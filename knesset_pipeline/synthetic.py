"""Synthetic presence and action data, so the three tables can be explored before real data exists.

Everything written here is tagged so it can be removed in one step before real collection starts:
  collector_run.collector_version = 'synthetic'   (presence_snapshot rows cascade from it)
  mk_action.source_table          = 'synthetic'

Behaviour model (made up, but shaped like a Knesset week):
* Each MK has a daily attendance propensity: ministers ~0.35, deputy ministers ~0.5, others ~0.75,
  with individual noise. Day-of-week weights: Sun 0.6, Mon-Wed 1.0, Thu 0.3, Fri/Sat ~0.
* Present days: arrival ~ 09:30 ± 1h local; departure ~ 19:30 on plenum days (Mon-Wed), else 16:30.
  30% of days have a 1-3h mid-day exit.
* Plenum votes Mon-Wed 16:00-22:00; MKs in the building vote with p=0.8; coalition mostly 'for',
  opposition mostly 'against'. Committee sessions Sun-Wed mornings for MKs in the building.
  Queries ~1/week per MK (2x for opposition), on weekdays during working hours.
"""
from __future__ import annotations

import random
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

IL = ZoneInfo("Asia/Jerusalem")
TAG = "synthetic"
STEP = timedelta(minutes=5)
DOW_WEIGHT = {6: 0.6, 0: 1.0, 1: 1.0, 2: 1.0, 3: 0.3, 4: 0.03, 5: 0.01}  # date.weekday(): Mon=0
PLENUM_DAYS = {0, 1, 2}


@dataclass
class MkInfo:
    mk_id: int
    bloc: str | None          # 'coalition' | 'opposition' | None
    role: str                 # 'minister' | 'deputy' | 'mk'


def _local(day: date, hours: float) -> datetime:
    hours = min(max(hours, 0.0), 23.99)
    return datetime.combine(day, time(0), IL) + timedelta(hours=hours)


def generate(mks: list[MkInfo], start: date, end: date, seed: int = 42):
    """Return (run_times, presence {run_index: set(mk_id)}, actions [dict]) for [start, end]."""
    rng = random.Random(seed)
    t0 = datetime.combine(start, time(0), IL).astimezone(timezone.utc)
    t1 = datetime.combine(end + timedelta(days=1), time(0), IL).astimezone(timezone.utc)
    runs = []
    t = t0
    while t < t1:
        runs.append(t)
        t += STEP

    base = {"minister": 0.35, "deputy": 0.5, "mk": 0.75}
    propensity = {m.mk_id: min(0.97, max(0.05, rng.gauss(base[m.role], 0.12))) for m in mks}
    presence: dict[int, set[int]] = {}
    intervals: dict[int, list[tuple[datetime, datetime]]] = {m.mk_id: [] for m in mks}

    day = start
    while day <= end:
        wd = day.weekday()
        for m in mks:
            if rng.random() > propensity[m.mk_id] * DOW_WEIGHT[wd]:
                continue
            arr = _local(day, rng.gauss(9.5, 1.0))
            dep_mean = 19.5 if wd in PLENUM_DAYS else 16.5
            dep = _local(day, rng.gauss(dep_mean, 1.5 if wd in PLENUM_DAYS else 1.2))
            if dep <= arr + timedelta(minutes=30):
                continue
            spans = [(arr, dep)]
            if rng.random() < 0.3:
                out = arr + (dep - arr) * rng.uniform(0.3, 0.6)
                back = out + timedelta(hours=rng.uniform(1, 3))
                spans = [(arr, out)] + ([(back, dep)] if back < dep else [])
            for a, b in spans:
                a, b = a.astimezone(timezone.utc), b.astimezone(timezone.utc)
                intervals[m.mk_id].append((a, b))
                for i in range(bisect_left(runs, a), bisect_left(runs, b)):
                    presence.setdefault(i, set()).add(m.mk_id)
        day += timedelta(days=1)

    def inside(mk_id: int, ts: datetime) -> bool:
        return any(a <= ts < b for a, b in intervals[mk_id])

    actions = []
    bloc = {m.mk_id: m.bloc for m in mks}
    day = start
    while day <= end:
        wd = day.weekday()
        if wd in PLENUM_DAYS:
            for k in range(rng.randint(8, 25)):
                ts = _local(day, rng.uniform(16, 22)).astimezone(timezone.utc)
                for m in mks:
                    if inside(m.mk_id, ts) and rng.random() < 0.8:
                        p_for = 0.85 if bloc[m.mk_id] == "coalition" else 0.2
                        r = rng.random()
                        sub = "for" if r < p_for else ("abstain" if r < p_for + 0.05 else "against")
                        actions.append(dict(mk_id=m.mk_id, at=ts, type="plenum_vote", sub=sub,
                                            sid=f"vote:{day}:{k}"))
        if wd in {6, 0, 1, 2}:
            for k in range(rng.randint(6, 14)):
                ts = _local(day, rng.uniform(9, 14)).astimezone(timezone.utc)
                for m in mks:
                    if inside(m.mk_id, ts) and rng.random() < 0.12:
                        actions.append(dict(mk_id=m.mk_id, at=ts, type="committee_attendance",
                                            sub=None, sid=f"cmt:{day}:{k}"))
        if wd in {6, 0, 1, 2, 3}:
            for m in mks:
                rate = (2.0 if bloc[m.mk_id] == "opposition" else 1.0) / 5
                if m.role != "mk":
                    rate = 0.0
                if rng.random() < rate:
                    ts = _local(day, rng.uniform(8, 18)).astimezone(timezone.utc)
                    actions.append(dict(mk_id=m.mk_id, at=ts, type="query_submitted", sub=None,
                                        sid=f"query:{day}:{m.mk_id}"))
        day += timedelta(days=1)
    return runs, presence, actions


def load_mks(conn) -> list[MkInfo]:
    rows = conn.execute(
        """
        SELECT p.mk_id, p.bloc,
               CASE WHEN EXISTS (SELECT 1 FROM cabinet_membership c WHERE c.mk_id = p.mk_id
                                 AND c.is_cabinet_member) THEN 'minister'
                    WHEN EXISTS (SELECT 1 FROM cabinet_membership c WHERE c.mk_id = p.mk_id)
                         THEN 'deputy'
                    ELSE 'mk' END
        FROM mk_profile p WHERE p.is_current AND p.site_id IS NOT NULL
        ORDER BY p.mk_id
        """
    ).fetchall()
    return [MkInfo(*r) for r in rows]


def clear(conn) -> None:
    with conn.transaction():
        conn.execute("DELETE FROM mk_action WHERE source_table = %s", (TAG,))
        conn.execute("TRUNCATE presence_interval, presence_hourly")
        conn.execute("DELETE FROM presence_unmatched_name WHERE first_seen_run IN"
                     " (SELECT run_id FROM collector_run WHERE collector_version = %s)", (TAG,))
        conn.execute("DELETE FROM collector_run WHERE collector_version = %s", (TAG,))


def write(conn, start: date, end: date, seed: int = 42) -> dict:
    """Replace any previous synthetic data with a fresh set for [start, end]."""
    mks = load_mks(conn)
    if not mks:
        raise RuntimeError("no current MKs in the DB: run load_members or seed-profiles first")
    runs, presence, actions = generate(mks, start, end, seed)
    clear(conn)
    with conn.transaction():
        with conn.cursor() as cur:
            with cur.copy("COPY collector_run (captured_at, ok, http_status, n_present, collector_version)"
                          " FROM STDIN") as cp:
                for i, ts in enumerate(runs):
                    cp.write_row((ts, True, 200, len(presence.get(i, ())), TAG))
        ids = [r[0] for r in conn.execute(
            "SELECT run_id FROM collector_run WHERE collector_version = %s AND captured_at >= %s"
            " AND captured_at <= %s ORDER BY captured_at", (TAG, runs[0], runs[-1]))]
        with conn.cursor() as cur:
            with cur.copy("COPY presence_snapshot (run_id, mk_id) FROM STDIN") as cp:
                for i, present in presence.items():
                    for mk_id in present:
                        cp.write_row((ids[i], mk_id))
            with cur.copy("COPY mk_action (mk_id, action_at, action_type, action_subtype,"
                          " source_table, source_id) FROM STDIN") as cp:
                for a in actions:
                    cp.write_row((a["mk_id"], a["at"], a["type"], a["sub"], TAG, a["sid"]))
    n_snap = sum(len(v) for v in presence.values())
    return {"mks": len(mks), "runs": len(runs), "presence_rows": n_snap, "actions": len(actions)}
