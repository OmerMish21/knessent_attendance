-- Sample queries for exploring the database. Every table and view joins on mk_id
-- (= KNS_Person.PersonID, unique per MK; primary key of mk).
-- Times: ts columns are timestamptz (UTC); date_local / day are Asia/Jerusalem dates.

-- 1. The three analyst tables
SELECT * FROM mk_profile ORDER BY mk_id LIMIT 10;        -- חברי כנסת
SELECT * FROM presence   ORDER BY ts DESC LIMIT 10;      -- נוכחות (one row per 5-min snapshot in the building)
SELECT * FROM action     ORDER BY ts DESC LIMIT 10;      -- פעולות

-- 2. mk_id is unique and present in every table
SELECT count(*) AS rows, count(DISTINCT mk_id) AS distinct_ids FROM mk_profile;

-- 3. Join all three: per MK, days present, hours present and actions by type (last 30 days)
WITH pres AS (
    SELECT mk_id, count(DISTINCT date_local) AS days_present,
           round(count(*) * 5 / 60.0, 1)     AS hours_present   -- each snapshot ≈ 5 minutes
    FROM presence
    WHERE date_local >= current_date - 30
    GROUP BY mk_id
), act AS (
    SELECT mk_id,
           count(*) FILTER (WHERE action_type = 'plenum_vote')          AS votes,
           count(*) FILTER (WHERE action_type = 'committee_attendance') AS committee_sessions,
           count(*) FILTER (WHERE action_type = 'query_submitted')      AS queries
    FROM action
    WHERE date_local >= current_date - 30
    GROUP BY mk_id
)
SELECT p.mk_id, p.mk_name, p.faction_name, p.bloc, p.is_cabinet,
       coalesce(pres.days_present, 0) AS days_present,
       coalesce(pres.hours_present, 0) AS hours_present,
       coalesce(act.votes, 0) AS votes, coalesce(act.committee_sessions, 0) AS committee_sessions,
       coalesce(act.queries, 0) AS queries
FROM mk_profile p
LEFT JOIN pres USING (mk_id)
LEFT JOIN act  USING (mk_id)
WHERE p.is_current
ORDER BY hours_present DESC;

-- 4. Average daily hours by bloc and day of week (0 = Sunday), from the daily aggregate
SELECT p.bloc, extract(dow FROM d.day)::int AS dow, round(avg(d.hours_present), 1) AS avg_hours
FROM presence_daily d
JOIN mk_profile p USING (mk_id)
GROUP BY 1, 2
ORDER BY 1, 2;

-- 5. Typical arrival time per faction (local time)
SELECT p.faction_name,
       to_char(percentile_cont(0.5) WITHIN GROUP (ORDER BY (d.first_entry_at AT TIME ZONE 'Asia/Jerusalem')::time),
               'HH24:MI') AS median_arrival
FROM presence_daily d
JOIN mk_profile p USING (mk_id)
GROUP BY 1
ORDER BY 2;

-- 6. Hour-of-day presence heatmap input for one MK
SELECT dow, hour_local, hours_with_presence, avg_minutes_when_present
FROM presence_hour_of_week
WHERE mk_id = (SELECT mk_id FROM mk_profile WHERE is_current ORDER BY mk_id LIMIT 1)
ORDER BY dow, hour_local;

-- 7. Weekly and monthly totals
SELECT * FROM presence_weekly  ORDER BY week_start DESC, hours_present DESC LIMIT 20;
SELECT * FROM presence_monthly ORDER BY month_start DESC, hours_present DESC LIMIT 20;

-- 8. Which data is synthetic?
SELECT collector_version, count(*) FROM collector_run GROUP BY 1;
SELECT source_table, count(*) FROM mk_action GROUP BY 1;
