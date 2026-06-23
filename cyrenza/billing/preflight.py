"""R7 — per-request cost preflight.

`check_tenant_quota` gates at the request boundary on rolling-24h
totals, which means a single batch or a deep delegation chain can
still push a tenant past its daily cap *within one request* — the
spend only shows up after the usage events land. This module fills
that gap with a projection-based gate the caller runs *before*
starting an expensive operation:

::

    projected_usd = estimate_request_cost(tier="expert", input=4000, output=8000)
    decision = await check_preflight_admission(
        tenant_id=ctx.tenant_id,
        projected_usd=projected_usd,
        db=ctx.db,
        site="delegate",
    )
    if not decision.ok:
        return ToolResult.error(decision.message, code=ErrorCode.QUOTA_EXCEEDED)

Two callers wire this in Phase 3:

* ``cyrenza/tools/batch/admission.py`` — replaces the hard-coded
  ``$15/1M`` constant with :func:`estimate_request_cost` so price
  changes land once in the model registry, not twice.
* ``cyrenza/tools/delegate_agent.py`` — new gate before the
  recursive mini-agentic loop; returns a typed ``ToolResult.error``
  rather than raising, because delegate is a tool and the parent
  loop needs a normal tool-result envelope.

Design notes:

* Cost math reuses ``cyrenza.llm.registry.get_pricing`` + ``resolve_model``
  so tier-pricing stays a single source of truth alongside ``billing.usage``.
* Daily spend lookup reuses ``compute_daily_spend_status`` — same
  authoritative path the 402 quota gate runs on — so the preflight
  can't disagree with the post-hoc check.
* A ``limit_usd <= 0`` policy means "gate disabled"; :func:`check_preflight_admission`
  admits freely in that case. Matches the behaviour of
  ``compute_daily_spend_status`` at ``limit_usd=0``.
* Default-on per CLAUDE.md principle #6 (``preflight_enabled=True``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings
from cyrenza.llm.registry import get_pricing, resolve_model

logger = structlog.get_logger(__name__)


Site = Literal["batch", "delegate"]


@dataclass(frozen=True)
class PreflightDecision:
    """Outcome of :func:`check_preflight_admission`.

    ``ok=True`` → caller proceeds. ``ok=False`` → caller emits a
    typed error (``ToolResult.error(code=QUOTA_EXCEEDED)`` for tools;
    ``HTTPException(402)`` for route handlers).
    """

    ok: bool
    reason: str | None = None
    message: str | None = None
    projected_usd: float = 0.0
    # Current rolling-24h spend at the moment of the check. Helps
    # the caller build a user-facing message; None when no daily
    # cap exists (limit_usd=0 → gate disabled).
    current_spend_usd: float | None = None
    limit_usd: float | None = None


def estimate_request_cost(
    *,
    tier: str,
    input_tokens: int,
    output_tokens: int,
) -> float:
    """Project the USD cost of a request that will run at ``tier``.

    Uses the tier's default model from :func:`resolve_model` and the
    per-model pricing from :func:`get_pricing` (USD per token). A
    conservative projection is the safer default — callers that need
    to be generous can pass a lower token estimate.
    """
    if input_tokens < 0 or output_tokens < 0:
        return 0.0
    model = resolve_model(tier)
    pricing = get_pricing(model.model_id)
    return (input_tokens * pricing["input"]) + (output_tokens * pricing["output"])


async def check_preflight_admission(
    *,
    tenant_id: str,
    projected_usd: float,
    db: AsyncSession,
    site: Site,
) -> PreflightDecision:
    """Admit ``projected_usd`` against the tenant's remaining daily cap.

    Admits freely when the feature flag is disabled or when the
    tenant's daily limit is 0 (policy = disabled). On breach, emits
    ``cyrenza_preflight_blocked_total{site}`` and returns a
    ``PreflightDecision`` with a message the caller can surface.
    """
    settings = get_settings()

    # Default-on, but still respect the kill-switch so emergency
    # rollback does not need a deploy. Matches how
    # ``reviewer_tier_override_enabled`` is intended to work.
    if not getattr(settings, "preflight_enabled", True):
        return PreflightDecision(ok=True, projected_usd=round(projected_usd, 6))

    if projected_usd <= 0:
        # Zero projection admits regardless of spend — a defensive
        # caller can legitimately ask about a no-op call.
        return PreflightDecision(ok=True, projected_usd=0.0)

    # Reuse the same spend-status computation the post-hoc 402 gate
    # runs on. Failures degrade to admit — a broken daily-spend
    # lookup must not hard-fail every delegate call.
    from cyrenza.billing.usage import compute_daily_spend_status

    try:
        status = await compute_daily_spend_status(tenant_id, db)
    # rationale: preflight is a cost guardrail — a broken lookup must fail open,
    # because the authoritative post-hoc check still runs and will 402.
    except Exception as exc:
        logger.warning(
            "preflight_spend_lookup_failed",
            tenant_id=tenant_id,
            site=site,
            error=str(exc)[:200],
        )
        return PreflightDecision(
            ok=True,
            projected_usd=round(projected_usd, 6),
        )

    if status.limit_usd <= 0:
        # Daily cap disabled by policy — admit.
        return PreflightDecision(
            ok=True,
            projected_usd=round(projected_usd, 6),
            current_spend_usd=round(status.spend_usd, 6),
            limit_usd=0.0,
        )

    total_if_admitted = status.spend_usd + projected_usd
    if total_if_admitted <= status.limit_usd:
        return PreflightDecision(
            ok=True,
            projected_usd=round(projected_usd, 6),
            current_spend_usd=round(status.spend_usd, 6),
            limit_usd=round(status.limit_usd, 6),
        )

    # Breach — emit the blocked counter and return a rich decision.
    try:
        from cyrenza.observability.metrics import record_preflight_blocked

        record_preflight_blocked(tenant_id=tenant_id, site=site)
    # rationale: metric emission best-effort; decision must still return
    except Exception:
        pass

    logger.info(
        "preflight_admission_blocked",
        tenant_id=tenant_id,
        site=site,
        projected_usd=round(projected_usd, 6),
        current_spend_usd=round(status.spend_usd, 6),
        limit_usd=round(status.limit_usd, 6),
        total_if_admitted=round(total_if_admitted, 6),
    )

    remaining = max(0.0, status.limit_usd - status.spend_usd)
    return PreflightDecision(
        ok=False,
        reason="preflight_spend_exceeded",
        message=(
            f"Projected spend ${projected_usd:.2f} would push the tenant "
            f"past its daily LLM cap (${status.spend_usd:.2f} already "
            f"spent of ${status.limit_usd:.2f}, only ${remaining:.2f} "
            "remaining). Wait for the rolling-24h window to roll over "
            "or have an admin raise the cap."
        ),
        projected_usd=round(projected_usd, 6),
        current_spend_usd=round(status.spend_usd, 6),
        limit_usd=round(status.limit_usd, 6),
    )


__all__ = [
    "PreflightDecision",
    "estimate_request_cost",
    "check_preflight_admission",
]
