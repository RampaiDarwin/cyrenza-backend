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

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import WallRow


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
      * the user is not a member of any wall's two sides.

    Database failures propagate. An authorization boundary must fail closed:
    callers may return no results or fail the request, but must never treat an
    unavailable wall registry as proof that no wall exists.
    """
    if not user_id or not tenant_id or not entity_type:
        return frozenset()

    stmt = select(WallRow).where(
        WallRow.tenant_id == tenant_id,
        WallRow.entity_type == entity_type,
        WallRow.active.is_(True),
    )
    rows = (await db.execute(stmt)).scalars().all()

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


async def excluded_entities_for_user(
    *,
    user_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> frozenset[tuple[str, str]]:
    """Return every ``(entity_type, entity_id)`` hidden by active walls.

    This form is used by corpus-wide Vault and retrieval operations where the
    request is not already scoped to one Deal or other entity type. Database
    failures propagate for the same fail-closed reason as the scoped resolver.
    """
    if not user_id or not tenant_id:
        return frozenset()

    stmt = select(WallRow).where(
        WallRow.tenant_id == tenant_id,
        WallRow.active.is_(True),
    )
    rows = (await db.execute(stmt)).scalars().all()

    excluded: set[tuple[str, str]] = set()
    for wall in rows:
        entity_type = str(wall.entity_type or "")
        if not entity_type:
            continue
        if user_id in (wall.side_a_user_ids or []):
            excluded.update((entity_type, str(value)) for value in (wall.side_b_entity_ids or []))
        elif user_id in (wall.side_b_user_ids or []):
            excluded.update((entity_type, str(value)) for value in (wall.side_a_entity_ids or []))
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
