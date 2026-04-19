"""Per-tenant feature-flag resolver — finishing item 4.

Lookup order:

    1. ``TenantFeatureFlagRow(tenant_id, flag_name)`` — if present:
         * ``enabled=False`` → ``False`` (hard off for this tenant)
         * ``scoped_agent_ids`` empty → ``True``  (tenant-wide)
         * ``scoped_agent_ids`` populated → ``True`` iff ``agent_id`` is in the list
    2. Fall back to ``settings.<flag_name>`` (global default).

The resolver keeps a tiny TTL cache so request-path reads don't hit the
DB on every turn. The cache is invalidated by ``invalidate_flag_cache()``
whenever the admin endpoints write.

Import surface intentionally minimal — just ``is_flag_enabled()`` and
``invalidate_flag_cache()``.
"""

from __future__ import annotations

import time
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


# Cache entry: (resolved_bool, inserted_at). None = "we know there's no row".
_CACHE_TTL_SECONDS = 30.0
_cache: dict[tuple[str, str, str | None], tuple[bool, float]] = {}


def _cache_get(key: tuple[str, str, str | None]) -> bool | None:
    entry = _cache.get(key)
    if entry is None:
        return None
    value, inserted = entry
    if (time.monotonic() - inserted) >= _CACHE_TTL_SECONDS:
        _cache.pop(key, None)
        return None
    return value


def _cache_put(key: tuple[str, str, str | None], value: bool) -> None:
    _cache[key] = (value, time.monotonic())


def invalidate_flag_cache(
    *, tenant_id: str | None = None, flag_name: str | None = None,
) -> int:
    """Drop cache entries matching the given scope.

    - No args: drop everything.
    - ``tenant_id`` only: drop all entries for that tenant.
    - ``tenant_id`` + ``flag_name``: drop entries matching the pair.

    Returns the number of entries removed.
    """
    if tenant_id is None and flag_name is None:
        removed = len(_cache)
        _cache.clear()
        return removed

    keys_to_drop = []
    for k in list(_cache.keys()):
        k_tenant, k_flag, _ = k
        if tenant_id is not None and k_tenant != tenant_id:
            continue
        if flag_name is not None and k_flag != flag_name:
            continue
        keys_to_drop.append(k)
    for k in keys_to_drop:
        _cache.pop(k, None)
    return len(keys_to_drop)


async def is_flag_enabled(
    flag_name: str,
    *,
    tenant_id: str,
    db: AsyncSession,
    agent_id: str | None = None,
) -> bool:
    """Resolve a feature flag with the (tenant, agent, global) lookup order
    described at the module docstring. Returns ``True`` or ``False``.

    Never raises: on DB errors, falls back to the global setting so
    request processing isn't gated on admin-table availability.
    """
    cache_key = (tenant_id or "", flag_name, agent_id)
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    resolved = await _resolve(flag_name, tenant_id, db, agent_id)
    _cache_put(cache_key, resolved)
    return resolved


async def _resolve(
    flag_name: str, tenant_id: str, db: AsyncSession, agent_id: str | None,
) -> bool:
    # --- 1. Tenant-specific override ------------------------------------
    row = None
    try:
        from cyrenza.models import TenantFeatureFlagRow

        stmt = (
            select(TenantFeatureFlagRow)
            .where(
                TenantFeatureFlagRow.tenant_id == tenant_id,
                TenantFeatureFlagRow.flag_name == flag_name,
            )
            .limit(1)
        )
        result = await db.execute(stmt)
        row = result.scalar_one_or_none()
    # rationale: flag resolver best-effort; fall back to default value on any lookup failure
    except Exception as e:
        logger.debug(
            "tenant_flag_lookup_failed",
            flag=flag_name, tenant_id=tenant_id, error=str(e),
        )
        # Fall through to global default.

    if row is not None:
        if not row.enabled:
            return False
        scope = row.scoped_agent_ids or []
        if not scope:
            return True
        return bool(agent_id and agent_id in scope)

    # --- 2. Global default -----------------------------------------------
    settings = get_settings()
    return bool(getattr(settings, flag_name, False))
