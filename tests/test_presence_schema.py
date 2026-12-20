"""Postgres integration tests for migrations, presence pipeline, flat views, seed and synthetic data.
Run with TEST_DATABASE_URL pointing to an EMPTY database (tables are created and truncated)."""
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from knesset_pipeline.db import connect, load_profile_seed, migrate
from knesset_pipeline.presence.collector import parse_payload, store_present_ids
from knesset_pipeline.presence.derive import rebuild

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
SEED = Path(__file__).resolve().parent.parent / "data" / "mk_profile" / "mk_profile_seed.sql"
GAP = timedelta(minutes=20)


@pytest.fixture()
def conn():
    c = connect(URL)
    migrate(c)
    c.execute("TRUNCATE collector_run, presence_snapshot, presence_interval, presence_hourly,"
              " presence_unmatched_name, mk_action, cabinet_membership, faction_membership,"
              " mk_term, mk, faction CASCADE")
    c.commit()
    yield c
    c.close()


def _two_mks(conn):
    conn.execute("INSERT INTO mk (mk_id, first_name, last_name, full_name, site_id, is_current) VALUES "
                 "(1, 'ישראל', 'ישראלי', 'ישראל ישראלי', 1001, true), (2, 'שרה', 'כהן', 'שרה כהן', 1002, true)")
    conn.execute("INSERT INTO faction (faction_id, knesset_num, name, is_current, is_coalition)"
                 " VALUES (10, 26, 'סיעה א', true, true)")
    conn.execute("INSERT INTO faction_membership (source_id, mk_id, faction_id, knesset_num, start_date)"
                 " VALUES (500, 1, 10, 26, '2022-11-15')")


def test_migrate_is_idempotent(conn):
    assert migrate(conn) == []


def test_pipeline_end_to_end(conn):
    _two_mks(conn)
    # Mon 2026-12-14, 08:00-10:00 Jerusalem (UTC+2) = 06:00-08:00 UTC; MK 1 inside 06:50-07:35 UTC
    t0 = datetime(2026, 12, 14, 6, 0, tzinfo=timezone.utc)
    for k in range(25):
        ts = t0 + timedelta(minutes=5 * k)
        rid = conn.execute("INSERT INTO collector_run (captured_at, ok) VALUES (%s, true)"
                           " RETURNING run_id", (ts,)).fetchone()[0]
        if timedelta(minutes=50) <= ts - t0 < timedelta(minutes=95):
            store_present_ids(conn, rid, [1001])
    conn.commit()

    assert rebuild(conn, GAP) == 1
    hourly = conn.execute("SELECT seconds_present FROM presence_hourly WHERE mk_id = 1 ORDER BY hour_start").fetchall()
    assert [s for (s,) in hourly] == [600, 2100]
    assert conn.execute("SELECT day, seconds_present, n_entries FROM presence_daily WHERE mk_id = 1"
                        ).fetchone() == (date(2026, 12, 14), 2700, 1)
    week = conn.execute("SELECT week_start FROM presence_weekly WHERE mk_id = 1").fetchone()[0]
    assert week == date(2026, 12, 13) and week.isoweekday() == 7
    assert conn.execute("SELECT hours_present FROM presence_monthly WHERE mk_id = 1").fetchone()[0] == 0.75
    assert conn.execute("SELECT count(*) FROM presence WHERE mk_id = 1").fetchone()[0] == 9
    assert conn.execute("SELECT count(*) FROM presence_snapshot_full WHERE mk_id = 2 AND NOT is_present"
                        ).fetchone()[0] == 25


def test_flat_views(conn):
    _two_mks(conn)
    conn.execute("UPDATE mk SET gender = 'M', birth_date = '1970-06-01', first_mk_date = '2015-03-31' WHERE mk_id = 1")
    conn.execute("INSERT INTO cabinet_membership (mk_id, valid, role) VALUES (1, daterange('2023-01-01', NULL), 'שר')")
    conn.execute("INSERT INTO mk_action (mk_id, action_at, action_type, action_subtype, source_table, source_id)"
                 " VALUES (1, '2026-12-14 22:30+00', 'plenum_vote', 'for', 'KNS_PlenumVoteResult', '123')")
    p = conn.execute("SELECT mk_name, faction_name, bloc, is_cabinet, age FROM mk_profile WHERE mk_id = 1").fetchone()
    assert p == ("ישראל ישראלי", "סיעה א", "coalition", True, 56)
    assert conn.execute("SELECT date_local FROM action").fetchone()[0] == date(2026, 12, 15)  # 00:30 local


def test_unknown_site_id_is_logged(conn):
    _two_mks(conn)
    ids, _ = parse_payload(b'[{"MkId": 1001, "IsPresent": true}, {"MkId": 1002, "IsPresent": false},'
                           b' {"MkId": 999, "IsPresent": true}]')
    assert ids == [1001, 999]
    rid = conn.execute("INSERT INTO collector_run (captured_at, ok) VALUES (now(), true) RETURNING run_id").fetchone()[0]
    store_present_ids(conn, rid, ids)
    assert conn.execute("SELECT mk_id FROM presence_snapshot WHERE run_id = %s", (rid,)).fetchall() == [(1,)]
    assert conn.execute("SELECT 1 FROM presence_unmatched_name WHERE name_raw = 'MkId:999'").fetchone()


def test_profile_seed_and_synthetic(conn):
    from knesset_pipeline.synthetic import clear, write
    assert load_profile_seed(conn, SEED) == 131
    assert load_profile_seed(conn, SEED) == 131  # idempotent
    assert conn.execute("SELECT mk_id FROM mk WHERE site_id = 1136").fetchone() == (30964,)
    n_current, n_bloc = conn.execute("SELECT count(*), count(bloc) FROM mk_profile WHERE is_current").fetchone()
    assert n_current == 120 and n_bloc >= 119

    stats = write(conn, date(2026, 12, 6), date(2026, 12, 19), seed=1)
    assert stats["mks"] == 120 and stats["runs"] == 14 * 288
    rebuild(conn, GAP)
    # Mon-Wed should be busier than Thursday, and Saturday nearly empty
    by_dow = dict(conn.execute("SELECT extract(dow FROM day)::int, avg(hours_present) * count(*)"
                               " FROM presence_daily GROUP BY 1").fetchall())
    assert by_dow[1] > by_dow[4] > by_dow.get(6, 0)
    assert conn.execute("SELECT count(DISTINCT action_type) FROM action").fetchone()[0] == 3
    clear(conn)
    assert conn.execute("SELECT count(*) FROM presence").fetchone()[0] == 0
