import uuid
from datetime import date, datetime, timezone

import httpx

from store import Store

WATER_PATH = "/api/v2/measurements/water-intake"


class SparkyError(Exception):
    pass


def client_id(at: datetime, amount_ml: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"waterh:{at.astimezone(timezone.utc).isoformat()}:{amount_ml}"))


async def _request(url: str, token: str, method: str, path: str, transport, **kwargs):
    try:
        async with httpx.AsyncClient(base_url=url.rstrip("/"), transport=transport, timeout=15) as client:
            response = await client.request(method, path, headers={"Authorization": f"Bearer {token}"}, **kwargs)
            response.raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        raise SparkyError(str(error)) from error


async def check(url: str, token: str, day: date, transport=None):
    if not url.startswith(("http://", "https://")):
        raise SparkyError("the address must start with http:// or https://")
    await _request(url, token, "GET", f"{WATER_PATH}/{day.isoformat()}", transport)


async def push(store: Store, drinks: list[tuple[datetime, int]], transport=None) -> int:
    settings = store.load_sparky()
    if not settings:
        return 0
    sent = 0
    for at, amount in sorted(drinks):
        identifier = client_id(at, amount)
        if at.date() < settings["since"] or store.was_sent(identifier):
            continue
        body = {"entry_date": at.date().isoformat(), "water_ml": amount, "client_id": identifier}
        await _request(settings["url"], settings["token"], "POST", f"{WATER_PATH}/custom", transport, json=body)
        store.mark_sent(identifier)
        sent += 1
    return sent
