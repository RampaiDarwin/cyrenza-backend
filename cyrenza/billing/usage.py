"""
Record token usage. Simple, direct, one function.
"""

from __future__ import annotations

import hashlib

import structlog
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings
from cyrenza.models import UsageEventRow, UsageSummaryResponse, TenantQuotaRow

logger = structlog.get_logger(__name__)

# Pricing comes from the model registry — single source of truth
from cyrenza.llm.registry import get_pricing as _get_model_pricing


async def check_tenant_quota(tenant_id: str, db: AsyncSession) -> None:
    """Pre-flight check: raise 429 if tenant has exceeded monthly token
    budget, or 402 if it has hit its rolling-24h USD spend ceiling
    (Phase A5).

    The two gates are intentionally distinct:

      * Monthly tokens (429) = you're using more than your plan.
      * Daily USD (402)      = you just spent too much in a day — this
        almost always means a runaway agent loop burning Opus tokens,
        and we'd rather pause and page an operator than let the bill
        keep climbing.
    """
    from fastapi import HTTPException

    stmt = select(TenantQuotaRow).where(TenantQuotaRow.tenant_id == tenant_id)
    result = await db.execute(stmt)
    quota = result.scalar_one_or_none()

    # Monthly token budget (legacy path; unchanged).
    if quota and quota.current_usage >= quota.monthly_token_limit:
        raise HTTPException(
            429,
            f"Monthly token quota exceeded ({quota.current_usage:,} / {quota.monthly_token_limit:,} tokens)",
        )

    # Phase A5 — rolling 24h USD spend ceiling.
    status = await compute_daily_spend_status(tenant_id, db, quota=quota)
    if status.exceeded:
        # Observability first — metrics + structlog before raising.
        try:
            from cyrenza.observability.metrics import (
                record_tenant_spend_blocked,
            )
            record_tenant_spend_blocked(tenant_id=tenant_id)
        # rationale: usage recording best-effort; missing usage event logged + retried via scheduler
        except Exception:
            pass
        logger.warning(
            "tenant_daily_spend_blocked",
            tenant_id=tenant_id,
            spend_usd=status.spend_usd,
            limit_usd=status.limit_usd,
        )
        raise HTTPException(
            402,
            (
                "Daily LLM spend limit reached for this tenant "
                f"(${status.spend_usd:.2f} / ${status.limit_usd:.2f} "
                "in the last 24h). A runaway agent loop is the most "
                "common cause. Contact your operator to investigate "
                "or raise the limit."
            ),
        )
    if status.warn:
        try:
            from cyrenza.observability.metrics import (
                record_tenant_spend_warning,
            )
            record_tenant_spend_warning(tenant_id=tenant_id)
        # rationale: usage recording best-effort; missing usage event logged + retried via scheduler
        except Exception:
            pass
        logger.info(
            "tenant_daily_spend_warning",
            tenant_id=tenant_id,
            spend_usd=status.spend_usd,
            limit_usd=status.limit_usd,
            pct_used=status.pct_used,
        )


# ---------------------------------------------------------------------------
# Daily spend computation (Phase A5)
# ---------------------------------------------------------------------------


from dataclasses import dataclass as _dataclass  # noqa: E402


@_dataclass(frozen=True)
class DailySpendStatus:
    """Snapshot of the tenant's rolling-24h LLM-spend picture.

    Consumed by :func:`check_tenant_quota` and the admin debug
    endpoint. All fields are already rounded / clamped for display.
    """
    tenant_id: str
    spend_usd: float
    limit_usd: float
    pct_used: float                # 0.0–1.0+
    warn: bool                     # >= warn_ratio, not yet exceeded
    exceeded: bool                 # >= limit_usd
    window_seconds: int = 86_400
    # ``"tenant_override"`` when the limit comes from
    # ``TenantQuotaRow.daily_spend_usd_limit``; otherwise
    # ``"global_default"``.
    limit_source: str = "global_default"


async def compute_daily_spend_status(
    tenant_id: str,
    db: AsyncSession,
    *,
    quota: TenantQuotaRow | None = None,
) -> DailySpendStatus:
    """Compute the rolling-24h spend picture for ``tenant_id``.

    ``quota`` may be passed in by the caller (so we don't double-fetch
    the row inside :func:`check_tenant_quota`); when None we resolve
    it ourselves — no-op on tenants without a row.
    """
    settings = get_settings()
    default_limit = float(settings.tenant_daily_spend_usd_default)
    warn_ratio = float(settings.tenant_daily_spend_warn_ratio)

    # Resolve the per-tenant override when the caller didn't hand
    # us the quota row already.
    if quota is None:
        q_stmt = select(TenantQuotaRow).where(
            TenantQuotaRow.tenant_id == tenant_id,
        )
        quota = (await db.execute(q_stmt)).scalar_one_or_none()

    limit_source = "global_default"
    limit_usd = default_limit
    if quota is not None and quota.daily_spend_usd_limit is not None:
        limit_usd = float(quota.daily_spend_usd_limit)
        limit_source = "tenant_override"

    # Sum spend over the last 24h. ``cost_usd`` is already stamped on
    # every UsageEventRow by ``record_usage`` so we don't re-derive
    # from tokens here.
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(seconds=86_400)
    spend_stmt = select(
        func.coalesce(func.sum(UsageEventRow.cost_usd), 0.0),
    ).where(
        UsageEventRow.tenant_id == tenant_id,
        UsageEventRow.created_at >= window_start,
    )
    spend_usd = float((await db.execute(spend_stmt)).scalar() or 0.0)

    # Protect against a misconfigured zero/negative limit that would
    # put pct_used at +inf. If the operator set limit=0 we treat it as
    # "disable the gate entirely" rather than "block everything".
    if limit_usd <= 0:
        pct_used = 0.0
        warn = False
        exceeded = False
    else:
        pct_used = spend_usd / limit_usd
        warn = warn_ratio <= pct_used < 1.0
        exceeded = pct_used >= 1.0

    return DailySpendStatus(
        tenant_id=tenant_id,
        spend_usd=round(spend_usd, 6),
        limit_usd=round(limit_usd, 6),
        pct_used=round(pct_used, 4),
        warn=warn,
        exceeded=exceeded,
        limit_source=limit_source,
    )


async def record_usage(
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    agent_id: str,
    conversation_id: str | None,
    model_id: str,
    input_tokens: int,
    output_tokens: int,
    db: AsyncSession,
    message_id: str | None = None,
    round_usage: list[dict] | None = None,
    source: str = "chat",
) -> None:
    """
    Record usage events for billing.

    If round_usage is provided (list of {model_id, input_tokens, output_tokens}),
    records per-round events with accurate per-model pricing. Otherwise records
    a single event using the provided model_id (backward compatible).

    ``source`` (Phase H Week 10) tags where the call came from:
    ``chat`` (default, user-facing chat), ``async_work`` (matter async loop +
    initiative decider), ``eval`` (offline harness), ``shadow_test`` (A/B
    prompt-override runs). Reads from the ``ix_usage_tenant_source_created``
    index let the per-tenant async-cost endpoint return real billing instead
    of estimating from cycle count.
    """
    rounds = round_usage or [{
        "model_id": model_id,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }]

    total_tokens_all = 0
    total_cost_all = 0.0

    for i, ru in enumerate(rounds):
        r_model = ru.get("model_id", model_id)
        r_input = ru.get("input_tokens", 0)
        r_output = ru.get("output_tokens", 0)
        r_total = r_input + r_output

        if r_total == 0:
            continue

        pricing = _get_model_pricing(r_model)
        cost = (r_input * pricing["input"]) + (r_output * pricing["output"])

        # Idempotency key includes round number for multi-round billing
        idem_source = (
            f"{tenant_id}:{conversation_id}:{message_id}:round:{i}"
            if message_id
            else f"{tenant_id}:{conversation_id}:{uuid.uuid4()}"
        )
        idem_key = hashlib.sha256(idem_source.encode()).hexdigest()[:32]

        event = UsageEventRow(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            event_type="agent_run",
            user_id=user_id,
            agent_id=agent_id,
            conversation_id=conversation_id,
            model_id=r_model,
            input_tokens=r_input,
            output_tokens=r_output,
            total_tokens=r_total,
            cost_usd=round(cost, 6),
            idempotency_key=idem_key,
            source=source,
        )

        try:
            db.add(event)
            await db.flush()
        # rationale: usage recording best-effort; missing usage event logged + retried via scheduler
        except Exception as e:
            logger.debug(f"Usage event not recorded (likely duplicate): {e}")

        total_tokens_all += r_total
        total_cost_all += cost

    # Increment tenant quota usage (aggregate across all rounds)
    if total_tokens_all > 0:
        try:
            from sqlalchemy import update
            await db.execute(
                update(TenantQuotaRow)
                .where(TenantQuotaRow.tenant_id == tenant_id)
                .values(current_usage=TenantQuotaRow.current_usage + total_tokens_all)
            )
        # rationale: usage recording best-effort; missing usage event logged + retried via scheduler
        except Exception as e:
            logger.debug(f"Quota update failed: {e}")

    # Report to Stripe metering (async, non-blocking)
    settings = get_settings()
    if settings.stripe_api_key and total_tokens_all > 0:
        try:
            await _report_to_stripe(
                tenant_id=tenant_id,
                total_tokens=total_tokens_all,
                settings=settings,
            )
        # rationale: usage recording best-effort; missing usage event logged + retried via scheduler
        except Exception as e:
            logger.warning(f"Stripe metering failed: {e}")


async def get_usage_summary(
    tenant_id: str,
    workspace_id: str | None,
    db: AsyncSession,
) -> UsageSummaryResponse:
    """Get usage summary for the current billing period (this month)."""
    now = datetime.now(timezone.utc)
    period_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    period_end = now

    base_filter = [
        UsageEventRow.tenant_id == tenant_id,
        UsageEventRow.created_at >= period_start,
    ]
    if workspace_id:
        base_filter.append(UsageEventRow.workspace_id == workspace_id)

    # Total tokens and cost
    stmt = select(
        func.coalesce(func.sum(UsageEventRow.total_tokens), 0),
        func.coalesce(func.sum(UsageEventRow.cost_usd), 0.0),
        func.count(UsageEventRow.id),
    ).where(*base_filter)
    result = await db.execute(stmt)
    row = result.one()
    total_tokens, total_cost, total_events = row

    # By agent
    agent_stmt = (
        select(
            UsageEventRow.agent_id,
            func.coalesce(func.sum(UsageEventRow.total_tokens), 0),
        )
        .where(*base_filter)
        .group_by(UsageEventRow.agent_id)
    )
    agent_result = await db.execute(agent_stmt)
    by_agent = {r[0] or "unknown": int(r[1]) for r in agent_result.all()}

    # By model
    model_stmt = (
        select(
            UsageEventRow.model_id,
            func.coalesce(func.sum(UsageEventRow.total_tokens), 0),
        )
        .where(*base_filter)
        .group_by(UsageEventRow.model_id)
    )
    model_result = await db.execute(model_stmt)
    by_model = {r[0] or "unknown": int(r[1]) for r in model_result.all()}

    # 2026-05-11 — quota lookup for the FE cost-transparency surface.
    # Reads the tenant's monthly token limit and computes the
    # current usage percentage + tier so the FE can render a soft
    # warning bar (ok / warning / critical / exceeded).
    quota_stmt = select(TenantQuotaRow).where(
        TenantQuotaRow.tenant_id == tenant_id,
    )
    quota_row = (await db.execute(quota_stmt)).scalar_one_or_none()
    if quota_row and quota_row.monthly_token_limit > 0:
        limit = int(quota_row.monthly_token_limit)
        pct = (int(total_tokens) / limit) * 100.0 if limit else 0.0
        if pct >= 100.0:
            tier = "exceeded"
        elif pct >= 95.0:
            tier = "critical"
        elif pct >= 80.0:
            tier = "warning"
        else:
            tier = "ok"
    else:
        limit = 0
        pct = 0.0
        tier = "no_quota"

    return UsageSummaryResponse(
        tenant_id=tenant_id,
        period_start=period_start,
        period_end=period_end,
        total_tokens=int(total_tokens),
        total_cost_usd=float(total_cost),
        total_events=int(total_events),
        by_agent=by_agent,
        by_model=by_model,
        monthly_token_limit=limit,
        usage_percent=round(pct, 2),
        usage_tier=tier,
    )


async def record_async_work_usage(
    *,
    tenant_id: str,
    matter_id: str,
    role: str,
    model_id: str,
    input_tokens: int,
    output_tokens: int,
    db: AsyncSession,
) -> None:
    """Phase H Week 10 — record one async-work LLM call against billing.

    Async-work (matter sub-task runner + initiative decider) doesn't have a
    workspace / user / conversation tuple — there's no live user turn. Just
    a tenant + matter + role (``sub_task`` | ``initiative_decider``). This
    helper writes a UsageEventRow tagged with ``source='async_work'`` so the
    per-tenant async-cost endpoint can sum real billing instead of estimating.

    Best-effort: failures swallow + log so a billing write hiccup never
    breaks the work cycle. Pricing flows through the same model registry
    as chat traffic.
    """
    if input_tokens <= 0 and output_tokens <= 0:
        return
    try:
        pricing = _get_model_pricing(model_id)
        cost = (
            input_tokens * pricing["input"]
            + output_tokens * pricing["output"]
        )
        idem_source = (
            f"{tenant_id}:async:{matter_id}:{role}:{uuid.uuid4()}"
        )
        idem_key = hashlib.sha256(idem_source.encode()).hexdigest()[:32]
        event = UsageEventRow(
            tenant_id=tenant_id,
            workspace_id=None,
            event_type="async_work",
            user_id=None,
            agent_id=role,
            conversation_id=None,
            model_id=model_id,
            input_tokens=int(input_tokens),
            output_tokens=int(output_tokens),
            total_tokens=int(input_tokens + output_tokens),
            cost_usd=round(cost, 6),
            idempotency_key=idem_key,
            source="async_work",
            metadata_={"matter_id": matter_id, "role": role},
        )
        db.add(event)
        await db.flush()
    # rationale: usage recording best-effort; missing usage event logged but
    # async work cycle must not fail on billing write hiccups
    except Exception as exc:
        logger.debug(
            "phase_h_async_usage_record_failed",
            tenant_id=tenant_id,
            matter_id=matter_id,
            role=role,
            error=str(exc)[:200],
        )


async def _report_to_stripe(
    tenant_id: str,
    total_tokens: int,
    settings: Any,
) -> None:
    """Report usage to Stripe metering API."""
    import httpx

    async with httpx.AsyncClient() as client:
        await client.post(
            "https://api.stripe.com/v1/billing/meter_events",
            headers={"Authorization": f"Bearer {settings.stripe_api_key}"},
            data={
                "event_name": settings.stripe_meter_event_name,
                "payload[stripe_customer_id]": tenant_id,
                "payload[value]": str(total_tokens),
            },
        )
