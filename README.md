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
