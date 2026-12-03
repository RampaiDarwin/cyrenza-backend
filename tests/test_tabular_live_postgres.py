"""Real PostgreSQL commits drive live table views; no timed table polling."""

import asyncio
from contextlib import aclosing
from types import SimpleNamespace

import pytest
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from cyrenza.cre.tabular_live import TabularNotifications, table_change_frames
from cyrenza.models import (
    Base,
    TabularCellRow,
    TabularColumnRow,
    TabularSubjectRow,
    TabularTableRow,
    UserRow,
    WorkspaceRow,
)
from tests.production_ownership import own_production
from tests.test_stream_execution_postgres import isolated_stream_database  # noqa: F401

pytestmark = pytest.mark.real_db


@pytest.fixture
async def live_table(isolated_stream_database):  # noqa: F811
    factory, admin, tenant, worker_url = isolated_stream_database
    user, workspace, table, subject, column, cell = [f"{prefix}-{tenant}" for prefix in ("u", "w", "t", "s", "c", "v")]
    async with async_sessionmaker(admin, expire_on_commit=False)() as db:
        db.add(UserRow(id=user, tenant_id=tenant, email=f"{user}@example.test", role="user", status="active"))
        await db.flush()
        db.add(WorkspaceRow(id=workspace, tenant_id=tenant, owner_id=user, name="Private", slug=workspace, is_personal=True))
        await db.flush()
        common = {"tenant_id": tenant, "workspace_id": workspace}
        review = TabularTableRow(id=table, **common, title="Controlled table", owner_user_id=user,
            row_subject_type="loan_proposal", created_by_user_id=user)
        own_production(db, review)
        db.add(review)
        await db.flush()
        db.add_all([
            TabularSubjectRow(id=subject, **common, tabular_id=table, label="Proposal", record_key="proposal", subject_type="loan_proposal", created_by_user_id=user),
            TabularColumnRow(id=column, **common, tabular_id=table, key="cost", label="Cost", mode="manual", data_type="money", created_by_user_id=user),
        ])
        await db.flush()
        db.add(TabularCellRow(id=cell, **common, tabular_id=table, row_id=subject, column_id=column, value=135000, execution_status="completed"))
        await db.commit()
    hub = TabularNotifications(worker_url)
    try:
        yield factory, tenant, table, cell, hub
    finally:
        await hub.close()
        async with admin.begin() as db:
            await db.execute(text("SET LOCAL session_replication_role = replica"))
            for model in reversed(Base.metadata.sorted_tables):
                if "tenant_id" in model.c:
                    await db.execute(model.delete().where(model.c.tenant_id == tenant))


@pytest.mark.asyncio
async def test_commit_notifies_immediately_but_uncommitted_and_rollback_do_not(live_table):
    factory, tenant, table, cell, hub = live_table
    async with hub.subscribe(tenant, table) as (_, changed), hub.subscribe("different-firm", table) as (_, other):
        async with factory() as db:
            await db.execute(update(TabularCellRow).where(TabularCellRow.id == cell).values(value=122500))
            await asyncio.sleep(0.05)
            assert not changed.is_set()
            await db.rollback()
            await asyncio.sleep(0.05)
            assert not changed.is_set()
            await db.execute(update(TabularCellRow).where(TabularCellRow.id == cell).values(value=122500))
            await db.commit()
            await asyncio.wait_for(changed.wait(), 2)
            assert not other.is_set()
        async with factory() as db:
            assert (await db.get(TabularCellRow, cell)).value == 122500


@pytest.mark.asyncio
async def test_source_invalidation_and_reconnect_use_latest_committed_grid(live_table):
    factory, tenant, table, cell, hub = live_table
    async with aclosing(table_change_frames(hub, tenant_id=tenant, tabular_id=table)) as frames:
        assert b"tabular_changed" in await anext(frames)
        async with factory() as db:
            await db.execute(update(TabularCellRow).where(TabularCellRow.id == cell).values(is_stale=True))
            await db.commit()
        notice = await asyncio.wait_for(anext(frames), 2)
        assert b"tabular_changed" in notice
        assert b"135000" not in notice and b"run_id" not in notice
    # Changes while disconnected are recovered from SQL, not a transient log.
    async with factory() as db:
        await db.execute(update(TabularCellRow).where(TabularCellRow.id == cell).values(value=122500, is_stale=False))
        await db.commit()
    async with aclosing(table_change_frames(hub, tenant_id=tenant, tabular_id=table)) as reopened:
        assert b"tabular_changed" in await anext(reopened)
        async with factory() as db:
            row = await db.get(TabularCellRow, cell)
            assert row.value == 122500 and not row.is_stale


@pytest.mark.asyncio
async def test_real_subscription_stops_on_revocation_before_emitting_change(live_table):
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.routers.cre_tabular import live_tabular_updates

    factory, tenant, table, cell, hub = live_table
    app = SimpleNamespace(state=SimpleNamespace(tabular_notifications=hub, session_factory_test=factory))
    async with factory() as db:
        response = await live_tabular_updates(table, SimpleNamespace(app=app),
            AuthContext(tenant_id=tenant, user_id=f"u-{tenant}", role="user"), db)
    async with aclosing(response.generator) as frames:
        assert b"tabular_changed" in await anext(frames)
        async with factory() as db:
            await db.execute(update(UserRow).where(UserRow.id == f"u-{tenant}").values(status="suspended"))
            await db.execute(update(TabularCellRow).where(TabularCellRow.id == cell).values(value=999999))
            await db.commit()
        revoked = await asyncio.wait_for(anext(frames), 2)
        assert b"ACCESS_REVOKED" in revoked and b"tabular_changed" not in revoked
        with pytest.raises(StopAsyncIteration):
            await anext(frames)
