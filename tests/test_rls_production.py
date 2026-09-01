"""Cross-tenant isolation under RLS — real PostgreSQL.

These tests prove that even if application code forgets ``WHERE
tenant_id = X``, RLS still hides the other tenant's rows. They run
against a disposable real PostgreSQL instance configured explicitly by
``CYRENZA_TEST_DB_URL``. The test never guesses a developer database.

Skipped in the default unit-test job. Runs in the dedicated
``rls-integration`` CI job that boots a Postgres 15 service container.
"""

from __future__ import annotations

import os

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

pytestmark = pytest.mark.real_db


def _test_db_url() -> str:
    url = os.environ.get("CYRENZA_TEST_DB_URL", "").strip()
    if not url:
        pytest.skip(
            "real_db tests require an explicit disposable CYRENZA_TEST_DB_URL"
        )
    if "postgresql" not in url:
        pytest.skip("real_db tests require PostgreSQL; got " + url)
    return url


TENANT_A = "tenant-aaaa"
TENANT_B = "tenant-bbbb"


@pytest_asyncio.fixture
async def real_db():
    """Yields ``(engine, session_factory)`` against a real Postgres instance.

    Drops + recreates schema, applies RLS policies, registers the per-checkout
    tenant-context hook, seeds two tenants with data in representative tables,
    and disposes the engine on teardown.
    """
    from cyrenza.db import (
        Base,
        _register_rls_hooks,
        clear_current_tenant,
    )
    from cyrenza.models import (
        ConversationRow,
        MemoryRow,
        MessageRow,
        TenantRow,
        UserRow,
        VaultFileRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )
    from cyrenza.security.rls import apply_rls_policies

    url = _test_db_url()
    owner_engine = create_async_engine(url, pool_pre_ping=True)
    engine = None

    try:
        import subprocess
        import sys
        from pathlib import Path

        try:
            async with owner_engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
                await conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        except OSError as exc:
            pytest.skip(f"PostgreSQL unreachable at {url}: {exc}")

        # Phase 1.3: build the schema with `alembic upgrade head` (the prod DDL
        # path) instead of create_all, so cross-tenant RLS is validated against
        # the SAME schema production actually runs — not create_all's idealized
        # one. Subprocess so env.py reads the overridden DATABASE_URL fresh
        # (sidesteps the get_settings() lru_cache hazard).
        _repo_root = Path(__file__).resolve().parent.parent
        _result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env={
                **os.environ,
                "DATABASE_URL": url,
                "MIGRATION_DATABASE_URL": url,
            },
            cwd=str(_repo_root),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if _result.returncode != 0:
            pytest.fail(
                "alembic upgrade head failed in real_db fixture:\n"
                f"stdout:\n{_result.stdout}\n\nstderr:\n{_result.stderr}"
            )

        await apply_rls_policies(owner_engine)

        async with owner_engine.begin() as conn:
            await conn.execute(text(
                "DO $$ BEGIN "
                "IF NOT EXISTS (SELECT 1 FROM pg_roles "
                "WHERE rolname = 'cyrenza_test_app') THEN "
                "CREATE ROLE cyrenza_test_app LOGIN PASSWORD 'cyrenza_test'; "
                "END IF; END $$"
            ))
            await conn.execute(text(
                "GRANT USAGE ON SCHEMA public TO cyrenza_test_app"
            ))
            await conn.execute(text(
                "GRANT SELECT, INSERT, UPDATE, DELETE "
                "ON ALL TABLES IN SCHEMA public TO cyrenza_test_app"
            ))
            await conn.execute(text(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                "TO cyrenza_test_app"
            ))
            await conn.execute(text(
                "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles "
                "WHERE rolname = 'cyrenza_worker') THEN "
                "CREATE ROLE cyrenza_worker LOGIN; END IF; END $$"
            ))
            await conn.execute(text(
                "ALTER ROLE cyrenza_worker PASSWORD 'cyrenza_worker_test'"
            ))
            await conn.execute(text(
                "GRANT USAGE ON SCHEMA public TO cyrenza_worker"
            ))
            await conn.execute(text(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                "IN SCHEMA public TO cyrenza_worker"
            ))
            await conn.execute(text(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                "TO cyrenza_worker"
            ))

        app_url = make_url(url).set(
            username="cyrenza_test_app",
            password="cyrenza_test",
        ).render_as_string(hide_password=False)
        engine = create_async_engine(app_url, pool_pre_ping=True)
        _register_rls_hooks(engine)

        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        worker_url = make_url(url).set(
            username="cyrenza_worker",
            password="cyrenza_worker_test",
        ).render_as_string(hide_password=False)
        worker_engine = create_async_engine(worker_url, pool_pre_ping=True)
        worker_factory = async_sessionmaker(worker_engine, expire_on_commit=False)

        async with worker_factory() as session:
            async with session.begin():
                for tid in (TENANT_A, TENANT_B):
                    session.add(TenantRow(id=tid, name=tid, slug=tid, plan="enterprise"))
                    # Flush between parent and child rows so FKs (tenants.id,
                    # users.id, workspaces.id) resolve before the dependent
                    # inserts hit the wire.
                    await session.flush()
                    session.add(UserRow(
                        id=f"user-{tid}", tenant_id=tid,
                        email=f"u@{tid}.example", username=f"u-{tid}",
                        password_hash="x", role="owner", status="active",
                        email_verified=True,
                    ))
                    await session.flush()
                    session.add(WorkspaceRow(
                        id=f"ws-{tid}", tenant_id=tid, name="ws", slug="ws",
                        owner_id=f"user-{tid}", is_personal=True,
                    ))
                    await session.flush()
                    session.add(WorkspaceMemberRow(
                        id=f"wm-{tid}", tenant_id=tid,
                        workspace_id=f"ws-{tid}", user_id=f"user-{tid}",
                        role="owner",
                    ))
                    session.add(ConversationRow(
                        id=f"conv-{tid}", tenant_id=tid, user_id=f"user-{tid}",
                        workspace_id=f"ws-{tid}", title=f"conv {tid}",
                    ))
                    session.add(MessageRow(
                        id=f"msg-{tid}", tenant_id=tid,
                        conversation_id=f"conv-{tid}", role="user",
                        content=f"hello from {tid}", sequence=0,
                    ))
                    await session.flush()
                    session.add(VaultFileRow(
                        id=f"vf-{tid}", tenant_id=tid,
                        workspace_id=f"ws-{tid}", owner_id=f"user-{tid}",
                        filename=f"f-{tid}.txt",
                        storage_path=f"/{tid}/f.txt",
                        document_type="text", size_bytes=10, status="ready",
                    ))
                    session.add(MemoryRow(
                        id=f"mem-{tid}", tenant_id=tid,
                        user_id=f"user-{tid}", workspace_id=f"ws-{tid}",
                        content=f"memory for {tid}", memory_type="fact",
                        importance=0.5, entities=[],
                    ))

        yield engine, session_factory

    finally:
        clear_current_tenant()
        if engine is not None:
            await engine.dispose()
        if "worker_engine" in locals():
            await worker_engine.dispose()
        await owner_engine.dispose()


async def _query_count(session, model) -> int:
    result = await session.execute(select(model))
    return len(result.scalars().all())


async def _query_ids(session, model) -> list[str]:
    result = await session.execute(select(model))
    return sorted(row.id for row in result.scalars().all())


@pytest.mark.asyncio
async def test_select_returns_only_active_tenant_rows(real_db):
    """The classic 'forgot the WHERE clause' attack — verify RLS catches it."""
    from cyrenza.db import set_current_tenant
    from cyrenza.models import (
        ConversationRow,
        MemoryRow,
        MessageRow,
        TenantRow,
        VaultFileRow,
        WorkspaceMemberRow,
    )

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        for model in (
            TenantRow, WorkspaceMemberRow, ConversationRow, MessageRow,
            MemoryRow, VaultFileRow,
        ):
            ids = await _query_ids(session, model)
            assert len(ids) == 1, f"{model.__name__}: leaked rows {ids}"
            assert ids[0].endswith(TENANT_A), f"{model.__name__}: wrong row {ids}"

    set_current_tenant(TENANT_B)
    async with session_factory() as session:
        for model in (
            TenantRow, WorkspaceMemberRow, ConversationRow, MessageRow,
            MemoryRow, VaultFileRow,
        ):
            ids = await _query_ids(session, model)
            assert len(ids) == 1
            assert ids[0].endswith(TENANT_B)


@pytest.mark.asyncio
async def test_insert_with_other_tenants_id_fails(real_db):
    """Tenant A authenticated cannot insert a row claiming to belong to tenant B."""
    from cyrenza.db import set_current_tenant
    from cyrenza.models import MemoryRow

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        async with session.begin():
            session.add(MemoryRow(
                id="mem-attack", tenant_id=TENANT_B,  # B, not A
                user_id=f"user-{TENANT_A}", workspace_id=f"ws-{TENANT_A}",
                content="cross-tenant write attempt",
                memory_type="fact", importance=0.5, entities=[],
            ))
            with pytest.raises(DBAPIError):
                # WITH CHECK fails on commit (or earlier on flush)
                await session.flush()


@pytest.mark.asyncio
async def test_update_cannot_touch_other_tenant_rows(real_db):
    """Tenant A cannot update tenant B's rows even with explicit ID."""
    from cyrenza.db import set_current_tenant
    from cyrenza.models import MemoryRow

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        async with session.begin():
            # Direct UPDATE bypassing the ORM — most pessimistic test.
            result = await session.execute(text(
                "UPDATE memories SET content = 'hacked' WHERE id = :id"
            ), {"id": f"mem-{TENANT_B}"})
            # RLS makes the row invisible — UPDATE matches zero rows.
            assert result.rowcount == 0

    # Confirm tenant B's row is unchanged when read with B's context.
    set_current_tenant(TENANT_B)
    async with session_factory() as session:
        row = await session.get(MemoryRow, f"mem-{TENANT_B}")
        assert row is not None
        assert row.content == f"memory for {TENANT_B}"


@pytest.mark.asyncio
async def test_delete_cannot_touch_other_tenant_rows(real_db):
    """Same for DELETE — RLS makes other tenant's rows invisible to the predicate."""
    from cyrenza.db import set_current_tenant
    from cyrenza.models import MemoryRow

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(text(
                "DELETE FROM memories WHERE id = :id"
            ), {"id": f"mem-{TENANT_B}"})
            assert result.rowcount == 0

    set_current_tenant(TENANT_B)
    async with session_factory() as session:
        row = await session.get(MemoryRow, f"mem-{TENANT_B}")
        assert row is not None


@pytest.mark.asyncio
async def test_no_tenant_context_returns_zero_rows(real_db):
    """Without a tenant context set, RLS hides everything."""
    from cyrenza.db import clear_current_tenant
    from cyrenza.models import MemoryRow, TenantRow, WorkspaceMemberRow

    _engine, session_factory = real_db
    clear_current_tenant()

    async with session_factory() as session:
        for model in (TenantRow, WorkspaceMemberRow, MemoryRow):
            ids = await _query_ids(session, model)
            assert ids == [], f"{model.__name__} leaked with no tenant context"


@pytest.mark.asyncio
async def test_application_settable_guc_cannot_bypass_rls(real_db):
    """A custom setting controlled by application SQL grants no access."""
    from cyrenza.db import clear_current_tenant
    from cyrenza.models import MemoryRow

    _engine, session_factory = real_db
    clear_current_tenant()

    async with session_factory() as session:
        async with session.begin():
            await session.execute(text("SET LOCAL app.untrusted_flag = 'true'"))
            ids = await _query_ids(session, MemoryRow)
            assert ids == []


@pytest.mark.asyncio
async def test_join_does_not_leak_across_tenants(real_db):
    """A JOIN through workspace_id (no tenant_id on join column) still respects
    per-table RLS on each side."""
    from cyrenza.db import set_current_tenant

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        # workspaces RLS should hide tenant B's workspace; the join then has
        # nothing to match against tenant B's conversations either.
        result = await session.execute(text(
            "SELECT c.id FROM conversations c "
            "JOIN workspaces w ON c.workspace_id = w.id"
        ))
        rows = [r[0] for r in result]
        assert len(rows) == 1
        assert rows[0].endswith(TENANT_A)


@pytest.mark.asyncio
async def test_guc_is_visible_inside_application_transaction(real_db):
    """Targeted regression for the begin-event RLS hook.

    Pre-fix the hook ran on ``checkout`` with ``set_config(..., true)``. asyncpg
    runs ``cursor.execute`` outside any explicit transaction, so the LOCAL GUC
    landed in an autocommit micro-txn and was discarded before the application
    transaction even started. ``current_setting('app.current_tenant_id', true)``
    then returned '' inside the real query, so RLS predicates silently failed
    open or denied everything depending on policy shape.

    The fix moves the listener to ``begin`` so the GUC is set inside the real
    transaction. This test proves that — and that the binding survives across
    multiple statements in the same transaction, which is the actual contract
    every RLS predicate depends on.
    """
    from cyrenza.db import set_current_tenant

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        async with session.begin():
            for _ in range(3):
                result = await session.execute(text(
                    "SELECT current_setting('app.current_tenant_id', true)"
                ))
                assert result.scalar() == TENANT_A, (
                    "GUC must be visible to every statement in the txn — "
                    "this is the contract RLS USING clauses depend on"
                )


@pytest.mark.asyncio
async def test_postgres_work_authority_fails_closed_for_multi_deal_walls(real_db):
    """The production PostgreSQL path must authorize an exact Vault version
    from every Deal relationship before Work or any derived representation is
    returned."""
    from cyrenza.cre.work_authority import (
        WorkEvidenceAccessError,
        create_work,
        get_authorized_work,
    )
    from cyrenza.db import set_current_tenant
    from cyrenza.models import DealDocumentRow, DealRow, WallRow

    _engine, session_factory = real_db
    user_id = f"user-{TENANT_A}"
    workspace_id = f"ws-{TENANT_A}"
    file_id = f"vf-{TENANT_A}"
    visible_deal_id = "pg-wall-visible-deal"
    hidden_deal_id = "pg-wall-hidden-deal"

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        async with session.begin():
            session.add_all([
                DealRow(
                    id=visible_deal_id,
                    tenant_id=TENANT_A,
                    workspace_id=workspace_id,
                    name="Visible acquisition",
                    deal_type="acquisition",
                    stage="underwriting",
                    status="active",
                    currency="USD",
                    created_by_user_id=user_id,
                ),
                DealRow(
                    id=hidden_deal_id,
                    tenant_id=TENANT_A,
                    workspace_id=workspace_id,
                    name="Restricted acquisition",
                    deal_type="acquisition",
                    stage="underwriting",
                    status="active",
                    currency="USD",
                    created_by_user_id=user_id,
                ),
                WallRow(
                    tenant_id=TENANT_A,
                    name="PostgreSQL Work wall",
                    entity_type="deal",
                    side_a_user_ids=[user_id],
                    side_a_entity_ids=[visible_deal_id],
                    side_b_user_ids=["restricted-team-user"],
                    side_b_entity_ids=[hidden_deal_id],
                    active=True,
                ),
            ])
            # Persist protected Deals before their relationship rows. The
            # frozen PostgreSQL baseline enforces this foreign key even when
            # the ORM unit-of-work contains only scalar IDs and no relationship
            # attributes from which to infer insert ordering.
            await session.flush()
            session.add(DealDocumentRow(
                tenant_id=TENANT_A,
                workspace_id=workspace_id,
                deal_id=visible_deal_id,
                vault_file_id=file_id,
                document_kind="other",
                linked_by_user_id=user_id,
            ))
            await session.flush()
            work = await create_work(
                session,
                tenant_id=TENANT_A,
                workspace_id=workspace_id,
                user_id=user_id,
                assignment_type="structured_evidence_review",
                title="Permissioned evidence review",
                purpose="Establish the material terms from admitted evidence.",
                subjects=[{
                    "subject_type": "document",
                    "subject_id": file_id,
                    "role": "primary",
                }],
                expected_outputs=["source-connected review"],
                responsibility_manifest={
                    "cyrenza_produces": ["reviewable work"],
                    "client_provides": ["complete evidence"],
                    "client_retains": ["professional judgment"],
                },
                evidence=[{"vault_file_id": file_id, "role": "primary"}],
            )
            work_id = str(work.id)
            session.add(DealDocumentRow(
                tenant_id=TENANT_A,
                workspace_id=workspace_id,
                deal_id=hidden_deal_id,
                vault_file_id=file_id,
                document_kind="other",
                linked_by_user_id=user_id,
            ))
            await session.flush()

            with pytest.raises(WorkEvidenceAccessError):
                await get_authorized_work(
                    session,
                    work_id=work_id,
                    tenant_id=TENANT_A,
                    user_id=user_id,
                    caller_role="owner",
                )
