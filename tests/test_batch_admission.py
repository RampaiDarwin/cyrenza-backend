"""Tier A1 — admission gate + loop-weighting + capacity limiter tests.

Covers:

* ``cyrenza.tools.batch.admission.check_batch_admission`` —
  quota / spend / concurrency / invalid rejection paths + happy path.
* ``cyrenza.tools.batch.admission.release_batch_slot`` — DECR + delete
  semantics, including the "goes negative" corner.
* ``cyrenza.pipeline.tool_routing`` — weighted tool-call counting and
  per-turn cap.
* ``cyrenza.llm.capacity`` — module-level (provider, tier) limiter
  registry, correct capacity resolution from settings.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.tools.batch.admission import (
    REASON_CONCURRENCY,
    REASON_INVALID,
    REASON_QUOTA,
    REASON_SPEND,
    AdmissionResult,
    check_batch_admission,
    release_batch_slot,
)

# =============================================================================
# Helpers
# =============================================================================

def _mock_redis_ok(slot_count: int = 1):
    """Return an AsyncMock redis that returns ``slot_count`` on incr."""
    redis = AsyncMock()
    redis.incr = AsyncMock(return_value=slot_count)
    redis.expire = AsyncMock(return_value=True)
    redis.decr = AsyncMock(return_value=max(0, slot_count - 1))
    redis.delete = AsyncMock(return_value=1)
    return redis


def _mock_db():
    db = MagicMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    db.execute = AsyncMock(return_value=result)
    db.flush = AsyncMock()
    return db


# =============================================================================
# admission.check_batch_admission
# =============================================================================

class TestCheckBatchAdmission:

    @pytest.mark.asyncio
    async def test_zero_files_rejected_as_invalid(self):
        result = await check_batch_admission(
            tenant_id="t-1", file_count=0,
            db=AsyncMock(), redis=_mock_redis_ok(),
        )
        assert not result.ok
        assert result.reason == REASON_INVALID

    @pytest.mark.asyncio
    async def test_quota_exceeded_returns_quota_reason(self):
        from fastapi import HTTPException
        with patch(
            "cyrenza.billing.usage.check_tenant_quota",
            new_callable=AsyncMock,
            side_effect=HTTPException(status_code=429, detail="over budget"),
        ):
            result = await check_batch_admission(
                tenant_id="t-1", file_count=10,
                db=_mock_db(), redis=_mock_redis_ok(),
            )
        assert not result.ok
        assert result.reason == REASON_QUOTA
        assert "over budget" in (result.message or "")

    @pytest.mark.asyncio
    async def test_projected_spend_over_remaining_budget_rejected(self):
        """Projected spend for 1000 files × 8k tokens × $15/1M ≈ $120 —
        exceeds the default $50 daily cap, so admission rejects."""
        from cyrenza.billing.usage import DailySpendStatus
        with (
            patch(
                "cyrenza.billing.usage.check_tenant_quota",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.billing.usage.compute_daily_spend_status",
                new_callable=AsyncMock,
                return_value=DailySpendStatus(
                    tenant_id="t-1", spend_usd=10.0, limit_usd=50.0,
                    pct_used=0.2, warn=False, exceeded=False,
                ),
            ),
        ):
            result = await check_batch_admission(
                tenant_id="t-1", file_count=1000,
                db=_mock_db(), redis=_mock_redis_ok(),
            )
        assert not result.ok
        assert result.reason == REASON_SPEND
        assert result.projected_spend_usd is not None
        assert result.projected_spend_usd > 50.0

    @pytest.mark.asyncio
    async def test_concurrency_cap_rejects_fourth_batch(self):
        """With the default cap of 3, a 4th concurrent batch is rejected
        with reason=concurrency and the counter rolls back."""
        from cyrenza.billing.usage import DailySpendStatus
        redis = _mock_redis_ok(slot_count=4)  # pretend this is the 4th
        with (
            patch(
                "cyrenza.billing.usage.check_tenant_quota",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.billing.usage.compute_daily_spend_status",
                new_callable=AsyncMock,
                return_value=DailySpendStatus(
                    tenant_id="t-1", spend_usd=0.0, limit_usd=500.0,
                    pct_used=0.0, warn=False, exceeded=False,
                ),
            ),
        ):
            result = await check_batch_admission(
                tenant_id="t-1", file_count=5,
                db=_mock_db(), redis=redis,
            )
        assert not result.ok
        assert result.reason == REASON_CONCURRENCY
        # INCR was called (to 4), then DECR rolled it back to 3.
        redis.incr.assert_awaited_once()
        redis.decr.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_redis_down_fails_open_on_slot_gate(self):
        """Authoritative spend gate already passed; if Redis errors we
        allow the batch (the spend gate is the hard cap)."""
        from cyrenza.billing.usage import DailySpendStatus
        redis = AsyncMock()
        redis.incr = AsyncMock(side_effect=RuntimeError("redis down"))
        with (
            patch(
                "cyrenza.billing.usage.check_tenant_quota",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.billing.usage.compute_daily_spend_status",
                new_callable=AsyncMock,
                return_value=DailySpendStatus(
                    tenant_id="t-1", spend_usd=0.0, limit_usd=500.0,
                    pct_used=0.0, warn=False, exceeded=False,
                ),
            ),
        ):
            result = await check_batch_admission(
                tenant_id="t-1", file_count=5,
                db=_mock_db(), redis=redis,
            )
        assert result.ok
        assert result.slot_ttl_seconds is None

    @pytest.mark.asyncio
    async def test_happy_path_returns_ok_with_projected_spend(self):
        from cyrenza.billing.usage import DailySpendStatus
        redis = _mock_redis_ok(slot_count=1)
        with (
            patch(
                "cyrenza.billing.usage.check_tenant_quota",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.billing.usage.compute_daily_spend_status",
                new_callable=AsyncMock,
                return_value=DailySpendStatus(
                    tenant_id="t-1", spend_usd=0.0, limit_usd=500.0,
                    pct_used=0.0, warn=False, exceeded=False,
                ),
            ),
        ):
            result = await check_batch_admission(
                tenant_id="t-1", file_count=50,
                db=AsyncMock(), redis=redis,
            )
        assert result.ok
        assert result.projected_spend_usd is not None
        assert result.projected_spend_usd > 0
        redis.incr.assert_awaited_once()
        redis.expire.assert_awaited_once()


# =============================================================================
# admission.release_batch_slot
# =============================================================================

class TestReleaseBatchSlot:

    @pytest.mark.asyncio
    async def test_decr_and_delete_on_zero(self):
        redis = AsyncMock()
        redis.decr = AsyncMock(return_value=0)
        redis.delete = AsyncMock(return_value=1)
        await release_batch_slot(tenant_id="t-1", redis=redis)
        redis.decr.assert_awaited_once()
        redis.delete.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_decr_only_when_positive(self):
        redis = AsyncMock()
        redis.decr = AsyncMock(return_value=2)
        redis.delete = AsyncMock(return_value=1)
        await release_batch_slot(tenant_id="t-1", redis=redis)
        redis.decr.assert_awaited_once()
        redis.delete.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_redis_down_is_silent(self):
        redis = AsyncMock()
        redis.decr = AsyncMock(side_effect=RuntimeError("boom"))
        # Should not raise.
        await release_batch_slot(tenant_id="t-1", redis=redis)


# =============================================================================
# pipeline.tool_routing — weighted counting + per-turn cap
# =============================================================================

class TestToolRoutingWeights:

    def test_batch_process_weight_scales_with_file_count(self):
        from cyrenza.pipeline.tool_routing import tool_call_weight
        # 10 files → weight 1.0 (min clamp)
        assert tool_call_weight(
            "batch_process", {"file_ids": list(range(10))},
        ) == pytest.approx(1.0)
        # 100 files → weight 10.0 (hits hard ceiling alone)
        assert tool_call_weight(
            "batch_process", {"file_ids": list(range(100))},
        ) == pytest.approx(10.0)
        # Missing file_ids → min clamp to 1.0
        assert tool_call_weight("batch_process", {}) == pytest.approx(1.0)

    def test_unknown_tool_defaults_to_one(self):
        from cyrenza.pipeline.tool_routing import tool_call_weight
        assert tool_call_weight("some_random_tool", {}) == 1.0

    def test_weighter_exception_falls_back_to_one(self):
        from cyrenza.pipeline.tool_routing import (
            TOOL_CALL_WEIGHTS,
            tool_call_weight,
        )
        # Inject a weighter that raises; confirm we don't crash.
        original = TOOL_CALL_WEIGHTS.get("batch_process")
        try:
            TOOL_CALL_WEIGHTS["batch_process"] = lambda _: 1 / 0
            assert tool_call_weight("batch_process", {}) == 1.0
        finally:
            if original is not None:
                TOOL_CALL_WEIGHTS["batch_process"] = original

    def test_per_turn_cap_blocks_second_batch_process(self):
        from cyrenza.pipeline.tool_routing import per_turn_cap_exceeded
        history = [{"name": "batch_process", "input": {"file_ids": [1, 2]}}]
        assert per_turn_cap_exceeded(history, "batch_process") is True

    def test_per_turn_cap_allows_first_batch_process(self):
        from cyrenza.pipeline.tool_routing import per_turn_cap_exceeded
        assert per_turn_cap_exceeded([], "batch_process") is False

    def test_per_turn_cap_no_entry_means_no_cap(self):
        from cyrenza.pipeline.tool_routing import per_turn_cap_exceeded
        history = [{"name": "vault_fetch_file"}] * 100
        # vault_fetch_file has no per-turn cap configured.
        assert per_turn_cap_exceeded(history, "vault_fetch_file") is False

    def test_weighted_total_sums_across_tools(self):
        from cyrenza.pipeline.tool_routing import weighted_tool_call_total
        history = [
            {"name": "vault_fetch_file"},             # weight 1
            {"name": "batch_process",
             "input": {"file_ids": list(range(50))}}, # weight 5
            {"name": "vault_fetch_file"},             # weight 1
        ]
        assert weighted_tool_call_total(history) == pytest.approx(7.0)


# =============================================================================
# batch_process integration — admission blocks before work starts
# =============================================================================

class TestBatchProcessAdmissionIntegration:

    @pytest.mark.asyncio
    async def test_tool_returns_error_when_admission_rejects(self):
        """When the admission gate rejects, the tool must return a
        typed ToolResult.error and never reach the planner."""
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.batch_process import BatchProcessTool

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=AsyncMock(), redis=AsyncMock(),
        )

        rejection = AdmissionResult(
            ok=False, reason=REASON_CONCURRENCY,
            message="Tenant has 3 batches in flight",
        )
        planner_mock = AsyncMock()
        with (
            patch(
                "cyrenza.tools.batch.batch_process.check_batch_admission",
                new_callable=AsyncMock, return_value=rejection,
            ),
            patch(
                "cyrenza.tools.batch.batch_process.release_batch_slot",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.tools.batch.planner.create_extraction_plan",
                planner_mock,
            ),
        ):
            result = await BatchProcessTool().execute(
                {"file_ids": ["f1", "f2"], "instruction": "extract"},
                ctx,
            )

        assert result.is_error
        assert result.error_code == f"admission_{REASON_CONCURRENCY}"
        planner_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_second_batch_process_in_same_turn_blocked(self):
        """Per-turn cap refuses a 2nd call in the same turn before
        even reaching the admission gate."""
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.batch_process import BatchProcessTool

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=AsyncMock(), redis=AsyncMock(),
            tool_results_this_turn={"batch_process": [{"dedup": 1}]},
        )

        admission_mock = AsyncMock()
        with patch(
            "cyrenza.tools.batch.batch_process.check_batch_admission",
            admission_mock,
        ):
            result = await BatchProcessTool().execute(
                {"file_ids": ["f1"], "instruction": "extract"},
                ctx,
            )
        assert result.is_error
        assert result.error_code == "per_turn_cap_exceeded"
        admission_mock.assert_not_awaited()


# =============================================================================
# llm.capacity — (provider, tier) limiter registry
# =============================================================================

class TestCapacityRegistry:

    def setup_method(self):
        from cyrenza.llm.capacity import reset_capacity_for_tests
        reset_capacity_for_tests()

    def test_returns_same_limiter_per_key(self):
        from cyrenza.llm.capacity import get_capacity_limiter
        a = get_capacity_limiter("anthropic", "advanced")
        b = get_capacity_limiter("anthropic", "advanced")
        assert a is b

    def test_different_tiers_get_distinct_limiters(self):
        from cyrenza.llm.capacity import get_capacity_limiter
        a = get_capacity_limiter("anthropic", "advanced")
        b = get_capacity_limiter("anthropic", "expert")
        assert a is not b

    def test_capacity_resolves_from_specific_then_default(self):
        from cyrenza.llm.capacity import get_capacity_limiter
        # anthropic_advanced has an explicit setting
        specific = get_capacity_limiter("anthropic", "advanced")
        assert specific.total_tokens == 25  # matches config default
        # openai_default covers all openai tiers
        openai = get_capacity_limiter("openai", "advanced")
        assert openai.total_tokens == 30

    def test_unknown_provider_falls_back_to_hard_default(self):
        from cyrenza.llm.capacity import get_capacity_limiter
        # No setting for "mistral_*" — should fall back to 20
        fallback = get_capacity_limiter("mistral", "advanced")
        assert fallback.total_tokens == 20

    def test_snapshot_returns_all_registered_limiters(self):
        from cyrenza.llm.capacity import (
            get_capacity_limiter,
            snapshot_capacity,
        )
        get_capacity_limiter("anthropic", "advanced")
        get_capacity_limiter("openai", "standard")
        snap = snapshot_capacity()
        assert "anthropic:advanced" in snap
        assert "openai:standard" in snap
        assert snap["anthropic:advanced"]["total_tokens"] == 25
