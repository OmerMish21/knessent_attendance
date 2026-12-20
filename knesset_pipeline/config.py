"""Settings from environment variables (optionally loaded from a .env file by the shell)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    presence_url: str | None
    poll_interval_seconds: int
    max_gap_seconds: int

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.environ.get(
                "DATABASE_URL", "postgresql://knesset:knesset@localhost:5432/knesset"
            ),
            presence_url=os.environ.get("PRESENCE_URL") or None,
            poll_interval_seconds=int(os.environ.get("POLL_INTERVAL_SECONDS", "300")),
            max_gap_seconds=int(os.environ.get("MAX_GAP_SECONDS", "1200")),
        )
