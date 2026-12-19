import json
from datetime import datetime

import protocol


def test_report_json_shape_is_stable():
    result = {
        "status": protocol.BottleStatus(battery=87, charging=False, firmware_raw=275, clock=datetime(2026, 12, 19, 10, 30, 5)),
        "logs": [
            protocol.WaterLog(at=datetime(2026, 12, 19, 9, 15, 0), amount_ml=180, tds=42, temperature_raw=2, is_drink=True)
        ],
        "expected_logs": 1,
    }
    assert json.loads(protocol.to_json(result)) == {
        "status": {"battery": 87, "charging": False, "firmware_raw": 275, "clock": "2026-12-19T10:30:05"},
        "logs": [
            {"at": "2026-12-19T09:15:00", "amount_ml": 180, "tds": 42, "temperature_raw": 2, "is_drink": True}
        ],
        "expected_logs": 1,
    }


def test_report_json_allows_missing_status():
    assert json.loads(protocol.to_json({"status": None, "logs": [], "expected_logs": None}))["status"] is None
