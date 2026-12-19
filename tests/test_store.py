from datetime import date, datetime

from waterh import protocol
from waterh.store import Store


def log(hour: int, amount: int, is_drink: bool = True) -> protocol.WaterLog:
    return protocol.WaterLog(
        at=datetime(2026, 12, 19, hour, 0, 0), amount_ml=amount, tds=0, temperature_raw=0, is_drink=is_drink
    )


def test_saved_logs_come_back_in_time_order(tmp_path):
    store = Store(tmp_path / "w.db")
    store.save_logs("AA", [log(12, 200), log(9, 100)])
    assert [entry.amount_ml for entry in store.list_logs("AA")] == [100, 200]


def test_saving_same_logs_twice_adds_nothing(tmp_path):
    store = Store(tmp_path / "w.db")
    assert store.save_logs("AA", [log(9, 100), log(12, 200)]) == 2
    assert store.save_logs("AA", [log(9, 100), log(12, 200), log(15, 50)]) == 1
    assert len(store.list_logs("AA")) == 3


def test_logs_are_kept_per_bottle(tmp_path):
    store = Store(tmp_path / "w.db")
    store.save_logs("AA", [log(9, 100)])
    store.save_logs("BB", [log(9, 300)])
    assert [entry.amount_ml for entry in store.list_logs("BB")] == [300]


def test_all_fields_round_trip(tmp_path):
    store = Store(tmp_path / "w.db")
    original = protocol.WaterLog(
        at=datetime(2026, 12, 19, 9, 15, 30), amount_ml=180, tds=42, temperature_raw=2, is_drink=False
    )
    store.save_logs("AA", [original])
    assert store.list_logs("AA") == [original]


def test_data_survives_reopening(tmp_path):
    path = tmp_path / "w.db"
    Store(path).save_logs("AA", [log(9, 100)])
    assert len(Store(path).list_logs("AA")) == 1


def test_new_logs_are_unposted_until_marked(tmp_path):
    store = Store(tmp_path / "w.db")
    store.save_logs("AA", [log(9, 100), log(12, 200)])
    store.mark_posted("AA", [log(9, 100)])
    assert store.unposted_logs("AA") == [log(12, 200)]


def test_saving_again_keeps_posted_state(tmp_path):
    store = Store(tmp_path / "w.db")
    store.save_logs("AA", [log(9, 100)])
    store.mark_posted("AA", [log(9, 100)])
    store.save_logs("AA", [log(9, 100)])
    assert store.unposted_logs("AA") == []


def test_raw_record_round_trips(tmp_path):
    store = Store(tmp_path / "w.db")
    store.save_logs("AA", [protocol.WaterLog(datetime(2026, 12, 19, 9), 100, 0, 0, True, raw="abcd")])
    assert store.list_logs("AA")[0].raw == "abcd"


def test_tokens_are_saved_and_cleared(tmp_path):
    store = Store(tmp_path / "w.db")
    assert store.load_tokens() is None
    store.save_tokens("a", "r", 7)
    assert Store(tmp_path / "w.db").load_tokens() == {"access_token": "a", "refresh_token": "r", "user_id": 7}
    store.clear_tokens()
    assert store.load_tokens() is None


def test_each_account_has_its_own_data(tmp_path):
    store = Store(tmp_path / "w.db")
    store.save_tokens("a", "r", 7)
    store.save_logs("AA", [log(9, 100)])
    store.save_bottle("addr", "waterh", "AA")
    store.save_sparky("http://mine", "key", date(2026, 12, 19))
    store.mark_sent("sip")

    store.save_tokens("a", "r", 8)
    assert store.list_logs("AA") == []
    assert store.unposted_logs("AA") == []
    assert store.load_bottle() is None
    assert store.load_sparky() is None
    assert not store.was_sent("sip")

    store.save_tokens("a", "r", 7)
    assert len(store.list_logs("AA")) == 1
    assert store.load_sparky()["url"] == "http://mine"
    assert store.was_sent("sip")
