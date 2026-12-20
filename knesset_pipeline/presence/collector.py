"""Presence collector: poll the live presence endpoint once and store a snapshot.

Per the exploration so far, the presence API returns one record per MK with ``MkId`` and
``IsPresent`` (and GetMkLobbyData120 gives name, faction, IsCoalition).
MkId is the website id (mk.site_id = KNS_MkSiteCode.SiteId), NOT KNS_Person.PersonID (mk.mk_id).
``parse_payload`` is the only piece that depends on the payload shape.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

import requests

COLLECTOR_VERSION = "0.1.0"
USER_AGENT = "knesset-attendance-research/0.1 (polite polling, every 5 min)"


def parse_payload(body: bytes) -> tuple[list[int], datetime | None]:
    """Return (MkIds currently present, source 'last updated' time).

    GUESS at the shape: a JSON list of objects with ``MkId`` and ``IsPresent``. Adjust once confirmed.
    """
    import json

    data = json.loads(body)
    records = data if isinstance(data, list) else data.get("mks") or data.get("value") or []
    return [int(r["MkId"]) for r in records if r.get("IsPresent")], None


def collect_once(conn, url: str) -> int:
    captured_at = datetime.now(timezone.utc)
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
        resp.raise_for_status()
        present_ids, source_updated_at = parse_payload(resp.content)
    except Exception as exc:  # record the failure: it marks a gap, not an absence
        status = getattr(getattr(exc, "response", None), "status_code", None)
        row = conn.execute(
            "INSERT INTO collector_run (captured_at, ok, http_status, error, collector_version)"
            " VALUES (%s, false, %s, %s, %s) RETURNING run_id",
            (captured_at, status, repr(exc)[:500], COLLECTOR_VERSION),
        ).fetchone()
        conn.commit()
        return row[0]

    with conn.transaction():
        run_id = conn.execute(
            "INSERT INTO collector_run (captured_at, source_updated_at, ok, http_status, n_present,"
            " payload_sha256, collector_version) VALUES (%s, %s, true, %s, %s, %s, %s) RETURNING run_id",
            (captured_at, source_updated_at, resp.status_code, len(present_ids),
             hashlib.sha256(resp.content).hexdigest(), COLLECTOR_VERSION),
        ).fetchone()[0]
        store_present_ids(conn, run_id, present_ids)
    return run_id


def store_present_ids(conn, run_id: int, site_ids: list[int]) -> None:
    """Store present MKs given website MkIds (mk.site_id). Unknown ids are logged for review."""
    known = dict(conn.execute("SELECT site_id, mk_id FROM mk WHERE site_id = ANY(%s)", (site_ids,)).fetchall())
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO presence_snapshot (run_id, mk_id) VALUES (%s, %s)"
                        " ON CONFLICT DO NOTHING", [(run_id, known[i]) for i in site_ids if i in known])
    for i in set(site_ids) - known.keys():
        _log_unmatched(conn, run_id, f"MkId:{i}")


def _log_unmatched(conn, run_id: int, name: str) -> None:
    """Record an id/name from the source we could not map to an mk row."""
    conn.execute(
        "INSERT INTO presence_unmatched_name (name_raw, first_seen_run, last_seen_run)"
        " VALUES (%(n)s, %(r)s, %(r)s) ON CONFLICT (name_raw) DO UPDATE"
        " SET last_seen_run = %(r)s, times_seen = presence_unmatched_name.times_seen + 1",
        {"n": name, "r": run_id},
    )
