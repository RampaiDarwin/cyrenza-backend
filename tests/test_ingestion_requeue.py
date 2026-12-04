"""Periodic re-drain of stuck ingestions — 2026-06-12 live-evidence fix.

Covers :func:`cyrenza.vault.ingestion_task.requeue_stuck_ingestions`,
the reconciler-cadence counterpart of the boot-time
``retry_pending_ingestions``. Before it existed, a row parked in
``retrying`` by a provider outage (live case: six documents stuck on
embedding 429s) was never re-fired until the next app restart — the
failure paths set ``next_retry_at`` and return, and the "next-tick
pickup" the old comments referenced never existed.

Safety contract under test: rows that may have a LIVE worker are never
re-fired (the ingest body owns an atomic fenced lease), dead-letter and
attempt-exhausted rows stay manual, and the spawn burst is capped.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from cyrenza.vault.ingestion_task import requeue_stuck_ingestions


async def _seed_pending(
    db_session,
    *,
    status: str = "retrying",
    next_retry_at: datetime | None = None,
    started_at: datetime | None = None,
    created_at: datetime | None = None,
    attempts: int = 1,
    max_attempts: int = 3,
    lease_owner_id: str | None = None,
    lease_expires_at: datetime | None = None,
):
    from cyrenza.models import PendingIngestionRow

    row = PendingIngestionRow(
        file_id=str(uuid.uuid4()),
        tenant_id="t1",
        workspace_id="w1",
        storage_path="vault/t1/w1/x/doc.pdf",
        filename="doc.pdf",
        document_type="pdf",
        status=status,
        attempts=attempts,
        max_attempts=max_attempts,
        next_retry_at=next_retry_at,
        started_at=started_at,
        lease_owner_id=lease_owner_id,
        lease_expires_at=lease_expires_at,
    )
    if created_at is not None:
        row.created_at = created_at
    db_session.add(row)
    await db_session.commit()
    return row


def _patch_session_factory(db_session):
    class _Factory:
        def __call__(self, *a, **kw):
            return self

        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *exc):
            return False

    return patch("cyrenza.db._worker_session_factory", _Factory())


def _capture_spawns():
    """Patch the task-manager spawn used by the requeue; record names
    and close the coroutines so the event loop stays clean."""
    spawned: list[str] = []

    def _fake_spawn(name, coro, **kw):
        spawned.append(name)
        coro.close()

    return spawned, patch(
        "cyrenza.observability.task_manager.spawn", _fake_spawn,
    )


@pytest.mark.asyncio
async def test_elapsed_retry_backoff_is_refired(db_session):
    row = await _seed_pending(
        db_session,
        status="retrying",
        next_retry_at=datetime.now(UTC) - timedelta(minutes=5),
    )
    spawned, spawn_patch = _capture_spawns()
    with _patch_session_factory(db_session), spawn_patch:
        n = await requeue_stuck_ingestions()
    assert n == 1
    assert spawned == [f"vault_ingest_requeue:{row.id}"]


@pytest.mark.asyncio
async def test_fresh_retry_backoff_is_not_raced(db_session):
    """A retrying row whose backoff has NOT elapsed must be left alone."""
    await _seed_pending(
        db_session,
        status="retrying",
        next_retry_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    spawned, spawn_patch = _capture_spawns()
    with _patch_session_factory(db_session), spawn_patch:
        n = await requeue_stuck_ingestions()
    assert n == 0
    assert spawned == []


@pytest.mark.asyncio
async def test_stale_processing_row_is_refired(db_session):
    """A processing row whose worker died with the process is rescued
    once it crosses the staleness threshold."""
    row = await _seed_pending(
        db_session,
        status="processing",
        started_at=datetime.now(UTC) - timedelta(hours=2),
        lease_owner_id="dead-worker",
        lease_expires_at=datetime.now(UTC) - timedelta(minutes=1),
    )
    spawned, spawn_patch = _capture_spawns()
    with _patch_session_factory(db_session), spawn_patch:
        n = await requeue_stuck_ingestions(stale_after_minutes=30)
    assert n == 1
    assert spawned == [f"vault_ingest_requeue:{row.id}"]


@pytest.mark.asyncio
async def test_fresh_processing_row_is_not_raced(db_session):
    """An active worker lease is never double-fired."""
    await _seed_pending(
        db_session,
        status="processing",
        started_at=datetime.now(UTC) - timedelta(hours=2),
        lease_owner_id="live-worker",
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    spawned, spawn_patch = _capture_spawns()
    with _patch_session_factory(db_session), spawn_patch:
        n = await requeue_stuck_ingestions(stale_after_minutes=30)
    assert n == 0
    assert spawned == []


@pytest.mark.asyncio
async def test_stale_pending_row_is_refired(db_session):
    row = await _seed_pending(
        db_session,
        status="pending",
        attempts=0,
        created_at=datetime.now(UTC) - timedelta(hours=1),
    )
    spawned, spawn_patch = _capture_spawns()
    with _patch_session_factory(db_session), spawn_patch:
        n = await requeue_stuck_ingestions(stale_after_minutes=30)
    assert n == 1
    assert spawned == [f"vault_ingest_requeue:{row.id}"]


@pytest.mark.asyncio
async def test_exhausted_and_dead_letter_rows_stay_manual(db_session):
    await _seed_pending(
        db_session,
        status="retrying",
        next_retry_at=datetime.now(UTC) - timedelta(minutes=5),
        attempts=3,
        max_attempts=3,
    )
    await _seed_pending(db_session, status="dead_letter")
    spawned, spawn_patch = _capture_spawns()
    with _patch_session_factory(db_session), spawn_patch:
        n = await requeue_stuck_ingestions()
    assert n == 0
    assert spawned == []


@pytest.mark.asyncio
async def test_batch_cap_bounds_the_spawn_burst(db_session):
    for _ in range(5):
        await _seed_pending(
            db_session,
            status="retrying",
            next_retry_at=datetime.now(UTC) - timedelta(minutes=5),
        )
    spawned, spawn_patch = _capture_spawns()
    with _patch_session_factory(db_session), spawn_patch:
        n = await requeue_stuck_ingestions(batch_cap=2)
    assert n == 2
    assert len(spawned) == 2
