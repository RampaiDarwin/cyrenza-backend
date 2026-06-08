#!/usr/bin/env python
"""Standalone Alembic migration runner — the deploy-step / Cloud Run Job entry.

Run this BEFORE starting the service in a multi-instance rollout, then set
``RUN_MIGRATIONS_ON_BOOT=false`` so the N service instances don't race
``CREATE TABLE`` at boot:

    python -m scripts.migrate            # upgrade to head (default)
    python -m scripts.migrate <rev>      # upgrade to a specific revision

For single-instance / dev, the app also migrates on boot
(``run_migrations_on_boot``, default True) so you don't strictly need this — but
this is the canonical, race-free path for production.

Reads the DB URL from ``DATABASE_URL`` (via cyrenza settings). Exits non-zero on
failure so a CI / deploy step fails loudly instead of starting a service against
an unmigrated schema (the "prod ran on whatever schema existed" root cause).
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

    url = get_settings().database_url
    if "postgresql" not in url:
        scheme = url.split("://")[0] if "://" in url else url
        print(
            f"[migrate] refusing to run: DATABASE_URL is not PostgreSQL ({scheme}://...). "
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
