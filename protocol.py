import json
from dataclasses import asdict, dataclass, field
from datetime import datetime

WRITE_CHAR = "0000ffe9-0000-1000-8000-00805f9b34fb"
NOTIFY_CHAR = "0000ffe4-0000-1000-8000-00805f9b34fb"
REQUEST_BOTTLE_DATA = bytes.fromhex("47540001ff")
REQUEST_WATER_LOGS = bytes.fromhex("4754000106")
RECORD_SIZE = 13


@dataclass(frozen=True)
class BottleStatus:
    battery: int
    charging: bool
    firmware_raw: int
    clock: datetime | None


@dataclass(frozen=True)
class WaterLog:
    at: datetime
    amount_ml: int
    tds: int
    temperature_raw: int
    is_drink: bool
    raw: str = field(default="", compare=False)


def parse_report(packet: bytes) -> tuple[str, int | bool] | None:
    if len(packet) <= 6 or packet[:2] != b"RT":
        return None
    if packet[5] == 2:
        return "battery", packet[6]
    if packet[5] == 23:
        return "charging", packet[6] != 0
    return None


def is_no_new_logs(packet: bytes) -> bool:
    return len(packet) > 6 and packet[:2] == b"RP" and packet[5] == 6 and packet[6] == 0


def clear_logs_command(record_count: int) -> bytes:
    return bytes.fromhex("525000040306") + (record_count * RECORD_SIZE).to_bytes(2, "big")


def is_bottle_status(packet: bytes) -> bool:
    return len(packet) > 31 and packet[:2] == b"RP" and packet[2] == 0 and packet[3] == 39


def parse_bottle_status(packet: bytes) -> BottleStatus:
    year, month, day, hour, minute, second = packet[9:15]
    try:
        clock = datetime(2000 + year, month, day, hour, minute, second)
    except ValueError:
        clock = None
    return BottleStatus(
        battery=packet[6],
        charging=packet[31] != 0,
        firmware_raw=int.from_bytes(packet[25:27], "big"),
        clock=clock,
    )


def is_first_log_packet(packet: bytes) -> bool:
    return len(packet) > 6 and packet[:2] == b"PT" and packet[5] == 6


def is_next_log_packet(packet: bytes) -> bool:
    return len(packet) > 2 and packet[1] == 6 and packet[:2] != b"PT"


def expected_log_count(first_packet: bytes) -> int:
    return int.from_bytes(first_packet[2:4], "big") // RECORD_SIZE


def parse_log_records(packet: bytes, start: int) -> list[WaterLog]:
    logs = []
    for i in range(start, len(packet) - RECORD_SIZE + 1, RECORD_SIZE):
        record = packet[i : i + RECORD_SIZE]
        year, month, day, hour, minute, second = record[:6]
        logs.append(
            WaterLog(
                at=datetime(2000 + year, month, day, hour, minute, second),
                amount_ml=int.from_bytes(record[6:8], "big"),
                tds=int.from_bytes(record[8:10], "big"),
                temperature_raw=record[10],
                is_drink=record[12] == 0,
                raw=record[:12].hex(),
            )
        )
    return logs


def _encode(value):
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(type(value))


def to_json(result: dict) -> str:
    plain = {
        "status": asdict(result["status"]) if result["status"] else None,
        "logs": [{k: v for k, v in asdict(log).items() if k != "raw"} for log in result["logs"]],
        "expected_logs": result["expected_logs"],
    }
    return json.dumps(plain, default=_encode, indent=2)
