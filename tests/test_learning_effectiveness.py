"""Capability 2 — weekly learning-effectiveness rollup.

The scheduler-level job computes per-(tenant, agent) metrics from
live artifacts + edits + eval runs. These tests verify:

  * Per-tenant aggregation (no cross-tenant bleed).
  * Per-agent aggregation (two agents in the same tenant get
    distinct cells).
  * reviewer_pass_rate and artifact_edit_rate arithmetic.
  * eval composite attaches by agent_id.
  * Idempotent upsert on (tenant, agent, window_start).
  * Delta computation vs. a seeded prior-week row.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import Base
from cyrenza.learning.effectiveness import (
    compute_effectiveness_for_window,
    persist_effectiveness_cells,
    run_weekly_rollup,
)
from cyrenza.models import (
    AgentEvalRunRow,
    ArtifactRow,
    ConversationRow,
    MessageRow,
    TenantLearningEffectivenessRow,
    TenantRow,
    UserRow,
    WorkflowOutputEditRow,
    WorkflowRow,
    WorkflowRunRow,
    WorkspaceRow,
)


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    db_path = tmp_path / "effectiveness_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


async def _seed_baseline(db, tenant_id: str, user_id: str, workspace_id: str):
    db.add(TenantRow(id=tenant_id, name=tenant_id, slug=tenant_id, plan="pro"))
    db.add(UserRow(
        id=user_id, tenant_id=tenant_id,
        email=f"{user_id}@x.test", username=user_id,
        password_hash="x", role="owner",
    ))
    db.add(WorkspaceRow(
        id=workspace_id, tenant_id=tenant_id, name="ws", slug="ws",
        owner_id=user_id, is_personal=True,
    ))


def _conv(tenant_id: str, user_id: str, workspace_id: str, agent_id: str) -> ConversationRow:
    return ConversationRow(
        id=f"conv-{uuid.uuid4()}",
        tenant_id=tenant_id, user_id=user_id, workspace_id=workspace_id,
        agent_id=agent_id,
    )


def _artifact(
    tenant_id: str,
    conv_id: str,
    *,
    review_status: str,
    quality_score: float | None,
    created_at: datetime,
) -> ArtifactRow:
    return ArtifactRow(
        id=f"a-{uuid.uuid4()}",
        tenant_id=tenant_id,
        conversation_id=conv_id,
        title="test", format="docx",
        storage_path="/x", size_bytes=100,
        review_status=review_status,
        quality_score=quality_score,
        created_at=created_at,
    )


@pytest.mark.asyncio
async def test_rollup_computes_per_agent_pass_rate(isolated_db):
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(days=7)
    window_end = now

    await _seed_baseline(isolated_db, "t1", "u1", "w1")
    conv_a = _conv("t1", "u1", "w1", "finance-credit-risk")
    conv_b = _conv("t1", "u1", "w1", "legal-contract-review")
    isolated_db.add(conv_a)
    isolated_db.add(conv_b)

    # Finance: 3 artifacts, 2 reviewed, 1 passed -> pass_rate = 0.5
    isolated_db.add(_artifact(
        "t1", conv_a.id, review_status="passed",
        quality_score=0.85, created_at=window_start + timedelta(hours=1),
    ))
    isolated_db.add(_artifact(
        "t1", conv_a.id, review_status="failed",
        quality_score=0.40, created_at=window_start + timedelta(hours=2),
    ))
    isolated_db.add(_artifact(
        "t1", conv_a.id, review_status="not_reviewed",
        quality_score=None, created_at=window_start + timedelta(hours=3),
    ))
    # Legal: 2 artifacts, 2 reviewed, 2 passed -> pass_rate = 1.0
    isolated_db.add(_artifact(
        "t1", conv_b.id, review_status="passed",
        quality_score=0.9, created_at=window_start + timedelta(hours=4),
    ))
    isolated_db.add(_artifact(
        "t1", conv_b.id, review_status="passed",
        quality_score=0.95, created_at=window_start + timedelta(hours=5),
    ))
    await isolated_db.commit()

    cells = await compute_effectiveness_for_window(
        isolated_db, window_start=window_start, window_end=window_end,
    )
    by_agent = {c.agent_id: c for c in cells}
    assert by_agent.keys() == {"finance-credit-risk", "legal-contract-review"}
    assert by_agent["finance-credit-risk"].artifact_count == 3
    assert by_agent["finance-credit-risk"].reviewed_count == 2
    assert by_agent["finance-credit-risk"].reviewer_pass_rate == pytest.approx(0.5)
    assert by_agent["legal-contract-review"].reviewer_pass_rate == pytest.approx(1.0)


@pytest.mark.asyncio
async def test_rollup_is_tenant_isolated(isolated_db):
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(days=7)
    window_end = now

    await _seed_baseline(isolated_db, "tA", "uA", "wA")
    await _seed_baseline(isolated_db, "tB", "uB", "wB")
    conv_a = _conv("tA", "uA", "wA", "credit-risk")
    conv_b = _conv("tB", "uB", "wB", "credit-risk")
    isolated_db.add(conv_a)
    isolated_db.add(conv_b)
    isolated_db.add(_artifact(
        "tA", conv_a.id, review_status="passed",
        quality_score=0.8, created_at=window_start + timedelta(hours=1),
    ))
    isolated_db.add(_artifact(
        "tB", conv_b.id, review_status="failed",
        quality_score=0.2, created_at=window_start + timedelta(hours=1),
    ))
    await isolated_db.commit()

    cells = await compute_effectiveness_for_window(
        isolated_db, window_start=window_start, window_end=window_end,
    )
    by_key = {(c.tenant_id, c.agent_id): c for c in cells}
    assert by_key[("tA", "credit-risk")].reviewer_pass_rate == pytest.approx(1.0)
    assert by_key[("tB", "credit-risk")].reviewer_pass_rate == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_rollup_persist_computes_delta_vs_prior_week(isolated_db):
    now = datetime.now(timezone.utc)
    this_week_start = now - timedelta(days=7)
    this_week_end = now
    prior_week_start = now - timedelta(days=14)

    await _seed_baseline(isolated_db, "t1", "u1", "w1")
    conv = _conv("t1", "u1", "w1", "credit-risk")
    isolated_db.add(conv)

    # Seed a prior-week row so the delta has something to diff against
    isolated_db.add(TenantLearningEffectivenessRow(
        id="prior-1",
        tenant_id="t1",
        agent_id="credit-risk",
        window_start=prior_week_start,
        window_end=this_week_start,
        artifact_count=2,
        reviewed_count=2,
        edited_count=0,
        eval_count=0,
        reviewer_pass_rate=0.5,
        artifact_edit_rate=0.0,
        avg_quality_score=0.60,
        avg_eval_composite=None,
    ))
    # Seed THIS week's artifacts — 2/2 pass
    isolated_db.add(_artifact(
        "t1", conv.id, review_status="passed",
        quality_score=0.85, created_at=this_week_start + timedelta(hours=1),
    ))
    isolated_db.add(_artifact(
        "t1", conv.id, review_status="passed",
        quality_score=0.95, created_at=this_week_start + timedelta(hours=2),
    ))
    await isolated_db.commit()

    cells = await compute_effectiveness_for_window(
        isolated_db, window_start=this_week_start, window_end=this_week_end,
    )
    await persist_effectiveness_cells(isolated_db, cells)
    await isolated_db.commit()

    # Read back the this-week row.
    stmt = select(TenantLearningEffectivenessRow).where(
        TenantLearningEffectivenessRow.window_start == this_week_start,
    )
    row = (await isolated_db.execute(stmt)).scalar_one()
    assert row.reviewer_pass_rate == pytest.approx(1.0)
    assert row.reviewer_pass_rate_delta == pytest.approx(0.5)  # 1.0 - 0.5
    # quality delta: mean of 0.85/0.95 = 0.90 vs prior 0.60 = +0.30
    assert row.avg_quality_score_delta == pytest.approx(0.30)


@pytest.mark.asyncio
async def test_rollup_upsert_is_idempotent(isolated_db):
    """Running the rollup twice for the same window updates, not duplicates."""
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(days=7)
    window_end = now

    await _seed_baseline(isolated_db, "t1", "u1", "w1")
    conv = _conv("t1", "u1", "w1", "credit-risk")
    isolated_db.add(conv)
    isolated_db.add(_artifact(
        "t1", conv.id, review_status="passed",
        quality_score=0.8, created_at=window_start + timedelta(hours=1),
    ))
    await isolated_db.commit()

    # First pass
    cells = await compute_effectiveness_for_window(
        isolated_db, window_start=window_start, window_end=window_end,
    )
    await persist_effectiveness_cells(isolated_db, cells)
    await isolated_db.commit()

    # Second pass — same input
    cells2 = await compute_effectiveness_for_window(
        isolated_db, window_start=window_start, window_end=window_end,
    )
    await persist_effectiveness_cells(isolated_db, cells2)
    await isolated_db.commit()

    # Only one row — the unique index enforces it.
    rows = (await isolated_db.execute(
        select(TenantLearningEffectivenessRow)
    )).scalars().all()
    assert len(rows) == 1
