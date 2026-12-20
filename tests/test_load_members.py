"""Tests for the MK / faction loader.

The fixture holds real OData rows (Knesset 26, captured 2026-12-20) for five MKs
chosen to cover the edge cases: a faction switch (Feiglin, 1114 -> 1124),
an MK who resigned (Forer, faction head), his replacement (Sova),
a faction head who stays (Ofir Katz) and a female MK (Gamliel, position 61).

Postgres tests run only when TEST_DATABASE_URL is set.
"""

import json
import os
from datetime import date
from pathlib import Path

import pytest

from knesset_pipeline.load_members import fetch, load, transform
from knesset_pipeline.odata import ODataClient

FX = json.loads((Path(__file__).parent / "fixtures" / "k26_sample.json").read_text(encoding="utf-8"))


def bundle():
    return transform([26], FX["KNS_KnessetDates"], FX["KNS_Faction"], FX["KNS_PersonToPosition"],
                     FX["KNS_Person"], FX["KNS_MkSiteCode"], current_knesset=26)


def test_summary():
    assert bundle().summary() == {
        "knesset_nums": [26], "factions": 4, "mks_total": 5, "mks_current": 4,
        "mk_terms": 5, "faction_memberships": 6, "open_memberships": 4,
    }


def test_faction_switch_keeps_history():
    ms = sorted((m for m in bundle().memberships if m["mk_id"] == 23556), key=lambda m: m["start_date"])
    assert [(m["faction_id"], m["start_date"], m["end_date"], m["is_faction_head"]) for m in ms] == [
        (1114, date(2026, 11, 10), date(2026, 12, 2), False),
        (1124, date(2026, 12, 2), None, True),
    ]


def test_resigned_mk_not_current_and_replacement_is():
    mks = {m["mk_id"]: m for m in bundle().mks}
    assert mks[30121]["is_current"] is False
    assert mks[30722]["is_current"] is True
    forer = next(m for m in bundle().memberships if m["mk_id"] == 30121)
    assert forer["end_date"] == date(2026, 12, 13) and forer["is_faction_head"]


def test_person_fields():
    mks = {m["mk_id"]: m for m in bundle().mks}
    assert mks[1025]["gender"] == "F" and mks[30701]["gender"] == "M"
    assert mks[1025]["full_name"] == "גילה גמליאל"
    assert mks[30701]["site_id"] == 976


def test_timestamps_are_utc():
    f = bundle().factions[0]
    # 09:00 Israel winter time (UTC+2) -> 07:00 UTC
    assert f["source_updated_at"].utcoffset().total_seconds() == 0
    assert f["source_updated_at"].hour == 7


def test_knesset_term_open_ended():
    (t,) = bundle().knesset_terms
    assert t == {"knesset_num": 26, "name": "העשרים ושש", "start_date": date(2026, 11, 10),
                 "end_date": None, "is_current": True}


def test_missing_person_raises():
    with pytest.raises(ValueError, match="30722"):
        transform([26], FX["KNS_KnessetDates"], FX["KNS_Faction"], FX["KNS_PersonToPosition"],
                  [p for p in FX["KNS_Person"] if p["PersonID"] != 30722], FX["KNS_MkSiteCode"], 26)


# ---------------------------------------------------------------- client paging with a fake HTTP session

class FakeResp:
    def __init__(self, payload, url):
        self.payload, self.url, self.status_code = payload, url, 200

    def json(self):
        return self.payload

    def raise_for_status(self):
        pass


class FakeSession:
    """Serves fixture rows with 2-row pages and odata.nextLink, like the real server (100/page)."""

    def __init__(self):
        self.headers, self.calls = {}, []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params))
        entity = url.rsplit("/", 1)[-1]
        skip = 0
        if "?" in entity:
            entity, qs = entity.split("?")
            skip = int(qs.split("skip=")[1])
        rows = FX[entity]
        page = rows[skip: skip + 2]
        payload = {"value": page}
        if skip + 2 < len(rows):
            payload["odata.nextLink"] = f"{entity}?skip={skip + 2}"
        return FakeResp(payload, url)


def test_fetch_follows_paging():
    s = FakeSession()
    b = fetch(ODataClient(session=s, min_interval=0), None)
    assert b.summary()["faction_memberships"] == 6
    assert any("skip=" in url for url, _ in s.calls)
    # the filter goes on the first request only; nextLink carries it after that
    assert all(params is None for url, params in s.calls if "skip=" in url)


# ---------------------------------------------------------------- Postgres

DB_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL not set")
def test_load_into_postgres_is_idempotent():
    import psycopg

    with psycopg.connect(DB_URL) as conn:
        conn.execute("DROP VIEW IF EXISTS current_mk; DROP TABLE IF EXISTS faction_membership, mk_term, mk, faction, knesset_term")
        conn.commit()
        load(conn, bundle())
        conn.execute("UPDATE faction SET is_coalition = TRUE WHERE faction_id = 1113")
        conn.commit()
        load(conn, bundle())  # second run: no duplicates, curated column kept

        counts = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                  for t in ("faction", "mk", "mk_term", "faction_membership")}
        assert counts == {"faction": 4, "mk": 5, "mk_term": 5, "faction_membership": 6}
        assert conn.execute("SELECT is_coalition FROM faction WHERE faction_id = 1113").fetchone()[0] is True

        current = dict(conn.execute("SELECT mk_id, faction_id FROM current_mk").fetchall())
        assert current == {23556: 1124, 30722: 1119, 30701: 1113, 1025: 1113}

        # a row that vanished upstream is removed on the next load
        b = bundle()
        b.memberships = [m for m in b.memberships if m["source_id"] != 33937]
        load(conn, b)
        assert conn.execute("SELECT count(*) FROM faction_membership").fetchone()[0] == 5
