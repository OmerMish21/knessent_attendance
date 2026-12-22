#!/usr/bin/env python3
"""Fetch log: every fetch from every source, and whether what we have is up to date.

Two inputs:
  - the collector's raw files (raw/presence/*.jsonl, raw/roster/*.json): one row per request,
    plus a "gap" row wherever no poll happened for more than GAP_MINUTES;
  - fetch logs written with record(): data/fetch_log.csv on main (sources fetched by hand: MK profiles,
    logos) and logs/*.csv on the data branch (written by .github/workflows/actions.yml: action fetches
    and dashboard publications).

Two outputs, written next to the raw files on the `presence-data` branch after every collector block:
  - fetch_log.csv : the full log, oldest first
  - README.md     : status per source + the latest log rows; GitHub shows it on the branch page

  python3 collector/fetch_log.py --data-dir presence-data [--manual data/fetch_log.csv]

Stdlib only (runs inside the collector job).
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "data" / "fetch_log.csv"
IL = ZoneInfo("Asia/Jerusalem")
GAP_MINUTES = 20
LATEST_ROWS = 60
FIELDS = ["fetched_at_utc", "source", "status", "records", "data_until", "detail"]

ACTIONS_CADENCE = "אוטומטי, כמה פעמים ביום"
# source: (Hebrew name, where it comes from, how it is fetched, hours until it counts as out of date)
SOURCES = {
    "presence": ("נוכחות במשכן", "אתר הכנסת", "אוטומטי, כל 5 דקות", GAP_MINUTES / 60),
    "roster": ("רשימת חברי הכנסת", "אתר הכנסת", "אוטומטי, פעם ביום", 26),
    "plenum_votes": ("הצבעות במליאה", "OData של הכנסת", ACTIONS_CADENCE, 24),
    "queries": ("שאילתות", "OData של הכנסת", ACTIONS_CADENCE, 24),
    "bills": ("הצעות חוק", "OData של הכנסת", ACTIONS_CADENCE, 24),
    "mk_profile": ("פרופיל חברי הכנסת", "אתר הכנסת וויקיפדיה", "ידני", 24 * 30),
    "party_logos": ("לוגואים של מפלגות", "ויקימדיה", "ידני", None),
}
STATUS = {"ok": "✅ הצליחה", "error": "❌ נכשלה", "gap": "⚠️ לא נאסף"}


def row(at: datetime, source: str, status: str, records="", data_until="", detail="") -> dict:
    return {"fetched_at_utc": at.astimezone(timezone.utc).isoformat(timespec="seconds"), "source": source,
            "status": status, "records": records, "data_until": data_until, "detail": " ".join(str(detail).split())}


def record(source: str, status: str = "ok", records="", data_until="", detail="", path: Path = MANUAL) -> None:
    """Append one fetch to a log file (default: the hand-run log)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow(row(datetime.now(timezone.utc), source, status, records, data_until, detail))


def read_manual(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def presence_rows(data_dir: Path) -> list[dict]:
    out, prev = [], None
    for f in sorted((data_dir / "raw" / "presence").glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                at = datetime.fromisoformat(r["captured_at"])
            except (ValueError, KeyError):  # a line cut short by a crash
                continue
            if prev and at - prev > timedelta(minutes=GAP_MINUTES):
                minutes = round((at - prev).total_seconds() / 60)
                out.append(row(prev, "presence", "gap", detail=f"אין דגימות במשך {minutes // 60}:{minutes % 60:02d} שעות, "
                               f"עד {at.astimezone(IL):%d.%m %H:%M}"))
            prev = at
            p = r.get("payload")
            if r.get("status") == 200 and isinstance(p, list):
                out.append(row(at, "presence", "ok", len(p), at.astimezone(IL).isoformat(timespec="seconds"),
                               f"{sum(1 for x in p if x.get('IsPresent'))} נוכחים"))
            else:
                out.append(row(at, "presence", "error", detail=r.get("error") or f"HTTP {r.get('status')}"))
    return out


def roster_rows(data_dir: Path) -> list[dict]:
    out = []
    for f in sorted((data_dir / "raw" / "roster").glob("*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        at = datetime.fromisoformat(r["captured_at"])
        out.append(row(at, "roster", "ok", len((r.get("payload") or {}).get("mks", [])),
                       at.astimezone(IL).isoformat(timespec="seconds")))
    return out


def il(iso: str) -> str:
    return f"{datetime.fromisoformat(iso).astimezone(IL):%d.%m.%Y %H:%M}" if iso else "–"


def last_ok(rows: list[dict], source: str) -> dict | None:
    return max((r for r in rows if r["source"] == source and r["status"] == "ok"),
               key=lambda r: r["fetched_at_utc"], default=None)


def render(rows: list[dict], now: datetime) -> str:
    cell = lambda s: str(s).replace("|", "\\|").replace("<", "&lt;")
    shown = last_ok(rows, "dashboard")
    out = ['<div dir="rtl">', "", "# לוג שליפות נתונים", "",
           f"עודכן: **{now.astimezone(IL):%d.%m.%Y %H:%M}** (שעון ישראל). הלוג מתעדכן בערך פעם בשעה. "
           "אם עברו יותר משעתיים מאז, האיסוף האוטומטי לא רץ.", "",
           "## מצב המקורות", "",
           "| מקור | מאיפה | תדירות | שליפה אחרונה שהצליחה | הנתון האחרון שנשלף | מצב | מוצג בדשבורד |",
           "|---|---|---|---|---|---|---|"]
    for src, (name, origin, cadence, max_hours) in SOURCES.items():
        r = last_ok(rows, src)
        if not r:
            out.append(f"| {name} | {origin} | {cadence} | – | – | ❌ לא נשלף | – |")
            continue
        at = datetime.fromisoformat(r["fetched_at_utc"])
        fresh = max_hours is None or now - at <= timedelta(hours=max_hours)
        if src == "roster":
            in_dash = "לא בשימוש"
        elif not shown:
            in_dash = "–"
        elif src == "presence":
            behind = datetime.fromisoformat(r["data_until"]) - datetime.fromisoformat(shown["data_until"])
            in_dash = "✅ הכול" if behind <= timedelta(minutes=1) else f"⚠️ רק עד {il(shown['data_until'])}"
        else:
            in_dash = "✅ הכול" if shown["fetched_at_utc"] >= r["fetched_at_utc"] else "⚠️ השליפה האחרונה לא נכנסה"
        out.append(f"| {name} | {origin} | {cadence} | {il(r['fetched_at_utc'])} | {il(r['data_until'])} | "
                   f"{'✅ עדכני' if fresh else '⚠️ לא עדכני'} | {in_dash} |")
    out += ["", f"הדשבורד פורסם לאחרונה: **{il(shown['fetched_at_utc']) if shown else '–'}**", "",
            "נחשב לא עדכני: נוכחות אחרי 20 דקות, רשימת חברי הכנסת אחרי 26 שעות, פעולות אחרי יממה, פרופיל אחרי 30 יום.", "",
            f"## {LATEST_ROWS} הרשומות האחרונות", "", "הלוג המלא: [fetch_log.csv](fetch_log.csv)", "",
            "| זמן | מקור | תוצאה | רשומות | פירוט |", "|---|---|---|---|---|"]
    for r in rows[::-1][:LATEST_ROWS]:
        name = SOURCES[r["source"]][0] if r["source"] in SOURCES else {"dashboard": "דשבורד"}.get(r["source"], r["source"])
        out.append(f"| {il(r['fetched_at_utc'])} | {name} | {STATUS.get(r['status'], r['status'])} | "
                   f"{cell(r['records'] or '–')} | {cell(r['detail'])[:200]} |")
    return "\n".join(out + ["", "</div>", ""])


def write(data_dir: Path, manual: Path, now: datetime) -> list[dict]:
    rows = presence_rows(data_dir) + roster_rows(data_dir) + read_manual(manual)
    for f in sorted((data_dir / "logs").glob("*.csv")):
        rows += read_manual(f)
    rows.sort(key=lambda r: r["fetched_at_utc"])
    with open(data_dir / "fetch_log.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, ["fetched_at_israel"] + FIELDS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({"fetched_at_israel": f"{datetime.fromisoformat(r['fetched_at_utc']).astimezone(IL):%Y-%m-%d %H:%M:%S}", **r})
    (data_dir / "README.md").write_text(render(rows, now), encoding="utf-8")
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=ROOT / "presence-data")
    ap.add_argument("--manual", type=Path, default=MANUAL)
    a = ap.parse_args()
    print(len(write(a.data_dir, a.manual, datetime.now(timezone.utc))), "log rows")


if __name__ == "__main__":
    main()
