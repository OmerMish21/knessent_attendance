# MK profile snapshot — Knesset 26 (as of 2026-12-20)

`mk_profile_k26.csv` (UTF-8 with BOM, opens cleanly in Excel) and `mk_profile_seed.sql` (Postgres staging table `mk_profile_seed`).
134 rows: the 120 serving MKs plus 14 others: 13 ministers and deputy ministers who resigned their seat under the Norwegian law, and Alex Kushnir, a minister who is not an MK this term.

**Membership update 2026-12-31** (the other rows are still as of 2026-12-20): on 2026-12-30 יאיר גולן, חמד עמאר and יורם כהן left the Knesset, and מורן זר קצנשטיין, אלוירה קוליחמן and שי פישר replaced them.
`dashboard/build.py` prints `unknown ids [...]` when the presence API returns someone who has no row here. Such a person is left out of the dashboard until a row is added to both files.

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

## Personal fields (added 2026-12-20)
| Column | Meaning / source |
|---|---|
| `age_years` | Age on 2026-12-20 (the DB view `mk_profile.age` recomputes it daily from `birth_date`) |
| `residence`, `residence_source` | Knesset site value when present; otherwise he.wikipedia ("מתגורר ב..."). 5 still unknown |
| `residence_lat/lon` | Locality centre, hand-entered (±1–2 km) |
| `distance_to_knesset_km` | Straight-line (haversine) km from the locality to the Knesset building, not road distance |
| `residence_district` | Official district (מחוז, משרד הפנים), incl. יהודה ושומרון |
| `residence_region` | Dashboard region: ירושלים והסביבה, מרכז (גוש דן), השרון, שפלה, דרום, יהודה ושומרון, המשולש וואדי עארה, עמקים, חיפה והכרמל, גליל, רמת הגולן |
| `marital_status` | נשוי/נשואה, גרוש/ה, אלמן/ה, רווק/ה, בזוגיות, לא ידוע — he.wikipedia, as stated there |
| `children_count`, `children_bucket` | Number of children (bucket 0/1/2/3/4+); empty when Wikipedia doesn't give a number |
| `marriage_count` | Only where Wikipedia says remarried (2 = second marriage, 3 = third) |
| `family_status_label` | e.g. "נשוי +4+ ילדים" — reading of Omer's "נשוי 1/2/3/4+" as married + number of children |

Gaps: residence unknown for אלהואשלה, חוג'יראת, סון הר מלך, קרעי, גולדקנופף; family status "לא ידוע" for 14 people.
Family data reflects Wikipedia as of 2026-12-20 and may be out of date for individuals.
