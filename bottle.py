import re
import time

from bleak import BleakClient, BleakScanner

import sync
from store import Store
from waterh_api import ApiError, WaterHApi

MAC_PATTERN = re.compile(r"([0-9A-F]{2}:){5}[0-9A-F]{2}")
MONTH = 30 * 86400


def is_waterh(name: str | None) -> bool:
    return bool(name) and name.startswith("WaterH")


async def scan():
    return await BleakScanner.find_device_by_filter(
        lambda device, advert: is_waterh(advert.local_name or device.name), timeout=10
    )


async def mac_from_server(api: WaterHApi, name: str) -> str | None:
    now = int(time.time())
    history = await api.get_logs(now - MONTH, now + 86400)
    return next(
        (entry["mac_address"].upper() for entry in history["data"]
         if entry.get("source_id") == name and entry.get("mac_address")),
        None,
    )


async def find_mac(store: Store, api: WaterHApi, address: str, name: str) -> str | None:
    if MAC_PATTERN.fullmatch(address.upper()):
        return address.upper()
    known = store.load_bottle()
    if known and known["address"] == address:
        return known["mac"]
    if api.logged_in():
        return await mac_from_server(api, name)
    return None


async def check(store: Store, api: WaterHApi, find=scan, client_factory=BleakClient,
                settle: float = 1.5, timeout: float = 15.0) -> dict:
    failed = {"cleared": False, "error": None, "status": None, "new_logs": 0}
    device = await find()
    if not device:
        return {**failed, "error": "Bottle not found"}
    name = (device.name or "WaterH").lower()
    try:
        mac = await find_mac(store, api, device.address, name)
    except ApiError as error:
        return {**failed, "error": str(error)}
    if not mac:
        return {**failed, "error": "Log in to WaterH once so the bottle's MAC can be found"}
    store.save_bottle(device.address, name, mac)
    return await sync.sync_once(
        device, mac, name, store, api, client_factory=client_factory, settle=settle, timeout=timeout
    )
