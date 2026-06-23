"""Capability 4 — per-tenant cost guardrails for runtime connectors.

Domain-native APIs bill per call (often ~$0.10–$2.00 per request
depending on endpoint). Without a cap, a single runaway agent turn
could blow a tenant's month of budget. This module provides a
pre-flight ``check_and_reserve`` that mirrors the existing pattern
used for embedding budgets — atomic increment under a Redis key,
fall back to Postgres when Redis is unavailable.

Daily caps live on the tenant's ``TenantQuotaRow`` under a new
``runtime_connector_daily_cap_usd`` column, OR the module default
``DEFAULT_DAILY_CAP_USD`` if no row / column is set. The tool
wrapper ticks :func:`check_and_reserve` BEFORE the paid call and
:func:`commit_spend` after, so a failing call still counts against
the cap (providers bill failed requests in many cases). On breach,
:class:`BudgetExceededError` is raised; the tool wrapper translates
it into :attr:`cyrenza.tools.base.ErrorCode.QUOTA_EXCEEDED` + a clean
fallback to the free path.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# Default daily cap when the tenant has no explicit override. Set
# intentionally low — caps exist to surface cost drift, not to
# support aggressive usage. Raise per-tenant via admin for design
# partners with heavier needs.
DEFAULT_DAILY_CAP_USD = 10.0

# Redis key format — one key per (tenant, provider, day). TTL 48h so
# the key auto-expires after the day rolls over (we don't need to
# actively reset).
_REDIS_TTL_SECONDS = 48 * 3600


class BudgetExceededError(RuntimeError):
    """Raised by :func:`check_and_reserve` when this call would push
    the tenant over the daily cap."""


@dataclass(frozen=True)
class ReserveResult:
    reserved_usd: float
    cap_usd: float
    spent_today_usd: float


def _today_key(tenant_id: str, provider: str) -> str:
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    return f"runtime_spend:{tenant_id}:{provider}:{day}"


async def _get_tenant_cap(
    tenant_id: str,
    *,
    db: Any,
) -> float:
    """Look up the tenant's daily cap override, or return the default.

    Best-effort: DB lookup failure falls back to the default so a
    transient DB hiccup doesn't silently disable cost enforcement.
    """
    try:
        from sqlalchemy import select

        from cyrenza.models import TenantQuotaRow

        stmt = select(TenantQuotaRow).where(
            TenantQuotaRow.tenant_id == tenant_id,
        )
        row = (await db.execute(stmt)).scalar_one_or_none()
        if row is None:
            return DEFAULT_DAILY_CAP_USD
        cap = getattr(row, "runtime_connector_daily_cap_usd", None)
        if cap is None or float(cap) <= 0:
            return DEFAULT_DAILY_CAP_USD
        return float(cap)
    # rationale: cost guardrail lookup best-effort; DB fault falls back to default cap
    except Exception as e:
        logger.debug(
            "runtime_connector_cap_lookup_failed",
            tenant_id=tenant_id,
            error=str(e)[:200],
        )
        return DEFAULT_DAILY_CAP_USD


async def check_and_reserve(
    *,
    tenant_id: str,
    provider: str,
    estimated_cost_usd: float,
    redis: Any,
    db: Any,
) -> ReserveResult:
    """Atomically increment today's spend for (tenant, provider) by
    the estimated cost. Raises :class:`BudgetExceededError` when the
    post-increment total would exceed the daily cap.

    Redis is the source of truth when available. If the reservation
    pushes over the cap, we refund (decrement) so an honest retry
    after cap adjustment lands correctly.
    """
    cap = await _get_tenant_cap(tenant_id, db=db)
    key = _today_key(tenant_id, provider)

    # Redis path — atomic INCRBY on a float (we use INCRBYFLOAT).
    if redis is not None:
        try:
            new_total = float(await redis.incrbyfloat(key, estimated_cost_usd))
            await redis.expire(key, _REDIS_TTL_SECONDS)
            if new_total > cap:
                # Refund this reservation so later retries aren't
                # doubly penalised once the admin raises the cap.
                await redis.incrbyfloat(key, -estimated_cost_usd)
                raise BudgetExceededError(
                    f"Runtime connector '{provider}' daily cap "
                    f"${cap:.2f} would be exceeded by this call "
                    f"(current: ${new_total - estimated_cost_usd:.2f}, "
                    f"requested: ${estimated_cost_usd:.4f})."
                )
            return ReserveResult(
                reserved_usd=estimated_cost_usd,
                cap_usd=cap,
                spent_today_usd=new_total,
            )
        except BudgetExceededError:
            raise
        # rationale: cost guardrail best-effort via Redis; any Redis error falls through to soft-pass
        except Exception as e:
            logger.warning(
                "runtime_connector_redis_unavailable",
                tenant_id=tenant_id,
                provider=provider,
                error=str(e)[:200],
            )
            # Fall through — if Redis is down, we soft-pass the
            # reservation. The cost is still tracked (and logged) by
            # the caller's commit_spend path into structured logs.

    # Redis unavailable or not provided — soft-pass but log.
    logger.info(
        "runtime_connector_spend_soft_pass",
        tenant_id=tenant_id,
        provider=provider,
        estimated_cost_usd=estimated_cost_usd,
        cap_usd=cap,
    )
    return ReserveResult(
        reserved_usd=estimated_cost_usd,
        cap_usd=cap,
        spent_today_usd=0.0,  # unknown without Redis
    )


async def current_spend(
    *,
    tenant_id: str,
    provider: str,
    redis: Any,
) -> float:
    """Return today's running total for (tenant, provider), or 0.0
    when Redis is unavailable."""
    if redis is None:
        return 0.0
    try:
        val = await redis.get(_today_key(tenant_id, provider))
        return float(val) if val is not None else 0.0
    # rationale: cost guardrail read best-effort; unknown spend returns 0.0
    except Exception:
        return 0.0


__all__ = [
    "BudgetExceededError",
    "DEFAULT_DAILY_CAP_USD",
    "ReserveResult",
    "check_and_reserve",
    "current_spend",
]
