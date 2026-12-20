"""Database connection, migrations and the MK profile-seed loader.

Schema order: db/schema.sql (core tables, also applied by load_members; idempotent), then
db/migrations/*.sql in name order, each applied once and recorded in schema_migration.
"""
from __future__ import annotations

from pathlib import Path

import psycopg

DB_DIR = Path(__file__).resolve().parent.parent / "db"
CORE_SCHEMA = DB_DIR / "schema.sql"
MIGRATIONS_DIR = DB_DIR / "migrations"
SEED_DIR = DB_DIR / "seed"


def connect(database_url: str) -> psycopg.Connection:
    conn = psycopg.connect(database_url)
    conn.execute("SET TIME ZONE 'UTC'")
    return conn


def migrate(conn: psycopg.Connection) -> list[str]:
    with conn.transaction():
        conn.execute(CORE_SCHEMA.read_text(encoding="utf-8"))
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migration ("
                     " name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
    done = {r[0] for r in conn.execute("SELECT name FROM schema_migration")}
    applied = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in done:
            continue
        with conn.transaction():
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migration (name) VALUES (%s)", (path.name,))
        applied.append(path.name)
    return applied


def load_profile_seed(conn: psycopg.Connection, seed_sql_path: str | Path) -> int:
    """Run the MK profile seed (creates/fills mk_profile_seed), then map it into the core tables."""
    with conn.transaction():
        conn.execute(Path(seed_sql_path).read_text(encoding="utf-8"))
        conn.execute((SEED_DIR / "from_mk_profile_seed.sql").read_text(encoding="utf-8"))
        return conn.execute("SELECT count(*) FROM mk").fetchone()[0]
