from dataclasses import dataclass, field
from datetime import datetime

WRITE_CHAR = "0000ffe9-0000-1000-8000-00805f9b34fb"
NOTIFY_CHAR = "0000ffe4-0000-1000-8000-00805f9b34fb"
REQUEST_WATER_LOGS = bytes.fromhex("4754000106")
RECORD_SIZE = 13


@dataclass(frozen=True)
class WaterLog:
    at: datetime
    amount_ml: int
    tds: int
    temperature_raw: int
    is_drink: bool
    raw: str = field(default="", compare=False)


@dataclass(frozen=True)
class BadRecord:
    raw: str


def is_no_new_logs(packet: bytes) -> bool:
    return len(packet) > 6 and packet[:2] == b"RP" and packet[5] == 6 and packet[6] == 0


def clear_logs_command(record_count: int) -> bytes:
    return bytes.fromhex("525000040306") + (record_count * RECORD_SIZE).to_bytes(2, "big")


def is_first_log_packet(packet: bytes) -> bool:
    return len(packet) > 6 and packet[:2] == b"PT" and packet[5] == 6


def is_next_log_packet(packet: bytes) -> bool:
    return len(packet) > 2 and packet[1] == 6 and packet[:2] != b"PT"


def expected_log_count(first_packet: bytes) -> int:
    return int.from_bytes(first_packet[2:4], "big") // RECORD_SIZE


def parse_log_records(packet: bytes, start: int) -> list[WaterLog | BadRecord]:
    logs = []
    for i in range(start, len(packet) - RECORD_SIZE + 1, RECORD_SIZE):
        record = packet[i : i + RECORD_SIZE]
        year, month, day, hour, minute, second = record[:6]
        try:
            at = datetime(2000 + year, month, day, hour, minute, second)
        except ValueError:
            logs.append(BadRecord(record[:12].hex()))
            continue
        logs.append(
            WaterLog(
                at=at,
                amount_ml=int.from_bytes(record[6:8], "big"),
                tds=int.from_bytes(record[8:10], "big"),
                temperature_raw=record[10],
                is_drink=record[12] == 0,
                raw=record[:12].hex(),
            )
        )
    return logs
