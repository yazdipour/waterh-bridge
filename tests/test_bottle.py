import asyncio
from dataclasses import dataclass
from datetime import datetime

import bottle
from store import Store
from tests.fakes import FakeBottle, FakeServer
from tests.packets import first_log_packet, record, status_packet
from waterh_api import WaterHApi

MAC = "AA:BB:CC:DD:EE:FF"
MAC_UUID = "00000000-1111-2222-3333-444444444444"


@dataclass
class Device:
    address: str
    name: str = "WaterH-Boost-24oz"


def setup(tmp_path, logged_in=True):
    server = FakeServer()
    store = Store(tmp_path / "w.db")
    api = WaterHApi("cid", "secret", store, "Europe/Berlin", transport=server.transport)
    if logged_in:
        asyncio.run(api.login("me@example.com", "pw"))
    return server, store, api


def check(store, api, device):
    sips = [record(datetime(2026, 12, 19, 8), 100)]
    fake = FakeBottle(status_packet(), [first_log_packet(1, sips)])

    async def find():
        return device

    result = asyncio.run(bottle.check(store, api, find=find, client_factory=fake, settle=0, timeout=0.2))
    return fake, result


def server_entry(mac=MAC.lower(), source="waterh-boost-24oz"):
    return {"amount": 1, "date_created": "2026-12-19T00:00:00.000000Z", "mac_address": mac, "source_id": source}


def test_missing_bottle_is_reported(tmp_path):
    _, store, api = setup(tmp_path)
    fake, result = check(store, api, None)
    assert result["error"] == "Bottle not found"
    assert fake.writes == []


def test_linux_address_is_the_mac(tmp_path):
    server, store, api = setup(tmp_path, logged_in=False)
    fake, _ = check(store, api, Device(MAC.lower()))
    assert store.load_bottle() == {"address": MAC.lower(), "name": "waterh-boost-24oz", "mac": MAC}
    assert len(store.list_logs(MAC)) == 1


def test_other_addresses_take_the_mac_from_server_history(tmp_path):
    server, store, api = setup(tmp_path)
    server.history = [server_entry("aa:bb:cc:dd:ee:ff", "other-bottle"), server_entry()]
    check(store, api, Device(MAC_UUID))
    assert store.load_bottle()["mac"] == MAC
    assert server.posts()[0]["data"][0]["mac_address"] == MAC
    assert server.posts()[0]["data"][0]["source_id"] == "waterh-boost-24oz"


def test_known_mac_is_reused(tmp_path):
    server, store, api = setup(tmp_path)
    store.save_bottle(MAC_UUID, "waterh-boost-24oz", MAC)
    fake, _ = check(store, api, Device(MAC_UUID))
    assert [r.method for r in server.requests[1:]] == ["POST"]


def test_bottle_is_left_alone_while_mac_is_unknown(tmp_path):
    _, store, api = setup(tmp_path, logged_in=False)
    fake, result = check(store, api, Device(MAC_UUID))
    assert "Log in" in result["error"]
    assert fake.writes == []


def test_only_waterh_devices_match():
    assert bottle.is_waterh("WaterH-Boost-24oz")
    assert not bottle.is_waterh("ShaPhone")
    assert not bottle.is_waterh(None)
