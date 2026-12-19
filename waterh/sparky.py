import uuid
from datetime import date, datetime, timezone

import httpx

from waterh.store import Store

WATER_PATH = "/api/v2/measurements/water-intake"


class SparkyError(Exception):
    pass


class SparkyClient:
    def __init__(self, url: str, token: str, transport=None):
        if not url.startswith(("http://", "https://")):
            raise SparkyError("the address must start with http:// or https://")
        self.url = url.rstrip("/")
        self.token = token
        self.transport = transport

    async def check(self, day: date):
        await self._request("GET", f"{WATER_PATH}/{day.isoformat()}")

    async def add_water(self, day: date, amount_ml: int, client_id: str):
        body = {"entry_date": day.isoformat(), "water_ml": amount_ml, "client_id": client_id}
        await self._request("POST", f"{WATER_PATH}/custom", json=body)

    async def _request(self, method: str, path: str, **kwargs):
        headers = {"Authorization": f"Bearer {self.token}"}
        try:
            async with httpx.AsyncClient(base_url=self.url, transport=self.transport, timeout=15) as client:
                response = await client.request(method, path, headers=headers, **kwargs)
                response.raise_for_status()
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise SparkyError(str(error)) from error


class SparkyPublisher:
    def __init__(self, store: Store, transport=None):
        self.store = store
        self.transport = transport

    @staticmethod
    def client_id(at: datetime, amount_ml: int) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"waterh:{at.astimezone(timezone.utc).isoformat()}:{amount_ml}"))

    @property
    def url(self) -> str | None:
        settings = self.store.load_sparky()
        return settings["url"] if settings else None

    async def connect(self, url: str, token: str, today: date):
        await SparkyClient(url, token, self.transport).check(today)
        previous = self.store.load_sparky()
        self.store.save_sparky(url, token, previous["since"] if previous else today)

    def disconnect(self):
        self.store.clear_sparky()

    async def push(self, drinks: list[tuple[datetime, int]]) -> int:
        settings = self.store.load_sparky()
        if not settings:
            return 0
        client = SparkyClient(settings["url"], settings["token"], self.transport)
        sent = 0
        for at, amount in sorted(drinks):
            identifier = self.client_id(at, amount)
            if at.date() < settings["since"] or self.store.was_sent(identifier):
                continue
            await client.add_water(at.date(), amount, identifier)
            self.store.mark_sent(identifier)
            sent += 1
        return sent
