"""Retention deletes old mutable activity and preserves immutable content."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# Module-level model imports so Base.metadata.create_all sees them.
from cyrenza.models import ActivityLogRow  # noqa: F401
from cyrenza.scheduler.runner import _purge_activity_logs


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    from cyrenza.db import Base
    db_path = tmp_path / "activity_log_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


def _row(*, age_days: int, immutable: bool, action: str = "x") -> ActivityLogRow:
    created = datetime.now(UTC) - timedelta(days=age_days)
    return ActivityLogRow(
        id=str(uuid.uuid4()),
        tenant_id="t1",
        actor_id="u1",
        action=action,
        immutable=immutable,
        created_at=created,
    )


@pytest.mark.asyncio
async def test_purge_deletes_old_non_immutable_keeps_recent(isolated_db):
    isolated_db.add(_row(age_days=400, immutable=False, action="old_op"))
    isolated_db.add(_row(age_days=10, immutable=False, action="recent_op"))
    await isolated_db.commit()

    class _Settings:
        activity_log_retention_days = 365
    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        await _purge_activity_logs(isolated_db)
    await isolated_db.commit()

    rows = (await isolated_db.execute(select(ActivityLogRow))).scalars().all()
    actions = sorted(r.action for r in rows)
    assert actions == ["recent_op"], (
        f"Old non-immutable row should be deleted; recent kept. Got: {actions}"
    )


@pytest.mark.asyncio
async def test_purge_archives_immutable_in_place_idempotently(isolated_db):
    isolated_db.add(_row(age_days=400, immutable=True, action="old_immutable"))
    isolated_db.add(_row(age_days=10, immutable=True, action="recent_immutable"))
    await isolated_db.commit()

    class _Settings:
        activity_log_retention_days = 365
    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        await _purge_activity_logs(isolated_db)
    await isolated_db.commit()

    rows = (await isolated_db.execute(select(ActivityLogRow))).scalars().all()
    actions = sorted(r.action for r in rows)
    assert actions == ["old_immutable", "recent_immutable"], (
        f"Immutable rows must not be deleted. Got: {actions}"
    )
    old = next(row for row in rows if row.action == "old_immutable")
    recent = next(row for row in rows if row.action == "recent_immutable")
    await isolated_db.refresh(old)
    assert old.archived_at is not None and recent.archived_at is None
    archived_at, created_at = old.archived_at, old.created_at
    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        await _purge_activity_logs(isolated_db)
    await isolated_db.commit()
    await isolated_db.refresh(old)
    assert (old.archived_at, old.created_at) == (archived_at, created_at)


@pytest.mark.asyncio
async def test_purge_zero_retention_disables_sweep(isolated_db):
    isolated_db.add(_row(age_days=400, immutable=False, action="should_survive"))
    await isolated_db.commit()

    class _Settings:
        activity_log_retention_days = 0
    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        await _purge_activity_logs(isolated_db)
    await isolated_db.commit()

    count = len((await isolated_db.execute(select(ActivityLogRow))).scalars().all())
    assert count == 1, "retention=0 must disable the sweep"
