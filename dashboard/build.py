#!/usr/bin/env python3
"""Build the dashboard ("נוכחות כנסת"): one self-contained HTML file, real data only.

  presence : the cloud collector (presence-data branch, raw/presence/*.jsonl), polled every 5 minutes.
  actions  : raw/actions/actions_k26.csv on the same branch, from knesset_pipeline/fetch_actions.py (Knesset OData:
             plenum votes, queries, bills; bill dates are approximate).
  MKs      : data/mk_profile/mk_profile_k26.csv. Party logos: dashboard/assets/logos/*.png (fetch_logos.py).

  python3 dashboard/build.py [--presence-dir DIR] [--profile CSV] [--actions CSV]
  -> dashboard/dist/index.html  (+ dashboard/dist/data.json)
"""
from __future__ import annotations

import argparse
import hashlib
import urllib.parse
import base64
import csv
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import daily

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
IL = ZoneInfo("Asia/Jerusalem")
POLL = 5
TF = {"true": "כן", "false": "לא"}
# Security cabinet (ועדת השרים לענייני ביטחון לאומי), by full name; source noted in the file
POLITICAL = {k: v for k, v in json.loads((Path(__file__).parent / "assets" / "political_roles.json").read_text(encoding="utf-8")).items() if not k.startswith("_")}
CABINET = set(json.loads((Path(__file__).parent / "assets" / "security_cabinet.json").read_text(encoding="utf-8"))["members"])
ACTION_TYPES = ["הצבעה במליאה", "שאילתה", "הצעת חוק"]
VOTED = {"בעד", "נגד", "נמנע"}
SHORT = {"התאחדות הספרדים": "ש״ס", "הרשימה הערבית המאוחדת": "רע״מ"}
# MK-table columns offered as filters: (column, label, kind, primary?)
FILTERS = [
    ("party", "מפלגה", "cat", 1), ("coalition", "קואליציה/אופוזיציה", "cat", 1), ("role_type", "תפקיד", "cat", 1),
    ("security_cabinet", "חבר/ת קבינט", "cat", 1), ("gender", "מגדר", "cat", 1),
    ("age", "גיל", "num", 0), ("cabinet", "שר/ה", "cat", 0), ("deputy_minister", "סגן/ית שר", "cat", 0),
    ("seniority_terms", "ותק (כנסות)", "num", 0), ("seniority_years", "ותק (שנים)", "num", 0), ("first_term", "קדנציה ראשונה", "cat", 0),
    ("origin", "ארץ לידה", "cat", 0), ("israel_born", "יליד/ת ישראל", "cat", 0), ("sector", "מגזר", "cat", 1),
    ("religious_stream", "זרם דתי", "cat", 0), ("residence_region", "אזור מגורים", "cat", 0), ("residence_district", "מחוז מגורים", "cat", 0),
    ("distance_km", "מרחק מהכנסת (ק״מ)", "num", 0), ("residence", "יישוב", "cat", 0), ("marital", "מצב משפחתי", "cat", 0),
    ("children", "מספר ילדים", "num", 0), ("is_current_mk", "ח״כ מכהן/ת", "cat", 0),
]
# personal details kept out of the public site (--public)
PRIVATE = {"residence", "residence_district", "distance_km", "marital", "children", "marriage_count"}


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


def role_type(pos: str) -> str:
    """Highest official role in a Knesset-site Position text (one person can hold several)."""
    p = pos.replace("–", "-")
    if p.startswith("ראש הממשלה"):
        return "ראש הממשלה"
    if re.search(r"סג(ן|נית) (ה?שר)", p):
        return "סגן/ית שר"
    if re.search(r"(^|[ ,ו])(ה?שר|שרת)( |$)", p) or "ראש הממשלה" in p:   # deputy / acting PM are ministers
        return "שר/ה"
    if re.match(r"יוש(ב|בת)-ראש הכנסת", p):
        return "יו״ר הכנסת"
    if "ראש האופוזיציה" in p:
        return "ראש האופוזיציה"
    if 'יו"ר הקואליציה' in p:
        return "יו״ר הקואליציה"
    if "מרכז האופוזיציה" in p or "מרכזת האופוזיציה" in p:
        return "מרכז/ת האופוזיציה"
    if re.search(r"יוש(ב|בת)-ראש (ועדת|הוועדה)", p):
        return "יו״ר ועדה"
    if re.search(r'סג(ן|נית) יו"ר הכנסת', p):
        return "סגן/ית יו״ר הכנסת"
    if "סיעת" in p:
        return "יו״ר סיעה"
    return "חבר/ת כנסת"


def load_roles() -> dict:
    """assets/mk_roles.json: current Position per site id (fetch_roles.py, from the Knesset site)."""
    src = HERE / "assets" / "mk_roles.json"
    return json.loads(src.read_text(encoding="utf-8")).get("roles", {}) if src.exists() else {}


def load_profiles(path: Path) -> list[dict]:
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    roles = load_roles()
    out = []
    for r in rows:
        # Knesset site first; ministers who left their seat (Norwegian law) keep their CSV minister role
        role = roles.get(r["site_id"]) or r.get("minister_role") or r.get("deputy_role") or r.get("knesset_role") or ""
        role = " ".join(role.replace(" | ", ", ").split())
        # party roles the Knesset site does not list (coalition chair, opposition whip): assets/political_roles.json
        extra = POLITICAL.get(f"{r['first_name']} {r['last_name']}")
        if extra and extra not in role:
            role = f"{extra}, {role}" if role else extra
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
            "role": role, "role_type": role_type(role),
            "security_cabinet": "כן" if f"{r['first_name']} {r['last_name']}" in CABINET else "לא",
        })
    return out


def intervals_from_polls(polls: list[tuple[int, int, int]], polled: set[tuple[int, int]] | None = None,
                         max_bridge: int = 20) -> list[int]:
    """polls: (mk_index, day, minute) where present -> flat [mk, day, start, end, ...] merged intervals.
    polled: (day, slot) pairs that had a successful poll. A break whose slots were never polled (a poll
    drifting past a 5-minute slot, or a failed request) is bridged up to max_bridge minutes: nobody was
    seen leaving. Longer collector gaps stay split; the page shows them hatched."""
    iv = []
    def unseen(d, a, b):
        return polled is not None and b - a <= max_bridge and not any((d, m) in polled for m in range(a, b, POLL))
    for mk, d, t in sorted(set(polls)):
        if iv and iv[-1][0] == mk and iv[-1][1] == d and (iv[-1][3] >= t or unseen(d, iv[-1][3], t)):
            iv[-1][3] = t + POLL
        else:
            iv.append([mk, d, t, t + POLL])
    return [v for x in iv for v in x]


def load_presence(presence_dir: Path, mks: list[dict]):
    by_site = {m["site_id"]: i for i, m in enumerate(mks)}
    polls, times, unknown = [], [], set()
    for f in sorted((presence_dir / "raw" / "presence").glob("*.jsonl")):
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
    return polls, times, unknown


def gaps(times: list[datetime], start: date, p0: date, max_gap: int = 20) -> list[int]:
    """Periods with no successful poll (collector not running): flat [day, start_min, end_min, ...]."""
    out = []
    by_day: dict[date, list[int]] = {}
    for t in times:
        by_day.setdefault(t.date(), []).append(t.hour * 60 + t.minute)
    d, last = p0, max(times).date()
    while d <= last:
        ms = sorted(by_day.get(d, []))
        cur = 0
        for m in ms:
            if m - cur > max_gap:
                out += [(d - start).days, cur, m]
            cur = m + POLL
        end = 24 * 60 if d < last else ms[-1] + POLL
        if end - cur > max_gap:
            out += [(d - start).days, cur, end]
        d += timedelta(days=1)
    return out


def load_actions(path: Path, mks: list[dict]):
    if not path.exists():
        return []
    by_person = {m["mk_id"]: i for i, m in enumerate(mks)}
    out = []
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        if r["action_type"] not in ACTION_TYPES or int(r["mk_id"]) not in by_person:
            continue
        if r["action_type"] == "הצבעה במליאה" and r["detail"] not in VOTED:
            continue
        ts = datetime.fromisoformat(r["ts"])
        out.append((by_person[int(r["mk_id"])], ts, ACTION_TYPES.index(r["action_type"])))
    return out


def load_photos() -> dict:
    """MK portraits: Wikimedia Commons thumbnails, loaded by the reader's browser, with credit.

    assets/mk_photos.json rows: [mk_id, he.wikipedia title, file, author, licence, repo 'c'|'l'],
    taken from each MK's he.wikipedia page image and its Commons licence metadata
    (free licences only). Returns {mk_id: [thumb url, author, licence, file page url]}.
    """
    src = HERE / "assets" / "mk_photos.json"
    if not src.exists():
        return {}
    out = {}
    for mk_id, _title, name, author, lic, repo in json.loads(src.read_text(encoding="utf-8")):
        if not lic:
            continue
        h = hashlib.md5(name.encode()).hexdigest()
        q = urllib.parse.quote(name)
        base = "commons" if repo == "c" else "he"
        page = ("https://commons.wikimedia.org/wiki/File:" if repo == "c" else "https://he.wikipedia.org/wiki/קובץ:") + q
        out[str(mk_id)] = [f"https://upload.wikimedia.org/wikipedia/{base}/thumb/{h[0]}/{h[:2]}/{q}/250px-{q}", author, lic, page]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=str(ROOT / "data" / "mk_profile" / "mk_profile_k26.csv"))
    ap.add_argument("--presence-dir", default=str(ROOT / "presence-data"))
    ap.add_argument("--actions", help="default: raw/actions in the presence dir (updated automatically), else data/actions")
    ap.add_argument("--public", action="store_true", help="leave out home town, distance, marital status and children (public site)")
    ap.add_argument("--out", default=str(HERE / "dist"))
    a = ap.parse_args()
    mks = load_profiles(Path(a.profile))
    filters = FILTERS
    if a.public:
        mks = [{k: v for k, v in m.items() if k not in PRIVATE} for m in mks]
        filters = [f for f in FILTERS if f[0] not in PRIVATE]
    polls, times, unknown = load_presence(Path(a.presence_dir), mks)
    auto = Path(a.presence_dir) / "raw" / "actions" / "actions_k26.csv"
    acts = load_actions(Path(a.actions) if a.actions else auto if auto.exists() else ROOT / "data" / "actions" / "actions_k26.csv", mks)
    if not times:
        raise SystemExit("no presence data in " + a.presence_dir)
    p0 = min(times).date()
    start = min([p0] + [t.date() for _, t, _ in acts])
    end = max([max(times).date()] + [t.date() for _, t, _ in acts])
    logos = {}
    for p in sorted((HERE / "assets" / "logos").glob("*.png")):
        logos[p.stem] = "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()
    photos = load_photos()
    cols = list(mks[0])
    data = {"built_at": datetime.now(timezone.utc).astimezone(IL).isoformat(timespec="minutes"),
            "fields": cols, "filters": filters, "mks": [[m[c] for c in cols] for m in mks],
            "logos": logos, "photos": photos, "start": start.isoformat(), "days": (end - start).days + 1,
            "presence_first_day": (p0 - start).days,
            "presence": intervals_from_polls([(mk, (d - start).days, m) for mk, d, m in polls],
                                             {((t.date() - start).days, (t.hour * 60 + t.minute) // POLL * POLL) for t in times}),
            "polls": len(times), "first_poll": min(times).isoformat(timespec="minutes"),
            "last_poll": max(times).isoformat(timespec="minutes"),
            "gaps": gaps(times, start, p0),
            "action_types": ACTION_TYPES,
            "actions": [v for mk, t, k in acts for v in (mk, (t.date() - start).days, t.hour * 60 + t.minute, k)],
            "actions_until": max(t for _, t, _ in acts).isoformat(timespec="minutes") if acts else None}
    sess = Path(a.presence_dir) / "raw" / "plenum" / "sessions.json"
    sess = sess if sess.exists() else ROOT / "data" / "plenum" / "sessions.json"
    # ministers who left their seat (Norwegian law) still show up in the presence feed: not MKs, left out
    data["daily"] = daily.reports([p for p in polls if mks[p[0]]["is_current_mk"] != "לא"], times, max(times), json.loads(sess.read_text(encoding="utf-8"))["sessions"] if sess.exists() else {},
                                  ROOT / "data" / "daily_events")
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "data.json").write_text(js, encoding="utf-8")
    html = (HERE / "src" / "index.html").read_text(encoding="utf-8")
    html = html.replace("/*__DAILY_CSS__*/", (HERE / "src" / "daily.css").read_text(encoding="utf-8"), 1)
    html = html.replace("/*__DAILY_JS__*/", (HERE / "src" / "daily.js").read_text(encoding="utf-8"), 1)
    (out / "index.html").write_text(html.replace("/*__DATA__*/", js.replace("</", "<\\/"), 1), encoding="utf-8")
    print(data["start"], data["days"], "days,", len(data["presence"]) // 4, "intervals,", len(acts), "actions, unknown ids", sorted(unknown))
    print(len(mks), "MKs,", len(logos), "logos")


if __name__ == "__main__":
    main()
