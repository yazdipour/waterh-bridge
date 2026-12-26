import asyncio
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from waterh import views
from waterh.sparky import SparkyError
from waterh.sync import SyncService
from waterh.waterh_api import ApiError

STATIC = Path(__file__).resolve().parents[1] / "static"


class WebApp:
    def __init__(self, service: SyncService, interval: float):
        self.service = service
        self.api = service.api
        self.store = service.store
        self.interval = interval
        self.app = FastAPI(lifespan=self._lifespan)
        self.app.mount("/static", StaticFiles(directory=STATIC), name="static")
        self.app.middleware("http")(self._reject_cross_site)
        get, post = self.app.get, self.app.post
        get("/", response_class=HTMLResponse)(self.index)
        get("/settings", response_class=HTMLResponse)(self.settings)
        post("/settings/goal")(self.set_goal)
        post("/settings/sparky")(self.connect_sparky)
        post("/settings/sparky/disconnect")(self.disconnect_sparky)
        post("/settings/bottle/forget")(self.forget_bottle)
        post("/refresh")(self.refresh)
        post("/login")(self.login)
        post("/logout")(self.logout)
        get("/api/status")(self.status)
        post("/api/sync")(self.sync_now)
        get("/api/logs")(self.logs)
        get("/api/server-logs")(self.server_logs)

    @asynccontextmanager
    async def _lifespan(self, _):
        task = asyncio.create_task(self._loop()) if self.interval > 0 else None
        yield
        if task:
            task.cancel()

    async def _loop(self):
        while True:
            try:
                await self.service.run()
            except Exception:
                logging.exception("background sync failed")
            await asyncio.sleep(self.interval)

    async def _reject_cross_site(self, request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method == "POST" and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "cross-site request"}, status_code=403)
        return await call_next(request)

    async def _front_page(self, message: str = "", status_code: int = 200) -> HTMLResponse:
        drinks, history_message = await self.service.history()
        today = datetime.now(self.api.zone).date()
        html = views.render(
            self.api.logged_in(), drinks, today, self.service.last_result, message or history_message,
            goal=self.store.daily_goal()
        )
        return HTMLResponse(html, status_code)

    def _settings_page(self, message: str = "", status_code: int = 200) -> HTMLResponse:
        html = views.render_settings(
            self.api.logged_in(), self.service.sparky.url, self.service.bottle_mac, message, goal=self.store.daily_goal()
        )
        return HTMLResponse(html, status_code)

    async def index(self):
        return await self._front_page()

    async def settings(self):
        return self._settings_page()

    async def set_goal(self, ml: int = Form(gt=0, le=99999)):
        if not self.api.logged_in():
            return self._settings_page(status_code=401)
        self.store.save_daily_goal(ml)
        return RedirectResponse("/settings", status_code=303)

    async def connect_sparky(self, url: str = Form(), token: str = Form()):
        if not self.api.logged_in():
            return self._settings_page(status_code=401)
        try:
            await self.service.sparky.connect(url.strip(), token.strip(), datetime.now(self.api.zone).date())
        except SparkyError as error:
            return self._settings_page(f"Could not connect to SparkyFitness: {error}", 400)
        return RedirectResponse("/settings", status_code=303)

    async def disconnect_sparky(self):
        self.service.sparky.disconnect()
        return RedirectResponse("/settings", status_code=303)

    async def forget_bottle(self):
        await self.service.forget_bottle()
        return RedirectResponse("/settings", status_code=303)

    async def refresh(self):
        await self.service.run()
        return RedirectResponse("/", status_code=303)

    async def login(self, background: BackgroundTasks, email: str = Form(), password: str = Form()):
        try:
            await self.service.login(email, password)
        except ApiError:
            return await self._front_page("Login failed", 401)
        background.add_task(self.service.run)
        return RedirectResponse("/", status_code=303)

    async def logout(self):
        await self.service.logout()
        return RedirectResponse("/", status_code=303)

    def _last_sync(self) -> dict | None:
        last = self.service.last_result
        return asdict(last) if last else None

    async def status(self):
        return {"logged_in": self.api.logged_in(), "last_sync": self._last_sync()}

    async def sync_now(self):
        await self.service.run()
        return self._last_sync()

    async def logs(self):
        return [
            {"at": log.at.isoformat(), "amount_ml": log.amount_ml, "tds": log.tds,
             "temperature_raw": log.temperature_raw, "is_drink": log.is_drink}
            for log in self.store.list_logs(self.service.bottle_mac)
        ]

    async def server_logs(self, days: int = 7):
        end = int(time.time())
        try:
            return await self.api.get_logs(end - days * 86400, end)
        except ApiError as error:
            raise HTTPException(502 if self.api.logged_in() else 401, str(error))
