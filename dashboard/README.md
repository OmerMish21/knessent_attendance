# Dashboard: נוכחות כנסת

One self-contained HTML page (Hebrew, RTL, plain SVG + JS, no chart library). All analysis runs in the
browser, so every filter (date range + every column of the MK table) drives every view. Real data only:

- presence: the cloud collector (`presence-data` branch), one poll every 5 minutes.
- actions: Knesset OData via `knesset_pipeline/fetch_actions.py` (plenum votes cast, queries, bills).
  Bills have no submission time in the API, so their date is approximate.

```bash
dashboard/refresh.sh                                     # fetch the data branch + build -> dashboard/dist/
dashboard/refresh.sh --published                         # after publishing: record it in the fetch log

# single steps
python3 dashboard/fetch_logos.py                         # party logos (needs upload.wikimedia.org)
python3 dashboard/build.py                               # -> dashboard/dist/index.html (+ data.json)
```

Actions are fetched by `.github/workflows/actions.yml` every 4 hours into `raw/actions/` on the `presence-data` branch.
The published page is a snapshot, rebuilt and republished from `main` three times a day: merge page changes to `main`
before publishing them, or the next refresh would replace them.

Tabs: off-hours presence + ties between MKs; presence trend (lines by group, stacked bars per group split by MK);
fixed patterns (most hours, earliest arrival / latest departure, arrival and departure bins, hour and weekday);
presence vs activity (bubble chart with party logos, per action type, points = MK or group, activity index);
behaviour clusters (k-means on chosen features, group cards, PCA map, silhouette quality).

Method notes
- Sitting day = a day on which at least one MK was in the building.
- Activity index = w·percentile(hours) + (1−w)·percentile(weighted actions); quadrants by medians.
- Ties: for each pair, share of arrivals/departures within N minutes on shared days, tested (binomial z)
  against the same two MKs on *different* days, so shared routine alone does not count. Needs ≥5 shared days.
- Off-hours: share of an MK's minutes in day-hours when fewer than X% of the filtered MKs were in.

## Daily analysis ("מה היה חריג אתמול")
`dashboard/daily.py` runs inside `build.py`, so the public site has yesterday's analysis from the first build after 05:00.
- A day is 05:00-05:00. Arrival, departure and time in the building are compared to the MK's own median (at least 3 earlier
  days; days of the same kind, Mon-Wed or Sun/Thu, once there are 3) and to the other MKs that day. A case needs both.
- When at least 12 MKs and 25% of the comparable ones shift together, it is one event, not many cases.
- `data/plenum/sessions.json` (live copy: `raw/plenum/` on the data branch, from `knesset_pipeline/fetch_sessions.py`) gives
  the plenum hours, items and votes.
- `data/daily_events/<date>.json` is the written summary from a web search: `{"title", "summary", "sources": [{"title", "url"}]}`.
  Without it the page shows the official data only.
- `python3 -m pytest tests/test_daily.py`
