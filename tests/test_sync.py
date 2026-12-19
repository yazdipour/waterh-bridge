import asyncio
from datetime import date, datetime

import httpx
import pytest

from waterh import protocol
from waterh.sparky import SparkyPublisher
from waterh.sync import SyncService
from waterh.store import Store
from tests.fakes import FakeBottle, FakeScanner, FakeServer
from tests.packets import first_log_packet, record
from waterh.waterh_api import WaterHApi

SIP = record(datetime(2026, 12, 19, 8), 100)
REFILL = record(datetime(2026, 12, 19, 9), 500, is_drink=False)
MAC = "AA:BB:CC:DD:EE:FF"


def setup(tmp_path, logged_in=True):
    server = FakeServer()
    store = Store(tmp_path / "w.db")
    api = WaterHApi("cid", "secret", store, "Europe/Berlin", transport=server.transport)
    if logged_in:
        asyncio.run(api.login("me@example.com", "pw"))
    return server, store, api


class Device:
    address = MAC
    name = "WaterH-Boost-24oz"


def check(store, api, bottle, timeout=0.2):
    service = SyncService(store, api, SparkyPublisher(store), FakeScanner(Device()), bottle, 0, timeout)
    result = asyncio.run(service.run())
    return result


def run(store, api, records, total=None):
    bottle = FakeBottle([first_log_packet(total or len(records), records)] if records else [])
    return bottle, check(store, api, bottle)


def cleared(bottle) -> list[str]:
    return [w.hex() for w in bottle.writes if w.startswith(b"RP")]


def test_saves_posts_then_clears(tmp_path):
    server, store, api = setup(tmp_path)
    bottle, result = run(store, api, [SIP, REFILL])
    assert [log.amount_ml for log in store.list_logs(MAC)] == [100, 500]
    assert [entry["amount"] for entry in server.posts()[0]["data"]] == [100]
    assert store.unposted_logs(MAC) == []
    assert cleared(bottle) == ["525000040306001a"]
    assert result.cleared is True


def test_failed_post_keeps_logs_on_bottle_and_retries(tmp_path):
    server, store, api = setup(tmp_path)
    server.fail_posts = True
    bottle, result = run(store, api, [SIP])
    assert cleared(bottle) == []
    assert len(store.unposted_logs(MAC)) == 1
    assert result.error

    server.fail_posts = False
    bottle, _ = run(store, api, [SIP])
    assert store.unposted_logs(MAC) == []
    assert cleared(bottle) == ["525000040306000d"]


def test_incomplete_read_is_never_cleared(tmp_path):
    server, store, api = setup(tmp_path)
    bottle, _ = run(store, api, [SIP], total=2)
    assert cleared(bottle) == []


def test_already_posted_logs_are_not_posted_twice(tmp_path):
    server, store, api = setup(tmp_path)
    run(store, api, [SIP])
    bottle, _ = run(store, api, [SIP])
    assert len(server.posts()) == 1
    assert cleared(bottle) == ["525000040306000d"]


def test_backlog_is_posted_even_when_bottle_is_empty(tmp_path):
    server, store, api = setup(tmp_path)
    store.save_logs(MAC, protocol.parse_log_records(bytes([13, 6]) + SIP, 2))
    run(store, api, [])
    assert len(server.posts()) == 1
    assert store.unposted_logs(MAC) == []


def test_empty_bottle_is_not_cleared_but_backlog_is_posted(tmp_path):
    server, store, api = setup(tmp_path)
    store.save_logs(MAC, protocol.parse_log_records(bytes([13, 6]) + SIP, 2))
    bottle = FakeBottle([bytes.fromhex("52500003020600")])
    result = check(store, api, bottle, timeout=1)
    assert len(server.posts()) == 1
    assert cleared(bottle) == []
    assert result.cleared is False


def test_logged_out_does_not_touch_the_bottle(tmp_path):
    server, store, api = setup(tmp_path, logged_in=False)
    bottle, result = run(store, api, [SIP])
    assert result is None
    assert bottle.writes == []


def test_refill_only_batch_is_cleared_without_posting(tmp_path):
    server, store, api = setup(tmp_path)
    bottle, result = run(store, api, [REFILL])
    assert server.posts() == []
    assert cleared(bottle) == ["525000040306000d"]
    assert result.error is None


def test_record_with_impossible_date_is_kept_and_does_not_block_clearing(tmp_path):
    server, store, api = setup(tmp_path)
    broken = bytes([26, 0, 0, 0, 0, 0]) + SIP[6:]
    bottle, result = run(store, api, [broken, SIP])
    assert store.list_bad_records(MAC) == [broken[:12].hex()]
    assert [log.amount_ml for log in store.list_logs(MAC)] == [100]
    assert cleared(bottle) == ["525000040306001a"]


def test_saved_bottle_is_the_only_one_looked_for(tmp_path):
    server, store, api = setup(tmp_path)
    store.save_bottle("saved-address", "waterh-boost-24oz", MAC)
    scanner = FakeScanner()
    asyncio.run(SyncService(store, api, SparkyPublisher(store), scanner).run())
    assert scanner.asked_for == "saved-address"


@pytest.mark.parametrize("reply", [
    httpx.Response(200, text="<html>maintenance</html>"),
    httpx.Response(200, json={"data": [{"amount": 1}]}),
])
def test_unexpected_server_reply_is_reported_not_raised(tmp_path, reply):
    server, store, api = setup(tmp_path)
    store.save_sparky("http://sparky.local", "key", date(2026, 1, 1))
    server.transport.handler = lambda request: reply
    result = asyncio.run(SyncService(store, api, SparkyPublisher(store), FakeScanner()).run())
    assert result.sparky_error
