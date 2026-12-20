-- 004_actions_and_views.sql — unified MK action log + the three analyst-facing views
-- matching Omer's sketch (חברי כנסת / נוכחות / פעולות).
-- Base tables stay normalised; the views join them back into the flat shape.

-- פעולות: one row per thing an MK did, whatever the source. Detail tables (vote results, queries,
-- committee attendance) come later; their sync also writes here so every action type can be
-- bucketed by time the same way.
CREATE TABLE mk_action (
    action_id       bigserial PRIMARY KEY,
    mk_id           integer NOT NULL REFERENCES mk,
    action_at       timestamptz NOT NULL,       -- UTC instant; local date derived in the view
    action_type     text NOT NULL CHECK (action_type IN (
                        'plenum_vote',          -- voted in a plenum vote
                        'query_submitted',      -- שאילתה הוגשה
                        'committee_attendance', -- attended a committee session (if data exists)
                        'bill_submitted',       -- הצעת חוק (GUESS: likely wanted later)
                        'speech'                -- נאום במליאה (GUESS: if data exists)
                    )),
    action_subtype  text,                       -- e.g. vote result 'for' / 'against' / 'abstain'
    source_table    text NOT NULL,              -- e.g. 'KNS_PlenumVoteResult', or 'synthetic'
    source_id       text NOT NULL,              -- id in the source table, for idempotent upserts
    details         jsonb,
    UNIQUE (source_table, source_id, mk_id)
);
CREATE INDEX mk_action_mk_time_idx ON mk_action (mk_id, action_at);
CREATE INDEX mk_action_type_time_idx ON mk_action (action_type, action_at);

-- חברי כנסת: flat profile as of today.
-- Coalition comes from faction.is_coalition (manual, db/coalition.sql) — current value only.
CREATE VIEW mk_profile AS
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
       -- seniority = years since first day as MK (GUESS: alternative is number of terms)
       round(((t.d - coalesce(m.first_mk_date, ft.d)) / 365.25)::numeric, 1) AS seniority_years,
       m.birth_country,
       m.sector,
       m.religious_stream,
       m.is_current
FROM mk m
CROSS JOIN today t
LEFT JOIN first_term ft ON ft.mk_id = m.mk_id
LEFT JOIN faction_membership fm
       ON fm.mk_id = m.mk_id AND fm.start_date <= t.d AND (fm.end_date IS NULL OR fm.end_date > t.d)
LEFT JOIN faction f ON f.faction_id = fm.faction_id;

-- נוכחות: one row per (MK, snapshot) where the MK was in the building.
CREATE VIEW presence AS
SELECT ps.mk_id,
       m.full_name                                          AS mk_name,
       (r.captured_at AT TIME ZONE 'Asia/Jerusalem')::date  AS date_local,
       r.captured_at                                        AS ts
FROM presence_snapshot ps
JOIN collector_run r USING (run_id)
JOIN mk m USING (mk_id);

-- פעולות, flat.
CREATE VIEW action AS
SELECT a.action_id,
       a.mk_id,
       m.full_name                                          AS mk_name,
       (a.action_at AT TIME ZONE 'Asia/Jerusalem')::date    AS date_local,
       a.action_at                                          AS ts,
       a.action_type,
       a.action_subtype
FROM mk_action a
JOIN mk m USING (mk_id);
