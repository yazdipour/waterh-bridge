import json
import os
from pathlib import Path

from waterh.sparky import SparkyPublisher
from waterh.store import Store
from waterh.sync import SyncService
from waterh.waterh_api import WaterHApi
from waterh.web import WebApp

DEFAULT_SYNC_INTERVAL = 900


def require_password(host: str, password: str | None):
    if host not in ("127.0.0.1", "localhost", "::1") and not password:
        raise SystemExit("Set WEB_PASSWORD before listening on the network")


def build():
    credentials = json.loads(Path(os.getenv("SECRETS_PATH", "secrets.json")).read_text())
    db = Path(os.getenv("DB_PATH", "data/waterh.db"))
    db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(db)
    api = WaterHApi(credentials["client_id"], credentials["client_secret"], store, os.getenv("TZ", "Europe/Berlin"))
    service = SyncService(store, api, SparkyPublisher(store))
    interval = float(os.getenv("SYNC_INTERVAL", DEFAULT_SYNC_INTERVAL))
    return WebApp(service, interval, os.getenv("WEB_PASSWORD")).app


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    require_password(host, os.getenv("WEB_PASSWORD"))
    uvicorn.run(build(), host=host, port=int(os.getenv("PORT", "8080")))
