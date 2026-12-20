# Dashboard: presence and activity of Knesset 26 MKs

One self-contained HTML page (Hebrew, RTL, plain SVG + JS, no chart library). All analysis runs in the
browser, so every filter (date range + every column of the MK table) drives every view.

Two datasets, switchable in the header:
- **נתוני אמת**: real presence from the collector (`presence-data` branch). Actions are still **synthetic**
  (generated only while each MK was really in the building) until the votes / queries / committee loaders exist.
- **דמו סינתטי**: the synthetic tables from `data/synthetic/` (5 weeks), to see the analyses with enough history.

```bash
git worktree add presence-data origin/presence-data      # or git -C presence-data pull
python3 data/synthetic/generate_tables.py                # demo tables
python3 dashboard/fetch_logos.py                         # party logos (needs upload.wikimedia.org)
python3 dashboard/build.py                               # -> dashboard/dist/index.html (+ data.json)
```

Sections: presence trend (hour/day/week/month × any dimension), recurring patterns (hour, weekday, heatmap),
ranking, presence-vs-actions bubble chart (party logos) with an activity index, k-means clusters on a PCA map
(feature groups selectable, incl. age and party), co-presence network, off-hours anomalies.

Method notes
- Sitting day = a day on which at least one MK was in the building.
- Activity index = w·percentile(hours) + (1−w)·percentile(weighted actions); quadrants by medians.
- Ties: for each pair, share of arrivals/departures within N minutes on shared days, tested (binomial z)
  against the same two MKs on *different* days, so shared routine alone does not count. Needs ≥5 shared days.
- Off-hours: share of an MK's minutes in day-hours when fewer than X% of the filtered MKs were in.
