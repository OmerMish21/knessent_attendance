-- Core reference tables: Knesset terms, factions, MKs and their memberships.
-- Source: Knesset OData, https://knesset.gov.il/Odata/ParliamentInfo.svc
-- Dates from the API are calendar dates in Israel time (no time-of-day), so they
-- are stored as DATE. Audit timestamps are stored as TIMESTAMPTZ (UTC).

CREATE TABLE IF NOT EXISTS knesset_term (
    knesset_num      INTEGER PRIMARY KEY,
    name             TEXT,
    start_date       DATE,          -- first plenum start (KNS_KnessetDates)
    end_date         DATE,          -- NULL while current
    is_current       BOOLEAN NOT NULL DEFAULT FALSE,
    loaded_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS faction (
    faction_id       INTEGER PRIMARY KEY,           -- KNS_Faction.FactionID
    knesset_num      INTEGER NOT NULL,
    name             TEXT NOT NULL,
    start_date       DATE,
    end_date         DATE,
    is_current       BOOLEAN NOT NULL DEFAULT FALSE,
    -- Not in the API. Filled manually (see db/coalition.sql); NULL = unknown.
    is_coalition     BOOLEAN,
    source_updated_at TIMESTAMPTZ,                  -- KNS_Faction.LastUpdatedDate
    loaded_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mk (
    mk_id            INTEGER PRIMARY KEY,           -- KNS_Person.PersonID
    first_name       TEXT,
    last_name        TEXT,
    full_name        TEXT,
    gender           TEXT,                          -- 'M' / 'F' / NULL
    site_id          INTEGER,                       -- KNS_MkSiteCode.SiteId (knesset.gov.il MK page id)
    is_current       BOOLEAN NOT NULL DEFAULT FALSE, -- serving MK in the current Knesset today
    source_updated_at TIMESTAMPTZ,
    loaded_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per continuous period of service as an MK (position 43/61).
-- An MK who resigns (e.g. under the "Norwegian law") and returns gets two rows.
CREATE TABLE IF NOT EXISTS mk_term (
    source_id        INTEGER PRIMARY KEY,           -- KNS_PersonToPosition.PersonToPositionID
    mk_id            INTEGER NOT NULL REFERENCES mk(mk_id),
    knesset_num      INTEGER NOT NULL,
    start_date       DATE NOT NULL,
    end_date         DATE,                          -- NULL = still serving
    source_updated_at TIMESTAMPTZ,
    loaded_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS mk_term_mk_idx ON mk_term (mk_id, start_date);

-- One row per period of membership in a faction (position 54).
CREATE TABLE IF NOT EXISTS faction_membership (
    source_id        INTEGER PRIMARY KEY,           -- KNS_PersonToPosition.PersonToPositionID
    mk_id            INTEGER NOT NULL REFERENCES mk(mk_id),
    faction_id       INTEGER NOT NULL REFERENCES faction(faction_id),
    knesset_num      INTEGER NOT NULL,
    start_date       DATE NOT NULL,
    end_date         DATE,                          -- NULL = still a member
    is_faction_head  BOOLEAN NOT NULL DEFAULT FALSE, -- has an overlapping position 48 row
    source_updated_at TIMESTAMPTZ,
    loaded_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS faction_membership_mk_idx ON faction_membership (mk_id, start_date);
CREATE INDEX IF NOT EXISTS faction_membership_faction_idx ON faction_membership (faction_id, start_date);

-- Convenience view: each MK's faction on any given day is
--   start_date <= d AND (end_date IS NULL OR end_date > d)
-- (end dates are exclusive in practice: a replacement starts on the same day).
CREATE OR REPLACE VIEW current_mk AS
SELECT m.mk_id, m.full_name, m.gender, m.site_id,
       f.faction_id, f.name AS faction_name, f.is_coalition, fm.is_faction_head
FROM mk m
JOIN faction_membership fm ON fm.mk_id = m.mk_id AND fm.end_date IS NULL
JOIN faction f ON f.faction_id = fm.faction_id AND f.is_current
WHERE m.is_current;
