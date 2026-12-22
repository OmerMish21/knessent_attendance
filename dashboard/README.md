# Dashboard: נוכחות כנסת

One self-contained HTML page (Hebrew, RTL, plain SVG + JS, no chart library). All analysis runs in the
browser, so every filter (date range + every column of the MK table) drives every view. Real data only:

- presence: the cloud collector (`presence-data` branch), one poll every 5 minutes.
- actions: Knesset OData via `knesset_pipeline/fetch_actions.py` (plenum votes cast, queries, bills).
  Bills have no submission time in the API, so their date is approximate.

```bash
git worktree add presence-data origin/presence-data      # later: git -C presence-data fetch && checkout
python3 -m knesset_pipeline.fetch_actions                # -> data/actions/actions_k26.csv (needs knesset.gov.il)
python3 dashboard/fetch_logos.py                         # party logos (needs upload.wikimedia.org)
python3 dashboard/build.py --log                         # -> dashboard/dist/index.html (+ data.json)
```

`--log` records the publication in `data/fetch_log.csv`; commit it so the fetch log knows what the dashboard shows.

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
