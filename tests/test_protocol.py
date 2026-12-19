from datetime import datetime

import protocol
from tests.packets import first_log_packet, next_log_packet, record, status_packet


def test_request_commands_are_stable():
    assert protocol.REQUEST_BOTTLE_DATA.hex() == "47540001ff"
    assert protocol.REQUEST_WATER_LOGS.hex() == "4754000106"


def test_characteristic_uuids_are_stable():
    assert protocol.WRITE_CHAR == "0000ffe9-0000-1000-8000-00805f9b34fb"
    assert protocol.NOTIFY_CHAR == "0000ffe4-0000-1000-8000-00805f9b34fb"


def test_status_packet_is_recognised():
    assert protocol.is_bottle_status(status_packet())
    assert not protocol.is_bottle_status(first_log_packet(1, [record(datetime(2026, 12, 19), 100)]))


def test_status_packet_fields():
    status = protocol.parse_bottle_status(status_packet(battery=64, charging=True, firmware=0x0113))
    assert status.battery == 64
    assert status.charging is True
    assert status.firmware_raw == 0x0113
    assert status.clock == datetime(2026, 12, 19, 10, 30, 5)


def test_status_with_invalid_clock_has_no_clock():
    status = protocol.parse_bottle_status(status_packet(clock=(0, 0, 0, 0, 0, 0)))
    assert status.clock is None


def test_first_log_packet_gives_expected_count_and_records():
    sip = record(datetime(2026, 12, 19, 9, 15, 0), amount_ml=180, tds=42, temperature=2)
    packet = first_log_packet(3, [sip])
    assert protocol.is_first_log_packet(packet)
    assert not protocol.is_next_log_packet(packet)
    assert protocol.expected_log_count(packet) == 3
    assert protocol.parse_log_records(packet, 6) == [
        protocol.WaterLog(at=datetime(2026, 12, 19, 9, 15, 0), amount_ml=180, tds=42, temperature_raw=2, is_drink=True)
    ]


def test_next_log_packet_records_start_at_offset_two():
    first = record(datetime(2026, 12, 19, 11, 0, 0), 250)
    second = record(datetime(2026, 12, 19, 12, 0, 0), 120)
    packet = next_log_packet([first, second])
    assert protocol.is_next_log_packet(packet)
    assert [log.amount_ml for log in protocol.parse_log_records(packet, 2)] == [250, 120]


def test_refill_flag_is_not_a_drink():
    refill = record(datetime(2026, 12, 19, 13, 0, 0), 500, is_drink=False)
    assert protocol.parse_log_records(next_log_packet([refill]), 2)[0].is_drink is False


def test_incomplete_trailing_record_is_ignored():
    packet = next_log_packet([record(datetime(2026, 12, 19, 8, 0, 0), 100)]) + b"\x01\x02"
    assert len(protocol.parse_log_records(packet, 2)) == 1


def test_record_keeps_first_twelve_raw_bytes():
    sip = record(datetime(2026, 12, 19, 9, 15, 0), 180)
    assert protocol.parse_log_records(next_log_packet([sip]), 2)[0].raw == sip[:12].hex()


def test_clear_command_carries_byte_length_of_received_records():
    assert protocol.clear_logs_command(1).hex() == "525000040306000d"
    assert protocol.clear_logs_command(20).hex() == "5250000403060104"


def test_pushed_battery_and_charging_reports():
    assert protocol.parse_report(bytes.fromhex("52540003020257")) == ("battery", 87)
    assert protocol.parse_report(bytes.fromhex("52540003021701")) == ("charging", True)
    assert protocol.parse_report(bytes.fromhex("52500003020600")) is None


def test_no_new_logs_reply_is_recognised():
    assert protocol.is_no_new_logs(bytes.fromhex("52500003020600"))
    assert not protocol.is_no_new_logs(bytes.fromhex("52500003020601"))
    assert not protocol.is_no_new_logs(bytes.fromhex("52540003020257"))
