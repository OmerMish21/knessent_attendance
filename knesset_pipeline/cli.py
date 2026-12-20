"""Command line entry point: python -m knesset_pipeline.cli <command>.

  migrate                    apply db/schema.sql + pending db/migrations
  seed-profiles PATH         load data/mk_profile/mk_profile_seed.sql into the core tables
  collect                    poll the presence endpoint once (PRESENCE_URL)
  derive                     rebuild presence intervals and aggregates
  synthetic [--weeks N]      replace synthetic presence/actions, then derive
  clear-synthetic            remove all synthetic data
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta

from .config import Settings
from .db import connect, load_profile_seed, migrate


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m knesset_pipeline.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sp = sub.add_parser("seed-profiles")
    sp.add_argument("seed_sql")
    sub.add_parser("collect")
    sub.add_parser("derive")
    sy = sub.add_parser("synthetic")
    sy.add_argument("--weeks", type=int, default=8)
    sy.add_argument("--end", type=date.fromisoformat, default=date.today() - timedelta(days=1))
    sy.add_argument("--seed", type=int, default=42)
    sub.add_parser("clear-synthetic")
    args = parser.parse_args(argv)

    s = Settings.from_env()
    max_gap = timedelta(seconds=s.max_gap_seconds)
    with connect(s.database_url) as conn:
        if args.cmd == "migrate":
            print("applied:", migrate(conn) or "nothing")
        elif args.cmd == "seed-profiles":
            print("mk rows:", load_profile_seed(conn, args.seed_sql))
        elif args.cmd == "collect":
            from .presence.collector import collect_once
            if not s.presence_url:
                parser.error("PRESENCE_URL is not set")
            print("run_id:", collect_once(conn, s.presence_url))
        elif args.cmd == "derive":
            from .presence.derive import rebuild
            print("intervals:", rebuild(conn, max_gap))
        elif args.cmd == "synthetic":
            from .presence.derive import rebuild
            from .synthetic import write
            start = args.end - timedelta(weeks=args.weeks) + timedelta(days=1)
            print(write(conn, start, args.end, args.seed))
            print("intervals:", rebuild(conn, max_gap))
        elif args.cmd == "clear-synthetic":
            from .presence.derive import rebuild
            from .synthetic import clear
            clear(conn)
            print("intervals:", rebuild(conn, max_gap))


if __name__ == "__main__":
    main()
