-- 003_presence_aggregates.sql — hourly / daily / weekly / monthly presence aggregates.
-- Buckets are calendar units in Asia/Jerusalem. Israel's UTC offset is whole hours,
-- so an hour bucket is the same instant range in UTC and local time.
-- Weeks start on Sunday (Israeli work week).

-- Hourly is a real table, refreshed incrementally for a time window by refresh_presence_hourly().
CREATE TABLE presence_hourly (
    mk_id           integer NOT NULL REFERENCES mk,
    hour_start      timestamptz NOT NULL,
    seconds_present integer NOT NULL CHECK (seconds_present BETWEEN 1 AND 3600),
    PRIMARY KEY (mk_id, hour_start)
);
CREATE INDEX presence_hourly_hour_idx ON presence_hourly (hour_start);

-- How much of each hour the collector actually covered (ok runs / expected runs).
-- Lets the UI grey out or flag hours where "0 presence" really means "no data".
CREATE MATERIALIZED VIEW collector_coverage_hourly AS
SELECT date_trunc('hour', captured_at)          AS hour_start,
       count(*) FILTER (WHERE ok)               AS ok_runs,
       count(*)                                 AS total_runs
FROM collector_run
GROUP BY 1;
CREATE UNIQUE INDEX ON collector_coverage_hourly (hour_start);

-- Split every interval overlapping [p_from, p_to) into hour buckets. Open intervals count up to now().
CREATE FUNCTION refresh_presence_hourly(p_from timestamptz, p_to timestamptz)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    v_from timestamptz := date_trunc('hour', p_from);
    v_to   timestamptz := date_trunc('hour', p_to) + CASE WHEN p_to = date_trunc('hour', p_to)
                                                          THEN interval '0' ELSE interval '1 hour' END;
    v_rows integer;
BEGIN
    DELETE FROM presence_hourly WHERE hour_start >= v_from AND hour_start < v_to;

    INSERT INTO presence_hourly (mk_id, hour_start, seconds_present)
    SELECT mk_id, h, sum(secs)::integer
    FROM (
        SELECT i.mk_id, h,
               extract(epoch FROM least(coalesce(i.exited_at, now()), h + interval '1 hour', v_to)
                                - greatest(i.entered_at, h, v_from)) AS secs
        FROM presence_interval i
        CROSS JOIN LATERAL generate_series(
                date_trunc('hour', greatest(i.entered_at, v_from)),
                least(coalesce(i.exited_at, now()), v_to) - interval '1 microsecond',
                interval '1 hour') AS h
        WHERE i.entered_at < v_to
          AND coalesce(i.exited_at, now()) > v_from
    ) s
    WHERE secs >= 1
    GROUP BY mk_id, h;

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    RETURN v_rows;
END $$;

-- Daily: hours in the building + arrival/departure pattern.
CREATE MATERIALIZED VIEW presence_daily AS
WITH hours AS (
    SELECT mk_id,
           (hour_start AT TIME ZONE 'Asia/Jerusalem')::date AS day,
           sum(seconds_present)                             AS seconds_present
    FROM presence_hourly
    GROUP BY 1, 2
), visits AS (
    SELECT mk_id,
           (entered_at AT TIME ZONE 'Asia/Jerusalem')::date AS day,
           count(*)                                         AS n_entries,
           min(entered_at)                                  AS first_entry_at,
           max(exited_at)                                   AS last_exit_at,   -- of visits that started this day
           bool_or(exit_censored)                           AS any_exit_censored
    FROM presence_interval
    GROUP BY 1, 2
)
SELECT h.mk_id, h.day, h.seconds_present,
       round(h.seconds_present / 3600.0, 2) AS hours_present,
       v.n_entries, v.first_entry_at, v.last_exit_at,
       coalesce(v.any_exit_censored, false) AS any_exit_censored
FROM hours h
LEFT JOIN visits v USING (mk_id, day);
CREATE UNIQUE INDEX ON presence_daily (mk_id, day);
CREATE INDEX ON presence_daily (day);

CREATE MATERIALIZED VIEW presence_weekly AS
SELECT mk_id,
       day - extract(dow FROM day)::int     AS week_start,   -- Sunday
       sum(seconds_present)                 AS seconds_present,
       round(sum(seconds_present) / 3600.0, 2) AS hours_present,
       count(*)                             AS days_present
FROM presence_daily
GROUP BY 1, 2;
CREATE UNIQUE INDEX ON presence_weekly (mk_id, week_start);

CREATE MATERIALIZED VIEW presence_monthly AS
SELECT mk_id,
       date_trunc('month', day)::date       AS month_start,
       sum(seconds_present)                 AS seconds_present,
       round(sum(seconds_present) / 3600.0, 2) AS hours_present,
       count(*)                             AS days_present
FROM presence_daily
GROUP BY 1, 2;
CREATE UNIQUE INDEX ON presence_monthly (mk_id, month_start);

-- Hour-of-day x day-of-week profile per MK (for heatmaps). Plain view; cheap at this scale.
CREATE VIEW presence_hour_of_week AS
SELECT mk_id,
       extract(dow  FROM hour_start AT TIME ZONE 'Asia/Jerusalem')::int AS dow,   -- 0 = Sunday
       extract(hour FROM hour_start AT TIME ZONE 'Asia/Jerusalem')::int AS hour_local,
       count(*)                                  AS hours_with_presence,
       round(avg(seconds_present) / 60.0, 1)     AS avg_minutes_when_present
FROM presence_hourly
GROUP BY 1, 2, 3;

-- One call after each derive: rebuild the hourly window, then the calendar roll-ups.
CREATE FUNCTION refresh_presence_aggregates(p_from timestamptz, p_to timestamptz)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    PERFORM refresh_presence_hourly(p_from, p_to);
    REFRESH MATERIALIZED VIEW CONCURRENTLY collector_coverage_hourly;
    REFRESH MATERIALIZED VIEW CONCURRENTLY presence_daily;
    REFRESH MATERIALIZED VIEW CONCURRENTLY presence_weekly;
    REFRESH MATERIALIZED VIEW CONCURRENTLY presence_monthly;
END $$;
