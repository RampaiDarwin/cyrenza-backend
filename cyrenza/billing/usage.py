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
    """Pre-flight check: raise 429 if tenant has exceeded monthly token budget."""
    from fastapi import HTTPException

    stmt = select(TenantQuotaRow).where(TenantQuotaRow.tenant_id == tenant_id)
    result = await db.execute(stmt)
    quota = result.scalar_one_or_none()

    if not quota:
        return  # No quota configured = unlimited

    if quota.current_usage >= quota.monthly_token_limit:
        raise HTTPException(
            429,
            f"Monthly token quota exceeded ({quota.current_usage:,} / {quota.monthly_token_limit:,} tokens)",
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
) -> None:
    """
    Record usage events for billing.

    If round_usage is provided (list of {model_id, input_tokens, output_tokens}),
    records per-round events with accurate per-model pricing. Otherwise records
    a single event using the provided model_id (backward compatible).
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
        )

        try:
            db.add(event)
            await db.flush()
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

    return UsageSummaryResponse(
        tenant_id=tenant_id,
        period_start=period_start,
        period_end=period_end,
        total_tokens=int(total_tokens),
        total_cost_usd=float(total_cost),
        total_events=int(total_events),
        by_agent=by_agent,
        by_model=by_model,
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
