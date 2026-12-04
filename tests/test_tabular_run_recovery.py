"""Durable leasing and process-death recovery for Tabular execution."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker


@pytest.mark.asyncio
async def test_recovery_schedules_queued_and_expired_runs_only(db_session):
    from cyrenza.cre.tabular import recover_tabular_runs
    from cyrenza.models import (
        TabularRunEventRow,
        TabularRunRow,
        TabularTableRow,
        TenantRow,
        UserRow,
        WorkspaceRow,
    )

    now = datetime.now(UTC)
    db_session.add_all([
        TenantRow(id="tabular-recovery-tenant", name="Recovery", slug="tabular-recovery"),
        UserRow(
            id="tabular-recovery-user",
            tenant_id="tabular-recovery-tenant",
            email="tabular-recovery@example.com",
        ),
        WorkspaceRow(
            id="tabular-recovery-workspace",
            tenant_id="tabular-recovery-tenant",
            name="Recovery",
            slug="tabular-recovery",
            owner_id="tabular-recovery-user",
        ),
        TabularTableRow(
            id="tabular-recovery-review",
            tenant_id="tabular-recovery-tenant",
            workspace_id="tabular-recovery-workspace",
            professional_work_id="tabular-recovery-work",
            title="Recovery schedule",
            row_subject_type="document",
            status="running",
            owner_user_id="tabular-recovery-user",
            created_by_user_id="tabular-recovery-user",
        ),
    ])
    await db_session.flush()
    common = {
        "tenant_id": "tabular-recovery-tenant",
        "workspace_id": "tabular-recovery-workspace",
        "tabular_id": "tabular-recovery-review",
        "target_column_ids": ["column"],
        "target_row_ids": ["row"],
        "total_cells": 1,
        "created_by_user_id": "tabular-recovery-user",
    }
    db_session.add_all([
        TabularRunRow(
            id="queued-tabular-run",
            idempotency_key="queued-tabular-run",
            status="queued",
            **common,
        ),
        TabularRunRow(
            id="expired-tabular-run",
            idempotency_key="expired-tabular-run",
            status="running",
            lease_owner_id="dead-process",
            lease_generation=1,
            lease_expires_at=now - timedelta(minutes=1),
            heartbeat_at=now - timedelta(minutes=20),
            attempt_count=1,
            **common,
        ),
        TabularRunRow(
            id="active-tabular-run",
            idempotency_key="active-tabular-run",
            status="running",
            lease_owner_id="live-process",
            lease_generation=1,
            lease_expires_at=now + timedelta(minutes=10),
            heartbeat_at=now,
            attempt_count=1,
            **common,
        ),
        TabularRunRow(
            id="exhausted-tabular-run",
            idempotency_key="exhausted-tabular-run",
            status="running",
            lease_owner_id="dead-process",
            lease_generation=3,
            lease_expires_at=now - timedelta(minutes=1),
            heartbeat_at=now - timedelta(minutes=20),
            attempt_count=3,
            max_attempts=3,
            **common,
        ),
    ])
    await db_session.commit()

    scheduled: list[tuple[str, str]] = []

    def capture(run_id: str, tenant_id: str, *, session_factory=None) -> None:
        assert session_factory is not None
        scheduled.append((run_id, tenant_id))

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    with patch("cyrenza.cre.tabular.schedule_tabular_run", capture):
        recovered = await recover_tabular_runs(
            session_factory=factory,
            batch_size=10,
        )

    assert recovered == 2
    assert {item[0] for item in scheduled} == {
        "queued-tabular-run",
        "expired-tabular-run",
    }
    db_session.expire_all()
    active = await db_session.get(TabularRunRow, "active-tabular-run")
    exhausted = await db_session.get(TabularRunRow, "exhausted-tabular-run")
    assert active is not None and active.status == "running"
    assert exhausted is not None and exhausted.status == "failed"
    assert exhausted.lease_owner_id is None
    terminal_event = await db_session.scalar(
        select(TabularRunEventRow).where(
            TabularRunEventRow.run_id == exhausted.id,
            TabularRunEventRow.event_type == "run_failed",
        )
    )
    assert terminal_event is not None


@pytest.mark.asyncio
async def test_active_lease_prevents_a_second_worker_from_executing(db_session):
    from cyrenza.cre.tabular import execute_run
    from cyrenza.models import TabularRunRow, TabularTableRow

    now = datetime.now(UTC)
    # This test needs only the run identity: a valid active lease must return
    # before the executor loads or mutates its Review.
    run = TabularRunRow(
        id="leased-tabular-run",
        tenant_id="tenant",
        workspace_id="workspace",
        tabular_id="review",
        idempotency_key="leased-tabular-run",
        status="running",
        lease_owner_id="first-worker",
        lease_generation=1,
        lease_expires_at=now + timedelta(minutes=10),
        heartbeat_at=now,
        attempt_count=1,
        target_column_ids=[],
        target_row_ids=[],
        created_by_user_id="user",
    )
    db_session.add(run)
    await db_session.commit()

    returned = await execute_run(
        db_session,
        run.id,
        worker_id="second-worker",
    )
    assert returned.status == "running"
    assert returned.lease_owner_id == "first-worker"
    assert await db_session.get(TabularTableRow, "review") is None
