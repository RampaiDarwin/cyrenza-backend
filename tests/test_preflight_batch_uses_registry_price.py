"""R7 — batch admission projection uses the model registry, not a
hard-coded ``$15/1M`` constant.

The pre-R7 constant drifted away from reality every time Anthropic
republished pricing; unifying through ``estimate_request_cost``
means price changes land once in the registry and every caller
benefits (billing, batch admission, delegate preflight).

Two guardrails here:

1. The old private constant is gone. If someone restores it, the
   registry integration is silently dead — and this test flags it
   at CI time.
2. The projection that batch admission computes matches the
   registry's expert-tier output (within rounding tolerance). We
   drive a 10-file batch past the admission gate and inspect the
   ``projected_spend_usd`` field of the admission result.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.billing.preflight import estimate_request_cost
from cyrenza.billing.usage import DailySpendStatus
from cyrenza.tools.batch import admission as admission_mod
from cyrenza.tools.batch.admission import check_batch_admission


def test_old_hard_coded_constant_is_gone():
    """The pre-R7 constant was the source of price drift. If it
    ever comes back, this test will fail — force the replacement
    to re-route through the registry."""
    assert not hasattr(admission_mod, "_EXPERT_TIER_USD_PER_MTOK"), (
        "pre-R7 hard-coded expert-tier price constant has returned. "
        "Use cyrenza.billing.preflight.estimate_request_cost instead."
    )


@pytest.mark.asyncio
async def test_batch_projection_matches_registry_pricing():
    """A 10-file batch at the default 8000 tokens/doc (80_000 total)
    must project to the same USD the registry computes for that
    token count at the expert tier."""
    settings = MagicMock()
    settings.batch_estimated_tokens_per_doc = 8000
    settings.batch_total_timeout_seconds = 300
    settings.max_concurrent_batches_per_tenant = 3

    fake_status = DailySpendStatus(
        tenant_id="t1",
        spend_usd=0.0,
        limit_usd=1000.0,  # Plenty of headroom.
        pct_used=0.0,
        warn=False,
        exceeded=False,
    )

    fake_redis = AsyncMock()
    fake_redis.incr.return_value = 1
    fake_redis.expire.return_value = True

    fake_db = MagicMock()

    # 10 files × 8000 tokens/doc = 80_000 tokens, split 50/50.
    expected_projection = estimate_request_cost(
        tier="expert",
        input_tokens=40_000,
        output_tokens=40_000,
    )

    with (
        patch(
            "cyrenza.tools.batch.admission.get_settings",
            return_value=settings,
        ),
        patch(
            "cyrenza.billing.usage.check_tenant_quota",
            new=AsyncMock(),
        ),
        patch(
            "cyrenza.billing.usage.compute_daily_spend_status",
            new=AsyncMock(return_value=fake_status),
        ),
    ):
        admission = await check_batch_admission(
            tenant_id="t1",
            file_count=10,
            db=fake_db,
            redis=fake_redis,
        )

    assert admission.ok is True, admission.message
    # Both sides are rounded at 2dp by the admission layer; compare
    # with tolerance rather than exact equality.
    assert admission.projected_spend_usd == pytest.approx(
        round(expected_projection, 2), abs=0.01,
    )
