from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

import app
from waterh import protocol, views
from waterh.store import Store
from tests.fake_sparky import FakeSparky
from tests.fakes import FakeBottle, FakeScanner, FakeServer
from waterh.sparky import SparkyPublisher
from waterh.sync import SyncService
from waterh.web import WebApp
from waterh.waterh_api import WaterHApi


class Device:
    address = "AA:BB:CC:DD:EE:FF"
    name = "WaterH-Boost-24oz"


def make(tmp_path, sparky_server=None, **bottle_fakes):
    server = FakeServer()
    store = Store(tmp_path / "w.db")
    api = WaterHApi("cid", "secret", store, "Europe/Berlin", transport=server.transport)

    transport = sparky_server.transport if sparky_server else None
    options = {"scanner": FakeScanner(), **bottle_fakes}
    service = SyncService(store, api, SparkyPublisher(store, transport), **options)
    return TestClient(WebApp(service, interval=0).app), server


def test_front_page_shows_login_form_when_logged_out(tmp_path):
    client, _ = make(tmp_path)
    assert 'action="/login"' in client.get("/").text


def test_login_then_status_reports_logged_in(tmp_path):
    client, _ = make(tmp_path)
    response = client.post("/login", data={"email": "me@example.com", "password": "pw"})
    assert response.status_code == 200
    assert 'action="/login"' not in response.text
    assert client.get("/api/status").json()["logged_in"] is True


def test_bad_login_shows_error(tmp_path):
    client, _ = make(tmp_path)
    response = client.post("/login", data={"email": "me@example.com", "password": "wrong"})
    assert response.status_code == 401
    assert "Login failed" in response.text


def test_logout_forgets_tokens(tmp_path):
    client, _ = make(tmp_path)
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    client.post("/logout")
    assert client.get("/api/status").json()["logged_in"] is False


def test_manual_sync_updates_last_sync(tmp_path):
    client, _ = make(tmp_path)
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    assert client.post("/api/sync").json()["new_logs"] == 0
    assert client.get("/api/status").json()["last_sync"]["new_logs"] == 0


def test_local_and_server_logs_endpoints(tmp_path):
    client, _ = make(tmp_path)
    assert client.get("/api/logs").json() == []
    assert client.get("/api/server-logs").status_code == 401
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    assert client.get("/api/server-logs").json() == {"data": [], "metrics": []}


def test_cross_site_form_posts_are_rejected(tmp_path):
    client, _ = make(tmp_path)
    response = client.post("/logout", headers={"Origin": "http://evil.example"})
    assert response.status_code == 403


def entry(amount: int) -> dict:
    noon = datetime.now(ZoneInfo("Europe/Berlin")).replace(hour=12, minute=0, second=0, microsecond=0)
    return {"amount": amount, "date_created": noon.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z")}


def test_front_page_shows_server_history_and_todays_total(tmp_path):
    client, server = make(tmp_path)
    server.history = [entry(145), entry(30)]
    page = client.post("/login", data={"email": "me@example.com", "password": "pw"}).text
    assert "Today: 175 ml" in page
    assert "Peak: 175 ml" in page
    assert "145 ml" in page
    assert "12:00" in page


def test_front_page_uses_stylesheet_and_bottle_image(tmp_path):
    client, _ = make(tmp_path)
    page = client.post("/login", data={"email": "me@example.com", "password": "pw"}).text
    assert "Last 7 days" in page
    assert 'name="period"' not in page
    assert 'href="/static/style.css"' in page
    assert 'src="/static/brand/bottle.png"' in page
    assert client.get("/static/style.css").headers["content-type"].startswith("text/css")


def test_weekly_chart_includes_last_seven_local_dates_without_todays_sips():
    today = datetime(2026, 1, 3)
    drinks = [(today - timedelta(days=age), ml) for age, ml in [(1, 20), (1, 50), (6, 45), (7, 100)]]
    page = views.render(True, drinks, today.date(), None)
    assert "Today: 0 ml" in page
    assert "Last 7 days" in page
    assert "Peak: 70 ml" in page
    assert "Sun 28 Dec: 45 ml" in page
    assert "Fri 02 Jan: 70 ml" in page
    assert "Sat 27 Dec: 100 ml" not in page


def test_history_is_grouped_by_day_with_daily_total(tmp_path):
    client, server = make(tmp_path)
    server.history = [entry(145), entry(30)]
    page = client.post("/login", data={"email": "me@example.com", "password": "pw"}).text
    assert page.count("<h3>") == 1
    assert "175 ml</span></h3>" in page


def test_front_page_has_no_battery_line(tmp_path):
    client, _ = make(tmp_path)
    assert "Battery" not in client.get("/").text


def test_front_page_has_refresh_and_settings_buttons_but_no_logout(tmp_path):
    client, _ = make(tmp_path)
    page = client.post("/login", data={"email": "me@example.com", "password": "pw"}).text
    assert 'action="/refresh"' in page
    assert 'aria-label="Refresh"' in page
    assert 'href="/settings"' in page
    assert 'aria-label="Settings"' in page
    assert 'action="/logout"' not in page


def test_refresh_button_syncs_and_returns_to_front_page(tmp_path):
    client, _ = make(tmp_path)
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    response = client.post("/refresh", follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/")
    assert client.get("/api/status").json()["last_sync"]["new_logs"] == 0


def test_logout_lives_in_settings(tmp_path):
    client, _ = make(tmp_path)
    assert 'action="/logout"' not in client.get("/settings").text
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    assert 'action="/logout"' in client.get("/settings").text


def log_in(client, email="me@example.com"):
    return client.post("/login", data={"email": email, "password": "pw"})


def connect(client, token="key"):
    log_in(client)
    return client.post("/settings/sparky", data={"url": "http://sparky.local", "token": token})


def test_goal_setting_and_bar_tooltips(tmp_path):
    client, server = make(tmp_path)
    assert client.post("/settings/goal", data={"ml": 2500}).status_code == 401
    server.history = [entry(200)]
    page = client.post("/login", data={"email": "me@example.com", "password": "pw"}).text
    assert "Goal: 2,000 ml" in page
    today = datetime.now(ZoneInfo("Europe/Berlin"))
    assert f'data-tip="{today:%a %d %b}: 200 ml"' in page
    assert client.post("/settings/goal", data={"ml": 0}).status_code == 422
    settings = client.post("/settings/goal", data={"ml": 2500}).text
    assert 'value="2500"' in settings
    page = client.get("/").text
    assert "<progress" not in page
    assert 'class="goal-line"' in page
    assert "Goal: 2,500 ml" in page


def test_settings_show_app_version(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_VERSION", "0.0.2")
    client, _ = make(tmp_path)
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    assert "Version 0.0.2" in client.get("/settings").text


def test_settings_has_sparkyfitness_form(tmp_path):
    client, _ = make(tmp_path)
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    assert 'action="/settings/sparky"' in client.get("/settings").text


def test_connecting_sparkyfitness_never_shows_the_token_again(tmp_path):
    sparky_server = FakeSparky()
    client, _ = make(tmp_path, sparky_server)
    page = connect(client).text
    assert "Connected to http://sparky.local" in page
    assert "Bearer" not in page and 'value="key"' not in page
    assert 'action="/settings/sparky/disconnect"' in page


def test_wrong_token_is_not_saved(tmp_path):
    client, _ = make(tmp_path, FakeSparky())
    response = connect(client, "nope")
    assert response.status_code == 400
    assert "Could not connect" in response.text
    assert "Connected to" not in client.get("/settings").text


def test_non_http_address_is_refused(tmp_path):
    client, _ = make(tmp_path, FakeSparky())
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    response = client.post("/settings/sparky", data={"url": "sparky.local", "token": "key"})
    assert response.status_code == 400


def test_disconnect_removes_sparkyfitness(tmp_path):
    client, _ = make(tmp_path, FakeSparky())
    connect(client)
    assert "Connected to" not in client.post("/settings/sparky/disconnect").text


def test_sync_sends_todays_history_to_sparkyfitness(tmp_path):
    sparky_server = FakeSparky()
    client, server = make(tmp_path, sparky_server)
    server.history = [entry(145), entry(30)]
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    connect(client)
    client.post("/api/sync")
    client.post("/api/sync")
    assert sorted(body["water_ml"] for body in sparky_server.added()) == [30, 145]


def test_sparkyfitness_failure_is_shown(tmp_path):
    sparky_server = FakeSparky()
    bottle = FakeBottle([bytes.fromhex("52500003020600")])
    client, server = make(tmp_path, sparky_server, scanner=FakeScanner(Device()), client_factory=bottle, settle=0)
    server.history = [entry(145)]
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    connect(client)
    sparky_server.fail = True
    client.post("/api/sync")
    assert "SparkyFitness" in client.get("/").text


def test_sparkyfitness_box_is_collapsed_by_default(tmp_path):
    client, _ = make(tmp_path)
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    page = client.get("/settings").text
    assert "<details><summary>Daily water goal (ml)</summary>" in page
    assert "<details><summary>SparkyFitness</summary>" in page
    assert "<details><summary>Bottle</summary>" in page
    assert "<details><summary>WaterH account</summary>" in page
    assert "Version dev" in page
    assert 'href="https://github.com/yazdipour/waterh-bridge">GitHub</a>' in page
    assert 'href="https://github.com/sponsors/yazdipour">Donate ♥</a>' in page


def test_connected_sparkyfitness_shows_disconnect_instead_of_form(tmp_path):
    client, _ = make(tmp_path, FakeSparky())
    page = connect(client).text
    assert 'action="/settings/sparky/disconnect"' in page
    assert 'action="/settings/sparky"' not in page


def test_sparkyfitness_box_stays_open_to_show_an_error(tmp_path):
    client, _ = make(tmp_path, FakeSparky())
    assert "<details open><summary>SparkyFitness</summary>" in connect(client, "nope").text


def test_bottle_is_checked_every_fifteen_minutes_by_default():
    assert app.DEFAULT_SYNC_INTERVAL == 900


def test_settings_shows_the_bottle_mac_once_found(tmp_path):
    client, _ = make(tmp_path)
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    assert "No bottle found yet" in client.get("/settings").text
    Store(tmp_path / "w.db").save_bottle("addr", "waterh-boost-24oz", "AA:BB:CC:DD:EE:FF")
    assert "AA:BB:CC:DD:EE:FF" in client.get("/settings").text


def test_logged_out_page_shows_only_the_login_form(tmp_path):
    client, _ = make(tmp_path)
    store = Store(tmp_path / "w.db")
    store.save_bottle("addr", "waterh-boost-24oz", "MAC")
    store.save_logs("MAC", [protocol.WaterLog(datetime.now(), 94, 0, 0, True)])
    page = client.get("/").text
    assert 'action="/login"' in page
    assert "94 ml" not in page
    assert "Today" not in page
    assert "bottle.png" not in page


def test_logged_out_checks_neither_bottle_nor_sparkyfitness(tmp_path):
    sparky_server = FakeSparky()
    client, _ = make(tmp_path, sparky_server)
    connect(client)
    client.post("/logout")
    store = Store(tmp_path / "w.db")
    store.save_bottle("addr", "waterh-boost-24oz", "MAC")
    store.save_logs("MAC", [protocol.WaterLog(datetime.now(), 94, 0, 0, True)])
    assert client.post("/api/sync").json() is None
    assert sparky_server.added() == []


def test_login_checks_the_bottle_at_once_and_logout_forgets_it(tmp_path):
    client, _ = make(tmp_path)
    client.post("/login", data={"email": "me@example.com", "password": "pw"})
    assert client.get("/api/status").json()["last_sync"] is not None
    client.post("/logout")
    assert client.get("/api/status").json()["last_sync"] is None


def test_another_account_does_not_see_my_sparkyfitness(tmp_path):
    client, _ = make(tmp_path, FakeSparky())
    connect(client)
    client.post("/logout")
    log_in(client, "other@example.com")
    assert "Connected to" not in client.get("/settings").text
    client.post("/logout")
    log_in(client)
    assert "Connected to http://sparky.local" in client.get("/settings").text


def test_logged_out_settings_hide_account_data(tmp_path):
    client, _ = make(tmp_path, FakeSparky())
    connect(client)
    client.post("/logout")
    page = client.get("/settings").text
    assert "SparkyFitness" not in page and "Bottle" not in page
    response = client.post("/settings/sparky", data={"url": "http://sparky.local", "token": "key"})
    assert response.status_code == 401


def test_other_drinks_count_only_their_water(tmp_path):
    client, server = make(tmp_path)
    server.history = [{**entry(200), "water_amount": 120}]
    page = log_in(client).text
    assert "Today: 120 ml" in page


def test_forget_bottle_lets_a_new_one_be_found(tmp_path):
    client, _ = make(tmp_path)
    log_in(client)
    Store(tmp_path / "w.db").save_bottle("addr", "waterh-boost-24oz", "AA:BB:CC:DD:EE:FF")
    assert 'action="/settings/bottle/forget"' in client.get("/settings").text
    assert "No bottle found yet" in client.post("/settings/bottle/forget").text
