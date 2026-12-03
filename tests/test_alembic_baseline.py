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
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import create_async_engine

pytestmark = pytest.mark.real_db


_REPO_ROOT = Path(__file__).resolve().parent.parent
_RETAINED_TABLES = {"firm_knowledge_ingest_queue", "routing_decisions"}


def _test_db_url() -> str:
    url = os.environ.get("CYRENZA_TEST_DB_URL", "").strip()
    if not url:
        pytest.skip(
            "real_db tests require an explicit disposable CYRENZA_TEST_DB_URL"
        )
    target = make_url(url)
    if target.get_backend_name() != "postgresql":
        pytest.fail("Schema reset requires an explicit disposable PostgreSQL URL")
    if "test" not in (target.database or "").replace("-", "_").split("_"):
        pytest.fail("Schema reset requires a disposable database named with a test segment")
    return url


@pytest_asyncio.fixture
async def alembic_applied_engine():
    """Drop everything, run alembic upgrade head, yield the engine."""
    url = _test_db_url()
    engine = create_async_engine(url, pool_pre_ping=True)

    try:
        try:
            async with engine.begin() as conn:
                # Reset the complete disposable schema. Removing only current
                # ORM tables leaves deliberately retired tables behind and
                # makes the baseline test measure yesterday's schema.
                await conn.execute(text("DROP SCHEMA public CASCADE"))
                await conn.execute(text("CREATE SCHEMA public"))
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
    """Require ORM coverage except for the frozen baseline's retired records."""
    async with alembic_applied_engine.connect() as conn:
        def _inspect_tables(sync_conn):
            insp = inspect(sync_conn)
            return set(insp.get_table_names())
        db_tables = await conn.run_sync(_inspect_tables)
        retained = await conn.execute(text("""
            SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
                   p.permissive, p.cmd, p.qual, p.with_check
            FROM pg_class AS c
            JOIN pg_namespace AS n ON n.oid = c.relnamespace
            JOIN pg_policies AS p ON p.schemaname = n.nspname
                AND p.tablename = c.relname AND p.policyname = c.relname || '_retired'
            WHERE n.nspname = current_schema() AND c.relname = ANY(:tables)
        """), {"tables": sorted(_RETAINED_TABLES)})
        assert set(retained.tuples().all()) == {
            (name, True, True, "RESTRICTIVE", "ALL", "false", "false")
            for name in _RETAINED_TABLES
        }

    metadata_tables = _metadata_tables()
    extras = db_tables - metadata_tables - {"alembic_version"} - _RETAINED_TABLES
    assert not extras, (
        f"Alembic created unrecognized tables with no matching model: {sorted(extras)}."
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


@pytest.mark.asyncio
async def test_work_history_is_physically_append_only(alembic_applied_engine):
    """Even a privileged connection cannot rewrite reviewed Work history."""
    from datetime import UTC, datetime

    from sqlalchemy import delete, insert, select, update
    from sqlalchemy.exc import DBAPIError

    from cyrenza.models import (
        ProfessionalWorkAcceptanceRow,
        ProfessionalWorkRevisionRow,
        ProfessionalWorkRow,
        TenantRow,
        UserRow,
        WorkspaceRow,
    )

    tenant_id, user_id, workspace_id, work_id = (
        "history-tenant", "history-user", "history-workspace", "history-work",
    )
    async with alembic_applied_engine.begin() as connection:
        await connection.execute(insert(TenantRow).values(id=tenant_id, name="History", slug="history"))
        await connection.execute(insert(UserRow).values(
            id=user_id, tenant_id=tenant_id, email="history@cyrenza.test", role="owner", status="active",
        ))
        await connection.execute(insert(WorkspaceRow).values(
            id=workspace_id, tenant_id=tenant_id, name="History", slug="history", owner_id=user_id,
        ))
        await connection.execute(insert(ProfessionalWorkRow).values(
            id=work_id, tenant_id=tenant_id, workspace_id=workspace_id,
            assignment_type="lease_review", title="Lease review", purpose="Review effective lease terms",
            created_by_user_id=user_id,
        ))
        await connection.execute(insert(ProfessionalWorkRevisionRow).values(
            id="history-revision", tenant_id=tenant_id, workspace_id=workspace_id,
            professional_work_id=work_id, version=1, snapshot={"production_basis": {"exact": True}},
            change_type="submitted", change_summary="Exact production submitted", changed_by_user_id=user_id,
        ))
        await connection.execute(insert(ProfessionalWorkAcceptanceRow).values(
            id="history-acceptance", tenant_id=tenant_id, workspace_id=workspace_id,
            professional_work_id=work_id, work_revision_id="history-revision", work_version=1,
            decision="accepted", note="Reviewed", reviewed_by_user_id=user_id,
            reviewer_role="Client professional", authority_source="Authenticated review", decided_at=datetime.now(UTC),
        ))
    for model, identifier, changes in (
        (ProfessionalWorkRevisionRow, "history-revision", {"snapshot": {"rewritten": True}}),
        (ProfessionalWorkAcceptanceRow, "history-acceptance", {"note": "Rewritten"}),
    ):
        for statement in (update(model).where(model.id == identifier).values(**changes),
                          delete(model).where(model.id == identifier)):
            with pytest.raises(DBAPIError, match="append-only"):
                async with alembic_applied_engine.begin() as connection:
                    await connection.execute(statement)
        async with alembic_applied_engine.connect() as connection:
            assert await connection.scalar(select(model.id).where(model.id == identifier)) == identifier


@pytest.mark.asyncio
async def test_native_production_owner_scope_and_deal_retention(alembic_applied_engine):
    """PostgreSQL enforces Work ownership when application checks are bypassed."""
    from datetime import date

    from sqlalchemy import delete, insert, select
    from sqlalchemy.exc import IntegrityError

    from cyrenza import models

    tenant, user, workspace, work, deal = "storage-t", "storage-u", "storage-w", "storage-work", "storage-deal"
    common = {"tenant_id": tenant, "workspace_id": workspace, "professional_work_id": work,
              "deal_id": deal, "created_by_user_id": user}
    parents = [
        (models.TabularTableRow, "storage-table", {"title": "Lease comparison", "owner_user_id": user, "row_subject_type": "document"}),
        (models.DealUnderwritingRunRow, "storage-analysis", {}),
        (models.DealValuationRunRow, "storage-value", {"valuation_date": date(2026, 8, 28), "currency": "USD", "input_hash": "a" * 64}),
        (models.DealDiligenceIssueRow, "storage-finding", {"title": "Lease conflict", "description": "Resolve evidence", "category": "lease", "severity": "high"}),
        (models.DealProductionDeliverableRow, "storage-output", {"title": "Lease review", "deliverable_type": "lease_abstract"}),
    ]
    async with alembic_applied_engine.begin() as connection:
        await connection.execute(insert(models.TenantRow).values(id=tenant, name="Storage", slug=tenant))
        await connection.execute(insert(models.UserRow).values(id=user, tenant_id=tenant, email="storage@cyrenza.test"))
        for identifier in (workspace, "storage-other-workspace"):
            await connection.execute(insert(models.WorkspaceRow).values(id=identifier, tenant_id=tenant, owner_id=user, name=identifier, slug=identifier))
        await connection.execute(insert(models.DealRow).values(id=deal, tenant_id=tenant, workspace_id=workspace, name="Optional context", deal_type="acquisition"))
        await connection.execute(insert(models.ProfessionalWorkRow).values(id=work, tenant_id=tenant, workspace_id=workspace,
            deal_context_id=deal, assignment_type="lease_review", title="Lease review", purpose="Establish effective lease terms", created_by_user_id=user))
        for model, identifier, values in parents:
            await connection.execute(insert(model).values(id=identifier, **common, **values))
        await connection.execute(insert(models.TabularColumnRow).values(id="storage-column", **{k: v for k, v in common.items() if k != "professional_work_id"},
            tabular_id="storage-table", key="rent", label="Rent", position=0, mode="extraction", data_type="money"))
        await connection.execute(delete(models.DealRow).where(models.DealRow.id == deal))
    async with alembic_applied_engine.connect() as connection:
        for model, identifier, _ in parents:
            stored = (await connection.execute(select(model.professional_work_id, model.deal_id).where(model.id == identifier))).one()
            assert tuple(stored) == (work, None)
        assert await connection.scalar(select(models.TabularColumnRow.id).where(models.TabularColumnRow.id == "storage-column")) == "storage-column"
    with pytest.raises(IntegrityError):
        async with alembic_applied_engine.begin() as connection:
            await connection.execute(delete(models.ProfessionalWorkRow).where(models.ProfessionalWorkRow.id == work))
    for model, _, values in parents:
        with pytest.raises(IntegrityError):
            async with alembic_applied_engine.begin() as connection:
                await connection.execute(insert(model).values(**{**common, "workspace_id": "storage-other-workspace", "deal_id": None}, **values))
