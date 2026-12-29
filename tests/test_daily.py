import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dashboard"))
import daily  # noqa: E402

IL = ZoneInfo("Asia/Jerusalem")
D0 = date(2026, 12, 7)   # Monday
DAYS = [D0 + timedelta(days=i) for i in (0, 1, 2, 7, 8)]   # Mon-Wed, Mon, Tue
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=IL)


def build(stays, skip=lambda t: False):
    """stays: {(mk, day): (start_min, end_min)} (end may pass 1440) -> polls, times"""
    times, polls = [], []
    t = datetime(2026, 12, 7, 0, 0, tzinfo=IL)
    while t < NOW:
        if not skip(t):
            times.append(t)
            for (mk, d), (a, b) in stays.items():
                m = (t.date() - d).days * 1440 + t.hour * 60 + t.minute
                if a <= m < b:
                    polls.append((mk, t.date(), t.hour * 60 + t.minute))
        t += timedelta(minutes=5)
    return polls, times


def usual(n=30):
    return {(i, d): (540 + 5 * (i % 6), 1080 + 5 * (i % 6)) for i in range(n) for d in DAYS}


def run(stays, **kw):
    return daily.reports(*build(stays, **kw), NOW)


def test_quiet_day_has_no_findings():
    r = run(usual())[0]
    assert r["date"] == "2026-12-15" and r["people"] == [] and r["events"] == []


def test_one_mk_leaving_late_is_personal():
    s = usual()
    s[3, DAYS[-1]] = (555, 1080 + 300)
    r = run(s)[0]
    assert r["events"] == []
    assert [p["mk"] for p in r["people"]] == [3]
    assert {f["kind"] for f in r["people"][0]["flags"]} == {"dep", "dur"}


def test_wide_late_night_is_one_event_not_many_people():
    s = usual()
    for i in range(25):
        s[i, DAYS[-1]] = (s[i, DAYS[-1]][0], 1445 + 5 * (i % 3))
    s[7, DAYS[-1]] = (545, 1445 + 120)          # stayed two hours after everybody
    r = run(s)[0]
    ev = {e["kind"]: e for e in r["events"]}
    assert ev["dep"]["n"] == 25 and ev["dep"]["window"][2] >= 24
    assert [p["mk"] for p in r["people"]] == [7]


def test_after_midnight_belongs_to_the_day_before():
    s = usual()
    s[2, DAYS[-1]] = (550, 1500)
    t = daily.day_table(*build(s))
    assert t[DAYS[-1]]["mk"][2]["dep"] == 1500
    assert 2 not in t[DAYS[-1] + timedelta(days=1)]["mk"]


def test_whole_night_is_a_missed_checkout():
    s = usual()
    s[2, DAYS[-1]] = (550, 1440 + 600)
    r = run(s)[0]
    assert r["stuck"] == [2] and r["people"] == []


def test_values_next_to_a_collection_gap_are_unknown():
    last = DAYS[-1]
    s = usual()
    s[3, last] = (700, 1100)
    t = daily.day_table(*build(s, skip=lambda t: t.date() == last and 660 <= t.hour * 60 + t.minute < 720))
    assert t[last]["mk"][3]["arr"] is None and t[last]["mk"][3]["dep"] == 1100


def test_short_history_is_not_judged():
    s = {k: v for k, v in usual().items() if not (k[0] == 3 and k[1] in DAYS[:3])}
    s[3, DAYS[-1]] = (555, 1380)
    assert run(s)[0]["people"] == []


def test_event_is_explained_by_the_plenum_session(tmp_path):
    s = usual()
    for i in range(25):
        s[i, DAYS[-1]] = (540, 1450)
    sess = {"1": {"type": "plenum", "start": "2026-12-15T16:00:00+02:00", "end": "2026-12-16T00:10:00+02:00",
                  "items": ["x"], "votes": [{"id": 1, "at": "2026-12-16T00:07:00+02:00", "title": "v"}]}}
    (tmp_path / "2026-12-15.json").write_text(json.dumps({"title": "t", "summary": "s", "sources": [
        {"title": "ok", "url": "https://a.example"}, {"title": "bad", "url": "javascript:1"}]}))
    r = daily.reports(*build(s), NOW, sess, tmp_path)[0]
    assert r["plenum"]["end"] == 1450 and r["plenum"]["votes"] == [[1447, "v"]]
    assert len(r["plenum"]["who"]) == 25 and r["plenum"]["at_end"] == 25
    assert [x["title"] for x in r["note"]["sources"]] == ["ok"]
