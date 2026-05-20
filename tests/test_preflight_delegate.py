"""R7 — cost preflight admission + delegate_to_agent refusal.

Two surfaces covered here:

1. :func:`cyrenza.billing.preflight.check_preflight_admission` — the
   projection-based gate itself. The branches that matter: (a)
   kill-switch off, (b) policy disabled (limit_usd=0), (c) under
   cap admits, (d) over cap refuses + emits metric, (e) lookup
   failure degrades to admit.
2. :class:`cyrenza.tools.delegate_agent.DelegateToAgent` — the
   delegate path wires preflight before the recursive mini-agentic
   loop and returns ``ToolResult.error(code=QUOTA_EXCEEDED)`` on
   breach. Tests here lock that contract: when preflight refuses,
   the tool short-circuits, does NOT call the inner loop, and
   tags the error with the right stable code.
"""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.billing.preflight import (
    PreflightDecision,
    check_preflight_admission,
    estimate_request_cost,
)
from cyrenza.billing.usage import DailySpendStatus
from cyrenza.tools.base import ErrorCode


# ---------------------------------------------------------------------------
# Preflight module tests
# ---------------------------------------------------------------------------


def _status(spend: float, limit: float) -> DailySpendStatus:
    return DailySpendStatus(
        tenant_id="t1",
        spend_usd=spend,
        limit_usd=limit,
        pct_used=(spend / limit) if limit > 0 else 0.0,
        warn=False,
        exceeded=(limit > 0 and spend >= limit),
    )


def test_estimate_request_cost_uses_registry_pricing():
    """R7 removes the hard-coded ``$15/1M`` constant from batch
    admission; estimate_request_cost must read from the registry."""
    # 1M input + 1M output at expert tier = Opus 4.6 = $15 in + $75 out.
    cost = estimate_request_cost(
        tier="expert", input_tokens=1_000_000, output_tokens=1_000_000,
    )
    # Pricing can drift with the registry, but the shape (10-100 USD)
    # must be sane. Guard against accidentally reading zero.
    assert 10.0 < cost < 1000.0, f"registry pricing suspicious: {cost}"


def test_estimate_request_cost_rejects_negative_tokens():
    """Defense-in-depth: a bad caller input returns 0, not a
    negative projection that would inadvertently admit."""
    assert estimate_request_cost(
        tier="expert", input_tokens=-100, output_tokens=1000,
    ) == 0.0


@pytest.mark.asyncio
async def test_admits_when_flag_disabled():
    """Kill-switch off → admit without touching the spend lookup."""
    fake_db = MagicMock()
    with patch("cyrenza.billing.preflight.get_settings") as mock_s:
        mock_s.return_value.preflight_enabled = False
        decision = await check_preflight_admission(
            tenant_id="t1", projected_usd=50.0, db=fake_db, site="delegate",
        )
    assert decision.ok is True


@pytest.mark.asyncio
async def test_admits_when_limit_zero_means_policy_disabled():
    """Daily limit = 0 is the "no cap" policy; must admit."""
    fake_db = MagicMock()
    with (
        patch("cyrenza.billing.preflight.get_settings") as mock_s,
        patch(
            "cyrenza.billing.usage.compute_daily_spend_status",
            new=AsyncMock(return_value=_status(spend=5.0, limit=0.0)),
        ),
    ):
        mock_s.return_value.preflight_enabled = True
        decision = await check_preflight_admission(
            tenant_id="t1", projected_usd=50.0, db=fake_db, site="delegate",
        )
    assert decision.ok is True
    assert decision.limit_usd == 0.0


@pytest.mark.asyncio
async def test_admits_when_projection_fits_under_cap():
    """Under cap = admit."""
    fake_db = MagicMock()
    with (
        patch("cyrenza.billing.preflight.get_settings") as mock_s,
        patch(
            "cyrenza.billing.usage.compute_daily_spend_status",
            new=AsyncMock(return_value=_status(spend=2.0, limit=10.0)),
        ),
    ):
        mock_s.return_value.preflight_enabled = True
        decision = await check_preflight_admission(
            tenant_id="t1", projected_usd=5.0, db=fake_db, site="delegate",
        )
    assert decision.ok is True
    assert decision.projected_usd == 5.0
    assert decision.current_spend_usd == 2.0
    assert decision.limit_usd == 10.0


@pytest.mark.asyncio
async def test_blocks_when_projection_would_breach_cap():
    """Over cap = refuse + tick counter."""
    fake_db = MagicMock()
    blocked_spy = MagicMock()
    with (
        patch("cyrenza.billing.preflight.get_settings") as mock_s,
        patch(
            "cyrenza.billing.usage.compute_daily_spend_status",
            new=AsyncMock(return_value=_status(spend=9.5, limit=10.0)),
        ),
        patch(
            "cyrenza.observability.metrics.record_preflight_blocked",
            new=blocked_spy,
        ),
    ):
        mock_s.return_value.preflight_enabled = True
        decision = await check_preflight_admission(
            tenant_id="t1", projected_usd=5.0, db=fake_db, site="batch",
        )
    assert decision.ok is False
    assert decision.reason == "preflight_spend_exceeded"
    assert "daily LLM cap" in (decision.message or "")
    blocked_spy.assert_called_once()
    kwargs = blocked_spy.call_args.kwargs
    assert kwargs["tenant_id"] == "t1"
    assert kwargs["site"] == "batch"


@pytest.mark.asyncio
async def test_lookup_failure_degrades_to_admit():
    """If compute_daily_spend_status raises, preflight must NOT
    hard-fail every call — the post-hoc 402 is still the
    authoritative gate."""
    fake_db = MagicMock()
    with (
        patch("cyrenza.billing.preflight.get_settings") as mock_s,
        patch(
            "cyrenza.billing.usage.compute_daily_spend_status",
            new=AsyncMock(side_effect=RuntimeError("db exploded")),
        ),
    ):
        mock_s.return_value.preflight_enabled = True
        decision = await check_preflight_admission(
            tenant_id="t1", projected_usd=5.0, db=fake_db, site="delegate",
        )
    assert decision.ok is True


# ---------------------------------------------------------------------------
# delegate_to_agent wire-in tests
# ---------------------------------------------------------------------------


@dataclass
class _FakeCtx:
    tenant_id: str = "tenant-abc"
    user_id: str = "u1"
    workspace_id: str = "ws-1"
    db: object = None
    redis: object = None
    delegation_depth: int = 0
    agent_registry: object = None
    conversation_id: str | None = None
    message_id: str | None = None
    accumulated_text: str = ""
    agent_prompt: str = ""
    agent_name: str = "caller-agent"
    agent_industry: str = "finance"
    _current_agent_id: str = "caller-agent"


@pytest.mark.asyncio
async def test_delegate_blocks_on_preflight_refusal():
    """When preflight refuses, the tool must return ``ToolResult.error``
    with ``code=QUOTA_EXCEEDED`` and must NOT invoke the inner
    mini-agentic loop (``_run_delegated_loop``)."""
    from cyrenza.tools.delegate_agent import DelegateAgentTool

    tool = DelegateAgentTool()
    ctx = _FakeCtx(
        db=MagicMock(),
        redis=MagicMock(),
        agent_registry=MagicMock(),
    )
    args = {
        "agent_id": "finance-analyst",
        "sub_question": "What is the P/E ratio for AAPL at Q1 close?",
    }

    refused = PreflightDecision(
        ok=False,
        reason="preflight_spend_exceeded",
        message="tenant over cap",
        projected_usd=1.25,
        current_spend_usd=48.75,
        limit_usd=50.0,
    )

    run_loop_spy = AsyncMock()

    with (
        patch(
            "cyrenza.tools.delegate_agent._resolve_max_depth",
            new=AsyncMock(return_value=3),
        ),
        patch(
            "cyrenza.billing.preflight.check_preflight_admission",
            new=AsyncMock(return_value=refused),
        ),
        patch(
            "cyrenza.tools.delegate_agent._run_delegated_loop",
            new=run_loop_spy,
        ),
        patch(
            "cyrenza.tools.delegate_agent._safe_record",
            new=AsyncMock(),
        ),
    ):
        result = await tool.execute(args, ctx)

    assert result.is_error is True
    assert result.error_code == ErrorCode.QUOTA_EXCEEDED
    assert "tenant over cap" in (result.error_message or "")
    run_loop_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_delegate_admits_when_preflight_ok():
    """Preflight ``ok=True`` must not short-circuit the tool — the
    usual resolution path should continue. We stop short of booting
    the full inner loop by giving the registry an unknown agent
    (fast rejection path) and asserting the VALIDATION error, which
    only fires after preflight admitted."""
    from cyrenza.tools.delegate_agent import DelegateAgentTool

    tool = DelegateAgentTool()

    # Registry that returns None for the target agent — simulates
    # "unknown agent" without actually booting a delegation loop.
    fake_registry = MagicMock()
    fake_registry.get.return_value = None
    list_all_agent = MagicMock()
    list_all_agent.agent_id = "dummy-agent"
    fake_registry.list_all.return_value = [list_all_agent]

    ctx = _FakeCtx(
        db=MagicMock(),
        redis=MagicMock(),
        agent_registry=fake_registry,
    )
    args = {
        "agent_id": "nonexistent-agent",
        "sub_question": "Does not matter.",
    }

    ok_decision = PreflightDecision(
        ok=True,
        projected_usd=0.5,
        current_spend_usd=1.0,
        limit_usd=50.0,
    )

    with (
        patch(
            "cyrenza.tools.delegate_agent._resolve_max_depth",
            new=AsyncMock(return_value=3),
        ),
        patch(
            "cyrenza.billing.preflight.check_preflight_admission",
            new=AsyncMock(return_value=ok_decision),
        ),
        patch(
            "cyrenza.tools.delegate_agent._safe_record",
            new=AsyncMock(),
        ),
    ):
        result = await tool.execute(args, ctx)

    # Preflight admitted; the downstream "agent not found" path ran.
    # That proves we did NOT short-circuit on preflight.
    assert result.is_error is True
    assert "not found" in (result.error_message or "").lower()
    # Must NOT be tagged QUOTA_EXCEEDED — that code is reserved for
    # the preflight path.
    assert result.error_code != ErrorCode.QUOTA_EXCEEDED
