"""A clean development firm remains accessible through local authentication."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest.mark.asyncio
async def test_dev_startup_adds_one_local_identity_and_personal_workspace(
    monkeypatch,
) -> None:
    from cyrenza import db
    from cyrenza.app import _seed_dev_user
    from cyrenza.db import Base
    from cyrenza.models import TenantRow, UserRow, WorkspaceRow

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db, "_session_factory", factory)

    async with factory() as session:
        session.add(TenantRow(
            id="dev-tenant",
            name="Cyrenza Development Firm",
            slug="cyrenza-development",
            plan="enterprise",
        ))
        await session.commit()

    await _seed_dev_user()
    await _seed_dev_user()

    async with factory() as session:
        user = await session.get(UserRow, "dev-user")
        assert user is not None
        assert user.email == "dev@cyrenza.com"
        assert user.identity_provider == "local"
        assert user.status == "active"
        personal = await session.scalar(select(WorkspaceRow).where(
            WorkspaceRow.tenant_id == "dev-tenant",
            WorkspaceRow.owner_id == "dev-user",
            WorkspaceRow.is_personal.is_(True),
        ))
        assert personal is not None
        assert (await session.scalar(select(func.count(WorkspaceRow.id)).where(
            WorkspaceRow.tenant_id == "dev-tenant",
            WorkspaceRow.owner_id == "dev-user",
            WorkspaceRow.is_personal.is_(True),
        ))) == 1

    await engine.dispose()
