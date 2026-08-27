"""Schema parity between ``alembic upgrade head`` and ``Base.metadata``.

Runs against a real PostgreSQL instance (the same one the rls-integration
CI job spins up). Starts from an empty schema, applies every migration
in ``alembic/versions/``, and asserts the resulting schema covers every
table declared in :mod:`cyrenza.models`.

Catches the most common drift class: a model change that ships without
a paired migration. Without this gate, dev + prod can end up on
different schemas because dev has historically used
``Base.metadata.create_all()``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import create_async_engine

pytestmark = pytest.mark.real_db


_REPO_ROOT = Path(__file__).resolve().parent.parent


def _test_db_url() -> str:
    url = os.environ.get("CYRENZA_TEST_DB_URL", "").strip()
    if not url:
        pytest.skip(
            "real_db tests require an explicit disposable CYRENZA_TEST_DB_URL"
        )
    if "postgresql" not in url:
        pytest.skip("real_db tests require PostgreSQL; got " + url)
    return url


@pytest_asyncio.fixture
async def alembic_applied_engine():
    """Drop everything, run alembic upgrade head, yield the engine."""
    url = _test_db_url()
    engine = create_async_engine(url, pool_pre_ping=True)

    try:
        from cyrenza.db import Base

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
                await conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        except (OSError, OperationalError) as exc:
            pytest.skip(f"real_db tests require reachable PostgreSQL: {exc}")

        # Run alembic upgrade head in a subprocess so env.py gets fresh
        # settings from the overridden DATABASE_URL (avoids the lru_cache
        # hazard on get_settings()).
        # Pin both settings to the disposable database. A developer's .env may
        # legitimately define MIGRATION_DATABASE_URL, which otherwise takes
        # precedence over DATABASE_URL and would migrate the wrong database.
        env = {
            **os.environ,
            "DATABASE_URL": url,
            "MIGRATION_DATABASE_URL": url,
        }
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env=env,
            cwd=str(_REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            pytest.fail(
                "alembic upgrade head failed:\n"
                f"stdout:\n{result.stdout}\n\nstderr:\n{result.stderr}"
            )

        yield engine

    finally:
        await engine.dispose()


def _metadata_tables() -> set[str]:
    import cyrenza.models  # noqa: F401
    from cyrenza.db import Base
    return set(Base.metadata.tables.keys())


@pytest.mark.asyncio
async def test_alembic_head_creates_every_models_table(alembic_applied_engine):
    """Every table in :data:`Base.metadata` must exist after upgrade head."""
    async with alembic_applied_engine.connect() as conn:
        def _inspect_tables(sync_conn):
            insp = inspect(sync_conn)
            return set(insp.get_table_names())
        db_tables = await conn.run_sync(_inspect_tables)

    metadata_tables = _metadata_tables()
    missing = metadata_tables - db_tables
    assert not missing, (
        "Drift detected — these tables are declared in models.py but "
        f"alembic upgrade head did not create them: {sorted(missing)}. "
        "Add the migration before landing the model change."
    )


@pytest.mark.asyncio
async def test_alembic_head_does_not_leave_extra_tables(alembic_applied_engine):
    """The reverse check: any table Alembic creates must have a matching
    model. Orphaned tables are dead weight and a sign that a model was
    removed without a drop migration."""
    async with alembic_applied_engine.connect() as conn:
        def _inspect_tables(sync_conn):
            insp = inspect(sync_conn)
            return set(insp.get_table_names())
        db_tables = await conn.run_sync(_inspect_tables)

    metadata_tables = _metadata_tables()
    # Alembic's own bookkeeping table is always present after upgrade.
    extras = db_tables - metadata_tables - {"alembic_version"}
    assert not extras, (
        f"Alembic created tables with no matching model: {sorted(extras)}. "
        "Drop them with a migration or add the corresponding model class."
    )


@pytest.mark.asyncio
async def test_alembic_head_creates_every_models_column(alembic_applied_engine):
    """Column-level parity — every column declared in ``models.py`` must exist
    on the migrated table.

    This is the drift class the table-level checks miss: a new model field
    added WITHOUT a paired migration. The table already exists, so
    ``test_alembic_head_creates_every_models_table`` stays green, but the new
    column is absent from the migrated schema — and at runtime every INSERT/
    SELECT touching it explodes (or, worse, silently drops data) in prod while
    dev's ``create_all`` made it look fine. The Phase-1 exit gate is exactly
    this: "a deliberately-unmigrated column is caught by the parity test."
    """
    import cyrenza.models  # noqa: F401
    from cyrenza.db import Base

    async with alembic_applied_engine.connect() as conn:
        def _inspect_columns(sync_conn):
            insp = inspect(sync_conn)
            tables = set(insp.get_table_names())
            return {t: {c["name"] for c in insp.get_columns(t)} for t in tables}

        db_cols = await conn.run_sync(_inspect_columns)

    drift: dict[str, list[str]] = {}
    for table_name, table in Base.metadata.tables.items():
        if table_name not in db_cols:
            continue  # missing-table case is owned by the table-level test
        model_cols = {c.name for c in table.columns}
        missing = sorted(model_cols - db_cols[table_name])
        if missing:
            drift[table_name] = missing

    assert not drift, (
        "Column drift — these columns are declared in models.py but "
        f"`alembic upgrade head` did not create them: {drift}. Generate the "
        "migration (alembic revision --autogenerate -m ...) and land it "
        "WITH the model change."
    )


@pytest.mark.asyncio
async def test_alembic_version_table_carries_head(alembic_applied_engine):
    """After upgrade head, alembic_version.version_num must equal the
    head revision from the script directory."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    ini_path = _REPO_ROOT / "alembic.ini"
    script = ScriptDirectory.from_config(Config(str(ini_path)))
    expected_head = script.get_heads()[0]

    async with alembic_applied_engine.connect() as conn:
        result = await conn.execute(text("SELECT version_num FROM alembic_version"))
        row = result.first()
        assert row is not None, "alembic_version table is empty"
        assert row[0] == expected_head, (
            f"alembic_version reports {row[0]!r}, "
            f"script directory head is {expected_head!r}"
        )
