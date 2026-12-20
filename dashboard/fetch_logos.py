#!/usr/bin/env python3
"""Download party logos (Wikipedia / Wikimedia Commons thumbnails) into assets/logos/<party>.png."""
import json
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
out = HERE / "assets" / "logos"
out.mkdir(parents=True, exist_ok=True)
for party, url in json.loads((HERE / "assets" / "logo_sources.json").read_text(encoding="utf-8")).items():
    req = urllib.request.Request(url, headers={"User-Agent": "knesset-dashboard/0.1 (logo fetch)"})
    (out / f"{party}.png").write_bytes(urllib.request.urlopen(req, timeout=30).read())
    print("ok", party)
