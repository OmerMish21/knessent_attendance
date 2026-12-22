import csv
import sys

from collector import fetch_log
from knesset_pipeline import fetch_actions as fa


def test_incremental_and_partial_failure(tmp_path, monkeypatch):
    out, log = tmp_path / "a.csv", tmp_path / "logs" / "l.csv"
    fetched = []

    def get(url):
        if "KNS_PlenumVoteResult" in url:
            fetched.append(url)
            return {"value": [{"MkId": 1, "VoteID": 6, "ResultDesc": "נגד"}]}
        if "KNS_PlenumVote" in url:
            return {"value": [{"Id": i, "VoteDateTime": f"2026-12-1{i}T01:00:00+02:00"} for i in (5, 6)]}
        if "KNS_BillInitiator" in url:
            return {"value": [{"PersonID": 1, "BillID": 9, "IsInitiator": True, "LastUpdatedDate": "2026-12-20T10:00:00"}]}
        if "KNS_Bill" in url:
            return {"value": [{"BillID": 9, "SubTypeDesc": "פרטית"}]}
        raise RuntimeError("HTTP 473")

    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([["mk_id", "ts", "action_type", "detail", "source_id"],
                                 ["1", "2026-12-15T01:00:00", fa.VOTE, "בעד", "5"],
                                 ["1", "2026-12-16T09:00:00", fa.QUERY, "דחופה", "7"],
                                 ["1", "2026-12-14T10:00:00", fa.BILL, "פרטית", "9"]])
    monkeypatch.setattr(fa, "get", get)
    monkeypatch.setattr(sys, "argv", ["x", "--out", str(out), "--log-file", str(log)])
    assert fa.main() == 1  # queries failed
    rows = list(csv.reader(open(out, encoding="utf-8-sig")))[1:]
    assert len(fetched) == 1  # vote 5 was already there
    assert sorted((r[2], r[4], r[1][:10]) for r in rows) == sorted([
        (fa.VOTE, "5", "2026-12-15"), (fa.VOTE, "6", "2026-12-16"),
        (fa.QUERY, "7", "2026-12-16"), (fa.BILL, "9", "2026-12-14")])  # old query kept, first bill date kept
    assert [r["status"] for r in fetch_log.read_manual(log)] == ["ok", "error", "ok"]
