"""Prove that a Cyrenza PostgreSQL backup restores without schema or data loss.

This command is deliberately destructive only toward a narrowly named,
explicitly confirmed drill database.  It never changes the source database.
It creates a custom-format ``pg_dump``, restores it into the drill database,
and compares a semantic schema manifest plus normalized data-only dumps from
both databases.  PostgreSQL may reformat an equivalent check expression while
restoring it, so raw schema SQL is intentionally not used as the authority.

The drill proves the repository-controlled PostgreSQL recovery path.  It does
not prove point-in-time recovery, object-storage recovery, vector recovery,
an approved RTO/RPO, or a hosted-provider failover procedure.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine

RESTORE_DATABASE_PREFIX = "cyrenza_restore_drill_"
_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_]{0,62}$")


@dataclass(frozen=True)
class RecoveryDrillRequest:
    admin_url: URL
    source_url: URL
    restore_database: str


def validate_recovery_drill_request(
    *,
    admin_url: str,
    source_url: str,
    restore_database: str,
    confirmation: str,
) -> RecoveryDrillRequest:
    """Validate every destructive boundary before opening a connection."""
    if not admin_url or not source_url:
        raise SystemExit("--admin-url and --source-url are required")
    try:
        parsed_admin = make_url(admin_url)
        parsed_source = make_url(source_url)
    except Exception as exc:
        raise SystemExit("Database URLs must be valid SQLAlchemy URLs") from exc
    if not parsed_admin.drivername.startswith("postgresql"):
        raise SystemExit("The administrator URL must use PostgreSQL")
    if not parsed_source.drivername.startswith("postgresql"):
        raise SystemExit("The source URL must use PostgreSQL")
    if not parsed_source.database:
        raise SystemExit("The source URL must name a database")
    if not _IDENTIFIER.fullmatch(restore_database):
        raise SystemExit("--restore-database must be a safe lowercase identifier")
    if not restore_database.startswith(RESTORE_DATABASE_PREFIX):
        raise SystemExit(
            f"--restore-database must start with {RESTORE_DATABASE_PREFIX}"
        )
    if confirmation != restore_database:
        raise SystemExit(
            "--confirm must exactly repeat the disposable restore database name"
        )
    if parsed_source.database == restore_database:
        raise SystemExit("The source and restore databases must be different")
    if parsed_admin.database == restore_database:
        raise SystemExit(
            "The administrator URL must target an administrative database, "
            "not the restore database"
        )
    if (parsed_admin.host, parsed_admin.port) != (
        parsed_source.host,
        parsed_source.port,
    ):
        raise SystemExit(
            "The administrator and source URLs must target the same PostgreSQL server"
        )
    return RecoveryDrillRequest(
        admin_url=parsed_admin,
        source_url=parsed_source,
        restore_database=restore_database,
    )


def _postgres_environment(url: URL) -> dict[str, str]:
    environment = dict(os.environ)
    if url.host:
        environment["PGHOST"] = url.host
    if url.port:
        environment["PGPORT"] = str(url.port)
    if url.username:
        environment["PGUSER"] = url.username
    if url.password:
        environment["PGPASSWORD"] = url.password
    if url.database:
        environment["PGDATABASE"] = url.database
    sslmode = url.query.get("sslmode")
    if sslmode:
        environment["PGSSLMODE"] = str(sslmode)
    return environment


def _normalized_dump(path: Path) -> bytes:
    """Remove only pg_dump's non-semantic, version-specific wrapper lines."""
    retained: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        if stripped.startswith(("\\restrict ", "\\unrestrict ")):
            continue
        retained.append(line.rstrip())
    return ("\n".join(retained) + "\n").encode()


def _run(command: list[str], *, environment: dict[str, str]) -> None:
    result = subprocess.run(
        command,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    if result.returncode != 0:
        executable = Path(command[0]).name
        detail = (result.stderr or result.stdout).strip()[-4000:]
        raise RuntimeError(f"{executable} failed: {detail}")


def _require_postgres_clients() -> tuple[str, str]:
    pg_dump = shutil.which("pg_dump")
    pg_restore = shutil.which("pg_restore")
    if not pg_dump or not pg_restore:
        raise SystemExit("pg_dump and pg_restore must be installed and available")
    return pg_dump, pg_restore


def _async_url(url: URL) -> str:
    return url.set(drivername="postgresql+asyncpg").render_as_string(
        hide_password=False
    )


async def _replace_restore_database(request: RecoveryDrillRequest) -> None:
    engine = create_async_engine(
        _async_url(request.admin_url),
        isolation_level="AUTOCOMMIT",
    )
    database = request.restore_database
    try:
        async with engine.connect() as connection:
            exists = (await connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :database"),
                {"database": database},
            )).scalar_one_or_none()
            if exists is not None:
                # ``database`` passed the strict identifier and prefix checks.
                await connection.execute(text(f'DROP DATABASE "{database}" WITH (FORCE)'))
            await connection.execute(text(f'CREATE DATABASE "{database}"'))
    finally:
        await engine.dispose()


async def _drop_restore_database(request: RecoveryDrillRequest) -> None:
    engine = create_async_engine(
        _async_url(request.admin_url),
        isolation_level="AUTOCOMMIT",
    )
    database = request.restore_database
    try:
        async with engine.connect() as connection:
            await connection.execute(text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'))
    finally:
        await engine.dispose()


def _plain_dump(
    pg_dump: str,
    *,
    environment: dict[str, str],
    output: Path,
    section: str,
) -> None:
    arguments = [
        pg_dump,
        "--format=plain",
        "--no-owner",
        "--no-privileges",
        f"--{section}-only",
        f"--file={output}",
    ]
    if section == "data":
        # INSERT form is deterministic across the source and freshly restored
        # target and makes the comparison independent of COPY buffering.
        arguments.append("--column-inserts")
    _run(arguments, environment=environment)


_SCHEMA_MANIFEST_SQL = """
WITH application_relations AS (
    SELECT c.oid, c.relname, c.relkind, c.relrowsecurity, c.relforcerowsecurity
    FROM pg_catalog.pg_class AS c
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relkind IN ('r', 'p', 'S', 'v', 'm')
), manifest AS (
    SELECT
        'relation'::text AS object_type,
        r.relname::text AS identity,
        concat_ws('|', r.relkind, r.relrowsecurity, r.relforcerowsecurity) AS definition
    FROM application_relations AS r

    UNION ALL

    SELECT
        'column',
        r.relname || '.' || a.attname,
        concat_ws('|',
            a.attnum,
            pg_catalog.format_type(a.atttypid, a.atttypmod),
            a.attnotnull,
            a.attidentity,
            a.attgenerated,
            pg_catalog.pg_get_expr(d.adbin, d.adrelid)
        )
    FROM application_relations AS r
    JOIN pg_catalog.pg_attribute AS a ON a.attrelid = r.oid
    LEFT JOIN pg_catalog.pg_attrdef AS d
      ON d.adrelid = r.oid AND d.adnum = a.attnum
    WHERE a.attnum > 0 AND NOT a.attisdropped

    UNION ALL

    SELECT
        'constraint',
        r.relname || '.' || c.conname,
        concat_ws('|',
            c.contype,
            c.condeferrable,
            c.condeferred,
            c.convalidated,
            c.conkey::text,
            c.confkey::text,
            referenced.relname
        )
    FROM application_relations AS r
    JOIN pg_catalog.pg_constraint AS c ON c.conrelid = r.oid
    LEFT JOIN pg_catalog.pg_class AS referenced ON referenced.oid = c.confrelid

    UNION ALL

    SELECT
        'index',
        r.relname || '.' || index_relation.relname,
        concat_ws('|',
            i.indisunique,
            i.indisprimary,
            i.indisvalid,
            i.indisready,
            i.indkey::text,
            access_method.amname
        )
    FROM application_relations AS r
    JOIN pg_catalog.pg_index AS i ON i.indrelid = r.oid
    JOIN pg_catalog.pg_class AS index_relation ON index_relation.oid = i.indexrelid
    JOIN pg_catalog.pg_am AS access_method ON access_method.oid = index_relation.relam

    UNION ALL

    SELECT
        'policy',
        r.relname || '.' || p.polname,
        concat_ws('|',
            p.polpermissive,
            (
                SELECT string_agg(role.rolname, ',' ORDER BY role.rolname)
                FROM unnest(p.polroles) AS role_id
                JOIN pg_catalog.pg_roles AS role ON role.oid = role_id
            ),
            p.polcmd
        )
    FROM application_relations AS r
    JOIN pg_catalog.pg_policy AS p ON p.polrelid = r.oid

    UNION ALL

    SELECT
        'trigger',
        r.relname || '.' || t.tgname,
        concat_ws('|',
            t.tgenabled,
            t.tgtype,
            function_namespace.nspname || '.' || function_definition.proname,
            pg_catalog.pg_get_function_identity_arguments(function_definition.oid)
        )
    FROM application_relations AS r
    JOIN pg_catalog.pg_trigger AS t ON t.tgrelid = r.oid AND NOT t.tgisinternal
    JOIN pg_catalog.pg_proc AS function_definition ON function_definition.oid = t.tgfoid
    JOIN pg_catalog.pg_namespace AS function_namespace
      ON function_namespace.oid = function_definition.pronamespace

    UNION ALL

    SELECT
        'function',
        p.proname || '(' || pg_catalog.pg_get_function_identity_arguments(p.oid) || ')',
        concat_ws('|',
            p.prokind,
            p.provolatile,
            p.prosecdef,
            p.prosrc,
            p.proconfig::text
        )
    FROM pg_catalog.pg_proc AS p
    JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public'

    UNION ALL

    SELECT
        'enum',
        t.typname || '.' || e.enumlabel,
        e.enumsortorder::text
    FROM pg_catalog.pg_type AS t
    JOIN pg_catalog.pg_namespace AS n ON n.oid = t.typnamespace
    JOIN pg_catalog.pg_enum AS e ON e.enumtypid = t.oid
    WHERE n.nspname = 'public'
)
SELECT object_type, identity, definition
FROM manifest
ORDER BY object_type, identity, definition
"""


async def _schema_manifest(url: URL) -> list[tuple[str, str, str]]:
    """Return a semantic catalog manifest without owner/environment grants."""
    engine = create_async_engine(_async_url(url), pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            rows = (await connection.execute(text(_SCHEMA_MANIFEST_SQL))).all()
            return [
                (str(row.object_type), str(row.identity), str(row.definition))
                for row in rows
            ]
    finally:
        await engine.dispose()


async def run_recovery_drill(
    request: RecoveryDrillRequest,
    *,
    retain_restore_database: bool = False,
) -> dict[str, object]:
    pg_dump, pg_restore = _require_postgres_clients()
    source_environment = _postgres_environment(request.source_url)
    restore_url = request.admin_url.set(database=request.restore_database)
    restore_environment = _postgres_environment(restore_url)

    with tempfile.TemporaryDirectory(prefix="cyrenza-pg-recovery-") as directory:
        root = Path(directory)
        archive = root / "cyrenza.dump"
        source_data = root / "source-data.sql"
        restored_data = root / "restored-data.sql"

        _run(
            [
                pg_dump,
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                f"--file={archive}",
            ],
            environment=source_environment,
        )
        _plain_dump(
            pg_dump,
            environment=source_environment,
            output=source_data,
            section="data",
        )
        source_manifest = await _schema_manifest(request.source_url)

        await _replace_restore_database(request)
        try:
            _run(
                [
                    pg_restore,
                    "--exit-on-error",
                    "--no-owner",
                    "--no-privileges",
                    f"--dbname={request.restore_database}",
                    str(archive),
                ],
                environment=restore_environment,
            )
            _plain_dump(
                pg_dump,
                environment=restore_environment,
                output=restored_data,
                section="data",
            )
            restored_manifest = await _schema_manifest(restore_url)

            source_data_bytes = _normalized_dump(source_data)
            if source_manifest != restored_manifest:
                raise RuntimeError(
                    "Restored PostgreSQL schema differs from the source backup"
                )
            if source_data_bytes != _normalized_dump(restored_data):
                raise RuntimeError(
                    "Restored PostgreSQL data differs from the source backup"
                )
            return {
                "status": "verified",
                "source_database": request.source_url.database,
                "restore_database": request.restore_database,
                "archive_bytes": archive.stat().st_size,
                "schema_object_count": len(source_manifest),
                "schema_sha256": hashlib.sha256(
                    json.dumps(source_manifest, separators=(",", ":")).encode()
                ).hexdigest(),
                "data_sha256": hashlib.sha256(source_data_bytes).hexdigest(),
                "restore_database_retained": retain_restore_database,
            }
        finally:
            if not retain_restore_database:
                await _drop_restore_database(request)


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--admin-url",
        default=os.environ.get("CYRENZA_DATABASE_ADMIN_URL", ""),
    )
    parser.add_argument(
        "--source-url",
        default=(
            os.environ.get("CYRENZA_BACKUP_SOURCE_URL")
            or os.environ.get("MIGRATION_DATABASE_URL")
            or os.environ.get("DATABASE_URL", "")
        ),
    )
    parser.add_argument("--restore-database", required=True)
    parser.add_argument("--confirm", required=True)
    parser.add_argument("--retain-restore-database", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = _arguments()
    request = validate_recovery_drill_request(
        admin_url=args.admin_url,
        source_url=args.source_url,
        restore_database=args.restore_database,
        confirmation=args.confirm,
    )
    result = asyncio.run(run_recovery_drill(
        request,
        retain_restore_database=args.retain_restore_database,
    ))
    print("PostgreSQL recovery drill verified")
    for key, value in result.items():
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
