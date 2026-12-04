"""Private provider-attempt receipts; independent of customer billing.

The receipt is committed before dispatch. A hard crash leaves `started` with
unknown usage for reconciliation. Never infer a zero-cost call from a failure.
No prompt, source passage, credential, or provider error body is stored here.
"""

from __future__ import annotations

import asyncio
import copy
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from typing import Any, TypeVar, cast

import structlog
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from cyrenza.config import get_settings
from cyrenza.db import bind_tenant_to_session, get_session_factory
from cyrenza.models import TenantQuotaRow, TenantRow, UsageEventRow
from cyrenza.security.ai_egress import LOCAL_ENVIRONMENTS, AIEgressDecision, validate_provider_pricing

logger = structlog.get_logger(__name__)
_T = TypeVar("_T")
_USAGE_FIELDS = frozenset({"input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "requests"})


class ProviderAccountingUnavailableError(PermissionError):
    """Dispatch is prohibited when its durable receipt cannot be established."""


class ProviderBudgetExceededError(ProviderAccountingUnavailableError):
    """Existing charges and in-flight reservations leave insufficient capacity."""


def reservation_ceiling(pricing: dict | None, units: dict[str,int] | None) -> Decimal:
    if not pricing or not units:
        raise ProviderAccountingUnavailableError("Exact rates and bounded provider usage are required")
    rates = pricing["usd_per_unit"]
    if any(type(value) is not int or value<0 for value in units.values()) or set(units)-_USAGE_FIELDS:
        raise ProviderAccountingUnavailableError("Invalid provider reservation units")
    if set(rates)-set(units):
        raise ProviderAccountingUnavailableError("Reservation does not cover every billable unit")
    if any(value and key not in rates for key,value in units.items() if key!="requests"):
        raise ProviderAccountingUnavailableError("Provider rates do not cover possible token charges")
    # Deliberately do not net cached input against ordinary input: this is a
    # conservative ceiling, not the settled price calculation.
    with localcontext() as context:
        context.prec=50
        amount = sum((Decimal(units[key])*Decimal(rate) for key,rate in rates.items()),Decimal(0))
    if not amount.is_finite() or amount<0:
        raise ProviderAccountingUnavailableError("Invalid provider reservation price")
    return amount


async def _require_provider_budget(db, tenant_id: str, amount: Decimal) -> dict[str,str]:
    """Caller holds the firm row lock; settlement can only release capacity."""
    quota = await db.scalar(select(TenantQuotaRow).where(TenantQuotaRow.tenant_id==tenant_id))
    configured = quota.daily_spend_usd_limit if quota and quota.daily_spend_usd_limit is not None else get_settings().tenant_daily_spend_usd_default
    cap = Decimal(str(configured))
    if not cap.is_finite() or cap<=0:
        raise ProviderAccountingUnavailableError("A positive deployed provider spending cap is required")
    cutoff = datetime.now(UTC)-timedelta(days=1)
    total, cursor = Decimal(0), ""
    while True:
        rows = (await db.execute(select(UsageEventRow.id,UsageEventRow.metadata_).where(
            UsageEventRow.tenant_id==tenant_id, UsageEventRow.event_type=="provider_attempt",
            UsageEventRow.id>cursor,
            or_(UsageEventRow.created_at>=cutoff,
                UsageEventRow.metadata_["cost"]["status"].as_string()!="estimated",
                UsageEventRow.metadata_["cost"]["status"].as_string().is_(None)),
        ).order_by(UsageEventRow.id).limit(100))).all()
        if not rows:
            break
        for _, metadata in rows:
            cost, reservation = metadata.get("cost") or {}, metadata.get("spend_reservation") or {}
            value = cost.get("amount_usd") if cost.get("status")=="estimated" else reservation.get("amount_usd")
            if value is None:
                raise ProviderAccountingUnavailableError("Unpriced earlier provider usage requires reconciliation")
            consumed = Decimal(value)
            if not consumed.is_finite() or consumed<0:
                raise ProviderAccountingUnavailableError("Invalid earlier provider accounting")
            total += consumed
        cursor = rows[-1].id
    if total+amount>cap:
        raise ProviderBudgetExceededError("Provider spending capacity is reserved or exhausted")
    return {"amount_usd":format(amount,"f"),"cap_usd":format(cap,"f"),"basis":"conservative_usage_ceiling"}


@dataclass(frozen=True)
class ProviderAttempt:
    id: str
    tenant_id: str


async def begin_attempt(
    decision: AIEgressDecision, model_id: str, *, reservation_units: dict[str,int] | None = None,
) -> ProviderAttempt | None:
    if decision.reason == "local_environment":
        return None
    if not decision.authorized or not decision.tenant_id:
        raise ProviderAccountingUnavailableError("An authorized firm is required")
    try:
        validate_provider_pricing(decision.pricing)
    except ValueError as exc:
        raise ProviderAccountingUnavailableError("The provider rate card is invalid") from exc
    pricing = copy.deepcopy(decision.pricing.get(model_id))
    enforce_budget = get_settings().environment not in LOCAL_ENVIRONMENTS
    amount = reservation_ceiling(pricing,reservation_units) if enforce_budget else None
    attempt = ProviderAttempt(str(uuid.uuid4()), decision.tenant_id)
    try:
        async with get_session_factory()() as db:
            await bind_tenant_to_session(db, attempt.tenant_id)
            # NO KEY UPDATE serializes reservations without deadlocking a
            # caller transaction's ordinary tenant foreign-key references.
            tenant = await db.scalar(select(TenantRow).where(TenantRow.id==attempt.tenant_id)
                .with_for_update(key_share=True))
            if tenant is None or not tenant.is_active:
                raise ProviderAccountingUnavailableError("The firm is unavailable or inactive")
            reservation = await _require_provider_budget(db,attempt.tenant_id,amount) if amount is not None else None
            context = structlog.contextvars.get_contextvars()
            # Context attribution is optional, and must belong to the same firm.
            context = context if context.get("tenant_id") == attempt.tenant_id else {}
            db.add(UsageEventRow(
                id=attempt.id, tenant_id=attempt.tenant_id,
                event_type="provider_attempt", source="provider",
                model_id=model_id,
                workspace_id=context.get("workspace_id"),
                user_id=context.get("user_id"),
                conversation_id=context.get("conversation_id"),
                idempotency_key=f"provider:{attempt.id}",
                # These counters belong to billing. Actual attempt usage lives
                # in the private metadata and cannot increment a customer bill.
                input_tokens=0, output_tokens=0, total_tokens=0, cost_usd=0,
                metadata_={
                    "state": "started", "usage_status": "unknown",
                    "provider": decision.provider, "endpoint": decision.endpoint,
                    "routing_scope": decision.region, "purpose": decision.purpose,
                    "data_class": decision.data_class,
                    "contract_reference": decision.contract_reference,
                    "policy_fingerprint": decision.policy_fingerprint,
                    "message_id": context.get("message_id"),
                    "context_fingerprint": context.get("context_fingerprint"),
                    "started_at": datetime.now(UTC).isoformat(),
                    "input_tokens": None, "output_tokens": None,
                    "pricing": pricing, "cost": {"status": "unknown_usage", "amount_usd": None},
                    "model_release": decision.model_release,
                    "spend_reservation": reservation,
                },
            ))
            await db.commit()
    except (SQLAlchemyError, AssertionError, TypeError, ValueError) as exc:
        raise ProviderAccountingUnavailableError("Provider receipt could not be persisted") from exc
    return attempt


async def finish_attempt(
    attempt: ProviderAttempt | None, *, state: str,
    usage: dict[str, Any] | None = None,
    provider_request_id: str | None = None,
) -> bool:
    if attempt is None:
        return False
    if state not in {"completed", "failed", "interrupted"}:
        raise ValueError("Invalid provider-attempt terminal state")
    async with get_session_factory()() as db:
        await bind_tenant_to_session(db, attempt.tenant_id)
        row = (await db.execute(
            select(UsageEventRow).where(
                UsageEventRow.id == attempt.id,
                UsageEventRow.tenant_id == attempt.tenant_id,
                UsageEventRow.event_type == "provider_attempt",
            ).with_for_update()
        )).scalar_one_or_none()
        if row is None or (row.metadata_ or {}).get("state") != "started":
            return False
        metadata = dict(row.metadata_)
        metadata.update(state=state, finished_at=datetime.now(UTC).isoformat())
        if usage is not None:
            if not usage or set(usage) - _USAGE_FIELDS:
                raise ValueError("Invalid provider usage fields")
            for key, value in usage.items():
                if type(value) is not int or value < 0:
                    raise ValueError("Provider usage must contain non-negative integer counters")
                metadata[key] = value
            metadata["usage_status"] = "reported" if "input_tokens" in usage else "request_only"
        if isinstance(provider_request_id, str) and re.fullmatch(r"[A-Za-z0-9_.:/-]{1,200}", provider_request_id):
            metadata["provider_request_id"] = provider_request_id
        metadata["cost"] = estimate_provider_cost(metadata)
        row.metadata_ = metadata
        await db.commit()
        return True


def estimate_provider_cost(receipt: dict[str, Any]) -> dict[str, Any]:
    """Calculate only from this attempt's captured rate card and counters."""
    card = receipt.get("pricing")
    if not card:
        return {"status": "unpriced", "amount_usd": None}
    rates = card["usd_per_unit"]
    raw_units = {key: receipt.get(key) for key in rates}
    if any(type(value) is not int or value < 0 for value in raw_units.values()):
        return {"status": "unknown_usage", "amount_usd": None}
    units = cast(dict[str, int], raw_units)
    if "input_tokens" in rates and card["input_includes_cache"]:
        raw_cached = [receipt.get("cache_read_tokens"), receipt.get("cache_write_tokens")]
        if any(type(value) is not int or value < 0 for value in raw_cached):
            return {"status": "unknown_usage", "amount_usd": None}
        cached = cast(list[int], raw_cached)
        units["input_tokens"] -= sum(cached)
        if units["input_tokens"] < 0:
            return {"status": "inconsistent_usage", "amount_usd": None}
        if any(count and key not in rates for key, count in zip(("cache_read_tokens", "cache_write_tokens"), cached, strict=True)):
            return {"status": "unpriced_cache_usage", "amount_usd": None}
    # A cache-exclusive provider reports these in addition to input tokens.
    elif "input_tokens" in rates:
        for key in ("cache_read_tokens", "cache_write_tokens"):
            value = receipt.get(key)
            if type(value) is not int:
                return {"status": "unknown_usage", "amount_usd": None}
            if value and key not in rates:
                return {"status": "unpriced_cache_usage", "amount_usd": None}
    if "input_tokens" in rates and receipt.get("output_tokens") is None:
        return {"status": "unknown_usage", "amount_usd": None}
    if "input_tokens" in rates and receipt.get("output_tokens") and "output_tokens" not in rates:
        return {"status": "unpriced_output_usage", "amount_usd": None}
    with localcontext() as context:
        context.prec = 50
        amount = sum((Decimal(units[key]) * Decimal(rate) for key, rate in rates.items()), Decimal(0))
    return {"status": "estimated", "amount_usd": format(amount, "f"), "pricing_version": card["version"]}


async def metered_call(
    decision: AIEgressDecision, model_id: str,
    call: Callable[[], Awaitable[_T]],
    *, usage_of: Callable[[_T], dict[str, int] | None] = lambda result: None,
    request_id_of: Callable[[_T], str | None] = lambda result: None,
    reservation_units: dict[str,int] | None = None,
) -> _T:
    """One HTTP/SDK attempt using the same receipt lifecycle as streaming.

    `requests=1` means an observed successful response, not an assertion that
    the provider billed exactly one credit. Unknown/failed calls stay unknown.
    """
    attempt = await begin_attempt(decision, model_id, reservation_units=reservation_units)
    usage = None
    request_id = None
    state = "interrupted"
    try:
        result = await call()
        request_id = request_id_of(result)
        usage = {"requests": 1, **(usage_of(result) or {})}
        state = "completed"
        return result
    except asyncio.CancelledError:
        raise
    # rationale: any transport or decode failure is a failed attempt; retain
    # the original exception for retry decisions and never invent usage.
    except Exception:
        state = "failed"
        raise
    finally:
        try:
            await finish_attempt(attempt, state=state, usage=usage, provider_request_id=request_id)
        # rationale: receipt settlement failure after dispatch must never
        # cause a second paid call; the committed started receipt survives.
        except Exception as exc:
            logger.error("provider_receipt_unsettled", attempt_id=getattr(attempt, "id", None), error_type=type(exc).__name__)
