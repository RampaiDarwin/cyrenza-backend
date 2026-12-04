"""Pre-dispatch estimate reservations for paid CRE connector calls.

An unavailable budget store blocks paid dispatch. Redis reservations are not
a durable provider-cost ledger or invoice settlement; those remain distinct
release requirements. Failed calls retain their reservation conservatively.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite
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


class BudgetUnavailableError(RuntimeError):
    """The paid call cannot safely establish its spending authorization."""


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

    An absent override selects the default; an unavailable or invalid policy
    does not. A configured zero cap explicitly prohibits paid dispatch.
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
        if cap is None:
            return DEFAULT_DAILY_CAP_USD
        if not isfinite(float(cap)) or float(cap) < 0:
            raise BudgetUnavailableError("Invalid connector spending policy")
        return float(cap)
    # rationale: a policy lookup failure must withhold paid dispatch, not
    # silently replace a firm's potentially stricter limit with the default.
    except Exception as e:
        logger.debug(
            "runtime_connector_cap_lookup_failed",
            tenant_id=tenant_id,
            error=type(e).__name__,
        )
        raise BudgetUnavailableError("Connector spending policy is unavailable") from e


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
    if not tenant_id or not provider or not isfinite(estimated_cost_usd) or estimated_cost_usd < 0:
        raise BudgetUnavailableError("Invalid connector spending reservation")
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
        # rationale: an uncertain reservation must never authorize a paid call.
        except Exception as e:
            logger.warning(
                "runtime_connector_redis_unavailable",
                tenant_id=tenant_id,
                provider=provider,
                error=type(e).__name__,
            )
            raise BudgetUnavailableError("Connector spending reservation is unavailable") from e

    raise BudgetUnavailableError("Connector spending store is unavailable")


async def current_spend(
    *,
    tenant_id: str,
    provider: str,
    redis: Any,
) -> float:
    """Return the observed reservation total; unavailable is never zero."""
    if redis is None:
        raise BudgetUnavailableError("Connector spending store is unavailable")
    try:
        val = await redis.get(_today_key(tenant_id, provider))
        return float(val) if val is not None else 0.0
    # rationale: distinguish missing accounting from a known empty counter.
    except Exception as exc:
        raise BudgetUnavailableError("Connector spending total is unavailable") from exc


__all__ = [
    "BudgetExceededError",
    "BudgetUnavailableError",
    "DEFAULT_DAILY_CAP_USD",
    "ReserveResult",
    "check_and_reserve",
    "current_spend",
]
