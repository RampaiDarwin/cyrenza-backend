"""Destructively rebuild Cyrenza's one canonical local development database.

This command is intentionally narrow. It will only operate on a local
PostgreSQL server, only rebuild ``cyrenza_cre_enterprise``, and only after the
operator repeats that exact database name through ``--confirm``.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine

from cyrenza.security.database_roles import LOGIN_ROLES
from scripts.postgres.bootstrap_roles import _run as bootstrap_roles

ROOT = Path(__file__).resolve().parents[2]
DEVELOPMENT_DATABASE = "cyrenza_cre_enterprise"
LOCAL_HOSTS = {None, "", "localhost", "127.0.0.1", "::1"}


def _repository_environment() -> dict[str, str]:
    values = dotenv_values(ROOT / ".env")
    return {key: str(value) for key, value in values.items() if value}


def _local_admin_url() -> str:
    """Use the conventional local PostgreSQL superuser when no URL is set.

    Homebrew/Postgres.app installations normally create the current operating
    system user as the local administrator. Container installations should set
    the explicit URL documented in ``.env.example``.
    """
    return URL.create(
        "postgresql+asyncpg",
        username=getpass.getuser(),
        host="127.0.0.1",
        port=5433,
        database="postgres",
    ).render_as_string(hide_password=False)


def validate_rebuild_request(
    admin_url: str,
    database: str,
    confirmation: str,
) -> URL:
    """Return a validated administrator URL or stop before any mutation."""
    if database != DEVELOPMENT_DATABASE:
        raise SystemExit(
            f"Refusing to rebuild any database except {DEVELOPMENT_DATABASE}"
        )
    if confirmation != DEVELOPMENT_DATABASE:
        raise SystemExit(
            f"Pass --confirm {DEVELOPMENT_DATABASE} to authorize the rebuild"
        )
    if not admin_url:
        raise SystemExit("CYRENZA_DATABASE_ADMIN_URL or --admin-url is required")
    try:
        parsed = make_url(admin_url)
    except Exception as exc:
        raise SystemExit("The administrator URL is not a valid database URL") from exc
    if not parsed.drivername.startswith("postgresql"):
        raise SystemExit("The administrator URL must use PostgreSQL")
    if parsed.host not in LOCAL_HOSTS:
        raise SystemExit("Refusing to rebuild a non-local PostgreSQL database")
    if parsed.username in LOGIN_ROLES:
        raise SystemExit("The rebuild requires a local database administrator role")
    if parsed.database == DEVELOPMENT_DATABASE:
        raise SystemExit(
            "The administrator URL must connect to an administrative database, "
            "such as postgres, not the database being rebuilt"
        )
    return parsed


async def rebuild(
    admin_url: str,
    database: str,
    confirmation: str,
    *,
    seed_development_identity: bool,
) -> None:
    validate_rebuild_request(admin_url, database, confirmation)
    engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            exists = (await connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :database"),
                {"database": database},
            )).scalar_one_or_none()
            if exists is not None:
                # ``database`` is the validated constant above, not user SQL.
                await connection.execute(text(f'DROP DATABASE "{database}" WITH (FORCE)'))
    finally:
        await engine.dispose()

    await bootstrap_roles(admin_url, database)
    if seed_development_identity:
        repository_environment = _repository_environment()
        subprocess.run(
            [sys.executable, "-m", "scripts.postgres.seed_development_identity"],
            cwd=ROOT,
            env={**os.environ, **repository_environment},
            check=True,
        )
    print(f"Rebuilt local development database: {database}")


def _arguments() -> argparse.Namespace:
    repository_environment = _repository_environment()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--admin-url",
        default=(
            os.environ.get("CYRENZA_DATABASE_ADMIN_URL")
            or repository_environment.get("CYRENZA_DATABASE_ADMIN_URL", "")
            or _local_admin_url()
        ),
        help="Local administrator URL targeting postgres or another admin database",
    )
    parser.add_argument("--database", default=DEVELOPMENT_DATABASE)
    parser.add_argument("--confirm", required=True)
    parser.add_argument(
        "--seed-development-identity",
        action="store_true",
        help="Seed the approved pending development owner after the clean rebuild",
    )
    return parser.parse_args()


def main() -> None:
    args = _arguments()
    asyncio.run(rebuild(
        args.admin_url,
        args.database,
        args.confirm,
        seed_development_identity=args.seed_development_identity,
    ))


if __name__ == "__main__":
    main()
