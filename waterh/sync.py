import asyncio
import re
import time
from dataclasses import dataclass
from datetime import datetime

from bleak import BleakClient

from waterh.bottle import Bottle, BottleScanner
from waterh.sparky import SparkyError, SparkyPublisher
from waterh.store import Store
from waterh.waterh_api import ApiError, WaterHApi

MAC_PATTERN = re.compile(r"([0-9A-F]{2}:){5}[0-9A-F]{2}")
DAY = 86400


@dataclass
class SyncResult:
    at: str
    new_logs: int = 0
    cleared: bool = False
    error: str | None = None
    sparky_error: str | None = None


class SyncService:
    def __init__(self, store: Store, api: WaterHApi, sparky: SparkyPublisher, scanner=None,
                 client_factory=BleakClient, settle: float = 1.5, timeout: float = 15.0):
        self.store = store
        self.api = api
        self.sparky = sparky
        self.scanner = scanner or BottleScanner()
        self.bottle_options = {"client_factory": client_factory, "settle": settle, "timeout": timeout}
        self.last_result: SyncResult | None = None
        self._lock = asyncio.Lock()

    @property
    def bottle_mac(self) -> str | None:
        known = self.store.load_bottle()
        return known["mac"] if known else None

    async def login(self, email: str, password: str):
        async with self._lock:
            await self.api.login(email, password)

    async def logout(self):
        async with self._lock:
            self.api.logout()
            self.last_result = None

    async def run(self) -> SyncResult | None:
        async with self._lock:
            if not self.api.logged_in():
                return None
            result = SyncResult(at=datetime.now().isoformat(timespec="seconds"))
            try:
                await self._check_bottle(result)
            except Exception as error:
                result.error = f"{type(error).__name__}: {error}"
            if self.sparky.url:
                drinks, _ = await self.history()
                try:
                    await self.sparky.push(drinks)
                except SparkyError as error:
                    result.sparky_error = str(error)
            self.last_result = result
            return result

    async def history(self) -> tuple[list[tuple[datetime, int]], str]:
        message = ""
        if self.api.logged_in():
            try:
                end = int(time.time()) + DAY
                history = await self.api.get_logs(end - 8 * DAY, end)
                return [
                    (datetime.fromisoformat(entry["date_created"]).astimezone(self.api.zone), entry["amount"])
                    for entry in history["data"]
                ], message
            except ApiError as error:
                message = f"Server history unavailable: {error}"
        local = [
            (log.at.replace(tzinfo=self.api.zone), log.amount_ml)
            for log in self.store.list_logs(self.bottle_mac)
            if log.is_drink
        ]
        return local, message

    async def _check_bottle(self, result: SyncResult):
        device = await self.scanner.find()
        if not device:
            result.error = "Bottle not found"
            return
        name = (device.name or "WaterH").lower()
        mac = await self._find_mac(device.address, name)
        if not mac:
            result.error = "Log in to WaterH once so the bottle's MAC can be found"
            return
        self.store.save_bottle(device.address, name, mac)
        uploaded = False

        async def on_complete(logs) -> bool:
            nonlocal uploaded
            result.new_logs = self.store.save_logs(mac, logs)
            uploaded = True
            accepted = await self._upload(mac, name, result)
            result.cleared = accepted and bool(logs)
            return accepted

        read = await Bottle(device, **self.bottle_options).read(on_complete)
        if not uploaded:
            result.new_logs = self.store.save_logs(mac, read.logs)
            await self._upload(mac, name, result)

    async def _upload(self, mac: str, source_id: str, result: SyncResult) -> bool:
        if not self.api.logged_in():
            return False
        pending = self.store.unposted_logs(mac)
        try:
            if pending:
                await self.api.post_logs(mac, source_id, pending)
                self.store.mark_posted(mac, pending)
        except ApiError as error:
            result.error = str(error)
            return False
        return True

    async def _find_mac(self, address: str, name: str) -> str | None:
        if MAC_PATTERN.fullmatch(address.upper()):
            return address.upper()
        known = self.store.load_bottle()
        if known and known["address"] == address:
            return known["mac"]
        if not self.api.logged_in():
            return None
        now = int(time.time())
        history = await self.api.get_logs(now - 30 * DAY, now + DAY)
        return next(
            (entry["mac_address"].upper() for entry in history["data"]
             if entry.get("source_id") == name and entry.get("mac_address")),
            None,
        )
