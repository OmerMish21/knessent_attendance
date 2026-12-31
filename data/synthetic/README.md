# The three tables (Knesset 26): חברי כנסת, נוכחות, פעולות

| File | Table | Real or synthetic | Grain |
|---|---|---|---|
| `mks.csv` | חברי כנסת | **real** (from `data/mk_profile/mk_profile_k26.csv`) | one row per person (120 serving MKs + the others the presence API also returns) |
| `presence.csv` | נוכחות | **synthetic** | one row per 5-minute poll in which the MK was in the building |
| `actions.csv` | פעולות | **synthetic** | one row per action: הצבעה במליאה, נאום במליאה, השתתפות בוועדה, שאילתה, הצעת חוק |

```bash
python3 data/synthetic/generate_tables.py            # -> data/synthetic/out/*.csv (git-ignored)
```

- Synthetic rows have `source = synthetic`. Behaviour patterns are assigned to MKs at random (fixed seed) and say nothing about the real person.
- Period 2026-11-10 (swearing-in) to 2026-12-18. `ts` is Asia/Jerusalem with offset (+02:00).
- Join keys: `mk_id` = OData `PersonID`; `site_id` = presence API `MkId`.
- `presence.csv` has the same shape as the poller output once it is flattened (present MKs only, one row per poll), so hours = rows × 5 min.
- Ministers who resigned their seat (Norwegian law) appear in presence but have no MK actions.
- CSVs are UTF-8 with BOM so Hebrew opens cleanly in Excel.
