#!/usr/bin/env python3
"""Turn the three tables (mks.csv, presence.csv, actions.csv) into the compact JSON the dashboard reads.

  python3 dashboard/build_from_tables.py [TABLES_DIR]      # default: data/synthetic/out
  -> dashboard/sample_data/sample.json, then dashboard/dist/index.html with the data inlined

presence.csv: one row per 5-minute poll while the MK was in the building; each row becomes
a 5-minute interval, and consecutive polls are merged.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "data" / "synthetic" / "out"
POLL = 5
TF = {"T": "כן", "F": "לא"}
# columns of the MK table offered as filters, in display order: (column, label, kind)
FIELDS = [
    ("party", "מפלגה", "cat"), ("coalition", "קואליציה/אופוזיציה", "cat"), ("gender", "מגדר", "cat"),
    ("age", "גיל", "num"), ("cabinet", "שר/ה", "cat"), ("deputy_minister", "סגן/ית שר", "cat"),
    ("seniority_terms", "ותק (כנסות)", "num"), ("seniority_years", "ותק (שנים)", "num"),
    ("first_term", "קדנציה ראשונה", "cat"), ("origin", "ארץ לידה", "cat"), ("israel_born", "יליד/ת ישראל", "cat"),
    ("sector", "מגזר", "cat"), ("religious_stream", "זרם דתי", "cat"), ("residence", "מקום מגורים", "cat"),
    ("is_current_mk", "ח״כ מכהן/ת", "cat"),
]


SHORT = {"התאחדות הספרדים": "ש״ס", "הרשימה הערבית המאוחדת": "רע״מ"}


def short_party(name: str) -> str:
    for k, v in SHORT.items():
        if name.startswith(k):
            return v
    s = re.split(r" בהנהגת| בראשות| תנועתו| - ", name)[0].strip()
    return s if len(s) <= 24 else s[:22] + "…"


def read(name):
    with open(SRC / name, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main() -> None:
    mks = read("mks.csv")
    pres = read("presence.csv")
    acts = read("actions.csv")
    idx = {m["mk_id"]: i for i, m in enumerate(mks)}
    days = sorted({r["date"] for r in pres} | {r["date"] for r in acts})
    start, end = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    dayi = lambda s: (date.fromisoformat(s) - start).days
    mins = lambda ts: int(ts[11:13]) * 60 + int(ts[14:16])

    rows = []
    for m in mks:
        rows.append({
            "mk_name": m["mk"], "mk_id": int(m["mk_id"]), "party": short_party(m["party"]) or "לא ידוע", "party_full": m["party"],
            "coalition": m["coalition_opposition"] or "לא ידוע", "gender": m["gender"], "age": int(m["age"]),
            "cabinet": TF.get(m["cabinet"], ""), "deputy_minister": TF.get(m["deputy_minister"], ""),
            "seniority_terms": int(m["seniority_terms"]), "seniority_years": float(m["seniority_years"]),
            "first_term": TF.get(m["first_term"], ""), "origin": re.sub(r"\s*\(\d{4}\)", "", m["origin_country"]) or "לא ידוע",
            "israel_born": TF.get(m["israel_born"], ""), "sector": m["sector"] or "לא ידוע",
            "religious_stream": m["religious_stream"] or "לא צוין", "residence": m["residence"] or "לא ידוע",
            "is_current_mk": TF.get(m["is_current_mk"], ""),
        })
    cols = list(rows[0])

    # snapshots -> merged intervals
    snaps = sorted((idx[r["mk_id"]], dayi(r["date"]), mins(r["ts"])) for r in pres if r["mk_id"] in idx)
    intervals = []
    for mk, d, t in snaps:
        if intervals and intervals[-1][0] == mk and intervals[-1][1] == d and intervals[-1][3] == t:
            intervals[-1][3] = t + POLL
        else:
            intervals.append([mk, d, t, t + POLL])
    types = sorted({r["action_type"] for r in acts}, key=lambda t: ["הצבעה במליאה", "נאום במליאה", "השתתפות בוועדה", "שאילתה", "הצעת חוק"].index(t) if t in ["הצבעה במליאה", "נאום במליאה", "השתתפות בוועדה", "שאילתה", "הצעת חוק"] else 99)
    synthetic = any(r.get("source") == "synthetic" for r in pres + acts)
    out = {
        "synthetic": synthetic, "start": start.isoformat(), "days": (end - start).days + 1, "recess": [],
        "fields": cols, "filters": FIELDS, "mks": [[r[c] for c in cols] for r in rows], "action_types": types,
        "presence": [v for iv in intervals for v in iv],
        "actions": [v for r in acts if r["mk_id"] in idx for v in (idx[r["mk_id"]], dayi(r["date"]), mins(r["ts"]), types.index(r["action_type"]))],
    }
    (HERE / "sample_data").mkdir(exist_ok=True)
    (HERE / "sample_data" / "sample.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    html = (HERE / "src" / "index.html").read_text(encoding="utf-8")
    (HERE / "dist").mkdir(exist_ok=True)
    (HERE / "dist" / "index.html").write_text(html.replace("/*__DATA__*/", json.dumps(out, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"), 1), encoding="utf-8")
    print(f"{len(rows)} MKs, {len(intervals)} intervals from {len(snaps)} polls, {len(acts)} actions, {start}..{end}")


if __name__ == "__main__":
    main()
