#!/usr/bin/env python3
"""Fetch real MK actions for a Knesset term from the Knesset OData services into one CSV.

  plenum votes : OdataV4 KNS_PlenumVoteResult (one row per MK per vote; exact vote time from KNS_PlenumVote)
  queries      : OData v3 KNS_Query (SubmitDate = exact submission time)
  bills        : OData v3 KNS_BillInitiator for bills of the term (IsInitiator = true). The API has no
                 submission time per bill, so the date is the initiator row's first LastUpdatedDate (approximate).

Each source is fetched independently: if one fails, its previous rows are kept and the exit code is 1.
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
from collector.fetch_log import IL, MANUAL, record  # noqa: E402

V3 = "https://knesset.gov.il/Odata/ParliamentInfo.svc"
V4 = "https://knesset.gov.il/OdataV4/ParliamentInfo"
HEADERS = {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible; knesset-research/0.1)"}


CACHE = None  # optional directory: every fetched page is saved there, so an interrupted run resumes

ATTEMPTS = 30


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
    for attempt in range(ATTEMPTS):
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
            if attempt + 1 < ATTEMPTS:
                time.sleep(wait)
    raise RuntimeError("giving up on " + url)


def pages(url: str):
    while url:
        d = get(url)
        yield from d.get("value", [])
        nxt = d.get("@odata.nextLink") or d.get("odata.nextLink")
        url = (nxt if nxt.startswith("http") else V3 + "/" + nxt) if nxt else None


def q(base: str, ent: str, params: dict) -> str:
    return f"{base}/{ent}?" + urllib.parse.urlencode(params, safe="$:,()'")


def fetch_votes(since: str, knesset: int, have: list) -> list:
    """Vote times first, then results per vote (deep $skip pages over the whole term time out on the
    server). Results of a vote don't change, so votes that are already in the file are not fetched again."""
    vt = {v["Id"]: v["VoteDateTime"] for v in pages(q(V4, "KNS_PlenumVote", {
        "$filter": f"VoteDateTime ge {since}T00:00:00+02:00", "$select": "Id,VoteDateTime,VoteTitle"}))}
    known = {r[4] for r in have}
    todo = sorted(v for v in vt if str(v) not in known)
    print("votes", len(vt), "new", len(todo), file=sys.stderr)
    rows = list(have)
    for vid in todo:
        for r in pages(q(V4, "KNS_PlenumVoteResult", {"$filter": f"VoteID eq {vid}", "$select": "MkId,VoteID,ResultDesc"})):
            rows.append((str(r["MkId"]), vt[vid][:19], VOTE, r["ResultDesc"], str(vid)))
    return rows


def fetch_queries(since: str, knesset: int, have: list) -> list:
    return [(str(r["PersonID"]), r["SubmitDate"][:19], QUERY, r.get("TypeDesc") or "", str(r["QueryID"]))
            for r in pages(q(V3, "KNS_Query", {"$filter": f"KnessetNum eq {knesset}", "$format": "json"}))
            if r.get("PersonID") and r.get("SubmitDate")]


def fetch_bills(since: str, knesset: int, have: list) -> list:
    """Initiators of the term's bills. Keeps the first date seen per bill and initiator: LastUpdatedDate
    moves when the row is edited, and the earliest one is the closest to the submission."""
    bills = {b["BillID"]: b for b in pages(q(V3, "KNS_Bill", {
        "$filter": f"KnessetNum eq {knesset}", "$select": "BillID,SubTypeDesc", "$format": "json"}))}
    first = {(r[0], r[4]): r[1] for r in have}
    rows = []
    for r in pages(q(V3, "KNS_BillInitiator", {"$filter": f"LastUpdatedDate ge datetime'{since}T00:00:00'", "$format": "json"})):
        if r["BillID"] in bills and r.get("IsInitiator"):
            mk, bill, when = str(r["PersonID"]), str(r["BillID"]), r["LastUpdatedDate"][:19]
            rows.append((mk, min(when, first.get((mk, bill), when)), BILL, bills[r["BillID"]].get("SubTypeDesc") or "", bill))
    return rows


VOTE, QUERY, BILL = "הצבעה במליאה", "שאילתה", "הצעת חוק"
SOURCES = [("plenum_votes", VOTE, fetch_votes), ("queries", QUERY, fetch_queries), ("bills", BILL, fetch_bills)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="2026-11-10")
    ap.add_argument("--knesset", type=int, default=26)
    ap.add_argument("--out", type=Path, default=Path("data/actions/actions_k26.csv"),
                    help="updated in place: existing votes are kept and only new ones are fetched")
    ap.add_argument("--log-file", type=Path, default=MANUAL, help="fetch log to append to")
    ap.add_argument("--attempts", type=int, default=30, help="tries per request before giving up")
    ap.add_argument("--cache", type=Path, help="directory to keep fetched pages in (lets an interrupted run resume)")
    a = ap.parse_args()
    global CACHE, ATTEMPTS
    ATTEMPTS = a.attempts
    if a.cache:
        CACHE = a.cache
        CACHE.mkdir(parents=True, exist_ok=True)
    old = []
    if a.out.exists():
        with open(a.out, encoding="utf-8-sig", newline="") as f:
            old = [tuple(r) for r in csv.reader(f)][1:]
    rows, failed = [], False
    for source, label, fetch in SOURCES:
        have = [r for r in old if r[2] == label]
        try:
            new = fetch(a.since, a.knesset, have)
        except Exception as e:  # keep what we had for this source and go on to the next one
            print(source, "failed:", e, file=sys.stderr)
            record(source, "error", detail=e, path=a.log_file)
            rows += have
            failed = True
            continue
        rows += new
        last = max((r[1] for r in new), default="")  # OData times are Israel local time without an offset
        record(source, "ok", len(new), datetime.fromisoformat(last).replace(tzinfo=IL).isoformat() if last else "",
               f"{len(new) - len(have)} חדשות" if len(new) > len(have) else "אין חדש", a.log_file)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.out.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["mk_id", "ts", "action_type", "detail", "source_id"])
        w.writerows(sorted(rows, key=lambda r: r[1]))
    tmp.replace(a.out)
    print(len(rows), "rows ->", a.out)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
