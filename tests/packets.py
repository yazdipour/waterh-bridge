from datetime import datetime

RECORD_SIZE = 13


def status_packet(battery=87, charging=False, firmware=0x0113, clock=(26, 12, 19, 10, 30, 5)) -> bytes:
    packet = bytearray(48)
    packet[0:2] = b"RP"
    packet[2] = 0
    packet[3] = 39
    packet[6] = battery
    packet[9:15] = bytes(clock)
    packet[25:27] = firmware.to_bytes(2, "big")
    packet[31] = 1 if charging else 0
    return bytes(packet)


def record(at: datetime, amount_ml: int, tds: int = 0, temperature: int = 0, is_drink: bool = True) -> bytes:
    return (
        bytes([at.year - 2000, at.month, at.day, at.hour, at.minute, at.second])
        + amount_ml.to_bytes(2, "big")
        + tds.to_bytes(2, "big")
        + bytes([temperature, 0, 0 if is_drink else 1])
    )


def first_log_packet(total_records: int, records: list[bytes]) -> bytes:
    body = b"".join(records)
    return b"PT" + (total_records * RECORD_SIZE).to_bytes(2, "big") + bytes([len(body)]) + b"\x06" + body


def next_log_packet(records: list[bytes]) -> bytes:
    body = b"".join(records)
    return bytes([len(body), 6]) + body
