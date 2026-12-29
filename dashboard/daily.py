#!/usr/bin/env python3
"""Daily behaviour analysis: who arrived, left or stayed unusually yesterday, and was it one wide event.

Every MK is compared twice, and an individual case needs both:
  - to themselves : distance from their own median on earlier days;
  - to the others : distance from that day's median, and also what is left after removing the shift
                    everyone had that day (value = MK's usual + the day's shift + remainder, by medians).
"Usual" uses earlier days of the same kind (Mon-Wed, when the plenum sits, or Sun/Thu) once there are
MIN_HISTORY of them, otherwise all earlier days.
When many MKs shift together it is reported once, as an event, not as many individual cases.

A day runs 05:00-05:00, so a sitting that ends after midnight belongs to the day it started.
Unbroken presence through 01:00-05:00 is a suspected missed check-out (same rule as the dashboard):
that departure and duration are unknown. Values next to a collection gap are unknown as well.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median

POLL = 5
DAY0 = 5 * 60                 # the day starts at 05:00
NIGHT = (25 * 60, 29 * 60)    # 01:00-05:00 on the day's own clock
GAP = 20                      # minutes without a poll that make a neighbouring value unknown
BRIDGE = 60                   # present on both sides of a gap this short: counted as present
KEYS = ("arr", "dep", "dur")
MIN_HISTORY = 3               # earlier days needed before an MK can be called unusual
MIN_DEV = {"arr": 60, "dep": 60, "dur": 90}   # minutes; smaller shifts are never reported
PRIOR = {"arr": 60, "dep": 75, "dur": 90}     # assumed day-to-day spread (min), blended with the MK's own
PRIOR_N = 4
Z = 2.0
EVENT_MIN, EVENT_SHARE = 12, .25   # an event: this many MKs, and this share of those comparable
MIN_CAME = 10                      # fewer MKs than this: not a sitting day


def plenum_day(d: date) -> bool:
    return d.weekday() in (0, 1, 2)


def clock(m) -> str | None:
    return None if m is None else f"{int(m) // 60 % 24:02d}:{int(m) % 60:02d}"


def day_table(polls, times):
    """polls: (mk, date, minute) when present; times: datetimes of successful polls (Israel time).
    -> {date: {"mk": {mk: {arr, dep, dur}}, "ok": {key: bool}, "slots": [...], "present": {mk: set}}}"""
    def shift(d, m):
        return (d, m) if m >= DAY0 else (d - timedelta(days=1), m + 1440)
    slots, present = defaultdict(set), defaultdict(lambda: defaultdict(set))
    for t in times:
        d, m = shift(t.date(), (t.hour * 60 + t.minute) // POLL * POLL)
        slots[d].add(m)
    for mk, d, m in polls:
        d, m = shift(d, m)
        present[d][mk].add(m)
    out = {}
    for d in sorted(slots):
        s = sorted(slots[d])
        edges = [DAY0 - POLL] + s + [DAY0 + 1440]
        gaps = [(a + POLL, b) for a, b in zip(edges, edges[1:]) if b - a - POLL > GAP]
        lost = lambda a, b: sum(max(0, min(b, y) - max(a, x)) for x, y in gaps)
        ok = {"arr": lost(7 * 60, 13 * 60) <= 120, "dep": lost(15 * 60, 25 * 60) <= 60}
        ok["dur"] = ok["arr"] and ok["dep"]
        prev_last = {mk for mk, v in present.get(d - timedelta(days=1), {}).items() if max(v) >= DAY0 + 1440 - 2 * POLL}
        rows = {}
        for mk, v in present[d].items():
            runs = []
            for m in sorted(v):
                if runs:
                    a, b = runs[-1][1], m
                    unseen = not any(a <= x < b for x in slots[d]) if b > a else True
                    if unseen and b - a <= BRIDGE:
                        runs[-1][1] = m + POLL
                        continue
                runs.append([m, m + POLL])
            if mk in prev_last and runs[0][0] <= DAY0 + POLL:
                runs = runs[1:]          # still marked since the night before
            stuck = [r for r in runs if r[0] <= NIGHT[0] and r[1] >= NIGHT[1] - POLL]
            if not runs:
                continue
            arr, dep, dur = runs[0][0], runs[-1][1], sum(b - a for a, b in runs)
            r = {"arr": arr, "dep": dep, "dur": dur, "stuck": bool(stuck), "min": False}
            if any(abs(arr - b) <= POLL for _, b in gaps):
                r["arr"] = None
                r["min"] = True      # already inside when polling resumed: the duration is a minimum
            if stuck or any(abs(dep - a) <= POLL for a, _ in gaps):
                r["dep"] = r["dur"] = None
            rows[mk] = r
        out[d] = {"mk": rows, "ok": ok, "gaps": gaps, "last": s[-1] + POLL, "present": present[d], "slots": s}
    return out


def fit(values: dict):
    """values: {(mk, day): x} -> (usual per MK, shift per day), by alternating medians."""
    mks, days = defaultdict(list), defaultdict(list)
    for (i, d) in values:
        mks[i].append(d)
        days[d].append(i)
    mu, sh = {i: 0. for i in mks}, {d: 0. for d in days}
    for _ in range(20):
        mu = {i: median(values[i, d] - sh[d] for d in ds) for i, ds in mks.items()}
        sh = {d: median(values[i, d] - mu[i] for i in is_) for d, is_ in days.items()}
        c = median(sh.values())
        sh = {d: v - c for d, v in sh.items()}
    mu = {i: median(values[i, d] - sh[d] for d in ds) for i, ds in mks.items()}
    return mu, sh


def busiest(vals, width=30):
    """Densest window: (start, end, count)."""
    best = (None, None, 0)
    v = sorted(vals)
    for a in v:
        inside = [x for x in v if a <= x < a + width]
        if len(inside) > best[2]:
            best = (a, inside[-1], len(inside))
    return best


def analyse(table: dict, d: date) -> dict | None:
    T = table[d]
    if len(T["mk"]) < MIN_CAME:
        return None
    past = [x for x in sorted(table) if x < d and len(table[x]["mk"]) >= MIN_CAME]
    rep = {"date": d.isoformat(), "came": len(T["mk"]), "stuck": sorted(i for i, r in T["mk"].items() if r["stuck"]),
           "gaps": [[clock(a), clock(b)] for a, b in T["gaps"]], "history_days": {}, "comparable": {}, "usual_day": {}, "events": [], "people": []}
    flags = defaultdict(list)
    for k in KEYS:
        hist = {(i, x): r[k] for x in past if table[x]["ok"][k] for i, r in table[x]["mk"].items()
                if r[k] is not None and not (k == "dur" and r["min"])}
        today = {i: r[k] for i, r in T["mk"].items() if r[k] is not None} if T["ok"][k] else {}
        n = defaultdict(int)
        for i, _ in hist:
            n[i] += 1
        rep["history_days"][k] = len({x for _, x in hist})
        rep["comparable"][k] = sum(1 for i in today if n[i] >= MIN_HISTORY)
        known = {i: v for i, v in today.items() if n[i]}
        if not known:
            continue
        base = {}
        for i in known:
            same = [v for (j, x), v in hist.items() if j == i and plenum_day(x) == plenum_day(d)]
            base[i] = same if len(same) >= MIN_HISTORY else [v for (j, _), v in hist.items() if j == i]
        own = {i: median(base[i]) for i in known}
        day_med = median(today.values())
        rep["usual_day"][k] = [day_med, median(own.values())]
        mu, _ = fit(hist)
        shift = median(known[i] - mu[i] for i in known)
        # one wide event: many MKs moved the same way against their own habit
        wide = {}
        for sgn in (1, -1):
            who = [i for i in known if sgn * (known[i] - own[i]) >= MIN_DEV[k]]
            if len(who) >= max(EVENT_MIN, EVENT_SHARE * len(known)) and sgn * (day_med - rep["usual_day"][k][1]) >= MIN_DEV[k] / 2:
                a, b, c = busiest([known[i] for i in who]) if k != "dur" else (None, None, 0)
                wide[sgn] = {"kind": k, "dir": sgn, "n": len(who), "of": len(known), "who": sorted(who),
                             "median": median(known[i] for i in who), "usual": median(own[i] for i in who),
                             "window": [a, b, sum(1 for v in today.values() if a <= v <= b)] if c >= EVENT_MIN else None}
                rep["events"].append(wide[sgn])
        for i, v in known.items():
            if n[i] < MIN_HISTORY:
                continue
            h = base[i]
            mad = 1.4826 * median(abs(x - own[i]) for x in h)
            sd = ((PRIOR_N * PRIOR[k] ** 2 + len(h) * mad ** 2) / (PRIOR_N + len(h))) ** .5 * (1 + 1 / len(h)) ** .5
            self_dev, rest = v - own[i], v - mu[i] - shift
            need = max(MIN_DEV[k], Z * sd)
            sgn = 1 if self_dev > 0 else -1
            at_least = k == "dur" and T["mk"][i]["min"]
            if at_least and sgn < 0:
                continue
            if abs(self_dev) < need or sgn * rest < need or sgn * (v - day_med) < MIN_DEV[k]:
                continue
            w = wide.get(sgn, {}).get("window")
            if w and w[0] <= v <= w[1]:
                continue                  # left (arrived) together with everybody
            flags[i].append({"kind": k, "dir": sgn, "value": v, "usual": own[i], "days": len(h),
                             "others": day_med, "min": at_least, "z": round(min(abs(self_dev), abs(rest)) / sd, 1)})
    for i, f in flags.items():
        rep["people"].append({"mk": i, "flags": sorted(f, key=lambda x: -x["z"]), "z": max(x["z"] for x in f)})
    rep["people"].sort(key=lambda p: -p["z"])
    # shape of the day, for the text and the chart
    occ = [[m, sum(1 for v in T["present"].values() if m in v)] for m in T["slots"]]
    peak = max(occ, key=lambda x: x[1])
    rep["peak"] = peak
    rep["occupancy"] = [x for x in occ if x[0] % 15 == 0]
    return rep


def minute(d: date, iso: str) -> int:
    t = datetime.fromisoformat(iso)
    return (t.date() - d).days * 1440 + t.hour * 60 + t.minute


def explain(rep: dict, T: dict, d: date, sessions: dict, notes: Path) -> None:
    """What the day was about: the plenum session of that day, who was in the building during it, and the
    written summary with news sources (data/daily_events/<date>.json) when there is one."""
    plenum = [s for s in sessions.values() if s["type"] == "plenum" and s["start"][:10] == d.isoformat() and s["end"]]
    if plenum:
        s = max(plenum, key=lambda s: minute(d, s["end"]) - minute(d, s["start"]))
        a, b = minute(d, s["start"]), minute(d, s["end"])
        inside = [m for m in T["slots"] if a <= m < b]
        at_end = [m for m in inside if m < b - 10][-1:]
        if inside:
            who = [mk for mk, v in T["present"].items() if 2 * sum(1 for m in inside if m in v) >= len(inside)]
            rep["plenum"] = {"start": a, "end": b, "items": s["items"], "who": sorted(who),
                             "peak": max(sum(1 for v in T["present"].values() if m in v) for m in inside),
                             "at_end": sum(1 for v in T["present"].values() if at_end and at_end[0] in v),
                             "votes": [[minute(d, v["at"]), v["title"]] for v in s["votes"]]}
    f = notes / f"{d.isoformat()}.json"
    if f.exists():
        n = json.loads(f.read_text(encoding="utf-8"))
        rep["note"] = {"title": n["title"], "summary": n["summary"],
                       "sources": [x for x in n.get("sources", []) if x["url"].startswith("https://")]}


def reports(polls, times, now: datetime, sessions: dict | None = None, notes: Path = Path("/nonexistent"),
            keep: int = 14) -> list[dict]:
    """Reports for the last finished days (a day is finished at 05:00 the next morning), newest first."""
    table = day_table(polls, times)
    last = (now - timedelta(minutes=DAY0)).date() - timedelta(days=1)
    out = []
    for d in sorted(table, reverse=True):
        if d > last or len(out) == keep:
            continue
        rep = analyse(table, d)
        if rep and rep["history_days"]["dep"] >= 2:
            explain(rep, table[d], d, sessions or {}, notes)
            out.append(rep)
    return out
