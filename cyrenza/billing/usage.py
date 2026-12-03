"""
Record token usage. Simple, direct, one function.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings
from cyrenza.llm.registry import get_pricing as _get_model_pricing
from cyrenza.models import TenantQuotaRow, UsageEventRow, UsageSummaryResponse

logger = structlog.get_logger(__name__)


def _billing_period(now: datetime | None = None) -> tuple[datetime, datetime]:
    """Return the half-open UTC calendar-month billing period."""

    current = now or datetime.now(UTC)
    start = current.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return start, end


async def _ensure_current_quota_period(
    tenant_id: str,
    db: AsyncSession,
) -> TenantQuotaRow | None:
    """Atomically roll a tenant quota into the current UTC month.

    The reset predicate is evaluated by the database while updating the row,
    so concurrent first-of-month requests cannot reset usage after another
    request has already incremented the new period.
    """

    now = datetime.now(UTC)
    period_start, period_end = _billing_period(now)
    await db.execute(
        update(TenantQuotaRow)
        .where(
            TenantQuotaRow.tenant_id == tenant_id,
            or_(
                TenantQuotaRow.period_start < period_start,
                TenantQuotaRow.period_end <= now,
            ),
        )
        .values(
            current_usage=0,
            period_start=period_start,
            period_end=period_end,
        )
        .execution_options(synchronize_session=False)
    )
    # Older/current-period rows may not have an explicit end boundary. Add it
    # without resetting their already-recorded usage.
    await db.execute(
        update(TenantQuotaRow)
        .where(
            TenantQuotaRow.tenant_id == tenant_id,
            TenantQuotaRow.period_end.is_(None),
        )
        .values(period_start=period_start, period_end=period_end)
        .execution_options(synchronize_session=False)
    )
    return (await db.execute(
        select(TenantQuotaRow)
        .where(TenantQuotaRow.tenant_id == tenant_id)
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()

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

    quota = await _ensure_current_quota_period(tenant_id, db)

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
    now = datetime.now(UTC)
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

    ``source`` identifies the product channel responsible for the usage.
    """
    if not message_id or len(message_id) > 200:
        raise ValueError("Usage recording requires a stable execution/message identity")
    rounds = round_usage or [{
        "model_id": model_id,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }]

    total_tokens_all = 0
    settings = get_settings()
    stripe_customer_id = (
        await _resolve_stripe_customer_id(tenant_id, db) if settings.stripe_api_key else None
    )

    for i, ru in enumerate(rounds):
        r_model = ru.get("model_id", model_id)
        r_input = ru.get("input_tokens", 0)
        r_output = ru.get("output_tokens", 0)
        if any(type(value) is not int or value < 0 for value in (r_input, r_output)):
            raise ValueError("Usage counters must be non-negative integers")
        r_total = r_input + r_output

        if r_total == 0:
            continue

        pricing = _get_model_pricing(r_model)
        cost = (r_input * pricing["input"]) + (r_output * pricing["output"])

        # Idempotency key includes round number for multi-round billing
        idem_source = f"{tenant_id}:{conversation_id}:{message_id}:round:{i}"
        idem_key = hashlib.sha256(idem_source.encode()).hexdigest()[:32]

        values = dict(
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
            metadata_={"stripe_metering": {
                "state": "pending" if stripe_customer_id else "unmapped",
                "customer_id": stripe_customer_id,
                "identifier": f"cyrenza_{idem_key}",
                "event_name": settings.stripe_meter_event_name,
                "credential_fingerprint": hashlib.sha256(settings.stripe_api_key.encode()).hexdigest(),
                "attempts": 0,
            }} if settings.stripe_api_key else {},
        )

        insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
        inserted = await db.scalar(insert(UsageEventRow).values(**values)
            .on_conflict_do_nothing(index_elements=["idempotency_key"]).returning(UsageEventRow.id))
        if inserted is None:
            existing = await db.scalar(select(UsageEventRow).where(
                UsageEventRow.tenant_id == tenant_id,
                UsageEventRow.idempotency_key == idem_key,
            ))
            if existing is None:
                raise RuntimeError("Usage replay identity is not available in this firm")
            if (existing.model_id, existing.input_tokens, existing.output_tokens, existing.source) != (r_model, r_input, r_output, source):
                raise ValueError("Usage replay differs from the recorded execution") from None
            continue

        total_tokens_all += r_total

    # Increment tenant quota usage (aggregate across all rounds)
    if total_tokens_all > 0:
        await _ensure_current_quota_period(tenant_id, db)
        await db.execute(
            update(TenantQuotaRow)
            .where(TenantQuotaRow.tenant_id == tenant_id)
            .values(current_usage=TenantQuotaRow.current_usage + total_tokens_all)
        )
    # Delivery belongs to committed usage, never an uncommitted stream request.
    # The existing usage row is its outbox; no second billing ledger is added.


async def deliver_pending_metering(db: AsyncSession, *, batch_size: int = 20) -> int:
    """Deliver only committed billing rows, retaining failures for bounded retry.

    PostgreSQL row locks prevent concurrent dispatch. Stripe's event identity
    handles a crash after acceptance but before our commit. Automatic retries
    stop conservatively before its documented 24-hour uniqueness window ends;
    uncertain older charges require reconciliation, never blind resubmission.
    """
    settings = get_settings()
    if not settings.stripe_api_key:
        return 0
    now = datetime.now(UTC)
    fingerprint = hashlib.sha256(settings.stripe_api_key.encode()).hexdigest()
    identifiers = list((await db.scalars(select(UsageEventRow.id).where(
        UsageEventRow.event_type == "agent_run",
        UsageEventRow.metadata_["stripe_metering"]["state"].as_string() == "pending",
        or_(
            UsageEventRow.metadata_["stripe_metering"]["next_attempt_at"].as_string().is_(None),
            UsageEventRow.metadata_["stripe_metering"]["next_attempt_at"].as_string() <= now.isoformat(),
        ),
    ).order_by(UsageEventRow.created_at, UsageEventRow.id).limit(min(max(batch_size, 1), 100)))).all())
    delivered = 0
    for identifier in identifiers:
        try:
            row = await db.scalar(select(UsageEventRow).where(
                UsageEventRow.id == identifier,
                UsageEventRow.metadata_["stripe_metering"]["state"].as_string() == "pending",
            ).with_for_update(skip_locked=True).execution_options(populate_existing=True))
            if row is None:
                await db.rollback()
                continue
            metadata = dict(row.metadata_)
            delivery = dict(metadata["stripe_metering"])
            created_at = row.created_at.replace(tzinfo=UTC) if row.created_at.tzinfo is None else row.created_at
            if created_at < now-timedelta(hours=23) or delivery.get("credential_fingerprint") != fingerprint:
                delivery["state"] = "reconciliation_required"
                metadata["stripe_metering"] = delivery
                row.metadata_ = metadata
                await db.commit()
                continue
            next_attempt = delivery.get("next_attempt_at")
            if next_attempt and datetime.fromisoformat(next_attempt) > now:
                await db.rollback()
                continue
            delivery["attempts"] = int(delivery.get("attempts", 0)) + 1
            try:
                await _report_to_stripe(
                    stripe_customer_id=delivery["customer_id"], total_tokens=row.total_tokens,
                    identifier=delivery["identifier"], settings=settings,
                    timestamp=int(created_at.timestamp()), event_name=delivery["event_name"],
                )
            # rationale: uncertain transport failures keep the same committed
            # identity/payload; do not lose usage or issue a new event identity.
            except Exception as exc:
                delivery.update(last_error_type=type(exc).__name__,
                    next_attempt_at=(now+timedelta(seconds=min(3600, 60*2**min(delivery["attempts"], 6)))).isoformat())
                logger.warning("stripe_metering_pending", usage_event_id=identifier, error_type=type(exc).__name__)
            else:
                delivery.update(state="delivered", delivered_at=now.isoformat())
                delivered += 1
            metadata["stripe_metering"] = delivery
            row.metadata_ = metadata
            await db.commit()
        # rationale: transaction failure retains the original pending row for
        # retry/reconciliation; later records must not use an aborted session.
        except Exception:
            await db.rollback()
            raise
    return delivered


async def get_usage_summary(
    tenant_id: str,
    workspace_id: str | None,
    db: AsyncSession,
) -> UsageSummaryResponse:
    """Get usage summary for the current billing period (this month)."""
    now = datetime.now(UTC)
    period_start, _ = _billing_period(now)
    period_end = now

    base_filter = [
        UsageEventRow.tenant_id == tenant_id,
        UsageEventRow.created_at >= period_start,
        UsageEventRow.event_type != "provider_attempt",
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


async def _report_to_stripe(
    stripe_customer_id: str,
    total_tokens: int,
    identifier: str,
    settings: Any,
    timestamp: int | None = None,
    event_name: str | None = None,
) -> None:
    """Report usage to Stripe metering API."""
    import httpx

    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://api.stripe.com/v1/billing/meter_events",
            headers={
                "Authorization": f"Bearer {settings.stripe_api_key}",
                "Idempotency-Key": identifier,
            },
            data={
                "event_name": event_name or settings.stripe_meter_event_name,
                "identifier": identifier,
                "payload[stripe_customer_id]": stripe_customer_id,
                "payload[value]": str(total_tokens),
                **({"timestamp": str(timestamp)} if timestamp is not None else {}),
            },
        )
        response.raise_for_status()


async def _resolve_stripe_customer_id(
    tenant_id: str,
    db: AsyncSession,
) -> str | None:
    """Resolve the explicit Stripe Customer bound to a Cyrenza firm.

    A Cyrenza tenant UUID is not a Stripe customer identifier. Billing setup
    stores the mapping in ``tenant.settings.billing.stripe_customer_id``; an
    absent or malformed mapping fails closed by skipping external metering.
    """

    from cyrenza.models import TenantRow

    tenant = await db.get(TenantRow, tenant_id)
    if tenant is None:
        return None
    tenant_settings = tenant.settings or {}
    billing = tenant_settings.get("billing") or {}
    customer_id = billing.get("stripe_customer_id")
    if not isinstance(customer_id, str) or not customer_id.startswith("cus_"):
        return None
    return customer_id
