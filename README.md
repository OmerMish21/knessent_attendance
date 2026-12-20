# Knesset attendance dashboard

Pipelines and dashboard for Knesset Member activity. Project plan: see the project's CLAUDE.md.

## Load MKs and factions
```bash
pip install -r requirements.txt
python -m knesset_pipeline.load_members --dry-run          # fetch + summary only
DATABASE_URL=postgresql://... python -m knesset_pipeline.load_members   # current Knesset
DATABASE_URL=postgresql://... python -m knesset_pipeline.load_members --knesset 25 26
```
Creates tables from `db/schema.sql` if missing and upserts. Coalition flags are manual: `db/coalition.sql`.
API notes: `docs/odata.md`.

## Tests
```bash
python -m pytest                       # unit tests
TEST_DATABASE_URL=postgresql://... python -m pytest   # plus Postgres integration test
```

## Presence, actions and the three analyst tables

All tables and views join on `mk_id` (= `KNS_Person.PersonID`, primary key of `mk`). Example queries: `docs/sample_queries.sql`.

```bash
docker compose up -d                                   # local Postgres 16 (optional)
export DATABASE_URL=postgresql://knesset:knesset@localhost:5432/knesset
python -m knesset_pipeline.cli migrate                 # db/schema.sql + db/migrations/*
python -m knesset_pipeline.cli seed-profiles data/mk_profile/mk_profile_seed.sql
python -m knesset_pipeline.cli synthetic --weeks 8     # fake presence + actions (until real data exists)
python -m knesset_pipeline.cli clear-synthetic         # remove it before real collection starts
python -m knesset_pipeline.cli collect                 # one presence poll (PRESENCE_URL)
python -m knesset_pipeline.cli derive                  # rebuild intervals + aggregates
```

| Sketch | View | Columns |
|---|---|---|
| חברי כנסת | `mk_profile` | mk_id, site_id, mk_name, faction, gender, age, bloc, is_cabinet, seniority_years, birth_country, sector, religious_stream |
| נוכחות | `presence` | mk_id, mk_name, date_local, ts |
| פעולות | `action` (table `mk_action`) | mk_id, mk_name, date_local, ts, action_type, action_subtype |

Views over normalised tables: faction membership and cabinet roles are kept over time, age and
seniority are computed, names live in one place.

Migrations (`db/migrations`, applied after `db/schema.sql`):
- `001_mk_profile.sql` — profile columns on `mk`, unique `site_id`, `cabinet_membership`, `knesset_period`
- `002_presence.sql` — `collector_run` (every poll, incl. failures), `presence_snapshot` (present MKs only), `presence_interval`
- `003_presence_aggregates.sql` — `presence_hourly` + `presence_daily/weekly/monthly`, `collector_coverage_hourly`, `presence_hour_of_week`
- `004_actions_and_views.sql` — `mk_action` + the three views

Decisions:
- **Two MK ids**: `mk_id` = `KNS_Person.PersonID`; `site_id` = website MkId (`KNS_MkSiteCode.SiteId`),
  which is what the presence API returns. The collector joins on `site_id`; unknown ids are logged
  to `presence_unmatched_name`.
- **Time**: `timestamptz` in UTC; buckets in Asia/Jerusalem; weeks start Sunday.
- **Absent vs. no data**: a run with `ok = true` and no row for an MK = absent; failed runs are gaps.
- **Intervals**: open at first sighting, close at the first ok run without the MK. A gap over
  `MAX_GAP_SECONDS` (20 min) closes them at the last sighting with `exit_censored = true`.
- **Synthetic data** is tagged (`collector_version` / `source_table` = `'synthetic'`); the model is
  described in `knesset_pipeline/synthetic.py`.

Open questions: what "מוצא" should mean (birth country / sector / religious stream are available);
seniority as years since first term vs. number of terms.

### Hosting the 5-minute collector
Recommended: a small always-on VPS (~$5/month) running `collect` + `derive` from a systemd timer,
Postgres on the same box or Supabase. Railway/Render cron is a managed alternative (verify current
pricing/minimum interval). GitHub Actions cron is unreliable at 5 minutes (runs delayed 10–30+ min
or dropped) but fine for the daily OData sync.
