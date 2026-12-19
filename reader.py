import asyncio
import sys

from bleak import BleakClient, BleakScanner

import protocol
from store import Store


async def read(
    address: str, timeout: float = 15.0, settle: float = 1.5, client_factory=BleakClient, on_complete=None
) -> dict:
    status = None
    logs = []
    reports = {}
    expected = None
    done = asyncio.Event()

    def on_packet(_, packet: bytearray):
        nonlocal status, expected
        data = bytes(packet)
        print("rx", data.hex(), file=sys.stderr)
        if report := protocol.parse_report(data):
            reports.update([report])
        elif protocol.is_no_new_logs(data):
            expected = 0
        elif protocol.is_bottle_status(data):
            status = protocol.parse_bottle_status(data)
        elif protocol.is_first_log_packet(data):
            expected = protocol.expected_log_count(data)
            logs.extend(protocol.parse_log_records(data, 6))
        elif protocol.is_next_log_packet(data):
            logs.extend(protocol.parse_log_records(data, 2))
        if expected is not None and len(logs) >= expected:
            done.set()

    async with client_factory(address) as client:
        await client.start_notify(protocol.NOTIFY_CHAR, on_packet)
        await asyncio.sleep(settle)
        await client.write_gatt_char(protocol.WRITE_CHAR, protocol.REQUEST_WATER_LOGS)
        try:
            await asyncio.wait_for(done.wait(), timeout)
        except asyncio.TimeoutError:
            pass
        if on_complete and len(logs) == expected:
            if await on_complete(logs) and logs:
                await client.write_gatt_char(protocol.WRITE_CHAR, protocol.clear_logs_command(len(logs)))
                await asyncio.sleep(settle)

    return {"status": status, "logs": logs, "expected_logs": expected, **reports}


async def scan(seconds: float = 8.0):
    found = await BleakScanner.discover(timeout=seconds, return_adv=True)
    for device, adv in found.values():
        print(device.address, adv.rssi, device.name or adv.local_name)


if __name__ == "__main__":
    if sys.argv[1] == "scan":
        asyncio.run(scan())
    else:
        address = sys.argv[1]
        result = asyncio.run(read(address))
        added = Store("waterh.db").save_logs(address, result["logs"])
        print(protocol.to_json(result))
        print(f"{added} new logs saved", file=sys.stderr)
