#!/usr/bin/env python3
"""Build the dashboard: one self-contained HTML file with two datasets.

  real : presence from the collector (presence-data branch, raw/presence/*.jsonl); actions are
         still SYNTHETIC (generated only while each MK was really in the building) until the
         votes / queries / committee loaders exist.
  demo : the synthetic tables from data/synthetic/generate_tables.py (5 weeks, 10.11–17.12).

MK profiles are real (data/mk_profile/mk_profile_k26.csv). Party logos: dashboard/assets/logos/*.png
(fetch with fetch_logos.py); parties without a logo get a lettered badge.

  python3 dashboard/build.py --presence-dir PATH_TO_presence-data_CHECKOUT [--profile CSV] [--demo DIR]
  -> dashboard/dist/index.html  (+ dashboard/dist/data.json for hosting the page and data separately)
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import random
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
ROOT = HERE.parent
IL = ZoneInfo("Asia/Jerusalem")
POLL = 5
TF = {"true": "כן", "false": "לא"}
ACTION_TYPES = ["הצבעה במליאה", "נאום במליאה", "השתתפות בוועדה", "שאילתה", "הצעת חוק"]
SHORT = {"התאחדות הספרדים": "ש״ס", "הרשימה הערבית המאוחדת": "רע״מ"}
# MK-table columns offered as filters: (column, label, kind, primary?)
FILTERS = [
    ("party", "מפלגה", "cat", 1), ("coalition", "קואליציה/אופוזיציה", "cat", 1), ("gender", "מגדר", "cat", 1),
    ("age", "גיל", "num", 1), ("cabinet", "שר/ה", "cat", 0), ("deputy_minister", "סגן/ית שר", "cat", 0),
    ("seniority_terms", "ותק (כנסות)", "num", 0), ("seniority_years", "ותק (שנים)", "num", 0), ("first_term", "קדנציה ראשונה", "cat", 0),
    ("origin", "ארץ לידה", "cat", 0), ("israel_born", "יליד/ת ישראל", "cat", 0), ("sector", "מגזר", "cat", 1),
    ("religious_stream", "זרם דתי", "cat", 0), ("residence_region", "אזור מגורים", "cat", 1), ("residence_district", "מחוז מגורים", "cat", 0),
    ("distance_km", "מרחק מהכנסת (ק״מ)", "num", 0), ("residence", "יישוב", "cat", 0), ("marital", "מצב משפחתי", "cat", 0),
    ("children", "מספר ילדים", "num", 0), ("is_current_mk", "ח״כ מכהן/ת", "cat", 0),
]


def short_party(name: str) -> str:
    for k, v in SHORT.items():
        if name.startswith(k):
            return v
    s = re.split(r" בהנהגת| בראשות| תנועתו| - ", name)[0].strip()
    return s if len(s) <= 24 else s[:22] + "…"


def marital(s: str) -> str:
    for a, b in (("נשו", "נשוי/אה"), ("רווק", "רווק/ה"), ("גרוש", "גרוש/ה"), ("אלמ", "אלמן/ה"), ("בזוגיות", "בזוגיות")):
        if s.startswith(a):
            return b
    return "לא ידוע"


def num(s, cast=float):
    try:
        return cast(s)
    except (TypeError, ValueError):
        return None


def load_profiles(path: Path) -> list[dict]:
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    out = []
    for r in rows:
        out.append({
            "mk_name": f"{r['first_name']} {r['last_name']}", "mk_id": int(r["mk_id"]), "site_id": int(r["site_id"]),
            "party": short_party(r["faction_name"]) or "לא ידוע", "party_full": r["faction_name"],
            "coalition": {"true": "קואליציה", "false": "אופוזיציה"}.get(r["is_coalition"], "לא ידוע"),
            "gender": {"M": "גבר", "F": "אישה"}.get(r["gender"], "לא ידוע"),
            "age": num(r.get("age_years") or r["age_2026_12_20"], int),
            "cabinet": TF.get(r["is_minister"], ""), "deputy_minister": TF.get(r["is_deputy_minister"], ""),
            "seniority_terms": num(r["knesset_terms"], int), "seniority_years": num(r["seniority_years"]),
            "first_term": TF.get(r["is_first_term"], ""), "origin": r["birth_country"] or "לא ידוע",
            "israel_born": TF.get(r["is_israel_born"], ""), "sector": r["sector"] or "לא ידוע",
            "religious_stream": r["religious_stream"] or "לא צוין",
            "residence_region": r.get("residence_region") or "לא ידוע", "residence_district": r.get("residence_district") or "לא ידוע",
            "distance_km": num(r.get("distance_to_knesset_km")), "residence": r["residence"] or "לא ידוע",
            "marital": marital(r.get("marital_status", "")), "children": num(r.get("children_count"), int),
            "is_current_mk": TF.get(r["is_current_mk"], ""),
        })
    return out


def intervals_from_polls(polls: list[tuple[int, int, int]]) -> list[int]:
    """polls: (mk_index, day, minute) where present -> flat [mk, day, start, end, ...] merged intervals."""
    iv = []
    for mk, d, t in sorted(set(polls)):
        if iv and iv[-1][0] == mk and iv[-1][1] == d and iv[-1][3] >= t:
            iv[-1][3] = t + POLL
        else:
            iv.append([mk, d, t, t + POLL])
    return [v for x in iv for v in x]


def real_dataset(presence_dir: Path, mks: list[dict]) -> dict | None:
    files = sorted((presence_dir / "raw" / "presence").glob("*.jsonl"))
    if not files:
        return None
    by_site = {m["site_id"]: i for i, m in enumerate(mks)}
    polls, times, unknown = [], [], set()
    for f in files:
        for line in open(f, encoding="utf-8"):
            r = json.loads(line)
            if r.get("status") != 200 or not isinstance(r.get("payload"), list):
                continue
            t = datetime.fromisoformat(r["captured_at"]).astimezone(IL)
            times.append(t)
            for x in r["payload"]:
                if x.get("IsPresent"):
                    if x["MkId"] in by_site:
                        polls.append((by_site[x["MkId"]], t.date(), (t.hour * 60 + t.minute) // POLL * POLL))
                    else:
                        unknown.add(x["MkId"])
    if not times:
        return None
    start = min(times).date()
    end = max(times).date()
    pres = intervals_from_polls([(mk, (d - start).days, m) for mk, d, m in polls])
    # SYNTHETIC actions, only while the MK was really in the building
    rng = random.Random(20)
    rate = {i: rng.lognormvariate(0, 0.4) for i in range(len(mks))}
    acts = []
    for k in range(0, len(pres), 4):
        mk, d, s, e = pres[k:k + 4]
        dow = (start + timedelta(days=d)).isoweekday() % 7  # Sun=0
        for _ in range(max(0, round(rng.gauss((e - s) / 60 * 0.6 * rate[mk], 0.6)))):
            typ = rng.choices(range(5), [8 if dow in (1, 2, 3) else 0.01, 1, 3, 0.4, 0.15])[0]
            acts += [mk, d, rng.randint(s, e - 1), typ]
    return {
        "label": "נתוני אמת", "start": start.isoformat(), "days": (end - start).days + 1, "recess": [],
        "presence": pres, "actions": acts, "action_types": ACTION_TYPES,
        "presence_synthetic": False, "actions_synthetic": True,
        "polls": len(times), "first_poll": min(times).isoformat(timespec="minutes"), "last_poll": max(times).isoformat(timespec="minutes"),
        "unknown_ids": sorted(unknown),
    }


def demo_dataset(demo_dir: Path, mks: list[dict]) -> dict | None:
    if not (demo_dir / "presence.csv").exists():
        return None
    idx = {str(m["mk_id"]): i for i, m in enumerate(mks)}
    pres = list(csv.DictReader(open(demo_dir / "presence.csv", encoding="utf-8-sig")))
    acts = list(csv.DictReader(open(demo_dir / "actions.csv", encoding="utf-8-sig")))
    start = date.fromisoformat(min(r["date"] for r in pres))
    end = date.fromisoformat(max(r["date"] for r in pres + acts))
    mins = lambda ts: int(ts[11:13]) * 60 + int(ts[14:16])
    polls = [(idx[r["mk_id"]], (date.fromisoformat(r["date"]) - start).days, mins(r["ts"])) for r in pres if r["mk_id"] in idx]
    return {
        "label": "דמו סינתטי", "start": start.isoformat(), "days": (end - start).days + 1, "recess": [],
        "presence": intervals_from_polls(polls), "action_types": ACTION_TYPES,
        "actions": [v for r in acts if r["mk_id"] in idx for v in (idx[r["mk_id"]], (date.fromisoformat(r["date"]) - start).days, mins(r["ts"]), ACTION_TYPES.index(r["action_type"]))],
        "presence_synthetic": True, "actions_synthetic": True,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=str(ROOT / "data" / "mk_profile" / "mk_profile_k26.csv"))
    ap.add_argument("--presence-dir", default=str(ROOT / "presence-data"))
    ap.add_argument("--demo", default=str(ROOT / "data" / "synthetic" / "out"))
    a = ap.parse_args()
    mks = load_profiles(Path(a.profile))
    datasets = {k: v for k, v in (("real", real_dataset(Path(a.presence_dir), mks)), ("demo", demo_dataset(Path(a.demo), mks))) if v}
    logos = {}
    for p in sorted((HERE / "assets" / "logos").glob("*.png")):
        logos[p.stem] = "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()
    cols = list(mks[0])
    data = {"built_at": datetime.now(timezone.utc).astimezone(IL).isoformat(timespec="minutes"),
            "fields": cols, "filters": FILTERS, "mks": [[m[c] for c in cols] for m in mks],
            "datasets": datasets, "logos": logos}
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (HERE / "dist").mkdir(exist_ok=True)
    (HERE / "dist" / "data.json").write_text(js, encoding="utf-8")
    html = (HERE / "src" / "index.html").read_text(encoding="utf-8")
    (HERE / "dist" / "index.html").write_text(html.replace("/*__DATA__*/", js.replace("</", "<\\/"), 1), encoding="utf-8")
    for k, v in datasets.items():
        print(k, v["start"], v["days"], "days,", len(v["presence"]) // 4, "intervals,", len(v["actions"]) // 4, "actions", v.get("unknown_ids", ""))
    print(len(mks), "MKs,", len(logos), "logos")


if __name__ == "__main__":
    main()
