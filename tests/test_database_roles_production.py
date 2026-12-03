"""Live PostgreSQL acceptance for Cyrenza's dedicated database identities."""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

pytestmark = pytest.mark.real_db


def _url(variable: str) -> str:
    value = os.environ.get(variable, "")
    if "postgresql" not in value:
        pytest.skip(f"{variable} is required for dedicated-role validation")
    return value


async def _bind(session, tenant_id: str) -> None:
    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
        {"tenant_id": tenant_id},
    )


@pytest.mark.asyncio
async def test_dedicated_database_roles_enforce_responsibilities(monkeypatch) -> None:
    from datetime import UTC, datetime, timedelta

    from cyrenza.models import (
        PendingIngestionRow,
        StreamingMessageSnapshotRow,
        TenantRow,
        UserRow,
        VaultFileRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    urls = {
        name: _url(f"CYRENZA_{name.upper()}_TEST_DB_URL")
        for name in ("runtime", "identity", "worker", "platform")
    }
    engines = {
        name: create_async_engine(url, pool_pre_ping=True)
        for name, url in urls.items()
    }
    factories = {
        name: async_sessionmaker(engine, expire_on_commit=False)
        for name, engine in engines.items()
    }
    suffix = uuid.uuid4().hex[:10]
    tenant_a = f"role-a-{suffix}"
    tenant_b = f"role-b-{suffix}"

    try:
        async with factories["platform"]() as session:
            for tenant_id in (tenant_a, tenant_b):
                user_id = f"user-{tenant_id}"
                workspace_id = f"ws-{tenant_id}"
                session.add(TenantRow(
                    id=tenant_id,
                    name=tenant_id,
                    slug=tenant_id,
                    auth0_org_id=f"org-{tenant_id}",
                ))
                await session.flush()
                session.add(UserRow(
                    id=user_id,
                    tenant_id=tenant_id,
                    email=f"owner@{tenant_id}.test",
                    role="owner",
                    status="active",
                ))
                await session.flush()
                session.add(WorkspaceRow(
                    id=workspace_id,
                    tenant_id=tenant_id,
                    name="Firm Workspace",
                    slug="firm",
                    owner_id=user_id,
                    is_personal=False,
                ))
                await session.flush()
            await session.commit()

        async with factories["worker"]() as session:
            assert not list((await session.scalars(select(WorkspaceRow.id))).all())
            for tenant_id in (tenant_a, tenant_b):
                await _bind(session, tenant_id)
                session.add(WorkspaceMemberRow(
                    id=f"member-{tenant_id}",
                    tenant_id=tenant_id,
                    workspace_id=f"ws-{tenant_id}",
                    user_id=f"user-{tenant_id}",
                    role="owner",
                ))
                session.add(VaultFileRow(id=f"file-{tenant_id}", tenant_id=tenant_id,
                    workspace_id=f"ws-{tenant_id}", owner_id=f"user-{tenant_id}",
                    filename="isolated.txt", storage_path="controlled", document_type="txt", size_bytes=1))
                await session.flush()
                session.add(PendingIngestionRow(id=f"job-{tenant_id}", tenant_id=tenant_id,
                    workspace_id=f"ws-{tenant_id}", file_id=f"file-{tenant_id}",
                    storage_path="controlled", filename="isolated.txt", document_type="txt", status="pending"))
                session.add(StreamingMessageSnapshotRow(stream_id=f"stream-{tenant_id}", tenant_id=tenant_id,
                    conversation_id=f"conv-{tenant_id}", message_id=f"msg-{tenant_id}", user_id=f"user-{tenant_id}",
                    status="streaming", content="Controlled partial result", updated_at=datetime.now(UTC)-timedelta(minutes=10)))
                await session.commit()
            await _bind(session, tenant_a)
            assert set((await session.scalars(select(VaultFileRow.id))).all()) == {f"file-{tenant_a}"}
            assert await session.get(VaultFileRow, f"file-{tenant_b}") is None
            with pytest.raises(DBAPIError):
                await session.execute(text("INSERT INTO vault_files (id,tenant_id,workspace_id,owner_id,filename,storage_path,document_type,size_bytes) VALUES (:id,:tenant,:workspace,:owner,'denied.txt','controlled','txt',1)"),
                    dict(id=f"denied-{suffix}", tenant=tenant_b, workspace=f"ws-{tenant_b}", owner=f"user-{tenant_b}"))
            await session.rollback()
            await _bind(session, tenant_a)
            denied_update = await session.execute(text("UPDATE vault_files SET filename='leaked' WHERE id=:id"), {"id": f"file-{tenant_b}"})
            assert denied_update.rowcount == 0
            denied_delete = await session.execute(text("DELETE FROM vault_files WHERE id=:id"), {"id": f"file-{tenant_b}"})
            assert denied_delete.rowcount == 0
            await session.commit()

        # The application worker session retains its chosen tenant after
        # commit, even when another task changes the ambient context.
        from cyrenza.db import TenantWorkerSession, clear_current_tenant, set_current_tenant
        pinned_factory = async_sessionmaker(engines["worker"], class_=TenantWorkerSession, expire_on_commit=False)
        clear_current_tenant()
        with pytest.raises(ValueError, match="tenant"):
            pinned_factory()
        set_current_tenant(tenant_a)
        async with pinned_factory() as session:
            assert set((await session.scalars(select(VaultFileRow.id))).all()) == {f"file-{tenant_a}"}
            await session.commit()
            set_current_tenant(tenant_b)
            assert set((await session.scalars(select(VaultFileRow.id))).all()) == {f"file-{tenant_a}"}
            from cyrenza.db import bind_tenant_to_session
            with pytest.raises(ValueError, match="cannot change tenant"):
                await bind_tenant_to_session(session, tenant_b)
            from cyrenza.vault.ingestion_task import _claim_ingestion
            assert await _claim_ingestion(session, pending_id=f"job-{tenant_b}", worker_id="wrong-firm") is None
            own = await _claim_ingestion(session, pending_id=f"job-{tenant_a}", worker_id="own-firm")
            assert own is not None and own.tenant_id == tenant_a
        clear_current_tenant()

        from cyrenza import db as database
        from cyrenza.pipeline.stream_persistence import recover_stale_stream_snapshots

        monkeypatch.setattr(database, "get_identity_session_factory", lambda: factories["identity"])
        monkeypatch.setattr(database, "get_worker_session_factory", lambda: pinned_factory)
        await database.run_tenant_maintenance(recover_stale_stream_snapshots)
        assert database.get_current_tenant() is None
        for tenant_id in (tenant_a, tenant_b):
            set_current_tenant(tenant_id)
            async with pinned_factory() as session:
                snapshots = list((await session.scalars(select(StreamingMessageSnapshotRow))).all())
                assert len(snapshots) == 1 and snapshots[0].status == "interrupted"
                assert snapshots[0].tenant_id == tenant_id
        clear_current_tenant()

        async with factories["runtime"]() as session:
            await _bind(session, tenant_a)
            tenant_ids = set((await session.execute(
                select(TenantRow.id)
            )).scalars())
            member_ids = set((await session.execute(
                select(WorkspaceMemberRow.id)
            )).scalars())
            assert tenant_ids == {tenant_a}
            assert member_ids == {f"member-{tenant_a}"}

        async with factories["identity"]() as session:
            # Organization discovery and credential lookup are cross-firm reads.
            visible_tenants = set((await session.execute(
                select(TenantRow.id).where(TenantRow.id.in_((tenant_a, tenant_b)))
            )).scalars())
            assert visible_tenants == {tenant_a, tenant_b}

            # Membership data remains hidden until identity establishes a firm.
            assert list((await session.execute(
                select(WorkspaceMemberRow.id)
            )).scalars()) == []
            await session.rollback()
            await _bind(session, tenant_a)
            assert set((await session.execute(
                select(WorkspaceMemberRow.id)
            )).scalars()) == {f"member-{tenant_a}"}

            with pytest.raises(DBAPIError):
                await session.execute(text("SELECT id FROM deals LIMIT 1"))
            await session.rollback()

        async with factories["platform"]() as session:
            platform_tenants = set((await session.execute(
                select(TenantRow.id).where(TenantRow.id.in_((tenant_a, tenant_b)))
            )).scalars())
            assert platform_tenants == {tenant_a, tenant_b}
    finally:
        try:
            async with factories["worker"]() as session:
                for tenant_id in (tenant_a, tenant_b):
                    await _bind(session, tenant_id)
                    for table in ("streaming_message_snapshots", "pending_ingestions", "vault_files", "workspace_members", "workspaces", "users", "tenants"):
                        await session.execute(text(
                            f"DELETE FROM {table} WHERE " + ("id" if table == "tenants" else "tenant_id") + " = :tenant"),
                            {"tenant": tenant_id})
                    await session.commit()
        finally:
            for engine in engines.values():
                await engine.dispose()
