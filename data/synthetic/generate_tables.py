#!/usr/bin/env python3
"""Build Omer's three tables for Knesset 26.

  mks.csv       חברי כנסת  — REAL, from data/mk_profile/mk_profile_k26.csv (no synthetic values)
  presence.csv  נוכחות     — SYNTHETIC: one row per 5-minute poll in which the MK was in the building
  actions.csv   פעולות     — SYNTHETIC: one row per action (vote, speech, committee, query, bill)

Presence and actions are made up until the poller and the OData loaders have real history.
Every synthetic row carries source='synthetic' so real rows can be appended later and told apart.
Behaviour patterns are assigned at random (fixed seed) and say NOTHING about the real MK.

Period: Knesset 26 swearing-in (2026-11-10) to 2026-12-18. Times are Asia/Jerusalem (+02:00 in this period).
Usage: python3 data/synthetic/generate_tables.py [--out DIR]
"""
from __future__ import annotations

import argparse
import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "data" / "mk_profile" / "mk_profile_k26.csv"
START, END = date(2026, 11, 10), date(2026, 12, 18)
TZ = "+02:00"
POLL_MIN = 5
SEED = 26

# weekday index: Sun=0 .. Sat=6. (arrive_mean_h, stay_mean_h, P(present) per weekday, action multiplier)
ARCH = {
    "regular":       (10.0, 7.5, [.55, .85, .9, .85, .45, 0, 0], 1.0),
    "early_bird":    (7.3, 7.0, [.6, .85, .9, .85, .55, 0, 0], 1.0),
    "night_owl":     (14.0, 8.0, [.4, .85, .9, .85, .3, 0, 0], 1.0),
    "plenum_only":   (11.5, 6.0, [.05, .9, .92, .88, .03, 0, 0], 0.9),
    "workaholic":    (8.5, 11.0, [.8, .95, .97, .95, .75, .03, 0], 1.6),
    "low_activity":  (9.5, 9.0, [.7, .92, .95, .92, .65, 0, 0], 0.15),
    "remote_active": (12.0, 3.5, [.2, .6, .65, .55, .15, 0, 0], 1.8),
    "minister":      (12.0, 3.0, [.15, .5, .6, .45, .1, 0, 0], 0.5),
}
ARCH_W = {"regular": 40, "early_bird": 10, "night_owl": 10, "plenum_only": 12,
          "workaholic": 8, "low_activity": 10, "remote_active": 6}
ACTION_TYPES = ["הצבעה במליאה", "נאום במליאה", "השתתפות בוועדה", "שאילתה", "הצעת חוק"]


def yes(v: str) -> bool:
    return v.strip().lower() == "true"


def load_mks() -> list[dict]:
    with open(PROFILE, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    mks = []
    for r in rows:
        coal = r["is_coalition"]
        origin = r["birth_country"] + (f" ({r['immigration_year']})" if r["immigration_year"] else "")
        mks.append({
            "mk": f"{r['first_name']} {r['last_name']}",
            "mk_id": r["mk_id"],                 # KNS_Person.PersonID
            "site_id": r["site_id"],             # = presence API MkId
            "party": r["faction_name"],
            "gender": {"M": "זכר", "F": "נקבה"}.get(r["gender"], r["gender"]),
            "birth_date": r["birth_date"],
            "age": r["age_2026_12_20"],
            "coalition_opposition": "קואליציה" if coal == "true" else "אופוזיציה" if coal == "false" else "",
            "cabinet": "T" if yes(r["is_minister"]) else "F",
            "deputy_minister": "T" if yes(r["is_deputy_minister"]) else "F",
            "seniority_terms": r["knesset_terms"],
            "seniority_years": r["seniority_years"],
            "first_term": "T" if yes(r["is_first_term"]) else "F",
            "origin_country": origin,
            "israel_born": "T" if yes(r["is_israel_born"]) else "F",
            "sector": r["sector"],
            "religious_stream": r["religious_stream"],
            "residence": r["residence"],
            "is_current_mk": "T" if yes(r["is_current_mk"]) else "F",
            "k26_start": r["k26_mk_start"],
            "k26_end": r["k26_mk_end"],
            "source": "real: " + r["source"],
            "as_of": r["as_of"],
        })
    return mks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).parent / "out"))
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    mks = load_mks()
    for m in mks:
        m["_arch"] = "minister" if m["cabinet"] == "T" else rng.choices(list(ARCH_W), list(ARCH_W.values()))[0]
        m["_act"] = rng.lognormvariate(0, 0.35)

    presence, actions = [], []
    d = START
    while d <= END:
        wd = (d.weekday() + 1) % 7
        day0 = datetime.combine(d, datetime.min.time())
        stamp = lambda h: (day0 + timedelta(minutes=round(h * 60)))
        for m in mks:
            serving_mk = m["k26_start"] and m["k26_start"] <= d.isoformat() and (not m["k26_end"] or d.isoformat() < m["k26_end"])
            if not serving_mk and m["cabinet"] != "T":
                continue  # not in the building in any role we model
            a_mean, stay, probs, mult = ARCH[m["_arch"]]
            if rng.random() >= probs[wd]:
                continue
            arrive = max(5.5, rng.gauss(a_mean, 1.0))
            dur = max(0.5, rng.gauss(stay, 1.5)) + (1.5 if wd == 1 and m["_arch"] != "minister" else 0)
            leave = min(23.9, arrive + dur)
            blocks = [(arrive, leave)]
            if leave - arrive > 5 and rng.random() < 0.35:
                mid = rng.uniform(arrive + 2, leave - 2)
                blocks = [(arrive, mid), (mid + rng.uniform(0.5, 1.5), leave)]
            for s, e in blocks:
                t = int(s * 60 // POLL_MIN + 1) * POLL_MIN  # first poll after arrival
                while t < e * 60:
                    ts = day0 + timedelta(minutes=t)
                    presence.append((m["mk"], m["mk_id"], m["site_id"], d.isoformat(), ts.strftime("%Y-%m-%dT%H:%M:00") + TZ, "synthetic"))
                    t += POLL_MIN
            if not serving_mk:
                continue  # resigned ministers (Norwegian law) don't vote or file as MKs
            hrs = leave - arrive
            rate = m["_act"] * mult
            plenum = wd in (1, 2, 3)
            lam = {
                "הצבעה במליאה": (rng.uniform(4, 14) if plenum else 0) * min(1.0, 0.3 + rate),
                "נאום במליאה": 0.35 * rate if plenum else 0,
                "השתתפות בוועדה": 0.25 * hrs * rate,
                "שאילתה": 0.12 * rate,
                "הצעת חוק": 0.05 * rate,
            }
            for typ, l in lam.items():
                n = int(l * 3) + 3
                for _ in range(sum(rng.random() < l / n for _ in range(n))):
                    lo = max(arrive, 11.0) if typ in ("הצבעה במליאה", "נאום במליאה") else arrive
                    if lo >= leave:
                        continue  # left before the plenum opened
                    h = rng.uniform(lo, leave)
                    actions.append((m["mk"], m["mk_id"], m["site_id"], d.isoformat(), stamp(h).strftime("%Y-%m-%dT%H:%M:00") + TZ, typ, "synthetic"))
        # queries/bills filed while not in the building
        for m in mks:
            serving_mk = m["k26_start"] and m["k26_start"] <= d.isoformat() and (not m["k26_end"] or d.isoformat() < m["k26_end"])
            if serving_mk and wd < 5 and m["_arch"] in ("remote_active", "minister") and rng.random() < 0.15 * m["_act"]:
                h = rng.uniform(8, 20)
                actions.append((m["mk"], m["mk_id"], m["site_id"], d.isoformat(), stamp(h).strftime("%Y-%m-%dT%H:%M:00") + TZ, rng.choice(["שאילתה", "הצעת חוק"]), "synthetic"))
        d += timedelta(days=1)

    pub = [k for k in mks[0] if not k.startswith("_")]
    write(out / "mks.csv", pub, [[m[k] for k in pub] for m in mks])
    write(out / "presence.csv", ["mk", "mk_id", "site_id", "date", "ts", "source"], sorted(presence, key=lambda r: (r[4], r[1])))
    write(out / "actions.csv", ["mk", "mk_id", "site_id", "date", "ts", "action_type", "source"], sorted(actions, key=lambda r: (r[4], r[1])))
    print(f"mks={len(mks)} presence={len(presence)} actions={len(actions)} -> {out}")


def write(path: Path, header: list[str], rows) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # BOM: Hebrew opens cleanly in Excel
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


if __name__ == "__main__":
    main()
