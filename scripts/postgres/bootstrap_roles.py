"""Create Cyrenza's local PostgreSQL roles and an isolated target database.

This is an infrastructure command, not application startup behavior. It is
idempotent and never drops a database, role, table, or row.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from cyrenza.security.database_roles import (
    LOGIN_ROLES,
    MIGRATION_ROLE,
    default_privilege_statements,
    post_migration_grant_statements,
)

_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
_PASSWORD_ENV = {
    role: f"{role.upper()}_PASSWORD" for role in LOGIN_ROLES
}
_DATABASE_URL_ENV = {
    "cyrenza_migration": "MIGRATION_DATABASE_URL",
    "cyrenza_runtime": "DATABASE_URL",
    "cyrenza_identity": "IDENTITY_DATABASE_URL",
    "cyrenza_worker": "WORKER_DATABASE_URL",
    "cyrenza_platform": "PLATFORM_DATABASE_URL",
}


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--admin-url",
        default=os.environ.get("CYRENZA_DATABASE_ADMIN_URL", ""),
        help="SQLAlchemy PostgreSQL URL for a local database administrator",
    )
    parser.add_argument("--database", default="cyrenza_cre_clean")
    parser.add_argument("--reuse-existing-roles", action="store_true",
        help="Keep existing local role credentials while preparing another isolated database")
    return parser.parse_args()


def _role_passwords_from_environment() -> dict[str, str]:
    """Resolve role secrets from overrides or the canonical database URLs."""
    repository_values = dotenv_values(Path(__file__).resolve().parents[2] / ".env")

    def _value(name: str) -> str:
        return os.environ.get(name) or str(repository_values.get(name) or "")

    passwords: dict[str, str] = {}
    for role, variable in _PASSWORD_ENV.items():
        password = _value(variable)
        if not password:
            role_url = _value(_DATABASE_URL_ENV[role])
            if role_url:
                parsed = make_url(role_url)
                if parsed.username != role:
                    raise SystemExit(
                        f"{_DATABASE_URL_ENV[role]} must use the {role} role"
                    )
                password = parsed.password or ""
        if len(password) < 16:
            raise SystemExit(
                f"{variable} or {_DATABASE_URL_ENV[role]} must provide a "
                "password containing at least 16 characters"
            )
        passwords[role] = password
    return passwords


async def _run(admin_url: str, database: str, *, reuse_existing_roles: bool = False) -> None:
    if not admin_url or "postgresql" not in admin_url:
        raise SystemExit("CYRENZA_DATABASE_ADMIN_URL must be a PostgreSQL URL")
    if not _IDENTIFIER.fullmatch(database):
        raise SystemExit("--database must be a safe lowercase PostgreSQL identifier")

    passwords = _role_passwords_from_environment()

    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with admin_engine.connect() as conn:
            for role in LOGIN_ROLES:
                exists = (await conn.execute(
                    text("SELECT 1 FROM pg_roles WHERE rolname = :role"),
                    {"role": role},
                )).scalar_one_or_none()
                if exists is None:
                    if reuse_existing_roles:
                        raise SystemExit(f"Required local role is missing: {role}")
                    await conn.execute(text(f"CREATE ROLE {role} LOGIN NOSUPERUSER "
                                            "NOCREATEDB NOCREATEROLE NOREPLICATION"))
                if not reuse_existing_roles:
                    await conn.execute(text(
                        f"ALTER ROLE {role} PASSWORD {_literal(passwords[role])}"
                    ))

            database_exists = (await conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :database"),
                {"database": database},
            )).scalar_one_or_none()
            if database_exists is None:
                await conn.execute(text(
                    f"CREATE DATABASE {database} OWNER {MIGRATION_ROLE}"
                ))
            for role in LOGIN_ROLES:
                await conn.execute(text(f"GRANT CONNECT ON DATABASE {database} TO {role}"))
    finally:
        await admin_engine.dispose()

    target_url = make_url(admin_url).set(database=database)
    target_engine = create_async_engine(
        target_url.render_as_string(hide_password=False),
        isolation_level="AUTOCOMMIT",
    )
    try:
        async with target_engine.connect() as conn:
            await conn.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
            await conn.execute(text(f"ALTER SCHEMA public OWNER TO {MIGRATION_ROLE}"))
            for statement in default_privilege_statements():
                await conn.execute(text(statement))
    finally:
        await target_engine.dispose()

    migration_url = target_url.set(
        username=MIGRATION_ROLE,
        password=passwords[MIGRATION_ROLE],
    ).render_as_string(hide_password=False)
    result = subprocess.run(
        [sys.executable, "-m", "scripts.migrate"],
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, "MIGRATION_DATABASE_URL": migration_url},
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit("Alembic failed; role grants were not applied")

    target_engine = create_async_engine(
        target_url.render_as_string(hide_password=False),
        isolation_level="AUTOCOMMIT",
    )
    try:
        async with target_engine.connect() as conn:
            for statement in post_migration_grant_statements():
                await conn.execute(text(statement))
    finally:
        await target_engine.dispose()

    print(f"Database role contract applied to {database}")


def main() -> None:
    args = _arguments()
    asyncio.run(_run(args.admin_url, args.database, reuse_existing_roles=args.reuse_existing_roles))


if __name__ == "__main__":
    main()
