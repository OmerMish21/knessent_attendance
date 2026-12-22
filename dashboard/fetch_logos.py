#!/usr/bin/env python3
"""Download party logos (Wikipedia / Wikimedia Commons thumbnails) into assets/logos/<party>.png.
Skips logos already downloaded; backs off politely when Wikimedia rate-limits."""
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
out = HERE / "assets" / "logos"
out.mkdir(parents=True, exist_ok=True)
for party, url in json.loads((HERE / "assets" / "logo_sources.json").read_text(encoding="utf-8")).items():
    dest = out / f"{party}.png"
    if dest.exists():
        continue
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "LogoFetcher/0.2 (one-off thumbnail download; python-urllib)"})
            dest.write_bytes(urllib.request.urlopen(req, timeout=30).read())
            print("ok", party)
            break
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(10 * (attempt + 1))
    time.sleep(4)
