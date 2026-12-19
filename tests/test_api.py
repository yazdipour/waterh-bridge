import asyncio
import json
from datetime import datetime

import pytest

from waterh import protocol
from waterh.store import Store
from tests.fakes import FakeServer
from waterh.waterh_api import ApiError, WaterHApi


def make(tmp_path, server: FakeServer) -> WaterHApi:
    return WaterHApi("cid", "secret", Store(tmp_path / "w.db"), "Europe/Berlin", transport=server.transport)


def sip(amount: int = 30, is_drink: bool = True, raw: str = "aa") -> protocol.WaterLog:
    return protocol.WaterLog(datetime(2026, 12, 19, 16, 35, 3), amount, 0, 1, is_drink, raw=raw)


def test_login_sends_app_credentials_and_stores_tokens_not_password(tmp_path):
    server = FakeServer()
    api = make(tmp_path, server)
    asyncio.run(api.login("me@example.com", "hunter2-secret"))
    assert json.loads(server.requests[0].content) == {
        "email": "me@example.com",
        "password": "hunter2-secret",
        "grant_type": "password",
        "client_id": "cid",
        "client_secret": "secret",
    }
    assert api.logged_in()
    assert b"hunter2-secret" not in (tmp_path / "w.db").read_bytes()


def test_bad_password_raises(tmp_path):
    api = make(tmp_path, FakeServer())
    with pytest.raises(ApiError):
        asyncio.run(api.login("me@example.com", "wrong"))
    assert not api.logged_in()


def test_post_body_matches_the_phone_app(tmp_path):
    server = FakeServer()
    api = make(tmp_path, server)

    async def flow():
        await api.login("me@example.com", "pw")
        await api.post_logs("AA:BB:CC:DD:EE:FF", "waterh-boost-24oz", [sip(raw="aa"), sip(500, False, "bb")])

    asyncio.run(flow())
    assert server.posts() == [
        {
            "data": [
                {
                    "amount": 30,
                    "date_created": "2026-12-19T15:35:03+00:00",
                    "source_id": "waterh-boost-24oz",
                    "tds": 0,
                    "temperature": 10,
                    "mac_address": "AA:BB:CC:DD:EE:FF",
                }
            ],
            "ble_data": ["aa", "bb"],
        }
    ]
    request = server.requests[-1]
    assert request.headers["Authorization"] == "Bearer access1"
    assert request.headers["Time-Zone"] == "Europe/Berlin"


def test_expired_token_is_refreshed_once(tmp_path):
    server = FakeServer()
    api = make(tmp_path, server)

    async def flow():
        await api.login("me@example.com", "pw")
        server.expired_tokens.add("access1")
        await api.post_logs("M", "s", [sip()])

    asyncio.run(flow())
    refresh = json.loads(server.requests[-2].content)
    assert refresh["grant_type"] == "refresh_token"
    assert refresh["refresh_token"] == "refresh1"
    assert server.requests[-1].headers["Authorization"] == "Bearer access2"


def test_server_history_query(tmp_path):
    server = FakeServer()
    api = make(tmp_path, server)

    async def flow():
        await api.login("me@example.com", "pw")
        return await api.get_logs(1000, 2000)

    assert asyncio.run(flow()) == {"data": [], "metrics": []}
    url = server.requests[-1].url
    assert url.path == "/account/7/log"
    assert dict(url.params) == {"period": "daily", "date_finished_from": "1000", "date_finished_to": "2000"}
