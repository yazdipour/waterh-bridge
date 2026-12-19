import asyncio
from datetime import datetime

import protocol
import sync
from store import Store
from tests.fakes import FakeBottle, FakeServer
from tests.packets import first_log_packet, record, status_packet
from waterh_api import WaterHApi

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


def run(store, api, records, total=None):
    packets = [first_log_packet(total or len(records), records)] if records else []
    bottle = FakeBottle(status_packet(), packets)
    result = asyncio.run(
        sync.sync_once("ADDR", MAC, "waterh-boost-24oz", store, api, client_factory=bottle, settle=0, timeout=0.2)
    )
    return bottle, result


def cleared(bottle) -> list[str]:
    return [w.hex() for w in bottle.writes if w.startswith(b"RP")]


def test_saves_posts_then_clears(tmp_path):
    server, store, api = setup(tmp_path)
    bottle, result = run(store, api, [SIP, REFILL])
    assert [log.amount_ml for log in store.list_logs(MAC)] == [100, 500]
    assert [entry["amount"] for entry in server.posts()[0]["data"]] == [100]
    assert store.unposted_logs(MAC) == []
    assert cleared(bottle) == ["525000040306001a"]
    assert result["cleared"] is True


def test_logged_out_keeps_logs_on_bottle(tmp_path):
    server, store, api = setup(tmp_path, logged_in=False)
    bottle, result = run(store, api, [SIP])
    assert len(store.unposted_logs(MAC)) == 1
    assert cleared(bottle) == []
    assert server.requests == []
    assert result["cleared"] is False


def test_failed_post_keeps_logs_on_bottle_and_retries(tmp_path):
    server, store, api = setup(tmp_path)
    server.fail_posts = True
    bottle, result = run(store, api, [SIP])
    assert cleared(bottle) == []
    assert len(store.unposted_logs(MAC)) == 1
    assert result["error"]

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


def test_pushed_battery_is_reported(tmp_path):
    server, store, api = setup(tmp_path)
    bottle = FakeBottle(bytes.fromhex("52540003020257"), [])
    result = asyncio.run(
        sync.sync_once("ADDR", MAC, "s", store, api, client_factory=bottle, settle=0, timeout=0.2)
    )
    assert result["battery"] == 87


def test_empty_bottle_is_not_cleared_but_backlog_is_posted(tmp_path):
    server, store, api = setup(tmp_path)
    store.save_logs(MAC, protocol.parse_log_records(bytes([13, 6]) + SIP, 2))
    bottle = FakeBottle(status_packet(), [bytes.fromhex("52500003020600")])
    result = asyncio.run(
        sync.sync_once("ADDR", MAC, "s", store, api, client_factory=bottle, settle=0, timeout=1)
    )
    assert len(server.posts()) == 1
    assert cleared(bottle) == []
    assert result["cleared"] is False
