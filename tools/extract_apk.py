import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ASSETS = {
    "res/font/montserrat_medium.ttf": "montserrat_medium.ttf",
    "res/font/montserrat_bold.ttf": "montserrat_bold.ttf",
    "res/drawable/img_boost_24_black.png": "bottle.png",
    "res/mipmap-xhdpi-v4/ic_launcher.webp": "icon.webp",
}
CLASS = "com.waterh.data.payloads.RefreshAccessTokenPayload"
DEFAULTS = r'\(i & 4\) != 0 \? "([^"]+)" : str3, \(i & 8\) != 0 \? "([^"]+)"'

apk = sys.argv[1]
root = Path(__file__).resolve().parents[1]
brand = root / "static/brand"
brand.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(apk) as archive:
    for source, target in ASSETS.items():
        (brand / target).write_bytes(archive.read(source))

with tempfile.TemporaryDirectory() as out:
    subprocess.run(["jadx", "-q", "--single-class", CLASS, "--single-class-output", out, apk], capture_output=True)
    code = next(Path(out).rglob("*.java")).read_text()
client_id, client_secret = re.search(DEFAULTS, code).groups()
(root / "secrets.json").write_text(json.dumps({"client_id": client_id, "client_secret": client_secret}))
(root / "secrets.json").chmod(0o600)
print("wrote secrets.json and static/brand/")
