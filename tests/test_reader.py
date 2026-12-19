import asyncio
from datetime import datetime

from waterh import protocol
from waterh.bottle import Bottle
from tests.fakes import FakeBottle
from tests.packets import first_log_packet, next_log_packet, record


def run(bottle: FakeBottle, timeout: float = 1.0):
    return asyncio.run(Bottle("AA:BB", client_factory=bottle, settle=0, timeout=timeout).read())


def test_read_collects_all_logs_across_packets():
    sips = [record(datetime(2026, 12, 19, h, 0, 0), 100 + h) for h in (8, 9, 10)]
    bottle = FakeBottle([first_log_packet(3, sips[:1]), next_log_packet(sips[1:])])
    result = run(bottle)
    assert [log.amount_ml for log in result.logs] == [108, 109, 110]
    assert result.expected == 3


def test_read_sends_only_the_water_log_request():
    bottle = FakeBottle([first_log_packet(1, [record(datetime(2026, 12, 19, 8), 100)])])
    run(bottle)
    assert bottle.writes == [protocol.REQUEST_WATER_LOGS]


def test_read_returns_partial_result_when_logs_never_complete():
    bottle = FakeBottle([first_log_packet(2, [record(datetime(2026, 12, 19, 8), 100)])])
    result = run(bottle, timeout=0.2)
    assert len(result.logs) == 1
    assert result.expected == 2


def test_read_with_no_logs_stored_returns_empty_list():
    bottle = FakeBottle([])
    result = run(bottle, timeout=0.2)
    assert result.logs == []
    assert result.expected is None


def test_read_stops_at_once_when_bottle_has_no_new_logs():
    bottle = FakeBottle([bytes.fromhex("52500003020600")])
    result = run(bottle, timeout=1)
    assert (result.logs, result.expected) == ([], 0)
