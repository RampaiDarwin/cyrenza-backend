"""delegate_agent A/B-eval harness tests (T-AE Phase 0 P0.6).

Covers:

  * ContextVar kill-switch (``is_delegation_enabled``,
    ``delegation_disabled``, ``delegation_enabled``) — including nesting.
  * Short-circuit behaviour of ``DelegateAgentTool.execute`` when
    the kill-switch is off.
  * A/B aggregation helpers (``compute_delegation_ab_delta`` and
    ``compute_delegation_ab_delta_per_industry``) over synthetic
    ``AgentEvalRunRow`` data.

End-to-end wiring (running ``run_prompt_pair_for_ab`` against a real
eval dataset + real judges) is deferred to the staging-environment
integration suite — the unit tests here exercise the
machinery that makes the A/B possible without requiring live LLM
calls.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from cyrenza.eval.reports import (
    DelegationABEntry,
    compute_delegation_ab_delta,
    compute_delegation_ab_delta_per_industry,
)
from cyrenza.models import AgentEvalRunRow
from cyrenza.tools.base import ErrorCode, ToolResult
from cyrenza.tools.delegate_agent import (
    DelegateAgentTool,
    delegation_disabled,
    delegation_enabled,
    is_delegation_enabled,
)


# ---------------------------------------------------------------------------
# Context-variable kill-switch.
# ---------------------------------------------------------------------------


class TestDelegationContextVar:

    def test_default_is_enabled(self):
        """Production default — delegation is on unless explicitly
        disabled by an A/B harness run."""
        assert is_delegation_enabled() is True

    def test_delegation_disabled_block(self):
        assert is_delegation_enabled() is True
        with delegation_disabled():
            assert is_delegation_enabled() is False
        assert is_delegation_enabled() is True

    def test_delegation_enabled_block_restores(self):
        with delegation_disabled():
            assert is_delegation_enabled() is False
            with delegation_enabled():
                assert is_delegation_enabled() is True
            assert is_delegation_enabled() is False
        assert is_delegation_enabled() is True

    def test_nested_disabled_still_disabled(self):
        with delegation_disabled():
            with delegation_disabled():
                assert is_delegation_enabled() is False
            assert is_delegation_enabled() is False
        assert is_delegation_enabled() is True


# ---------------------------------------------------------------------------
# DelegateAgentTool short-circuit.
# ---------------------------------------------------------------------------


class TestDelegateAgentToolKillSwitch:

    @pytest.mark.asyncio
    async def test_execute_short_circuits_when_disabled(self):
        """When the kill-switch is off the tool returns an ok result
        flagged ``delegation_disabled`` — no DB writes, no agent spin-up,
        no LLM calls."""
        tool = DelegateAgentTool()
        # ctx can be anything — the short-circuit runs before ctx is read.
        fake_ctx = object()

        with delegation_disabled():
            result: ToolResult = await tool.execute(
                args={
                    "agent_id": "legal-contract-review",
                    "sub_question": "Does this NDA have a change-of-control clause?",
                },
                ctx=fake_ctx,  # type: ignore[arg-type]
            )
        # ToolResult from the short-circuit is a success (not an error)
        # with a specific data payload indicating bypass.
        assert result.is_error is False
        assert isinstance(result.data, dict)
        assert result.data.get("status") == "delegation_disabled"
        assert "delegation_disabled_by_context" in result.data.get("caveats", [])

    @pytest.mark.asyncio
    async def test_execute_does_not_short_circuit_when_enabled(self):
        """When enabled, the tool proceeds past the kill-switch and
        validates input. With a missing required arg, the tool returns
        a validation error — proving we got past the short-circuit."""
        tool = DelegateAgentTool()
        # With no ctx details, validation should complain about
        # required fields before anything else runs.
        fake_ctx = object()

        # delegation is on by default — no need for a context manager.
        result = await tool.execute(
            args={},  # missing agent_id + sub_question
            ctx=fake_ctx,  # type: ignore[arg-type]
        )
        # Expect a validation error, NOT a delegation_disabled payload.
        assert result.is_error is True
        assert result.error_code == ErrorCode.VALIDATION


# ---------------------------------------------------------------------------
# A/B aggregation reports.
# ---------------------------------------------------------------------------


async def _seed_eval_row(
    db_session,
    *,
    agent_id: str,
    composite: float,
    use_delegation: bool | None,
    run_at: datetime | None = None,
    tenant_id: str | None = None,
) -> AgentEvalRunRow:
    row = AgentEvalRunRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        agent_id=agent_id,
        dataset_version="test-v1",
        prompt_hash="a" * 32,
        prompt_tags=[],
        response_text_hash="b" * 32,
        response_chars=100,
        scores={"depth": composite, "factual": composite},
        composite_score=composite,
        judge_model="test-judge",
        agent_model="test-model",
        use_delegation=use_delegation,
        duration_ms=100,
    )
    if run_at is not None:
        row.run_at = run_at
    db_session.add(row)
    await db_session.flush()
    return row


@pytest.mark.asyncio
async def test_compute_delta_returns_empty_when_no_rows(db_session):
    out = await compute_delegation_ab_delta(db_session)
    assert out == []


@pytest.mark.asyncio
async def test_compute_delta_ignores_null_use_delegation(db_session):
    """Rows written before migration 065 have NULL use_delegation and
    must NOT be pulled into the A/B aggregation."""
    await _seed_eval_row(
        db_session, agent_id="legal-foo",
        composite=0.8, use_delegation=None,
    )
    await _seed_eval_row(
        db_session, agent_id="legal-foo",
        composite=0.7, use_delegation=None,
    )
    out = await compute_delegation_ab_delta(db_session)
    assert out == []


@pytest.mark.asyncio
async def test_compute_delta_excludes_single_branch_agents(db_session):
    """An agent with only delegation-on rows (no off rows) is not
    A/B-comparable. Excluded from the report."""
    await _seed_eval_row(
        db_session, agent_id="legal-foo",
        composite=0.8, use_delegation=True,
    )
    await _seed_eval_row(
        db_session, agent_id="legal-foo",
        composite=0.82, use_delegation=True,
    )
    out = await compute_delegation_ab_delta(db_session)
    assert out == []


@pytest.mark.asyncio
async def test_compute_delta_helps_verdict(db_session):
    """Delegation yields a meaningful (>5%) quality lift → verdict
    ``helps``."""
    # With delegation: composite = 0.90 (median)
    await _seed_eval_row(
        db_session, agent_id="finance-ma", composite=0.90, use_delegation=True,
    )
    # Without delegation: composite = 0.75 (median). Delta = +0.15,
    # relative = 0.20 → well above the 5% threshold.
    await _seed_eval_row(
        db_session, agent_id="finance-ma", composite=0.75, use_delegation=False,
    )
    out = await compute_delegation_ab_delta(db_session)
    assert len(out) == 1
    entry = out[0]
    assert entry.agent_id == "finance-ma"
    assert entry.verdict == "helps"
    assert entry.median_delta == pytest.approx(0.15, rel=1e-6)
    assert entry.relative_delta == pytest.approx(0.20, rel=1e-6)


@pytest.mark.asyncio
async def test_compute_delta_hurts_verdict(db_session):
    """Delegation degrades quality below the 5% threshold → verdict
    ``hurts``."""
    await _seed_eval_row(
        db_session, agent_id="cre-foo", composite=0.60, use_delegation=True,
    )
    await _seed_eval_row(
        db_session, agent_id="cre-foo", composite=0.80, use_delegation=False,
    )
    out = await compute_delegation_ab_delta(db_session)
    assert len(out) == 1
    assert out[0].verdict == "hurts"
    assert out[0].median_delta < 0


@pytest.mark.asyncio
async def test_compute_delta_neutral_verdict_within_threshold(db_session):
    """Delta within ±5% → verdict ``neutral`` — the signal is not
    strong enough to justify keeping or killing delegation."""
    # With 0.82, without 0.80 → delta +0.02 (~2.5%). Within threshold.
    await _seed_eval_row(
        db_session, agent_id="consulting-foo",
        composite=0.82, use_delegation=True,
    )
    await _seed_eval_row(
        db_session, agent_id="consulting-foo",
        composite=0.80, use_delegation=False,
    )
    out = await compute_delegation_ab_delta(db_session)
    assert len(out) == 1
    assert out[0].verdict == "neutral"


@pytest.mark.asyncio
async def test_compute_delta_uses_median_not_mean(db_session):
    """Multiple rows per branch — median, not mean, drives the verdict.
    An outlier in the with-delegation set shouldn't flip the decision."""
    # With-delegation scores: [0.65, 0.66, 0.95 (outlier)] → median 0.66
    await _seed_eval_row(
        db_session, agent_id="insurance-foo", composite=0.65,
        use_delegation=True,
    )
    await _seed_eval_row(
        db_session, agent_id="insurance-foo", composite=0.66,
        use_delegation=True,
    )
    await _seed_eval_row(
        db_session, agent_id="insurance-foo", composite=0.95,
        use_delegation=True,
    )
    # Without: [0.80, 0.82, 0.84] → median 0.82
    await _seed_eval_row(
        db_session, agent_id="insurance-foo", composite=0.80,
        use_delegation=False,
    )
    await _seed_eval_row(
        db_session, agent_id="insurance-foo", composite=0.82,
        use_delegation=False,
    )
    await _seed_eval_row(
        db_session, agent_id="insurance-foo", composite=0.84,
        use_delegation=False,
    )
    out = await compute_delegation_ab_delta(db_session)
    assert len(out) == 1
    # delta = 0.66 - 0.82 = -0.16 → "hurts" despite the 0.95 outlier
    assert out[0].median_with == pytest.approx(0.66)
    assert out[0].median_without == pytest.approx(0.82)
    assert out[0].verdict == "hurts"


@pytest.mark.asyncio
async def test_compute_delta_respects_since_days_window(db_session):
    """Old rows outside the window are excluded."""
    old = datetime.now(timezone.utc) - timedelta(days=60)
    recent = datetime.now(timezone.utc)

    # Old rows — should be excluded from a 28-day window
    await _seed_eval_row(
        db_session, agent_id="legal-x",
        composite=0.90, use_delegation=True, run_at=old,
    )
    await _seed_eval_row(
        db_session, agent_id="legal-x",
        composite=0.50, use_delegation=False, run_at=old,
    )
    # Recent rows — should be used
    await _seed_eval_row(
        db_session, agent_id="legal-x",
        composite=0.70, use_delegation=True, run_at=recent,
    )
    await _seed_eval_row(
        db_session, agent_id="legal-x",
        composite=0.72, use_delegation=False, run_at=recent,
    )
    out = await compute_delegation_ab_delta(db_session, since_days=28)
    assert len(out) == 1
    # Median from the recent rows only (not pulled toward the old data)
    assert out[0].median_with == pytest.approx(0.70)
    assert out[0].median_without == pytest.approx(0.72)


@pytest.mark.asyncio
async def test_compute_delta_per_industry_aggregates(db_session):
    """Per-industry aggregation — multiple legal agents should combine
    into one legal-industry entry.

    IDs use the ``cy-<industry>-<name>`` convention that
    ``_industry_of`` recognises via its fallback parser. Production
    agent IDs (e.g. ``contract-review``) are mapped via the live
    registry; tests that seed DB rows directly need the parse-fallback
    path.
    """
    # legal agent 1 — delegation helps
    await _seed_eval_row(
        db_session, agent_id="cy-legal-dd", composite=0.90, use_delegation=True,
    )
    await _seed_eval_row(
        db_session, agent_id="cy-legal-dd", composite=0.75, use_delegation=False,
    )
    # legal agent 2 — delegation also helps
    await _seed_eval_row(
        db_session, agent_id="cy-legal-nda", composite=0.88, use_delegation=True,
    )
    await _seed_eval_row(
        db_session, agent_id="cy-legal-nda", composite=0.76, use_delegation=False,
    )
    # finance agent — delegation neutral
    await _seed_eval_row(
        db_session, agent_id="cy-finance-memo", composite=0.81,
        use_delegation=True,
    )
    await _seed_eval_row(
        db_session, agent_id="cy-finance-memo", composite=0.80,
        use_delegation=False,
    )

    by_industry = await compute_delegation_ab_delta_per_industry(db_session)
    assert "legal" in by_industry
    assert "finance" in by_industry
    assert by_industry["legal"].verdict == "helps"
    assert by_industry["finance"].verdict == "neutral"
    # Counts accumulate across agents in the industry
    assert by_industry["legal"].n_with == 2
    assert by_industry["legal"].n_without == 2
