"""Trust-tier resolver — per-tenant override → industry default.

The industry-default :mod:`cyrenza.tools._backends._trust` map is
the curated baseline. Operators override specific domains for a
tenant via :class:`TenantTrustOverrideRow`. This module glues the
two together, caches the per-tenant map for one turn, and degrades
fail-open when the DB is unreachable.

Caching
-------
Per-tenant override rows are stable across a single web_search
invocation — the caller resolves once per result. The cache is a
module-level :class:`functools.lru_cache` keyed on tenant_id with
size 128; a longer-lived cache would risk serving stale overrides
after an admin change. Tests can reset the cache via
:func:`_clear_cache`.

Fail-open
---------
If the DB lookup raises (Redis disconnect, migration not applied
yet in a fresh env, etc.), the resolver returns the industry
default. An override that's missing is strictly less harmful than
blocking the whole search path.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from cyrenza.tools._backends._trust import (
    TIER_UNCLASSIFIED,
    classify_domain,
)

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


# Per-tenant override cache. Module-level dict rather than
# functools.lru_cache on an async function — lru_cache can't wrap
# coroutines cleanly and we need to invalidate from tests.
_TENANT_OVERRIDE_CACHE: dict[str, dict[str, int]] = {}


def _clear_cache() -> None:
    """Reset the per-tenant override cache. Call from tests; never
    needed in production because overrides are expected to be
    low-frequency."""
    _TENANT_OVERRIDE_CACHE.clear()


async def _load_tenant_overrides(
    tenant_id: str, db: "AsyncSession | None",
) -> dict[str, int]:
    """Return a ``{domain: tier}`` map for this tenant. Result is
    cached for the process lifetime; an admin write that needs
    immediate pickup must call :func:`_clear_cache`."""
    if not tenant_id or db is None:
        return {}
    if tenant_id in _TENANT_OVERRIDE_CACHE:
        return _TENANT_OVERRIDE_CACHE[tenant_id]
    try:
        from sqlalchemy import select

        from cyrenza.models import TenantTrustOverrideRow
        stmt = select(
            TenantTrustOverrideRow.domain,
            TenantTrustOverrideRow.tier,
        ).where(TenantTrustOverrideRow.tenant_id == tenant_id)
        rows = (await db.execute(stmt)).all()
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as exc:
        # DB unreachable, table missing (fresh env), or any ORM
        # glitch — return empty override set. The industry default
        # still applies.
        logger.debug(
            "tenant_trust_overrides_load_failed",
            tenant_id=tenant_id,
            error=str(exc)[:200],
        )
        return {}
    overrides = {d.lower(): tier for d, tier in rows}
    _TENANT_OVERRIDE_CACHE[tenant_id] = overrides
    return overrides


async def resolve_trust_tier(
    domain: str,
    *,
    industry: str | None,
    tenant_id: str | None,
    db: "AsyncSession | None" = None,
) -> int:
    """Lookup order:

      1. Per-tenant override (:class:`TenantTrustOverrideRow`) wins.
      2. Industry-default map.
      3. Shared baseline.
      4. Untrusted set.
      5. Unknown → tier 3.

    ``domain`` should be eTLD+1 shape; callers normalise via
    :func:`cyrenza.tools.web_search._etld_plus_one` before calling.
    """
    if not domain:
        return TIER_UNCLASSIFIED
    d = domain.lower().strip()

    if tenant_id:
        overrides = await _load_tenant_overrides(tenant_id, db)
        if d in overrides:
            return overrides[d]

    return classify_domain(d, industry=industry)


__all__ = [
    "resolve_trust_tier",
    "_clear_cache",
]
