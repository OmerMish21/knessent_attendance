"""Turn raw presence snapshots into in-building intervals.

Rules (see db/migrations/002_presence.sql):
* An interval opens at the first ok run where the MK is present.
* It closes at the first later ok run where the MK is absent (exited_at = that run's time).
* If the gap between two consecutive ok runs exceeds ``max_gap``, any open interval is closed
  at the last run where the MK was seen, flagged ``exit_censored`` — we don't know when they left.
* Failed runs (ok = false) are ignored: they are neither presence nor absence.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable


@dataclass(frozen=True)
class Run:
    run_id: int
    captured_at: datetime
    present: frozenset[int]


@dataclass
class Interval:
    mk_id: int
    entered_at: datetime
    entered_run_id: int
    exited_at: datetime | None = None
    exited_run_id: int | None = None
    exit_censored: bool = False


def derive_intervals(runs: Iterable[Run], max_gap: timedelta) -> list[Interval]:
    """``runs`` must be ok runs only, sorted by captured_at. Returns closed and still-open intervals."""
    open_: dict[int, Interval] = {}
    last_seen: dict[int, Run] = {}
    out: list[Interval] = []
    prev: Run | None = None

    for run in runs:
        if prev is not None and run.captured_at - prev.captured_at > max_gap:
            for mk_id, iv in open_.items():
                seen = last_seen[mk_id]
                iv.exited_at, iv.exited_run_id, iv.exit_censored = seen.captured_at, seen.run_id, True
                out.append(iv)
            open_.clear()

        for mk_id in list(open_):
            if mk_id not in run.present:
                iv = open_.pop(mk_id)
                iv.exited_at, iv.exited_run_id = run.captured_at, run.run_id
                out.append(iv)

        for mk_id in run.present:
            if mk_id not in open_:
                open_[mk_id] = Interval(mk_id, run.captured_at, run.run_id)
            last_seen[mk_id] = run
        prev = run

    # Censored intervals whose only sighting was a single run have exited_at == entered_at; drop them,
    # they carry no measurable duration (a lone sighting before a gap).
    out = [iv for iv in out if iv.exited_at is None or iv.exited_at > iv.entered_at]
    out.extend(open_.values())
    out.sort(key=lambda iv: (iv.entered_at, iv.mk_id))
    return out


def load_runs(conn, since: datetime | None = None) -> list[Run]:
    rows = conn.execute(
        """
        SELECT r.run_id, r.captured_at,
               coalesce(array_agg(ps.mk_id) FILTER (WHERE ps.mk_id IS NOT NULL), '{}')
        FROM collector_run r
        LEFT JOIN presence_snapshot ps USING (run_id)
        WHERE r.ok AND (%(since)s::timestamptz IS NULL OR r.captured_at >= %(since)s)
        GROUP BY r.run_id, r.captured_at
        ORDER BY r.captured_at
        """,
        {"since": since},
    ).fetchall()
    return [Run(rid, ts, frozenset(ids)) for rid, ts, ids in rows]


def rebuild(conn, max_gap: timedelta) -> int:
    """Full rebuild of presence_interval + aggregates. Fine for months of data; make incremental later."""
    runs = load_runs(conn)
    intervals = derive_intervals(runs, max_gap)
    with conn.transaction():
        conn.execute("TRUNCATE presence_interval RESTART IDENTITY")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO presence_interval (mk_id, entered_at, exited_at, entered_run_id,"
                " exited_run_id, exit_censored) VALUES (%s, %s, %s, %s, %s, %s)",
                [(i.mk_id, i.entered_at, i.exited_at, i.entered_run_id, i.exited_run_id,
                  i.exit_censored) for i in intervals],
            )
        if runs:
            conn.execute(
                "SELECT refresh_presence_aggregates(%s, now() + interval '1 hour')",
                (runs[0].captured_at,),
            )
    return len(intervals)
