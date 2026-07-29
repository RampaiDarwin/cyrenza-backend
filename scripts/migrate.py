#!/usr/bin/env python
"""Standalone Alembic migration runner — the deploy-step / Cloud Run Job entry.

Run this BEFORE starting the service in a multi-instance rollout, then set
``RUN_MIGRATIONS_ON_BOOT=false`` so the N service instances don't race
``CREATE TABLE`` at boot:

    python -m scripts.migrate            # upgrade to head (default)
    python -m scripts.migrate <rev>      # upgrade to a specific revision

The application never migrates on boot. This command is the only supported
schema mutation path.

Reads ``MIGRATION_DATABASE_URL`` when configured and falls back to
``DATABASE_URL`` only for local development and tests.
"""
from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    target = argv[0] if argv else "head"

    from alembic.config import Config

    from alembic import command
    from cyrenza.config import get_settings

    settings = get_settings()
    url = getattr(settings, "migration_database_url", "") or settings.database_url
    if "postgresql" not in url:
        scheme = url.split("://")[0] if "://" in url else url
        print(
            f"[migrate] refusing to run: migration URL is not PostgreSQL ({scheme}://...). "
            "Alembic migrations target Postgres (RLS is Postgres-only).",
            file=sys.stderr,
        )
        return 2

    ini_path = _REPO_ROOT / "alembic.ini"
    cfg = Config(str(ini_path))
    cfg.set_main_option("sqlalchemy.url", url)

    # Print only the host/db (after the last '@') so credentials never hit logs.
    safe_target = url.rsplit("@", 1)[-1] if "@" in url else url
    print(f"[migrate] alembic upgrade {target} -> {safe_target}")
    command.upgrade(cfg, target)
    print(f"[migrate] done: schema at '{target}'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
