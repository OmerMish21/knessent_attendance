-- 001_mk_profile.sql — extends the core tables in db/schema.sql (owned by load_members)
-- with profile fields, cabinet roles and session/recess periods.
-- db/schema.sql is applied first by `migrate`, so mk / faction / faction_membership / mk_term exist.

CREATE EXTENSION IF NOT EXISTS btree_gist;

-- Profile fields not in the OData person table (seed: data/mk_profile, sources incl. he.wikipedia).
ALTER TABLE mk
    ADD COLUMN birth_date        date,          -- age is derived in mk_profile, never stored
    ADD COLUMN birth_city        text,
    ADD COLUMN birth_country     text,
    ADD COLUMN immigration_year  smallint,
    -- "מוצא": which definition Omer wants is open; these are the candidates we have data for
    ADD COLUMN sector            text,          -- e.g. יהודי / ערבי / דרוזי
    ADD COLUMN religious_stream  text,
    ADD COLUMN first_mk_date     date;          -- first day as an MK in any Knesset (seniority)

-- The presence API keys on site_id (website MkId), so it must be unique.
CREATE UNIQUE INDEX mk_site_id_uq ON mk (site_id);

-- Minister / deputy-minister roles over time. Ministers have low building presence by design,
-- so the dashboard needs this to flag them. Half-open daterange [start, end).
CREATE TABLE cabinet_membership (
    mk_id             integer NOT NULL REFERENCES mk,
    valid             daterange NOT NULL,
    role              text,
    is_cabinet_member boolean NOT NULL DEFAULT true,   -- false = deputy minister (not in cabinet)
    source            text NOT NULL DEFAULT 'odata',   -- KNS_PersonToPosition (to wire up) | 'seed_k26'
    PRIMARY KEY (mk_id, valid, is_cabinet_member)
);

-- Session / recess periods, to shade time-series charts and exclude recesses from comparisons.
CREATE TABLE knesset_period (
    period_id       serial PRIMARY KEY,
    knesset_num     integer NOT NULL,
    kind            text NOT NULL CHECK (kind IN ('session', 'recess', 'election')),
    valid           daterange NOT NULL,
    note            text,
    EXCLUDE USING gist (valid WITH &&)
);
