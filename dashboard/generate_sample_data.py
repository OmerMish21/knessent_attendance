#!/usr/bin/env python3
"""Generate SYNTHETIC sample data for the dashboard.

Real presence history barely exists yet (the poller started 2026-12-20), so the
dashboard is developed on fake data shaped like the planned flat views:

  mk_profile : mk_id, mk_name, party, gender, age, coalition, cabinet, seniority_terms, origin
  presence   : mk_id, date, entered_at, exited_at   (Asia/Jerusalem local time)
  action     : mk_id, date, ts, action_type

MK names and parties are fictional on purpose ("ח״כ 001", "מפלגה א׳"), so no
real person is tied to made-up behaviour. Each fake MK gets a hidden behaviour
archetype (early bird, night owl, plenum days only, dormant, minister, ...) so
that the clustering and anomaly views have something to find.

Outputs:
  sample_data/mk_profile.csv, presence.csv, action.csv
  sample_data/sample.json   compact form embedded by build_dashboard.py
"""
from __future__ import annotations

import csv
import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path

SEED = 26
START, END = date(2026, 1, 4), date(2026, 12, 17)
OUT = Path(__file__).parent / "sample_data"

# Recess periods (rough guess at the Knesset calendar, synthetic).
RECESS = [(date(2026, 3, 29), date(2026, 5, 3)), (date(2026, 7, 26), date(2026, 10, 18))]

PARTIES = [  # name, seats, coalition
    ("מפלגה א׳", 24, True), ("מפלגה ב׳", 14, True), ("מפלגה ג׳", 10, True),
    ("מפלגה ד׳", 9, True), ("מפלגה ה׳", 7, True),
    ("מפלגה ו׳", 20, False), ("מפלגה ז׳", 12, False), ("מפלגה ח׳", 10, False),
    ("מפלגה ט׳", 8, False), ("מפלגה י׳", 6, False),
]
ORIGINS = ["ישראל", "חבר העמים", "צפון אפריקה", "אירופה ואמריקה", "אסיה ומזה״ת", "אתיופיה"]
ORIGIN_W = [45, 15, 14, 12, 10, 4]
ACTION_TYPES = ["הצבעה", "נאום במליאה", "השתתפות בוועדה", "שאילתה", "הצעת חוק"]

# archetype: (arrive_mean, stay_mean_h, day_prob_by_weekday Sun..Sat, action_rate multiplier)
ARCH = {
    "regular":      (10.0, 7.5, [.55, .85, .9, .85, .45, 0, 0], 1.0),
    "early_bird":   (7.3, 7.0, [.6, .85, .9, .85, .55, 0, 0], 1.0),
    "night_owl":    (14.0, 8.0, [.4, .85, .9, .85, .3, 0, 0], 1.0),
    "plenum_only":  (11.5, 6.0, [.05, .9, .92, .88, .03, 0, 0], 0.9),
    "workaholic":   (8.5, 11.0, [.8, .95, .97, .95, .75, .03, 0], 1.6),
    "dormant":      (9.5, 9.0, [.7, .92, .95, .92, .65, 0, 0], 0.15),
    "minister":     (12.0, 3.0, [.15, .5, .6, .45, .1, 0, 0], 0.5),
    "remote_active":(12.0, 3.5, [.2, .6, .65, .55, .15, 0, 0], 1.8),
}
ARCH_W = {"regular": 40, "early_bird": 10, "night_owl": 10, "plenum_only": 12,
          "workaholic": 8, "dormant": 10, "remote_active": 6}


def in_recess(d: date) -> bool:
    return any(a <= d <= b for a, b in RECESS)


def make_mks(rng: random.Random) -> list[dict]:
    mks, n = [], 0
    for party, seats, coal in PARTIES:
        ministers = round(seats * 0.25) if coal else 0
        for i in range(seats):
            n += 1
            arch = "minister" if i < ministers else rng.choices(list(ARCH_W), list(ARCH_W.values()))[0]
            mks.append({
                "mk_id": 9000 + n,
                "mk_name": f"ח״כ {n:03d}",
                "party": party,
                "gender": "נקבה" if rng.random() < 0.27 else "זכר",
                "age": rng.randint(29, 78),
                "coalition": "קואליציה" if coal else "אופוזיציה",
                "cabinet": "כן" if arch == "minister" else "לא",
                "seniority_terms": max(1, min(10, int(rng.expovariate(1 / 2.2)) + 1)),
                "origin": rng.choices(ORIGINS, ORIGIN_W)[0],
                "_arch": arch,
                "_act": rng.lognormvariate(0, 0.35),
            })
    return mks


def main() -> None:
    rng = random.Random(SEED)
    mks = make_mks(rng)
    presence, actions = [], []
    d = START
    while d <= END:
        wd = (d.weekday() + 1) % 7  # Sun=0
        recess = in_recess(d)
        holiday = rng.random() < 0.03
        for mk in mks:
            a_mean, stay, probs, mult = ARCH[mk["_arch"]]
            p = probs[wd] * (0.25 if recess else 1.0) * (0.1 if holiday else 1.0)
            if rng.random() >= p:
                continue
            arrive = max(5.5, rng.gauss(a_mean, 1.0))
            dur = max(0.5, rng.gauss(stay * (0.6 if recess else 1.0), 1.5))
            if wd == 1 and mk["_arch"] != "minister":
                dur += 1.5  # long Monday plenum sessions
            leave = min(23.95, arrive + dur)
            blocks = [(arrive, leave)]
            if leave - arrive > 5 and rng.random() < 0.35:  # lunch / outside meeting
                mid = rng.uniform(arrive + 2, leave - 2)
                blocks = [(arrive, mid), (mid + rng.uniform(0.5, 1.5), leave)]
            for s, e in blocks:
                if e - s < 0.25:
                    continue
                ts = lambda h: datetime.combine(d, datetime.min.time()) + timedelta(minutes=round(h * 60))
                presence.append((mk["mk_id"], d.isoformat(), ts(s).strftime("%Y-%m-%d %H:%M"), ts(e).strftime("%Y-%m-%d %H:%M")))
            # actions while present
            hrs = leave - arrive
            rate = mk["_act"] * mult
            plenum_day = wd in (1, 2, 3) and not recess
            lam = {
                "הצבעה": (rng.uniform(4, 14) if plenum_day else 0) * min(1.0, 0.3 + rate),
                "נאום במליאה": 0.35 * rate if plenum_day else 0,
                "השתתפות בוועדה": 0.25 * hrs * rate,
                "שאילתה": 0.12 * rate,
                "הצעת חוק": 0.05 * rate,
            }
            for t, l in lam.items():
                k = sum(1 for _ in range(int(l * 3) + 3) if rng.random() < l / (int(l * 3) + 3))
                for _ in range(k):
                    h = rng.uniform(max(arrive, 11 if t in ("הצבעה", "נאום במליאה") else arrive), leave)
                    if h >= leave:
                        h = rng.uniform(arrive, leave)
                    when = datetime.combine(d, datetime.min.time()) + timedelta(minutes=int(h * 60))
                    actions.append((mk["mk_id"], d.isoformat(), when.strftime("%Y-%m-%d %H:%M"), t))
        # a few actions from MKs who weren't in the building (queries/bills filed remotely)
        for mk in mks:
            if mk["_arch"] in ("remote_active", "minister") and rng.random() < 0.15 * mk["_act"]:
                when = datetime.combine(d, datetime.min.time()) + timedelta(minutes=rng.randint(8 * 60, 20 * 60))
                actions.append((mk["mk_id"], d.isoformat(), when.strftime("%Y-%m-%d %H:%M"), rng.choice(["שאילתה", "הצעת חוק"])))
        d += timedelta(days=1)

    OUT.mkdir(exist_ok=True)
    pub = [k for k in mks[0] if not k.startswith("_")]
    with open(OUT / "mk_profile.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(pub); [w.writerow([m[k] for k in pub]) for m in mks]
    with open(OUT / "presence.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["mk_id", "date", "entered_at", "exited_at"]); w.writerows(presence)
    with open(OUT / "action.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["mk_id", "date", "ts", "action_type"]); w.writerows(actions)

    # compact JSON for the browser: day index from START, minutes from midnight
    idx = {m["mk_id"]: i for i, m in enumerate(mks)}
    def dayi(s): return (date.fromisoformat(s[:10]) - START).days
    def mins(s): return int(s[11:13]) * 60 + int(s[14:16])
    compact = {
        "synthetic": True,
        "start": START.isoformat(), "days": (END - START).days + 1,
        "recess": [[(a - START).days, (b - START).days] for a, b in RECESS],
        "fields": pub,
        "mks": [[m[k] for k in pub] for m in mks],
        "action_types": ACTION_TYPES,
        # flat arrays: [mk, day, start_min, end_min, ...]
        "presence": [v for r in presence for v in (idx[r[0]], dayi(r[1]), mins(r[2]), mins(r[3]))],
        # [mk, day, minute, type, ...]
        "actions": [v for r in actions for v in (idx[r[0]], dayi(r[1]), mins(r[2]), ACTION_TYPES.index(r[3]))],
        "_archetypes_for_validation": [m["_arch"] for m in mks],
    }
    (OUT / "sample.json").write_text(json.dumps(compact, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(mks)} MKs, {len(presence)} presence intervals, {len(actions)} actions")


if __name__ == "__main__":
    main()
