from datetime import timezone
from zoneinfo import ZoneInfo

import httpx

from waterh import protocol
from waterh.store import Store

BASE_URL = "https://api.waterh.com"
TOKEN_PATH = "/account/oauth/token/"


class ApiError(Exception):
    pass


class WaterHApi:
    def __init__(self, client_id: str, client_secret: str, store: Store, timezone_name: str,
                 base_url: str = BASE_URL, transport=None):
        self.credentials = {"client_id": client_id, "client_secret": client_secret}
        self.store = store
        self.zone = ZoneInfo(timezone_name)
        self.http = {"base_url": base_url, "transport": transport, "timeout": 30,
                     "headers": {"X-App-Version": "3.5.1", "Time-Zone": timezone_name}}

    def logged_in(self) -> bool:
        return self.store.load_tokens() is not None

    def logout(self):
        self.store.clear_tokens()

    async def login(self, email: str, password: str):
        body = await self._token({"email": email, "password": password, "grant_type": "password"})
        try:
            self.store.save_tokens(body["access_token"], body["refresh_token"], body["user"]["id"])
        except (KeyError, TypeError) as error:
            raise ApiError(f"unexpected login reply: {error!r}") from error

    async def post_logs(self, mac: str, source_id: str, logs: list[protocol.WaterLog]):
        if not any(log.is_drink for log in logs):
            return
        payload = {
            "data": [
                {
                    "amount": log.amount_ml,
                    "date_created": log.at.replace(tzinfo=self.zone).astimezone(timezone.utc).isoformat(),
                    "source_id": source_id,
                    "tds": log.tds,
                    "temperature": log.temperature_raw * 10,
                    "mac_address": mac,
                }
                for log in logs
                if log.is_drink
            ],
            "ble_data": [log.raw for log in logs],
        }
        await self._authorized("POST", json=payload)

    async def get_logs(self, start: int, end: int, period: str = "daily") -> dict:
        params = {"period": period, "date_finished_from": start, "date_finished_to": end}
        response = await self._authorized("GET", params=params)
        try:
            return response.json()
        except ValueError as error:
            raise ApiError("the server did not reply with JSON") from error

    async def _token(self, payload: dict) -> dict:
        try:
            async with httpx.AsyncClient(**self.http) as client:
                response = await client.post(TOKEN_PATH, json={**payload, **self.credentials})
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise ApiError(str(error)) from error

    async def _refresh(self):
        tokens = self.store.load_tokens()
        body = await self._token({"refresh_token": tokens["refresh_token"], "grant_type": "refresh_token"})
        self.store.save_tokens(
            body["access_token"], body.get("refresh_token") or tokens["refresh_token"], tokens["user_id"]
        )

    async def _authorized(self, method: str, **kwargs) -> httpx.Response:
        for attempt in (1, 2):
            tokens = self.store.load_tokens()
            if not tokens:
                raise ApiError("not logged in")
            try:
                async with httpx.AsyncClient(**self.http) as client:
                    response = await client.request(
                        method,
                        f"/account/{tokens['user_id']}/log",
                        headers={"Authorization": f"Bearer {tokens['access_token']}"},
                        **kwargs,
                    )
                    if response.status_code == 401 and attempt == 1:
                        await self._refresh()
                        continue
                    response.raise_for_status()
                    return response
            except httpx.HTTPError as error:
                raise ApiError(str(error)) from error
