import asyncio
import sys
from dataclasses import dataclass

from bleak import BleakClient, BleakScanner

from waterh import protocol


@dataclass
class ReadResult:
    logs: list[protocol.WaterLog]
    expected: int | None

    @property
    def complete(self) -> bool:
        return len(self.logs) == self.expected


class BottleScanner:
    @staticmethod
    def is_waterh(name: str | None) -> bool:
        return bool(name) and name.startswith("WaterH")

    async def find(self):
        return await BleakScanner.find_device_by_filter(
            lambda device, advert: self.is_waterh(advert.local_name or device.name), timeout=10
        )


class Bottle:
    def __init__(self, device, client_factory=BleakClient, settle: float = 1.5, timeout: float = 15.0):
        self.device = device
        self.client_factory = client_factory
        self.settle = settle
        self.timeout = timeout

    async def read(self, on_complete=None) -> ReadResult:
        result = ReadResult([], None)
        done = asyncio.Event()

        def on_packet(_, packet: bytearray):
            self._collect(result, bytes(packet))
            if result.expected is not None and len(result.logs) >= result.expected:
                done.set()

        async with self.client_factory(self.device) as client:
            await client.start_notify(protocol.NOTIFY_CHAR, on_packet)
            await asyncio.sleep(self.settle)
            await client.write_gatt_char(protocol.WRITE_CHAR, protocol.REQUEST_WATER_LOGS)
            try:
                await asyncio.wait_for(done.wait(), self.timeout)
            except asyncio.TimeoutError:
                pass
            if on_complete and result.complete:
                if await on_complete(result.logs) and result.logs:
                    await client.write_gatt_char(protocol.WRITE_CHAR, protocol.clear_logs_command(len(result.logs)))
                    await asyncio.sleep(self.settle)
        return result

    @staticmethod
    def _collect(result: ReadResult, data: bytes):
        print("rx", data.hex(), file=sys.stderr)
        if protocol.is_no_new_logs(data):
            result.expected = 0
        elif protocol.is_first_log_packet(data):
            result.expected = protocol.expected_log_count(data)
            result.logs.extend(protocol.parse_log_records(data, 6))
        elif protocol.is_next_log_packet(data):
            result.logs.extend(protocol.parse_log_records(data, 2))
