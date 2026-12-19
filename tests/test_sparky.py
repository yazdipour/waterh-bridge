import asyncio
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from waterh.sparky import SparkyError, SparkyPublisher
from waterh.store import Store
from tests.fake_sparky import FakeSparky

BERLIN = timezone(timedelta(hours=1))
SIP = (datetime(2026, 12, 19, 16, 35, 3, tzinfo=BERLIN), 30)
OLD = (datetime(2026, 12, 18, 9, 0, 0, tzinfo=BERLIN), 25)


def connected(tmp_path) -> Store:
    store = Store(tmp_path / "w.db")
    store.save_sparky("http://sparky.local:3004/", "key", date(2026, 12, 19))
    return store


def push(store, server, drinks):
    return asyncio.run(SparkyPublisher(store, server.transport).push(drinks))


def test_sip_is_sent_as_custom_water_amount(tmp_path):
    server = FakeSparky()
    assert push(connected(tmp_path), server, [SIP]) == 1
    request = server.requests[0]
    assert str(request.url) == "http://sparky.local:3004/api/v2/measurements/water-intake/custom"
    body = server.added()[0]
    assert (body["entry_date"], body["water_ml"]) == ("2026-12-19", 30)
    uuid.UUID(body["client_id"])


def test_same_instant_gives_same_id_in_any_timezone():
    at, amount = SIP
    assert SparkyPublisher.client_id(at, amount) == SparkyPublisher.client_id(at.astimezone(timezone.utc), amount)


def test_sips_are_sent_once(tmp_path):
    server, store = FakeSparky(), connected(tmp_path)
    push(store, server, [SIP])
    assert push(store, server, [SIP]) == 0
    assert len(server.added()) == 1


def test_sips_from_before_connecting_are_not_sent(tmp_path):
    server = FakeSparky()
    assert push(connected(tmp_path), server, [OLD]) == 0


def test_failed_sip_is_retried(tmp_path):
    server, store = FakeSparky(), connected(tmp_path)
    server.fail = True
    with pytest.raises(SparkyError):
        push(store, server, [SIP])
    server.fail = False
    assert push(store, server, [SIP]) == 1


def test_nothing_happens_when_not_connected(tmp_path):
    server = FakeSparky()
    assert push(Store(tmp_path / "w.db"), server, [SIP]) == 0
    assert server.requests == []
