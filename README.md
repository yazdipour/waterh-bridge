# WaterH bridge

Reads a WaterH Boost smart bottle over Bluetooth, uploads sips to your WaterH account and, optionally, to [SparkyFitness](https://github.com/CodeWithCJ/SparkyFitness).

Unofficial project, not affiliated with WaterH. Tested with one Boost 24oz (firmware 1.1.3).

<img src="docs/screenshot.png" alt="Today's water total and sip history" width="360">

## 1. Run with Docker Compose

You need a Linux host with Bluetooth and BlueZ.

1. Download the compose file:

   ```sh
   mkdir waterh-bridge && cd waterh-bridge
   curl -O https://raw.githubusercontent.com/yazdipour/waterh-bridge/main/docker-compose.yml
   ```

2. Set the web page password, and set `TZ` in `docker-compose.yml` to the time zone of your bottle:

   ```sh
   echo 'WEB_PASSWORD=choose-a-password' > .env
   ```

3. Log in to the registry if the image is private, using a GitHub token with `read:packages`, then start:

   ```sh
   docker login ghcr.io
   docker compose pull
   docker compose up -d --no-build
   ```

4. Open `http://<host>:8080`. The browser asks for the password (any user name). Then log in with your WaterH account. SparkyFitness is under settings.

The image has no WaterH artwork. To show it, create `static/brand/` as described below and copy it next to `docker-compose.yml`.

## 2. Develop and rebuild it yourself

### Get the app credentials and artwork

They are not in this repository. Extract them from your own copy of the WaterH Android app with [jadx](https://github.com/skylot/jadx) installed:

```sh
adb shell pm path com.waterh        # prints the path of base.apk
adb pull <that path> base.apk
python3 tools/extract_apk.py base.apk
```

This writes `secrets.json` and `static/brand/`.

### Run and test

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python app.py             # http://localhost:8080
.venv/bin/python -m pytest
```

### Build the image

```sh
WEB_PASSWORD=choose-a-password docker compose up -d --build
```

To publish from a fork: store the content of `secrets.json` as the Actions secret `WATERH_SECRETS`, point `image:` at your registry, and push a tag.

```sh
gh secret set WATERH_SECRETS < secrets.json
git tag 0.0.1 && git push origin 0.0.1
```

The image contains those credentials, so keep the package private.

### How it works

- `waterh/bottle.py` finds and reads the bottle. `waterh/protocol.py` holds the packet format.
- `waterh/sync.py` runs one check: read, save, upload, clear, send to SparkyFitness.
- `waterh/web.py` and `waterh/views.py` are the web page.

The protocol was worked out from the decompiled Android app and checked against a real bottle.

## Good to know

- After uploading, the bottle's sip log is cleared, just like the phone app does. Keep the phone's Bluetooth off so it does not take sips first.
- The first `WaterH` bottle found is saved and only that one is read afterwards. Use "Forget bottle" in settings to replace it.
- The bottle is checked every 15 minutes (`SYNC_INTERVAL`, in seconds).
- A password is required when listening beyond localhost. Traffic is plain HTTP and keys are stored unencrypted in `data/`, so do not expose it to the internet.
