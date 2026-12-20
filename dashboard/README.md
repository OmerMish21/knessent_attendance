# Dashboard: presence and activity (v0, synthetic data)

Single self-contained HTML page (Hebrew, RTL, plain SVG, no dependencies). All analysis runs in the
browser, so every filter (date range + every field of the MK table: party, coalition/opposition,
gender, age, cabinet, seniority, origin, specific MKs) drives every view.

**Data is synthetic** until the presence poller has collected real history. Names and parties are
fictional on purpose. The generator writes CSVs shaped like the planned flat views
(`mk_profile`, `presence`, `action`) so the switch to real data is a loader change, not a redesign.

```bash
python3 dashboard/generate_sample_data.py   # -> dashboard/sample_data/*.csv + sample.json
python3 dashboard/build_dashboard.py        # -> dashboard/dist/index.html (data inlined)
```

## Views
| Section | What it shows |
|---|---|
| סקירה | KPIs for the filtered MKs and date range |
| דפוסי זמן | hour-of-day profile, weekday bars, weekday×hour heatmap, daily/weekly/monthly series with recess shading; segment by any MK dimension |
| דירוג שעות | top 20 by average hours per sitting day, and average per segment |
| מדד פעילות | index = w·percentile(hours) + (1−w)·percentile(weighted actions); quadrants: active / dormant (present, little activity) / remote-active / absent; bubble chart X=hours, Y=actions, colour by coalition / party / MK / quadrant, size = average hours on days present |
| אשכולות | k-means (k-means++, 12 restarts) on hourly + weekday presence shares, daily volume and actions per hour, z-scored; elbow chart, per-cluster hourly profile and auto-described traits |
| אנומליות | share of each MK's presence in "quiet slots" (day-hour where < X% of filtered MKs were in), plus a loneliness score |

## Definitions and guesses (to confirm)
- Sitting day = a day on which at least one MK was in the building.
- Action weights (vote 1, plenum speech 3, committee 2, query 5, bill 10) are a first guess, editable in the UI.
- Bubble size: "average daily presence" read as average hours on days the MK came in (otherwise it duplicates X).
- Colour by party folds parties 8+ into "other" (8 distinguishable colours max).
- Recess dates in the sample are approximate.
- Presence = inside the building, not the plenum hall.
