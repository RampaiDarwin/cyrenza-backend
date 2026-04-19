"""PR5.F1 — daily ActivityLogRow retention sweep.

Two regressions:
  * Non-immutable rows older than ``activity_log_retention_days`` are
    deleted from ``activity_log``.
  * ``immutable=true`` rows older than the cutoff are removed from
    ``activity_log`` (and on PG would be moved to
    ``activity_log_archive``; in this in-memory SQLite test the
    archive table doesn't exist, so the helper logs that and skips
    the archive insert — what matters is that the immutable row
    gets DELETEd from the live table along with the rest).
  * Rows newer than the cutoff are untouched regardless of immutability.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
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
    created = datetime.now(timezone.utc) - timedelta(days=age_days)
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
async def test_purge_preserves_immutable_when_archive_table_missing(isolated_db):
    """Fail-safe: on a backend without the activity_log_archive table
    (e.g. this in-memory SQLite test) the archive INSERT raises and
    we abort the immutable-delete step. Better to keep an old
    immutable row than to lose the GDPR / compliance audit trail.

    On production Postgres with migration 050 applied, the archive
    INSERT succeeds and the live row is then deleted — covered by
    the @real_db integration suite."""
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
        "Immutable rows must NOT be deleted when the archive table "
        f"is missing. Got: {actions}"
    )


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
