from bleak import BleakClient

import reader
from store import Store
from waterh_api import ApiError, WaterHApi


async def sync_once(address: str, mac: str, source_id: str, store: Store, api: WaterHApi,
                    client_factory=BleakClient, settle: float = 1.5, timeout: float = 15.0) -> dict:
    outcome = {"cleared": False, "error": None, "status": None, "new_logs": 0}
    saved = False

    async def upload() -> bool:
        if not api.logged_in():
            return False
        pending = store.unposted_logs(mac)
        try:
            if pending:
                await api.post_logs(mac, source_id, pending)
                store.mark_posted(mac, pending)
        except ApiError as error:
            outcome["error"] = str(error)
            return False
        return True

    async def on_complete(logs) -> bool:
        nonlocal saved
        outcome["new_logs"] = store.save_logs(mac, logs)
        saved = True
        uploaded = await upload()
        outcome["cleared"] = uploaded and bool(logs)
        return uploaded

    result = await reader.read(
        address, timeout=timeout, settle=settle, client_factory=client_factory, on_complete=on_complete
    )
    outcome["status"] = result["status"]
    outcome["battery"] = result.get("battery")
    outcome["charging"] = result.get("charging")
    if not saved:
        outcome["new_logs"] = store.save_logs(mac, result["logs"])
        await upload()
    return outcome
