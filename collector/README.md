# Presence collector

Polls the Knesset website's live "MKs present in the building" data and stores raw snapshots.

## Source
The page `https://main.knesset.gov.il/mk/apps/mklobby/main/mks-attendance/all-mks-presences`
loads its data from a public JSON API (found 2026-12-20):

| What | Endpoint | Shape |
|---|---|---|
| Presence | `GET https://www.knesset.gov.il/WebSiteApi/knessetapi/MkLobby/GetMkPresent?lang=he` | `[{"MkId": 1136, "IsPresent": false}, ...]` (~131 rows) |
| Roster | `GET https://www.knesset.gov.il/WebSiteApi/knessetapi/MkLobby/GetMkLobbyData120?lang=he` | `{"CurrentKnesset": 26, "mks": [{MkId, Firstname, Lastname, FactionId, FactionName, IsCoalition, IsPresent, ...}]}` (120 current MKs) |

`MkId` matches `PersonID` in the OData API (not yet verified).
Presence = inside the building (ushers' data), not the plenum hall.

## Run
```bash
python3 collector/presence_poller.py            # loop, every 5 min
python3 collector/presence_poller.py --once     # one poll, for cron/launchd
```
No dependencies beyond Python 3.9+.

## In the cloud (GitHub Actions)
`.github/workflows/presence.yml` runs hourly: one job polls every 5 minutes for ~55 minutes,
then commits the raw files to the `presence-data` branch (orphan branch, data only).
Scheduled runs start only once the workflow is on `main`. A push to the dev branch runs a
one-poll smoke test instead. Expect a few minutes' gap around each hour boundary.

Output under `--data-dir` (default `data/`):
- `raw/presence/YYYY-MM-DD.jsonl` — one line per poll (`captured_at` UTC, `status`, `payload`), failed polls are recorded with `error` so gaps are visible
- `raw/roster/YYYY-MM-DD.json` — roster once per UTC day

## Open questions
- Whether the site's bot protection lets non-browser clients through (works from a browser; untested from a script).
- Whether non-Israeli / datacenter IPs are blocked (matters for cloud hosting).
- `GetMkPresent` returns ~131 rows vs 120 current MKs; the extra IDs are probably former MKs/ministers. Join on the roster to filter.
