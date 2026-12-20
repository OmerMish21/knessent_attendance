"""Load Knesset terms, factions, MKs and faction memberships from OData into Postgres.

Usage:
    python -m knesset_pipeline.load_members                 # current Knesset
    python -m knesset_pipeline.load_members --knesset 25 26
    python -m knesset_pipeline.load_members --dry-run       # fetch + transform, print summary, no DB

The database URL comes from --database-url or the DATABASE_URL env var.
The load is idempotent: rows are upserted by their OData ids, and membership rows
for the loaded Knesset(s) that disappeared upstream are deleted.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .odata import ODataClient

log = logging.getLogger(__name__)

IL_TZ = ZoneInfo("Asia/Jerusalem")

# KNS_Position ids (verified against KNS_Position on 2026-12-20)
POS_MK = {43, 61}          # חבר הכנסת / חברת הכנסת
POS_FACTION_MEMBER = 54    # חבר/ת סיעה
POS_FACTION_HEAD = 48      # יו"ר סיעה
GENDER = {251: "M", 250: "F"}

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "db" / "schema.sql"


# ---------------------------------------------------------------- parsing helpers

def to_date(value: str | None) -> date | None:
    """OData dates are naive Israel-local strings; keep only the calendar date."""
    if not value:
        return None
    return datetime.fromisoformat(value).date()


def to_utc(value: str | None) -> datetime | None:
    """LastUpdatedDate is naive Israel-local time; convert to aware UTC."""
    if not value:
        return None
    return datetime.fromisoformat(value).replace(tzinfo=IL_TZ).astimezone(ZoneInfo("UTC"))


def overlaps(a_start, a_end, b_start, b_end) -> bool:
    far = date.max
    return a_start < (b_end or far) and b_start < (a_end or far)


# ---------------------------------------------------------------- transform

@dataclass
class Bundle:
    knesset_terms: list[dict] = field(default_factory=list)
    factions: list[dict] = field(default_factory=list)
    mks: list[dict] = field(default_factory=list)
    mk_terms: list[dict] = field(default_factory=list)
    memberships: list[dict] = field(default_factory=list)
    knesset_nums: list[int] = field(default_factory=list)
    current_knesset: int | None = None

    def summary(self) -> dict:
        current = [m for m in self.mks if m["is_current"]]
        return {
            "knesset_nums": self.knesset_nums,
            "factions": len(self.factions),
            "mks_total": len(self.mks),
            "mks_current": len(current),
            "mk_terms": len(self.mk_terms),
            "faction_memberships": len(self.memberships),
            "open_memberships": sum(1 for m in self.memberships if m["end_date"] is None),
        }


def build_knesset_terms(knesset_dates: list[dict]) -> list[dict]:
    """Collapse KNS_KnessetDates (one row per assembly/session) into one row per Knesset."""
    terms: dict[int, dict] = {}
    for r in knesset_dates:
        n = r["KnessetNum"]
        t = terms.setdefault(n, {"knesset_num": n, "name": r.get("Name"), "start_date": None,
                                 "end_date": None, "is_current": False, "_open": False})
        start, finish = to_date(r.get("PlenumStart")), to_date(r.get("PlenumFinish"))
        if start and (t["start_date"] is None or start < t["start_date"]):
            t["start_date"] = start
        if finish is None:
            t["_open"] = True
        elif t["end_date"] is None or finish > t["end_date"]:
            t["end_date"] = finish
        t["is_current"] = t["is_current"] or bool(r.get("IsCurrent"))
    for t in terms.values():
        if t.pop("_open") or t["is_current"]:
            t["end_date"] = None
    return sorted(terms.values(), key=lambda t: t["knesset_num"])


def transform(
    knesset_nums: list[int],
    knesset_dates: list[dict],
    factions: list[dict],
    positions: list[dict],
    persons: list[dict],
    site_codes: list[dict],
    current_knesset: int,
) -> Bundle:
    b = Bundle(knesset_nums=sorted(knesset_nums), current_knesset=current_knesset)
    b.knesset_terms = build_knesset_terms(knesset_dates)

    b.factions = [
        {
            "faction_id": f["FactionID"],
            "knesset_num": f["KnessetNum"],
            "name": (f.get("Name") or "").strip(),
            "start_date": to_date(f.get("StartDate")),
            "end_date": to_date(f.get("FinishDate")),
            "is_current": bool(f.get("IsCurrent")),
            "source_updated_at": to_utc(f.get("LastUpdatedDate")),
        }
        for f in factions
    ]
    faction_ids = {f["faction_id"] for f in b.factions}

    rel = [p for p in positions if p["KnessetNum"] in knesset_nums]
    heads = [p for p in rel if p["PositionID"] == POS_FACTION_HEAD]

    for p in rel:
        if p["PositionID"] in POS_MK:
            b.mk_terms.append({
                "source_id": p["PersonToPositionID"],
                "mk_id": p["PersonID"],
                "knesset_num": p["KnessetNum"],
                "start_date": to_date(p["StartDate"]),
                "end_date": to_date(p.get("FinishDate")),
                "source_updated_at": to_utc(p.get("LastUpdatedDate")),
            })
        elif p["PositionID"] == POS_FACTION_MEMBER:
            if p.get("FactionID") is None:
                log.warning("faction membership %s has no FactionID; skipped", p["PersonToPositionID"])
                continue
            if p["FactionID"] not in faction_ids:
                log.warning("faction %s (row %s) missing from KNS_Faction; skipped",
                            p["FactionID"], p["PersonToPositionID"])
                continue
            start, end = to_date(p["StartDate"]), to_date(p.get("FinishDate"))
            is_head = any(
                h["PersonID"] == p["PersonID"] and h.get("FactionID") == p["FactionID"]
                and overlaps(start, end, to_date(h["StartDate"]), to_date(h.get("FinishDate")))
                for h in heads
            )
            b.memberships.append({
                "source_id": p["PersonToPositionID"],
                "mk_id": p["PersonID"],
                "faction_id": p["FactionID"],
                "knesset_num": p["KnessetNum"],
                "start_date": start,
                "end_date": end,
                "is_faction_head": is_head,
                "source_updated_at": to_utc(p.get("LastUpdatedDate")),
            })

    site_by_person = {s["KnsID"]: s["SiteId"] for s in site_codes}
    serving_now = {t["mk_id"] for t in b.mk_terms
                   if t["knesset_num"] == current_knesset and t["end_date"] is None}
    wanted = {t["mk_id"] for t in b.mk_terms} | {m["mk_id"] for m in b.memberships}
    for r in persons:
        pid = r["PersonID"]
        if pid not in wanted:
            continue
        first, last = (r.get("FirstName") or "").strip(), (r.get("LastName") or "").strip()
        b.mks.append({
            "mk_id": pid,
            "first_name": first,
            "last_name": last,
            "full_name": f"{first} {last}".strip(),
            "gender": GENDER.get(r.get("GenderID")),
            "site_id": site_by_person.get(pid),
            "is_current": pid in serving_now,
            "source_updated_at": to_utc(r.get("LastUpdatedDate")),
        })
    missing = wanted - {m["mk_id"] for m in b.mks}
    if missing:
        raise ValueError(f"KNS_Person rows missing for PersonIDs: {sorted(missing)}")
    b.mks.sort(key=lambda m: m["mk_id"])
    return b


# ---------------------------------------------------------------- extract

def fetch(client: ODataClient, knesset_nums: list[int] | None) -> Bundle:
    knesset_dates = client.rows("KNS_KnessetDates")
    current = max(r["KnessetNum"] for r in knesset_dates if r.get("IsCurrent"))
    nums = knesset_nums or [current]
    log.info("current Knesset: %s; loading %s", current, nums)

    num_filter = " or ".join(f"KnessetNum eq {n}" for n in nums)
    factions = client.rows("KNS_Faction", filter=num_filter)
    pos_filter = (f"({num_filter}) and (" +
                  " or ".join(f"PositionID eq {p}" for p in sorted(POS_MK | {POS_FACTION_MEMBER, POS_FACTION_HEAD}))
                  + ")")
    positions = client.rows("KNS_PersonToPosition", filter=pos_filter)
    person_ids = {p["PersonID"] for p in positions}
    persons = client.rows_by_ids("KNS_Person", "PersonID", person_ids)
    site_codes = client.rows_by_ids("KNS_MkSiteCode", "KnsID", person_ids)
    log.info("fetched %d factions, %d positions, %d persons", len(factions), len(positions), len(persons))
    return transform(nums, [r for r in knesset_dates if r["KnessetNum"] in nums],
                     factions, positions, persons, site_codes, current)


# ---------------------------------------------------------------- load

def _upsert(cur, table: str, key: str, rows: list[dict]) -> None:
    if not rows:
        return
    cols = list(rows[0].keys())
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != key)
    sql = (f"INSERT INTO {table} ({', '.join(cols)}, loaded_at) "
           f"VALUES ({', '.join(['%s'] * len(cols))}, now()) "
           f"ON CONFLICT ({key}) DO UPDATE SET {updates}, loaded_at = now()")
    cur.executemany(sql, [tuple(r[c] for c in cols) for r in rows])


def load(conn, b: Bundle, apply_schema: bool = True) -> None:
    with conn.transaction(), conn.cursor() as cur:
        if apply_schema:
            cur.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        _upsert(cur, "knesset_term", "knesset_num", b.knesset_terms)
        # is_coalition is curated by hand: never overwritten by the loader
        _upsert(cur, "faction", "faction_id", b.factions)
        _upsert(cur, "mk", "mk_id", b.mks)
        _upsert(cur, "mk_term", "source_id", b.mk_terms)
        _upsert(cur, "faction_membership", "source_id", b.memberships)
        for table, rows in (("mk_term", b.mk_terms), ("faction_membership", b.memberships)):
            cur.execute(
                f"DELETE FROM {table} WHERE knesset_num = ANY(%s) AND NOT (source_id = ANY(%s))",
                (b.knesset_nums, [r["source_id"] for r in rows]),
            )
            if cur.rowcount:
                log.info("deleted %d stale rows from %s", cur.rowcount, table)
        # someone who stopped serving drops out of "current" even if not reloaded
        if b.current_knesset in b.knesset_nums:
            cur.execute("UPDATE mk SET is_current = FALSE WHERE NOT (mk_id = ANY(%s))",
                        ([m["mk_id"] for m in b.mks if m["is_current"]],))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--knesset", type=int, nargs="*", help="Knesset number(s); default: current")
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    ap.add_argument("--dry-run", action="store_true", help="fetch and transform only")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    bundle = fetch(ODataClient(), args.knesset)
    print(json.dumps(bundle.summary(), ensure_ascii=False))
    if args.dry_run:
        return 0
    if not args.database_url:
        print("DATABASE_URL is not set (or pass --database-url)", file=sys.stderr)
        return 2
    import psycopg

    with psycopg.connect(args.database_url) as conn:
        load(conn, bundle)
    log.info("load complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
