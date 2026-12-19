import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from html import escape
from itertools import groupby
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

import bottle
import sparky
from store import Store
from waterh_api import ApiError, WaterHApi


DEFAULT_SYNC_INTERVAL = 900


def serialise_log(log) -> dict:
    return {"at": log.at.isoformat(), "amount_ml": log.amount_ml, "tds": log.tds,
            "temperature_raw": log.temperature_raw, "is_drink": log.is_drink}


def describe_sync(last_sync: dict | None) -> str:
    if not last_sync:
        return "Bottle not checked yet"
    at = last_sync["at"][11:16]
    if last_sync.get("error"):
        return f"Sync failed at {at}: {last_sync['error']}"
    if last_sync.get("sparky_error"):
        return f"SparkyFitness sync failed at {at}: {last_sync['sparky_error']}"
    return f"Bottle checked at {at}"


def render_history(drinks: list[tuple[datetime, int]]) -> str:
    if not drinks:
        return "<p>No sips yet. Take a drink and wait for the next sync.</p>"
    sections = []
    for day, group in groupby(sorted(drinks, reverse=True), key=lambda drink: drink[0].date()):
        sips = list(group)
        items = "".join(f"<li><time>{at:%H:%M}</time><b>{amount} ml</b></li>" for at, amount in sips)
        total = sum(amount for _, amount in sips)
        sections.append(f"<h3>{day:%A %d %B}<span>{total} ml</span></h3><ul>{items}</ul>")
    return "".join(sections)


def icon(path: str) -> str:
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"'
            f' stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{path}</svg>')


REFRESH_ICON = icon('<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>')
SETTINGS_ICON = icon('<path d="M4 7h10m4 0h2M4 17h2m4 0h10"/><circle cx="16" cy="7" r="2"/>'
                     '<circle cx="8" cy="17" r="2"/>')
BACK_ICON = icon('<path d="M19 12H5m7-7-7 7 7 7"/>')


def layout(title: str, actions: str, body: str) -> str:
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width"><title>{title}</title>'
        '<link rel="icon" href="/static/brand/icon.webp"><link rel="stylesheet" href="/static/style.css">'
        f'<header><img src="/static/brand/icon.webp" alt=""><strong>{title}</strong>{actions}</header>'
        f'<main>{body}</main></html>'
    )


def render_settings(logged_in: bool, sparky_url: str | None, mac: str | None, message: str = "") -> str:
    back = f'<a class="round" href="/" aria-label="Back">{BACK_ICON}</a>'
    if not logged_in:
        return layout("Settings", back, '<p>Log in on the <a href="/">front page</a> to see your settings.</p>')
    account = '<form class="stack" method="post" action="/logout"><button>Log out</button></form>'
    notice = f'<p class="notice" role="alert">{escape(message)}</p>' if message else ""
    if sparky_url:
        sparky_box = (f"<p>Connected to {escape(sparky_url)}</p>"
                      '<form class="stack" method="post" action="/settings/sparky/disconnect">'
                      "<button>Disconnect</button></form>")
    else:
        sparky_box = ('<form class="stack" method="post" action="/settings/sparky">'
                      '<input name="url" type="url" placeholder="Server address, like http://192.168.1.10:3004"'
                      ' aria-label="SparkyFitness address" required>'
                      '<input name="token" type="password" placeholder="API key" aria-label="SparkyFitness API key"'
                      ' autocomplete="off" required><button>Save</button></form>')
    opened = " open" if message else ""
    return layout("Settings", back,
                  f"{notice}<details{opened}><summary>SparkyFitness</summary>{sparky_box}</details>"
                  f"<h3>Bottle</h3><p>{f'MAC {escape(mac)}' if mac else 'No bottle found yet'}</p>"
                  f"<h3>WaterH account</h3>{account}")


def render(logged_in: bool, drinks: list[tuple[datetime, int]], today, last_sync: dict | None,
           message: str = "") -> str:
    actions = (
        f'<form method="post" action="/refresh"><button class="round" aria-label="Refresh">{REFRESH_ICON}</button></form>'
        f'<a class="round" href="/settings" aria-label="Settings">{SETTINGS_ICON}</a>')
    login = "" if logged_in else (
        '<form class="login" method="post" action="/login">'
        '<input name="email" type="email" placeholder="Email" aria-label="Email" autocomplete="username" required>'
        '<input name="password" type="password" placeholder="Password" aria-label="Password"'
        ' autocomplete="current-password" required><button>Log in</button></form>')
    total = sum(amount for at, amount in drinks if at.date() == today)
    notice = f'<p class="notice" role="alert">{escape(message)}</p>' if message else ""
    if not logged_in:
        return layout("WaterH", actions, f"{notice}{login}")
    return layout("WaterH", actions, (
        f'{notice}<section class="today"><div><h2>Today: {total} ml</h2>'
        f'<p>{escape(describe_sync(last_sync))}</p></div>'
        '<img src="/static/brand/bottle.png" alt="WaterH Boost bottle"></section>'
        f'{render_history(drinks)}'
    ))


def create_app(store: Store, api: WaterHApi, run_sync, interval: float, sparky_transport=None) -> FastAPI:
    state = {"last_sync": None}
    lock = asyncio.Lock()

    async def do_sync() -> dict | None:
        async with lock:
            if not api.logged_in():
                return None
            try:
                outcome = await run_sync()
            except Exception as error:
                outcome = {"cleared": False, "error": f"{type(error).__name__}: {error}", "status": None, "new_logs": 0}
            if outcome["status"]:
                outcome["status"] = {**asdict(outcome["status"]), "clock": str(outcome["status"].clock)}
            outcome["sparky_error"] = None
            if store.load_sparky():
                drinks, _ = await recent_drinks()
                try:
                    await sparky.push(store, drinks, transport=sparky_transport)
                except sparky.SparkyError as error:
                    outcome["sparky_error"] = str(error)
            state["last_sync"] = {"at": datetime.now().isoformat(timespec="seconds"), **outcome}
            return state["last_sync"]

    async def loop():
        while True:
            await do_sync()
            await asyncio.sleep(interval)

    @asynccontextmanager
    async def lifespan(_):
        task = asyncio.create_task(loop()) if interval > 0 else None
        yield
        if task:
            task.cancel()

    app = FastAPI(lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

    @app.middleware("http")
    async def reject_cross_site(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method == "POST" and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "cross-site request"}, status_code=403)
        return await call_next(request)

    def bottle_mac() -> str | None:
        known = store.load_bottle()
        return known["mac"] if known else None

    async def recent_drinks() -> tuple[list[tuple[datetime, int]], str]:
        if api.logged_in():
            try:
                end = int(time.time()) + 86400
                history = await api.get_logs(end - 8 * 86400, end)
                return [
                    (datetime.fromisoformat(entry["date_created"]).astimezone(api.zone), entry["amount"])
                    for entry in history["data"]
                ], ""
            except ApiError as error:
                message = f"Server history unavailable: {error}"
        else:
            message = ""
        local = [(log.at.replace(tzinfo=api.zone), log.amount_ml) for log in store.list_logs(bottle_mac()) if log.is_drink]
        return local, message

    async def page(message: str = "", status_code: int = 200) -> HTMLResponse:
        drinks, history_message = await recent_drinks()
        today = datetime.now(api.zone).date()
        html = render(api.logged_in(), drinks, today, state["last_sync"], message or history_message)
        return HTMLResponse(html, status_code)

    @app.get("/", response_class=HTMLResponse)
    async def index():
        return await page()

    def settings_page(message: str = "", status_code: int = 200) -> HTMLResponse:
        connection = store.load_sparky()
        url = connection["url"] if connection else None
        return HTMLResponse(render_settings(api.logged_in(), url, bottle_mac(), message), status_code)

    @app.get("/settings", response_class=HTMLResponse)
    async def settings():
        return settings_page()

    @app.post("/settings/sparky")
    async def connect_sparky(url: str = Form(), token: str = Form()):
        if not api.logged_in():
            return settings_page(status_code=401)
        url, token = url.strip(), token.strip()
        today = datetime.now(api.zone).date()
        try:
            await sparky.check(url, token, today, transport=sparky_transport)
        except sparky.SparkyError as error:
            return settings_page(f"Could not connect to SparkyFitness: {error}", 400)
        previous = store.load_sparky()
        store.save_sparky(url, token, previous["since"] if previous else today)
        return RedirectResponse("/settings", status_code=303)

    @app.post("/settings/sparky/disconnect")
    async def disconnect_sparky():
        store.clear_sparky()
        return RedirectResponse("/settings", status_code=303)

    @app.post("/refresh")
    async def refresh():
        await do_sync()
        return RedirectResponse("/", status_code=303)

    @app.post("/login")
    async def login(background: BackgroundTasks, email: str = Form(), password: str = Form()):
        try:
            async with lock:
                await api.login(email, password)
        except ApiError:
            return await page("Login failed", 401)
        background.add_task(do_sync)
        return RedirectResponse("/", status_code=303)

    @app.post("/logout")
    async def logout():
        async with lock:
            api.logout()
            state["last_sync"] = None
        return RedirectResponse("/", status_code=303)

    @app.get("/api/status")
    async def status():
        return {"logged_in": api.logged_in(), "last_sync": state["last_sync"]}

    @app.post("/api/sync")
    async def sync_now():
        return await do_sync()

    @app.get("/api/logs")
    async def logs():
        return [serialise_log(log) for log in store.list_logs(bottle_mac())]

    @app.get("/api/server-logs")
    async def server_logs(days: int = 7):
        end = int(time.time())
        try:
            return await api.get_logs(end - days * 86400, end)
        except ApiError as error:
            raise HTTPException(502 if api.logged_in() else 401, str(error))

    return app


def build() -> FastAPI:
    credentials = json.loads(Path(os.getenv("SECRETS_PATH", "secrets.json")).read_text())
    db = Path(os.getenv("DB_PATH", "data/waterh.db"))
    db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(db)
    api = WaterHApi(credentials["client_id"], credentials["client_secret"], store, os.getenv("TZ", "Europe/Berlin"))

    async def run_sync():
        return await bottle.check(store, api)

    return create_app(store, api, run_sync, float(os.getenv("SYNC_INTERVAL", DEFAULT_SYNC_INTERVAL)))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(build(), host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8080")))
