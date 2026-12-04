"""Capability 1 — daily MemoryRow retention sweep.

Three regressions:
  * Rows with ``expires_at`` in the past are deleted (explicit TTL).
  * Rows with no ``expires_at`` older than
    ``settings.memory_retention_days`` are deleted (default cap).
  * Rows newer than both cutoffs, or with ``expires_at`` still in
    the future, are preserved.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# Module-level model imports so Base.metadata.create_all sees them.
from cyrenza.models import MemoryRow  # noqa: F401
from cyrenza.scheduler.runner import _purge_expired_memories


@pytest.fixture(autouse=True)
def memory_vectors(monkeypatch):
    delete = AsyncMock(return_value=0)
    monkeypatch.setattr("cyrenza.rag.vector_store.get_vector_store", AsyncMock(return_value=SimpleNamespace(delete_memory=delete)))
    return delete


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    from cyrenza.db import Base
    db_path = tmp_path / "memory_retention_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


def _memory(
    *,
    age_days: int,
    expires_days: int | None,
    content: str,
) -> MemoryRow:
    now = datetime.now(UTC)
    expires_at = None
    if expires_days is not None:
        expires_at = now + timedelta(days=expires_days)
    return MemoryRow(
        id=str(uuid.uuid4()),
        tenant_id="t1",
        user_id="u1",
        workspace_id="w1",
        content=content,
        memory_type="fact",
        created_at=now - timedelta(days=age_days),
        expires_at=expires_at,
    )


@pytest.mark.asyncio
async def test_explicit_ttl_past_gets_deleted(isolated_db):
    isolated_db.add(_memory(age_days=30, expires_days=-5, content="past_ttl"))
    isolated_db.add(_memory(age_days=30, expires_days=5, content="future_ttl"))
    await isolated_db.commit()

    class _Settings:
        memory_retention_days = 365
    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        await _purge_expired_memories(isolated_db)
    await isolated_db.commit()

    rows = (await isolated_db.execute(select(MemoryRow))).scalars().all()
    contents = sorted(r.content for r in rows)
    assert contents == ["future_ttl"], (
        f"Past-TTL row should be deleted; future-TTL kept. Got: {contents}"
    )


@pytest.mark.asyncio
async def test_default_retention_deletes_old_no_ttl(isolated_db):
    isolated_db.add(_memory(age_days=400, expires_days=None, content="ancient"))
    isolated_db.add(_memory(age_days=10, expires_days=None, content="recent"))
    await isolated_db.commit()

    class _Settings:
        memory_retention_days = 365
    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        await _purge_expired_memories(isolated_db)
    await isolated_db.commit()

    rows = (await isolated_db.execute(select(MemoryRow))).scalars().all()
    contents = sorted(r.content for r in rows)
    assert contents == ["recent"], (
        f"Row older than retention should be deleted; recent kept. Got: {contents}"
    )


@pytest.mark.asyncio
async def test_default_retention_zero_disables_default_sweep(isolated_db):
    """Zero disables default-retention, but explicit TTL still fires."""
    isolated_db.add(_memory(age_days=1000, expires_days=None, content="ancient_no_ttl"))
    isolated_db.add(_memory(age_days=5, expires_days=-1, content="past_ttl"))
    await isolated_db.commit()

    class _Settings:
        memory_retention_days = 0
    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        await _purge_expired_memories(isolated_db)
    await isolated_db.commit()

    rows = (await isolated_db.execute(select(MemoryRow))).scalars().all()
    contents = sorted(r.content for r in rows)
    assert contents == ["ancient_no_ttl"], (
        "With memory_retention_days=0 only explicit-TTL sweep runs. "
        f"Got: {contents}"
    )


@pytest.mark.asyncio
async def test_old_row_with_future_ttl_is_preserved(isolated_db):
    """An explicit expires_at in the future overrides default retention:
    the caller asked us to keep it."""
    isolated_db.add(_memory(age_days=500, expires_days=30, content="old_but_valid"))
    await isolated_db.commit()

    class _Settings:
        memory_retention_days = 365
    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        await _purge_expired_memories(isolated_db)
    await isolated_db.commit()

    rows = (await isolated_db.execute(select(MemoryRow))).scalars().all()
    assert len(rows) == 1
    assert rows[0].content == "old_but_valid"


@pytest.mark.asyncio
async def test_memory_vector_failure_preserves_exact_expired_record_for_retry(isolated_db, memory_vectors):
    row = _memory(age_days=30, expires_days=-1, content="expired correction")
    identifier = row.id
    isolated_db.add(row)
    await isolated_db.commit()
    memory_vectors.side_effect = RuntimeError("controlled vector outage")
    await _purge_expired_memories(isolated_db)
    assert await isolated_db.get(MemoryRow, identifier) is not None
    memory_vectors.side_effect = None
    await _purge_expired_memories(isolated_db)
    assert await isolated_db.get(MemoryRow, identifier) is None
    assert memory_vectors.await_args.args == ("t1", "u1", identifier)
