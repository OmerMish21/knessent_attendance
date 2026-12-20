-- 002_presence.sql — raw presence snapshots and derived in-building intervals.

-- One row per poll of the presence endpoint, successful or not.
-- This is what lets us tell "MK absent" apart from "we have no data for that time".
CREATE TABLE collector_run (
    run_id          bigserial PRIMARY KEY,
    captured_at     timestamptz NOT NULL,       -- when the poll was made (our clock, UTC)
    source_updated_at timestamptz,              -- "last updated" time reported by the page, if any
    ok              boolean NOT NULL,
    http_status     smallint,
    error           text,
    n_present       smallint,                   -- NULL when ok = false
    payload_sha256  text,                       -- dedupe/debug; raw payload itself is kept out of the DB
    collector_version text
);
CREATE INDEX collector_run_captured_at_idx ON collector_run (captured_at);

-- Raw snapshot: only MKs reported PRESENT are stored.
-- An MK is "absent" in a run when the run is ok and they have no row.
-- Decision: storing only present MKs keeps volume ~3-5x lower than 120 rows/run;
-- presence_snapshot_full below gives the explicit is_present view the spec describes.
CREATE TABLE presence_snapshot (
    run_id          bigint NOT NULL REFERENCES collector_run ON DELETE CASCADE,
    mk_id           integer NOT NULL REFERENCES mk,
    PRIMARY KEY (run_id, mk_id)
);
CREATE INDEX presence_snapshot_mk_idx ON presence_snapshot (mk_id, run_id);

-- MkIds from the presence API we could not map to mk.site_id (e.g. a new MK before load_members ran).
CREATE TABLE presence_unmatched_name (
    name_raw        text PRIMARY KEY,
    first_seen_run  bigint NOT NULL REFERENCES collector_run,
    last_seen_run   bigint NOT NULL REFERENCES collector_run,
    times_seen      integer NOT NULL DEFAULT 1
);

-- Explicit (captured_at, mk_id, is_present) for every ok run x every current MK.
CREATE VIEW presence_snapshot_full AS
SELECT r.run_id, r.captured_at, m.mk_id, (ps.mk_id IS NOT NULL) AS is_present
FROM collector_run r
CROSS JOIN mk m
LEFT JOIN presence_snapshot ps ON ps.run_id = r.run_id AND ps.mk_id = m.mk_id
WHERE r.ok AND m.is_current;

-- Derived: continuous stretches in the building, rebuilt from snapshots by the derive job.
-- entered_at = first run the MK was seen present.
-- exited_at  = first ok run they were no longer present (NULL while still inside).
-- True times are within one polling interval before these; see exit_censored for data gaps.
CREATE TABLE presence_interval (
    interval_id     bigserial PRIMARY KEY,
    mk_id           integer NOT NULL REFERENCES mk,
    entered_at      timestamptz NOT NULL,
    exited_at       timestamptz,
    entered_run_id  bigint NOT NULL REFERENCES collector_run,
    exited_run_id   bigint REFERENCES collector_run,
    -- true when the interval was cut short by a gap in collection (no ok run for > max gap),
    -- so exited_at is the last time we SAW them, not when they left.
    exit_censored   boolean NOT NULL DEFAULT false,
    CHECK (exited_at IS NULL OR exited_at > entered_at),
    EXCLUDE USING gist (mk_id WITH =, tstzrange(entered_at, exited_at) WITH &&)
);
CREATE INDEX presence_interval_mk_time_idx ON presence_interval (mk_id, entered_at);
