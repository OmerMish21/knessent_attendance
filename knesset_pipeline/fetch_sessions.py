#!/usr/bin/env python3
"""Fetch plenum sessions (hours, items discussed, votes) and committee sessions of the last days into one JSON.

The daily analysis (dashboard/daily.py) uses it to say what a wide event was. Sessions already in the
file are kept; the last --days are fetched again, because end times and items are filled in later.
Usage: python -m knesset_pipeline.fetch_sessions --out data/plenum/sessions.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from knesset_pipeline import fetch_actions as od  # noqa: E402


def clean(s) -> str:
    return " ".join((s or "").split())


def fetch(since: date, knesset: int) -> dict:
    day = f"{since.isoformat()}T00:00:00Z"
    now = datetime.now(od.IL).isoformat()
    out = {}
    for s in od.pages(od.q(od.V4, "KNS_PlenumSession", {"$filter": f"KnessetNum eq {knesset} and StartDate ge {day}"})):
        if s["StartDate"] > now:
            continue
        sid = s["Id"]
        items = list(od.pages(od.q(od.V4, "KNS_PlmSessionItem", {"$filter": f"PlenumSessionID eq {sid} and IsDiscussion eq 1", "$orderby": "Ordinal"})))
        votes = list(od.pages(od.q(od.V4, "KNS_PlenumVote", {"$filter": f"SessionID eq {sid}", "$orderby": "VoteDateTime"})))
        out[str(sid)] = {"type": "plenum", "start": s["StartDate"], "end": s["FinishDate"],
                         "items": list(dict.fromkeys(clean(i["Name"]) for i in items)),
                         "votes": [{"id": v["Id"], "at": v["VoteDateTime"], "title": clean(v["VoteTitle"])} for v in votes]}
    flt = f"KnessetNum eq {knesset} and StartDate ge {day}"
    for s in od.pages(od.q(od.V4, "KNS_CommitteeSession", {"$filter": flt, "$expand": "KNS_Committee,KNS_CmtSessionItem"})):
        if s["StartDate"] > now or s.get("StatusDesc") == "מבוטלת":
            continue
        out[str(s["Id"])] = {"type": "committee", "start": s["StartDate"], "end": s["FinishDate"],
                             "name": clean((s.get("KNS_Committee") or {}).get("Name")),
                             "items": [clean(i["Name"]) for i in s.get("KNS_CmtSessionItem") or []]}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--days", type=int, default=4)
    ap.add_argument("--knesset", type=int, default=26)
    ap.add_argument("--attempts", type=int, default=6)
    a = ap.parse_args()
    od.ATTEMPTS = a.attempts
    f = Path(a.out)
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"sessions": {}}
    since = datetime.now(od.IL).date() - timedelta(days=a.days)
    new = fetch(since, a.knesset)
    kept = {k: v for k, v in old["sessions"].items() if v["start"][:10] < since.isoformat()}
    rows = dict(sorted({**kept, **new}.items(), key=lambda kv: kv[1]["start"]))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"fetched_at": datetime.now(od.IL).isoformat(timespec="seconds"), "sessions": rows},
                            ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(new), "sessions fetched,", len(rows), "in file")


if __name__ == "__main__":
    main()
