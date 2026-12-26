#!/usr/bin/env python3
"""Snapshot of each MK's current official role from the Knesset site.

GET https://knesset.gov.il/WebSiteApi/knessetapi/MKs/GetMkdetailsHeader?mkId=<site_id>&languageKey=he
returns "Position" (e.g. "שר הבריאות", "סגן יו\"ר הכנסת, יושב-ראש ועדת הכספים"). Ministers who resigned
their seat under the Norwegian law get their minister role from the profile CSV.
Writes dashboard/assets/mk_roles.json: {"as_of": ISO time, "roles": {site_id: position}}.
The site rate-limits, so requests go one at a time with a pause.
"""
import csv, json, pathlib, time, urllib.request
from datetime import datetime, timezone

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
URL = "https://knesset.gov.il/WebSiteApi/knessetapi/MKs/GetMkdetailsHeader?mkId={}&languageKey=he"
UA = {"User-Agent": "KnessetAttendanceDashboard/1.0 (https://github.com/OmerMish21/knessent_attendance)"}


def get(site_id):
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL.format(site_id), headers=UA), timeout=30) as r:
                return json.load(r)
        except Exception:
            time.sleep(3 * (attempt + 1))
    return None


def main():
    rows = list(csv.DictReader(open(ROOT / "data" / "mk_profile" / "mk_profile_k26.csv", encoding="utf-8-sig")))
    roles, failed = {}, []
    for r in rows:
        d = get(r["site_id"])
        if d is None:
            failed.append(r["site_id"])
            continue
        roles[r["site_id"]] = " ".join((d.get("Position") or "").split())
        time.sleep(0.4)
    out = {"as_of": datetime.now(timezone.utc).isoformat(timespec="minutes"), "roles": roles}
    (HERE / "assets" / "mk_roles.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(roles), "roles;", "failed:", failed)


if __name__ == "__main__":
    main()
