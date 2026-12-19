# WaterH bridge

Reads a WaterH Boost smart bottle over Bluetooth, uploads sips to your WaterH account and, optionally, to [SparkyFitness](https://github.com/CodeWithCJ/SparkyFitness).

Unofficial project, not affiliated with WaterH. Tested with one Boost 24oz (firmware 1.1.3).

<img src="docs/screenshot.png" alt="Today's water total and sip history" width="360">

## Setup

The app's API credentials and artwork are not in this repository. Extract them from your own copy of the WaterH Android APK (needs [jadx](https://github.com/skylot/jadx)):

```sh
adb shell pm path com.waterh   # find base.apk, then adb pull it
python3 tools/extract_apk.py base.apk
```

## Run

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Or on a Linux host with BlueZ (the Docker setup has not been tested yet):

```sh
docker compose up -d --build
```

Open http://localhost:8080 and log in with your WaterH account. SparkyFitness is under settings. Set `TZ` to the time zone of your bottle.

To use the published image instead of building, run `docker compose pull` and then `docker compose up -d`. The image includes the app credentials from the `WATERH_SECRETS` Actions secret, so keep the package private. It has no artwork, so put `static/brand/` next to `docker-compose.yml`. Pushing a tag like `0.0.1` publishes a new image.

## Good to know

- After uploading, the bottle's sip log is cleared, just like the phone app does. Keep the phone's Bluetooth off so it does not take sips first.
- The bottle is checked every 15 minutes (`SYNC_INTERVAL`, in seconds).
- The web page has no password and keys are stored unencrypted in `data/`. Do not expose it to the internet.

## Test

```sh
.venv/bin/python -m pytest
```
