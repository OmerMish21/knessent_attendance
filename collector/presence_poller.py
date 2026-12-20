#!/usr/bin/env python3
"""Minimal Knesset MK presence poller.

Polls the JSON endpoint behind the Knesset website's "נוכחות חברי הכנסת" page
(https://main.knesset.gov.il/mk/apps/mklobby/main/mks-attendance/all-mks-presences)
and stores every response as a raw snapshot. No parsing or deduplication here:
derive entry/exit intervals later from consecutive snapshots.

Endpoints (found 2026-12-20 by inspecting the page's XHR calls):
  presence: GET https://www.knesset.gov.il/WebSiteApi/knessetapi/MkLobby/GetMkPresent?lang=he
            -> [{"MkId": 1136, "IsPresent": false}, ...]
  roster:   GET https://www.knesset.gov.il/WebSiteApi/knessetapi/MkLobby/GetMkLobbyData120?lang=he
            -> {"CurrentKnesset": 26, "mks": [{"MkId", "Firstname", "Lastname",
                "FactionId", "FactionName", "IsCoalition", "IsPresent", ...}]}

Output layout (under --data-dir, default ./data):
  raw/presence/YYYY-MM-DD.jsonl   one line per poll: {captured_at, status, payload}
  raw/roster/YYYY-MM-DD.json      MK roster, fetched once per UTC day

Stdlib only. Usage:
  python presence_poller.py             # loop forever, every 5 minutes
  python presence_poller.py --once      # single poll (for cron / launchd)
  python presence_poller.py --interval 600
  python presence_poller.py --duration 3300   # loop ~55 min then exit (CI)
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API_BASE = "https://www.knesset.gov.il/WebSiteApi/knessetapi/MkLobby"
PRESENCE_URL = f"{API_BASE}/GetMkPresent?lang=he"
ROSTER_URL = f"{API_BASE}/GetMkLobbyData120?lang=he"

HEADERS = {
    # The site's own page sends these; a browser-like Referer/Origin may matter
    # for the site's bot protection (guess, not verified outside a browser).
    "User-Agent": "Mozilla/5.0 (compatible; knesset-presence-research/0.1)",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://main.knesset.gov.il/",
    "Origin": "https://main.knesset.gov.il",
}

log = logging.getLogger("presence_poller")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def fetch_json(url: str, timeout: float = 20.0, retries: int = 3) -> tuple[int, object]:
    """GET a URL and parse JSON. Retries with backoff on network/5xx errors."""
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8")
                ctype = resp.headers.get("Content-Type", "")
                if "json" not in ctype:
                    # Bot protection tends to answer with an HTML challenge page.
                    raise ValueError(f"non-JSON response ({ctype!r}): {body[:200]!r}")
                return resp.status, json.loads(body)
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code < 500 and e.code != 429:
                break  # 4xx other than rate limit: retrying won't help
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            last_err = e
        if attempt == retries:
            break
        wait = 2 ** attempt + random.random()
        log.warning("fetch failed (attempt %d/%d): %s; retrying in %.1fs", attempt, retries, last_err, wait)
        time.sleep(wait)
    raise RuntimeError(f"giving up on {url}: {last_err}")


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def poll_presence(data_dir: Path) -> None:
    captured_at = utc_now()
    out = data_dir / "raw" / "presence" / f"{captured_at:%Y-%m-%d}.jsonl"
    try:
        status, payload = fetch_json(PRESENCE_URL)
        record = {"captured_at": captured_at.isoformat(), "status": status, "payload": payload}
        n_present = sum(1 for r in payload if r.get("IsPresent")) if isinstance(payload, list) else None
        log.info("presence: %s present of %s", n_present, len(payload) if isinstance(payload, list) else "?")
    except Exception as e:  # keep a record of failures too, so gaps are visible
        record = {"captured_at": captured_at.isoformat(), "status": None, "error": str(e)}
        log.error("presence poll failed: %s", e)
    append_jsonl(out, record)


def ensure_roster(data_dir: Path) -> None:
    """Fetch the MK roster (names, factions, coalition flag) once per UTC day."""
    today = utc_now()
    out = data_dir / "raw" / "roster" / f"{today:%Y-%m-%d}.json"
    if out.exists():
        return
    try:
        status, payload = fetch_json(ROSTER_URL)
    except Exception as e:
        log.error("roster fetch failed: %s", e)
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"captured_at": today.isoformat(), "status": status, "payload": payload}, ensure_ascii=False),
        encoding="utf-8",
    )
    log.info("roster saved: %s", out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--interval", type=int, default=300, help="seconds between polls (default 300)")
    ap.add_argument("--once", action="store_true", help="poll once and exit")
    ap.add_argument("--duration", type=int, default=0,
                    help="stop looping after this many seconds (0 = forever); used by the hourly CI job")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.interval < 120:
        ap.error("--interval below 120s is not polite to the Knesset servers")

    deadline = time.monotonic() + args.duration if args.duration else None
    while True:
        started = time.monotonic()
        ensure_roster(args.data_dir)
        poll_presence(args.data_dir)
        if args.once:
            return 0
        # Align loosely to the interval; small jitter avoids hammering on the exact minute.
        elapsed = time.monotonic() - started
        pause = max(0.0, args.interval - elapsed) + random.uniform(0, 10)
        if deadline is not None and time.monotonic() + pause > deadline:
            return 0
        time.sleep(pause)


if __name__ == "__main__":
    sys.exit(main())
