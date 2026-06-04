"""PR7 — routing tuner aggregation + proposal lifecycle.

Coverage:
  * aggregate_audits maps RoutingDecisionRow.routing_source values
    into the four buckets and computes correct rates.
  * propose_deltas_for_tenant writes a proposal when llm_tiebreak_rate
    crosses the trigger; deltas are bounded ±0.05.
  * propose_deltas_for_tenant skips when audit volume is below
    MIN_AUDIT_VOLUME or no triggers fire.
  * Identical pending proposal is not duplicated.
  * apply_proposal writes / updates the tenant override row;
    idempotent on already-decided proposals.
  * reject_proposal flips status without touching the override row.
  * get_tenant_threshold_overrides returns the override row when
    present, all-NULL when absent.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.learning import routing_tuner
from cyrenza.learning.routing_tuner import (
    LLM_TIEBREAK_RATE_TRIGGER,
    MIN_AUDIT_VOLUME,
    aggregate_audits,
    apply_proposal,
    get_tenant_threshold_overrides,
    propose_deltas_for_tenant,
    reject_proposal,
)

# Module-level imports so create_all sees them before fixture runs.
from cyrenza.models import (  # noqa: F401
    RoutingDecisionRow,
    RoutingThresholdProposalRow,
    TenantRoutingThresholdRow,
)


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    from cyrenza.db import Base
    db_path = tmp_path / "routing_tuner_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def _clear_cache():
    routing_tuner.clear_threshold_cache()
    yield
    routing_tuner.clear_threshold_cache()


def _audit(*, tenant_id: str, source: str, was_overridden: bool = False) -> RoutingDecisionRow:
    return RoutingDecisionRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        stream_id=str(uuid.uuid4()),
        message_hash="x" * 64,
        message_length=10,
        selected_agent_id="legal-contract-review",
        routing_source=source,
        was_overridden=was_overridden,
        created_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )


# ---------------------------------------------------------------------------
# aggregate_audits
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_aggregate_audits_buckets_routing_source(isolated_db):
    # 60 audits: 30 embedding, 20 llm_tiebreak, 10 ambiguous, 5 with override.
    for _ in range(30):
        isolated_db.add(_audit(tenant_id="t1", source="embedding"))
    for _ in range(20):
        isolated_db.add(_audit(tenant_id="t1", source="llm_tiebreak"))
    for _ in range(10):
        isolated_db.add(_audit(tenant_id="t1", source="ambiguous"))
    for _ in range(5):
        isolated_db.add(_audit(
            tenant_id="t1", source="embedding", was_overridden=True,
        ))
    await isolated_db.commit()

    stats = await aggregate_audits(tenant_id="t1", db=isolated_db, window_days=7)
    assert stats.audit_count == 65
    # 30 + 5 (overrides counted in source bucket too) = 35 embedding
    assert stats.accept_embedding_count == 35
    assert stats.llm_tiebreak_count == 20
    assert stats.ambiguous_count == 10
    assert stats.correction_count == 5
    assert stats.llm_tiebreak_rate == pytest.approx(20 / 65, abs=1e-4)


# ---------------------------------------------------------------------------
# propose_deltas_for_tenant
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_propose_skips_when_volume_too_low(isolated_db):
    for _ in range(5):
        isolated_db.add(_audit(tenant_id="t1", source="llm_tiebreak"))
    await isolated_db.commit()

    proposal = await propose_deltas_for_tenant(
        tenant_id="t1", db=isolated_db, window_days=7,
    )
    assert proposal is None


@pytest.mark.asyncio
async def test_propose_writes_relative_margin_delta_on_high_tiebreak(isolated_db):
    """50% llm_tiebreak rate → propose -0.01 to relative_margin."""
    n_each = MIN_AUDIT_VOLUME // 2 + 5  # ensure trigger
    for _ in range(n_each):
        isolated_db.add(_audit(tenant_id="t1", source="llm_tiebreak"))
        isolated_db.add(_audit(tenant_id="t1", source="embedding"))
    await isolated_db.commit()

    proposal = await propose_deltas_for_tenant(
        tenant_id="t1", db=isolated_db, window_days=7,
    )
    assert proposal is not None
    deltas = proposal.proposed_deltas or {}
    # llm_tiebreak rate > LLM_TIEBREAK_RATE_TRIGGER → expect the
    # relative_margin lever.
    assert "relative_margin" in deltas
    assert deltas["relative_margin"] == pytest.approx(-0.01, abs=1e-6)
    # All bounded ±0.05.
    for v in deltas.values():
        assert -0.05 <= v <= 0.05


@pytest.mark.asyncio
async def test_propose_does_not_duplicate_pending_proposal(isolated_db):
    n_each = MIN_AUDIT_VOLUME // 2 + 5
    for _ in range(n_each):
        isolated_db.add(_audit(tenant_id="t1", source="llm_tiebreak"))
        isolated_db.add(_audit(tenant_id="t1", source="embedding"))
    await isolated_db.commit()

    p1 = await propose_deltas_for_tenant(
        tenant_id="t1", db=isolated_db, window_days=7,
    )
    p2 = await propose_deltas_for_tenant(
        tenant_id="t1", db=isolated_db, window_days=7,
    )
    assert p1 is not None
    assert p2 is None  # identical pending — no second row


# ---------------------------------------------------------------------------
# apply_proposal / reject_proposal
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_apply_proposal_writes_tenant_override_row(isolated_db):
    proposal = RoutingThresholdProposalRow(
        id=str(uuid.uuid4()),
        tenant_id="t1",
        proposed_deltas={"relative_margin": -0.01, "noisy_threshold": -0.02},
        evidence={},
        status="pending",
    )
    isolated_db.add(proposal)
    await isolated_db.commit()

    applied = await apply_proposal(
        proposal_id=proposal.id, admin_user_id="admin1",
        decision_reason="LGTM", db=isolated_db,
    )
    assert applied.status == "approved"
    override = await isolated_db.get(TenantRoutingThresholdRow, "t1")
    assert override is not None
    # Baseline routing_relative_margin is 0.07 (per existing settings);
    # -0.01 → 0.06.
    assert override.relative_margin == pytest.approx(0.06, abs=1e-3)
    assert override.noisy_threshold is not None
    assert override.high_threshold is None  # untouched


@pytest.mark.asyncio
async def test_reject_proposal_does_not_touch_override(isolated_db):
    proposal = RoutingThresholdProposalRow(
        id=str(uuid.uuid4()),
        tenant_id="t1",
        proposed_deltas={"relative_margin": -0.01},
        evidence={},
        status="pending",
    )
    isolated_db.add(proposal)
    await isolated_db.commit()

    rejected = await reject_proposal(
        proposal_id=proposal.id, admin_user_id="admin1",
        decision_reason="too aggressive", db=isolated_db,
    )
    assert rejected.status == "rejected"
    override = await isolated_db.get(TenantRoutingThresholdRow, "t1")
    assert override is None


@pytest.mark.asyncio
async def test_apply_proposal_is_idempotent(isolated_db):
    proposal = RoutingThresholdProposalRow(
        id=str(uuid.uuid4()),
        tenant_id="t1",
        proposed_deltas={"relative_margin": -0.01},
        evidence={},
        status="pending",
    )
    isolated_db.add(proposal)
    await isolated_db.commit()

    await apply_proposal(
        proposal_id=proposal.id, admin_user_id="admin1",
        decision_reason="", db=isolated_db,
    )
    # Second call should not double-apply.
    await apply_proposal(
        proposal_id=proposal.id, admin_user_id="admin1",
        decision_reason="", db=isolated_db,
    )
    override = await isolated_db.get(TenantRoutingThresholdRow, "t1")
    # Only one delta applied — value still 0.06, not 0.05.
    assert override.relative_margin == pytest.approx(0.06, abs=1e-3)


# ---------------------------------------------------------------------------
# get_tenant_threshold_overrides
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_overrides_returns_all_none_when_no_row(isolated_db):
    out = await get_tenant_threshold_overrides(tenant_id="t1", db=isolated_db)
    assert out == {
        "high_threshold": None,
        "medium_threshold": None,
        "noisy_threshold": None,
        "relative_margin": None,
    }


@pytest.mark.asyncio
async def test_get_overrides_returns_row_values(isolated_db):
    isolated_db.add(TenantRoutingThresholdRow(
        tenant_id="t1",
        high_threshold=0.70,
        medium_threshold=None,
        noisy_threshold=0.25,
        relative_margin=None,
    ))
    await isolated_db.commit()

    out = await get_tenant_threshold_overrides(tenant_id="t1", db=isolated_db)
    assert out["high_threshold"] == 0.70
    assert out["medium_threshold"] is None
    assert out["noisy_threshold"] == 0.25
    assert out["relative_margin"] is None
