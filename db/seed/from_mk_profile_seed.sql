-- Fill profile fields (and gaps) in the core tables from mk_profile_seed
-- (data/mk_profile/mk_profile_seed.sql, Knesset 26 snapshot as of 2026-12-20).
-- load_members (OData) is the source of truth for mk / faction / faction_membership; this only
-- fills what OData lacks, or rows that are missing because load_members hasn't run.
-- APPROXIMATIONS:
--   * Missing faction_membership rows get the CURRENT faction from k26_mk_start, with
--     source_id = -mk_id (negative = not an OData row). Switchers get wrong pre-switch history;
--     run load_members for real history.
--   * cabinet / deputy role from k26_mk_start onward (real appointment dates unknown).

INSERT INTO mk (mk_id, site_id, first_name, last_name, full_name, gender, is_current)
SELECT mk_id, site_id, first_name, last_name, first_name || ' ' || last_name,
       nullif(gender, ''), coalesce(is_current_mk, false)
FROM mk_profile_seed
ON CONFLICT (mk_id) DO NOTHING;

UPDATE mk SET
    site_id          = coalesce(mk.site_id, s.site_id),
    birth_date       = s.birth_date,
    birth_city       = nullif(s.birth_city, ''),
    birth_country    = nullif(s.birth_country, ''),
    immigration_year = s.immigration_year,
    sector           = nullif(s.sector, ''),
    religious_stream = nullif(s.religious_stream, ''),
    first_mk_date    = s.first_mk_date,
    residence              = nullif(s.residence, ''),
    residence_lat          = s.residence_lat,
    residence_lon          = s.residence_lon,
    distance_to_knesset_km = s.distance_to_knesset_km,
    residence_district     = nullif(s.residence_district, ''),
    residence_region       = nullif(s.residence_region, ''),
    marital_status         = nullif(s.marital_status, ''),
    children_count         = s.children_count,
    marriage_count         = s.marriage_count
FROM mk_profile_seed s
WHERE s.mk_id = mk.mk_id;

INSERT INTO faction (faction_id, knesset_num, name, is_current, is_coalition)
SELECT DISTINCT ON (faction_id) faction_id, 26, faction_name, true, is_coalition
FROM mk_profile_seed WHERE faction_id IS NOT NULL
ORDER BY faction_id, is_coalition IS NULL
ON CONFLICT (faction_id) DO NOTHING;

-- Coalition flags: fill only where the manual value is still unknown.
UPDATE faction f SET is_coalition = s.is_coalition
FROM (SELECT faction_id, bool_or(is_coalition) AS is_coalition
      FROM mk_profile_seed WHERE is_coalition IS NOT NULL GROUP BY faction_id) s
WHERE s.faction_id = f.faction_id AND f.is_coalition IS NULL;

INSERT INTO faction_membership (source_id, mk_id, faction_id, knesset_num, start_date, end_date)
SELECT -s.mk_id, s.mk_id, s.faction_id, 26, s.k26_mk_start, s.k26_mk_end
FROM mk_profile_seed s
WHERE s.faction_id IS NOT NULL AND s.k26_mk_start IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM faction_membership fm WHERE fm.mk_id = s.mk_id AND fm.knesset_num = 26)
ON CONFLICT (source_id) DO NOTHING;

DELETE FROM cabinet_membership WHERE source = 'seed_k26';
INSERT INTO cabinet_membership (mk_id, valid, role, is_cabinet_member, source)
SELECT mk_id, daterange(k26_mk_start, k26_mk_end), minister_role, true, 'seed_k26'
FROM mk_profile_seed WHERE is_minister AND k26_mk_start IS NOT NULL
UNION ALL
SELECT mk_id, daterange(k26_mk_start, k26_mk_end), deputy_role, false, 'seed_k26'
FROM mk_profile_seed WHERE is_deputy_minister AND k26_mk_start IS NOT NULL;
