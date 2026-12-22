#!/usr/bin/env python3
"""Fetch real MK actions for a Knesset term from the Knesset OData services into one CSV.

  plenum votes : OdataV4 KNS_PlenumVoteResult (one row per MK per vote; exact vote time from KNS_PlenumVote)
  queries      : OData v3 KNS_Query (SubmitDate = exact submission time)
  bills        : OData v3 KNS_BillInitiator for bills of the term (IsInitiator = true). The API has no
                 submission time per bill, so the date is the initiator row's first LastUpdatedDate (approximate).

The site rate-limits bots (HTTP 473 "access denied"), so requests are sequential with pauses and back-off.
Usage: python -m knesset_pipeline.fetch_actions --since 2026-11-10 --knesset 26 --out data/actions/actions_k26.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from collector.fetch_log import IL, record  # noqa: E402

V3 = "https://knesset.gov.il/Odata/ParliamentInfo.svc"
V4 = "https://knesset.gov.il/OdataV4/ParliamentInfo"
HEADERS = {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible; knesset-research/0.1)"}


CACHE = None  # optional directory: every fetched page is saved there, so an interrupted run resumes


def get(url: str) -> dict:
    if CACHE:
        import hashlib
        f = CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".json")
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8"))
        d = _get(url)
        f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        return d
    return _get(url)


def _get(url: str) -> dict:
    for attempt in range(30):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read().decode("utf-8")
            if body.lstrip().startswith("{"):
                time.sleep(0.7)
                return json.loads(body)
            raise ValueError(body[:80])
        except (urllib.error.URLError, ValueError, TimeoutError) as e:
            wait = min(20 * (attempt + 1), 120)
            print(f"  retry in {wait}s: {str(e)[:80]}", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError("giving up on " + url)


def pages(url: str):
    while url:
        d = get(url)
        yield from d.get("value", [])
        nxt = d.get("@odata.nextLink") or d.get("odata.nextLink")
        url = (nxt if nxt.startswith("http") else V3 + "/" + nxt) if nxt else None


def log_source(source: str, rows: list) -> None:
    """One line in data/fetch_log.csv. OData times are Israel local time without an offset."""
    last = max((r[1] for r in rows), default="")
    record(source, "ok", len(rows), datetime.fromisoformat(last).replace(tzinfo=IL).isoformat() if last else "")


def main() -> None:
    try:
        fetch()
    except Exception as e:
        record(CURRENT, "error", detail=e)
        raise


CURRENT = "plenum_votes"  # source being fetched, for the log when a fetch fails


def fetch() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-11-10")
    ap.add_argument("--knesset", type=int, default=26)
    ap.add_argument("--out", default="data/actions/actions_k26.csv")
    ap.add_argument("--cache", help="directory to keep fetched pages in (lets an interrupted run resume)")
    a = ap.parse_args()
    global CACHE, CURRENT
    if a.cache:
        CACHE = Path(a.cache)
        CACHE.mkdir(parents=True, exist_ok=True)
    rows = []
    q = lambda base, ent, params: f"{base}/{ent}?" + urllib.parse.urlencode(params, safe="$:,()'")

    # plenum votes: vote times first, then per-MK results
    vt = {}
    for v in pages(q(V4, "KNS_PlenumVote", {"$filter": f"VoteDateTime ge {a.since}T00:00:00+02:00", "$select": "Id,VoteDateTime,VoteTitle"})):
        vt[v["Id"]] = v["VoteDateTime"]
    print("votes", len(vt), file=sys.stderr)
    # per vote (deep $skip pages over the whole term time out on the server)
    n = 0
    for vid, when in sorted(vt.items()):
        for r in pages(q(V4, "KNS_PlenumVoteResult", {"$filter": f"VoteID eq {vid}", "$select": "MkId,VoteID,ResultDesc"})):
            rows.append((r["MkId"], when[:19], "הצבעה במליאה", r["ResultDesc"], vid))
            n += 1
    print("vote results", n, file=sys.stderr)
    log_source(CURRENT, rows)
    # queries
    CURRENT, done = "queries", len(rows)
    for r in pages(q(V3, "KNS_Query", {"$filter": f"KnessetNum eq {a.knesset}", "$format": "json"})):
        if r.get("PersonID") and r.get("SubmitDate"):
            rows.append((r["PersonID"], r["SubmitDate"][:19], "שאילתה", r.get("TypeDesc") or "", r["QueryID"]))
    print("queries done", file=sys.stderr)
    log_source(CURRENT, rows[done:])
    CURRENT, done = "bills", len(rows)
    # bills of the term -> initiators
    bills = {b["BillID"]: b for b in pages(q(V3, "KNS_Bill", {"$filter": f"KnessetNum eq {a.knesset}", "$select": "BillID,SubTypeDesc", "$format": "json"}))}
    for r in pages(q(V3, "KNS_BillInitiator", {"$filter": f"LastUpdatedDate ge datetime'{a.since}T00:00:00'", "$format": "json"})):
        if r["BillID"] in bills and r.get("IsInitiator"):
            rows.append((r["PersonID"], r["LastUpdatedDate"][:19], "הצעת חוק", bills[r["BillID"]].get("SubTypeDesc") or "", r["BillID"]))
    print("bills done", file=sys.stderr)
    log_source(CURRENT, rows[done:])
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["mk_id", "ts", "action_type", "detail", "source_id"])
        w.writerows(sorted(rows, key=lambda r: r[1]))
    print(len(rows), "rows ->", a.out)


if __name__ == "__main__":
    main()
