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
async def test_dedicated_database_roles_enforce_responsibilities() -> None:
    from cyrenza.models import TenantRow, UserRow, WorkspaceMemberRow, WorkspaceRow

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
        async with factories["worker"]() as session:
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
                session.add(WorkspaceMemberRow(
                    id=f"member-{tenant_id}",
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    user_id=user_id,
                    role="owner",
                ))
            await session.commit()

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
                for table in (
                    "workspace_members", "workspaces", "users", "tenants",
                ):
                    await session.execute(text(
                        f"DELETE FROM {table} WHERE "
                        + ("id" if table == "tenants" else "tenant_id")
                        + " IN (:tenant_a, :tenant_b)"
                    ), {"tenant_a": tenant_a, "tenant_b": tenant_b})
                await session.commit()
        finally:
            for engine in engines.values():
                await engine.dispose()
