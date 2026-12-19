from datetime import datetime

RECORD_SIZE = 13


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
