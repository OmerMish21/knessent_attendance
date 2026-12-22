import json
from datetime import datetime, timezone

from collector import fetch_log

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)


def make(tmp_path, polls, manual=()):
    d = tmp_path / "raw" / "presence"
    d.mkdir(parents=True)
    (d / "2026-12-22.jsonl").write_text("\n".join(p if isinstance(p, str) else json.dumps(p) for p in polls) + "\n")
    m = tmp_path / "manual.csv"
    m.write_text("\n".join([",".join(fetch_log.FIELDS), *manual]) + "\n", encoding="utf-8")
    return fetch_log.write(tmp_path, m, NOW)


def poll(t, **kw):
    return {"captured_at": f"2026-12-22T{t}:00+00:00", "status": 200, "payload": [{"MkId": 1, "IsPresent": True}], **kw}


def line(tmp_path, name):
    return next(x for x in (tmp_path / "README.md").read_text(encoding="utf-8").splitlines() if x.startswith(f"| {name}"))


def test_failures_gaps_and_cut_lines(tmp_path):
    rows = make(tmp_path, [poll("06:00"), poll("06:05", status=None, payload=None, error="a|b"), poll("08:00"), '{"captured'])
    assert [r["status"] for r in rows] == ["ok", "error", "gap", "ok"]
    assert "1:55" in rows[2]["detail"]
    assert "a\\|b" in (tmp_path / "README.md").read_text(encoding="utf-8")


def test_stale_presence_and_dashboard_behind(tmp_path):
    make(tmp_path, [poll("07:00")], ["2026-12-22T06:30:00+00:00,dashboard,ok,,2026-12-22T08:25:00+02:00,"])
    assert "לא עדכני" in line(tmp_path, "נוכחות") and "רק עד 22.12.2026 08:25" in line(tmp_path, "נוכחות")


def test_fresh_and_shown(tmp_path):
    make(tmp_path, [poll("08:55")], ["2026-12-22T08:00:00+00:00,queries,ok,3,2026-12-22T09:00:00+02:00,",
                                     "2026-12-22T08:56:00+00:00,dashboard,ok,,2026-12-22T10:55:00+02:00,"])
    for name in ("נוכחות", "שאילתות"):
        assert "✅ עדכני" in line(tmp_path, name) and "✅ הכול" in line(tmp_path, name)


def test_record_appends(tmp_path):
    p = tmp_path / "log.csv"
    fetch_log.record("bills", records=5, path=p)
    fetch_log.record("bills", "error", detail="HTTP 473\nblocked", path=p)
    assert [(r["status"], r["detail"]) for r in fetch_log.read_manual(p)] == [("ok", ""), ("error", "HTTP 473 blocked")]
