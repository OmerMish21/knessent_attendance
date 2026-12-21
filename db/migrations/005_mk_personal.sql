-- 005_mk_personal.sql — personal fields requested 2026-12-20: residence, distance to the Knesset,
-- region, family status. Seed: data/mk_profile (Knesset site + he.wikipedia). Age stays derived.

ALTER TABLE mk
    ADD COLUMN residence              text,
    ADD COLUMN residence_lat          numeric(7,4),
    ADD COLUMN residence_lon          numeric(7,4),
    ADD COLUMN distance_to_knesset_km numeric(5,1),   -- straight-line (haversine) km to the Knesset building
    ADD COLUMN residence_district     text,           -- official district (משרד הפנים)
    ADD COLUMN residence_region       text,           -- dashboard region: גליל, השרון, שפלה, דרום ...
    ADD COLUMN marital_status         text,           -- נשוי/נשואה, גרוש/ה, אלמן/ה, רווק/ה, בזוגיות, לא ידוע
    ADD COLUMN children_count         smallint,       -- NULL = not stated in sources
    ADD COLUMN marriage_count         smallint;       -- only where sources say remarried (2 = נשוי בשנית)

-- Same columns as in 004, new ones appended (CREATE OR REPLACE VIEW only allows appending).
CREATE OR REPLACE VIEW mk_profile AS
WITH today AS (SELECT (now() AT TIME ZONE 'Asia/Jerusalem')::date AS d),
first_term AS (SELECT mk_id, min(start_date) AS d FROM mk_term GROUP BY mk_id)
SELECT m.mk_id,
       m.site_id,
       m.full_name                                          AS mk_name,
       f.faction_id,
       f.name                                               AS faction_name,
       m.gender,
       date_part('year', age(t.d, m.birth_date))::int       AS age,
       CASE f.is_coalition WHEN true THEN 'coalition'
                           WHEN false THEN 'opposition' END AS bloc,
       EXISTS (SELECT 1 FROM cabinet_membership c
               WHERE c.mk_id = m.mk_id AND c.is_cabinet_member AND c.valid @> t.d) AS is_cabinet,
       round(((t.d - coalesce(m.first_mk_date, ft.d)) / 365.25)::numeric, 1) AS seniority_years,
       m.birth_country,
       m.sector,
       m.religious_stream,
       m.is_current,
       m.residence,
       m.distance_to_knesset_km,
       m.residence_district,
       m.residence_region,
       m.marital_status,
       m.children_count,
       CASE WHEN m.children_count IS NULL THEN NULL
            WHEN m.children_count >= 4 THEN '4+' ELSE m.children_count::text END AS children_bucket,
       m.marriage_count
FROM mk m
CROSS JOIN today t
LEFT JOIN first_term ft ON ft.mk_id = m.mk_id
LEFT JOIN faction_membership fm
       ON fm.mk_id = m.mk_id AND fm.start_date <= t.d AND (fm.end_date IS NULL OR fm.end_date > t.d)
LEFT JOIN faction f ON f.faction_id = fm.faction_id;
