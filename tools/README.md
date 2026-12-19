# Tools

One-time setup helpers. The running service does not use them.

`extract_apk.py` reads your own copy of the WaterH Android APK and writes what this repository does not ship:

- `secrets.json`: the app's API client ID and secret
- `static/brand/`: fonts, icon and bottle picture

```sh
python3 tools/extract_apk.py base.apk
```

It needs [jadx](https://github.com/skylot/jadx). The main [README](../README.md) shows how to get `base.apk`.
