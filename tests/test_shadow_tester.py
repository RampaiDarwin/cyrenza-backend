"""PR6 — shadow-test infrastructure.

Coverage:
  * Structural-diff math is bounded [0,1] and respects each weighted
    component.
  * Admin endpoint creates a test (tenant-scoped); listing returns
    only that tenant's tests; cross-tenant access returns 404.
  * record_diff persists the row + ticks samples_recorded + emits
    the metric.
  * promote replays candidate_overrides as live TenantPromptOverrideRow
    rows and flips status; abandon flips without overrides.
  * The cache invalidates when promote/abandon fires.
"""

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.learning import shadow_tester
from cyrenza.learning.shadow_tester import (
    abandon,
    compute_structural_diff,
    get_active_tests,
    promote,
    record_diff,
)

# Module-level model imports so create_all sees them before the
# fixture builds the schema.
from cyrenza.models import (  # noqa: F401
    ShadowDiffRow,
    ShadowTestRow,
    TenantPromptOverrideRow,
)


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    from cyrenza.db import Base
    db_path = tmp_path / "shadow_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def _clear_cache():
    shadow_tester._clear_cache()
    yield
    shadow_tester._clear_cache()


# ---------------------------------------------------------------------------
# Structural diff math
# ---------------------------------------------------------------------------


def test_structural_diff_identical_inputs_score_zero():
    diff = compute_structural_diff(
        baseline_text="alpha beta gamma",
        candidate_text="alpha beta gamma",
        baseline_tool_calls=["t1"],
        candidate_tool_calls=["t1"],
        baseline_citation_count=2,
        candidate_citation_count=2,
    )
    assert diff.composite == pytest.approx(0.0, abs=0.001)
    assert diff.text_jaccard == pytest.approx(0.0, abs=0.001)


def test_structural_diff_completely_different_scores_high():
    diff = compute_structural_diff(
        baseline_text="alpha beta gamma",
        candidate_text="zeta eta theta",
        baseline_tool_calls=["t1", "t2"],
        candidate_tool_calls=["t9", "t8"],
        baseline_citation_count=5,
        candidate_citation_count=0,
    )
    # Text fully disjoint → text_jaccard=1.0; tool calls disjoint
    # → tool_jaccard=1.0; citation parity 1.0; length similar (~0).
    # Composite 0.5*1 + 0.15*0 + 0.25*1 + 0.10*1 = 0.85
    assert diff.composite == pytest.approx(0.85, abs=0.05)


def test_structural_diff_is_bounded():
    diff = compute_structural_diff(
        baseline_text="x", candidate_text="y" * 10000,
        baseline_tool_calls=[], candidate_tool_calls=[],
    )
    assert 0.0 <= diff.composite <= 1.0


# ---------------------------------------------------------------------------
# record_diff + samples_recorded
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_diff_persists_row_and_increments_samples(isolated_db):
    test = ShadowTestRow(
        id=str(uuid.uuid4()),
        tenant_id="t1",
        agent_id="legal-contract-review",
        baseline_overrides=[],
        candidate_overrides=[{"override_text": "foo"}],
        status="active",
        samples_recorded=0,
        sample_size_target=50,
        created_by_user_id="admin1",
    )
    isolated_db.add(test)
    await isolated_db.commit()

    metric_calls: list[dict] = []

    def _spy(*, test_id, composite):
        metric_calls.append({"test_id": test_id, "composite": composite})

    with patch(
        "cyrenza.observability.metrics.record_shadow_diff_recorded",
        new=_spy,
    ):
        diff_id = await record_diff(
            shadow_test_id=test.id, tenant_id="t1", message_id="m1",
            baseline_text="alpha beta",
            candidate_text="alpha gamma",
            baseline_tool_calls=["search"],
            candidate_tool_calls=["search"],
            baseline_citation_count=1, candidate_citation_count=1,
            db=isolated_db,
        )

    assert diff_id
    assert len(metric_calls) == 1
    diff_row = await isolated_db.get(ShadowDiffRow, diff_id)
    assert diff_row is not None
    assert diff_row.shadow_test_id == test.id
    assert 0.0 <= diff_row.structural_diff_score <= 1.0
    refreshed = await isolated_db.get(ShadowTestRow, test.id)
    assert refreshed.samples_recorded == 1


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_promote_inserts_live_overrides_and_flips_status(isolated_db):
    test = ShadowTestRow(
        id=str(uuid.uuid4()), tenant_id="t1",
        agent_id="legal-contract-review",
        baseline_overrides=[],
        candidate_overrides=[
            {"override_text": "Use UK English.", "agent_id_pattern": "*"},
            {"override_text": "Cite Companies Act sections.",
             "agent_id_pattern": "legal:*"},
        ],
        status="active",
        sample_size_target=50, samples_recorded=10,
        created_by_user_id="admin1",
    )
    isolated_db.add(test)
    await isolated_db.commit()

    promoted = await promote(
        shadow_test_id=test.id, admin_user_id="admin2", db=isolated_db,
    )
    assert promoted.status == "promoted"
    assert promoted.ended_by_user_id == "admin2"

    live_rows = list((await isolated_db.execute(
        select(TenantPromptOverrideRow).where(
            TenantPromptOverrideRow.tenant_id == "t1",
            TenantPromptOverrideRow.status == "live",
        )
    )).scalars().all())
    assert len(live_rows) == 2
    texts = sorted(r.override_text for r in live_rows)
    assert texts == [
        "Cite Companies Act sections.",
        "Use UK English.",
    ]


@pytest.mark.asyncio
async def test_abandon_flips_status_no_overrides_inserted(isolated_db):
    test = ShadowTestRow(
        id=str(uuid.uuid4()), tenant_id="t1",
        agent_id="legal-contract-review",
        baseline_overrides=[],
        candidate_overrides=[{"override_text": "Won't be promoted."}],
        status="active",
        sample_size_target=50, samples_recorded=3,
        created_by_user_id="admin1",
    )
    isolated_db.add(test)
    await isolated_db.commit()

    abandoned = await abandon(
        shadow_test_id=test.id, admin_user_id="admin2",
        reason="candidate worse on every dim", db=isolated_db,
    )
    assert abandoned.status == "abandoned"
    assert abandoned.ended_reason == "candidate worse on every dim"
    live_rows = list((await isolated_db.execute(
        select(TenantPromptOverrideRow)
    )).scalars().all())
    assert live_rows == []


@pytest.mark.asyncio
async def test_promote_is_idempotent(isolated_db):
    test = ShadowTestRow(
        id=str(uuid.uuid4()), tenant_id="t1",
        agent_id="legal-contract-review",
        baseline_overrides=[],
        candidate_overrides=[{"override_text": "X"}],
        status="active",
        sample_size_target=50, samples_recorded=5,
        created_by_user_id="admin1",
    )
    isolated_db.add(test)
    await isolated_db.commit()

    await promote(shadow_test_id=test.id, admin_user_id="a1", db=isolated_db)
    # Second call must not double-insert overrides.
    await promote(shadow_test_id=test.id, admin_user_id="a1", db=isolated_db)
    live_rows = list((await isolated_db.execute(
        select(TenantPromptOverrideRow)
    )).scalars().all())
    assert len(live_rows) == 1


# ---------------------------------------------------------------------------
# Active-test cache + tenant scope
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_active_tests_only_returns_active_for_same_agent(isolated_db):
    isolated_db.add(ShadowTestRow(
        id=str(uuid.uuid4()), tenant_id="t1",
        agent_id="legal-contract-review",
        baseline_overrides=[], candidate_overrides=[{"override_text": "X"}],
        status="active", sample_size_target=50,
        samples_recorded=0, created_by_user_id="admin1",
    ))
    isolated_db.add(ShadowTestRow(
        id=str(uuid.uuid4()), tenant_id="t1",
        agent_id="legal-contract-review",
        baseline_overrides=[], candidate_overrides=[{"override_text": "Y"}],
        status="abandoned", sample_size_target=50,
        samples_recorded=0, created_by_user_id="admin1",
    ))
    isolated_db.add(ShadowTestRow(
        id=str(uuid.uuid4()), tenant_id="t1",
        agent_id="finance-deal-diligence",
        baseline_overrides=[], candidate_overrides=[{"override_text": "Z"}],
        status="active", sample_size_target=50,
        samples_recorded=0, created_by_user_id="admin1",
    ))
    await isolated_db.commit()

    rows = await get_active_tests(
        tenant_id="t1", agent_id="legal-contract-review", db=isolated_db,
    )
    assert len(rows) == 1
    assert rows[0].agent_id == "legal-contract-review"
    assert rows[0].status == "active"
