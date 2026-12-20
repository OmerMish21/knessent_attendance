# MK profile snapshot — Knesset 26 (as of 2026-12-20)

`mk_profile_k26.csv` (UTF-8 with BOM, opens cleanly in Excel) and `mk_profile_seed.sql` (Postgres staging table `mk_profile_seed`).
131 rows: the 120 serving MKs plus the 11 people the presence API still returns (10 ministers who resigned their seat under the Norwegian law, and Alex Kushnir, a minister who is not an MK this term).

## Sources
| Field(s) | Source |
|---|---|
| name, gender, Knesset terms, seniority, first term date, minister role | Knesset OData `KNS_Person`, `KNS_PersonToPosition` (positions 43/61 MK, 39/57/45 minister) |
| faction, coalition flag | `www.knesset.gov.il/WebSiteApi/knessetapi/MkLobby/GetMkLobbyData120` (`IsCoalition`, faction level) |
| birth date, birthplace, immigration year, residence, current Knesset role | `WebSiteApi/knessetapi/MKs/GetMkdetailsHeader` + `GetMkDetailsContent` |
| sector (Jewish / Arab Muslim / Arab Christian / Druze), Bedouin, Jewish religious stream | he.wikipedia "הכנסת העשרים ושש", section מאפייני חברי הכנסת |
| birth date of ניסן זאבי, אמיר סטרוגו (missing on the Knesset site) | he.wikipedia |

## Key facts
- **`site_id` ≠ `mk_id`.** The website / presence API `MkId` is `KNS_MkSiteCode.SiteId`; `KNS_Person.PersonID` is `KNS_MkSiteCode.KnsID`. Join presence data on `site_id`.
- `seniority_years` = total days served as MK across all Knessets (open term counted to 2026-12-20) / 365.25. `knesset_terms` = number of distinct Knessets served.
- `is_coalition` is faction-level: Gov 38 = ישר!, ביחד, הדמוקרטים, ישראל ביתנו, יהדות התורה (55 of 120 seats; minority government with outside support from רע"מ). Individual dissenters (e.g. Bennett, Elisaf Peretz voted against the government) still carry their faction's flag.
- `religious_stream` = 'לא צוין' when Wikipedia does not list the MK (mostly secular/traditional, not stated).
- `age_2026_12_20` is a snapshot; derive age from `birth_date` in the DB.
