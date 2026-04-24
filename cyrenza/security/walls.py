"""Ethical-wall / Chinese-wall resolution (T-AE Phase 1 P1.2).

Given a (user_id, tenant_id, entity_type), this module resolves the
list of entity_ids the user cannot see due to any active wall they
are on. The caller then drops rows whose (entity_type, entity_id)
appears in the exclusion list.

Design notes:

  * Walls are stored in :class:`cyrenza.models.WallRow` — one row
    per named barrier, with two-sided membership (user_ids +
    entity_ids on each side).
  * A user on side A gets side_b_entity_ids excluded. A user on
    side B gets side_a_entity_ids excluded. A user on neither side
    gets no exclusion from this row (other walls may still apply).
  * The resolver unions exclusions across every active wall the
    user is on. One user can be on multiple walls simultaneously.
  * Unscoped rows (entity_type IS NULL on the memory / vault /
    artifact row) are never blocked by a wall — walls operate on
    specific (entity_type, entity_id) pairs only.
  * Enforcement is OPT-IN per tenant: if a tenant has no walls
    configured, the resolver returns ``frozenset()`` and downstream
    filters no-op. Backwards-compatible.

The resolver is intentionally DB-bound (no in-process cache in this
file) — wall changes must take effect immediately for compliance
reasons, and wall count per tenant is typically small (< 100). A
tenant-scoped cache with TTL < 60s may be added later if call
frequency warrants it.
"""
from __future__ import annotations

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import WallRow

logger = structlog.get_logger(__name__)


async def excluded_entity_ids_for_user(
    *,
    user_id: str,
    tenant_id: str,
    entity_type: str,
    db: AsyncSession,
) -> frozenset[str]:
    """Return the set of entity_ids the user cannot see for this entity_type.

    Walks every active WallRow for the tenant + entity_type, checks
    which side (if any) the user is on, and collects the OTHER
    side's entity_ids into the exclusion set.

    Returns an empty frozenset when:
      * the tenant has no walls configured for this entity_type,
      * the user is not a member of any wall's two sides, or
      * the DB lookup fails (fail-open on infrastructure errors so
        the LLM hot path never 500s on a transient DB blip — walls
        are a compliance hardening, not a correctness gate).

    The "fail-open on DB error" call matches the platform's other
    security helpers — an infrastructure outage doesn't take down
    access; it just loses the extra enforcement until DB recovers.
    """
    if not user_id or not tenant_id or not entity_type:
        return frozenset()

    try:
        stmt = select(WallRow).where(
            WallRow.tenant_id == tenant_id,
            WallRow.entity_type == entity_type,
            WallRow.active.is_(True),
        )
        rows = (await db.execute(stmt)).scalars().all()
    # rationale: walls enforcement is fail-open on infrastructure errors — audit logs
    # carry the event, but the LLM hot path doesn't 500 on a transient DB blip.
    except Exception as e:
        logger.warning(
            "walls_lookup_failed",
            user_id=user_id, tenant_id=tenant_id,
            entity_type=entity_type, error=str(e)[:200],
        )
        return frozenset()

    excluded: set[str] = set()
    for wall in rows:
        side_a_users = list(wall.side_a_user_ids or [])
        side_b_users = list(wall.side_b_user_ids or [])
        if user_id in side_a_users:
            # User is on side A → cannot see side B's entities.
            excluded.update(wall.side_b_entity_ids or [])
        elif user_id in side_b_users:
            # User is on side B → cannot see side A's entities.
            excluded.update(wall.side_a_entity_ids or [])
        # Not on either side — no exclusion from this wall.

    return frozenset(excluded)


def user_is_walled_from(
    *,
    user_id: str,
    entity_id: str,
    excluded: frozenset[str],
) -> bool:
    """Predicate form — True when ``entity_id`` is in the exclusion
    set for this user. Callers typically precompute ``excluded`` once
    per request and use this to filter per-row in Python.
    """
    return bool(user_id) and entity_id in excluded
