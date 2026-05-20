"""Phase H — matter resolver.

Maps an ``(entity_type, entity_id)`` pair to a :class:`MatterRow` for a
given tenant. Idempotent: if the matter exists, returns it; otherwise
creates it with sensible defaults and returns the new row.

The shape mirrors the existing ``entity_type`` / ``entity_id`` contract
used across memory, vault, walls, etc. — the matter row promotes that
pair to a first-class entity without changing any existing identifier.

Concurrency: two turns racing to create the same matter are handled by
the unique constraint ``uq_matter_entity (tenant_id, entity_type,
entity_id)``. The loser of the race gets the row the winner wrote.

This is the only entry point that creates matters. Everything else
(workplan I/O, async work, initiative decisions) reads matters via this
resolver to ensure a consistent creation path.
"""
from __future__ import annotations

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import MatterRow

logger = structlog.get_logger(__name__)


_VALID_ENTITY_TYPES = frozenset({
    "matter",
    "deal",
    "property",
    "engagement",
    "client",
    "project",
})


async def resolve_matter(
    *,
    tenant_id: str,
    entity_type: str,
    entity_id: str,
    db: AsyncSession,
    name: str | None = None,
    workspace_id: str | None = None,
    assigned_agent_id: str | None = None,
) -> MatterRow:
    """Return the :class:`MatterRow` for ``(tenant_id, entity_type, entity_id)``.

    If the matter doesn't exist, create it with sensible defaults and
    return the new row. If a concurrent caller created the same matter
    between our check and insert, fall back to a re-read and return the
    winner's row.

    Args:
      tenant_id:        Required. Tenant scope.
      entity_type:      One of: matter | deal | property | engagement | client | project.
                        Caller is responsible for choosing the right type.
      entity_id:        Firm-supplied stable id (e.g. 'project-triton').
                        Lowercased + stripped — caller does not need to.
      db:               AsyncSession scoped to the request.
      name:             Optional human-readable name. Defaults to the
                        entity_id when creating; ignored on existing rows
                        (we don't rename a matter from the resolver path).
      workspace_id:     Optional. Set on creation only.
      assigned_agent_id: Optional. Set on creation only.

    Returns:
      The :class:`MatterRow` for this (tenant, entity_type, entity_id) tuple.

    Raises:
      ValueError: if entity_type isn't recognised or entity_id is empty.
    """
    if not tenant_id:
        raise ValueError("tenant_id is required")
    if entity_type not in _VALID_ENTITY_TYPES:
        raise ValueError(
            f"entity_type must be one of {sorted(_VALID_ENTITY_TYPES)}; "
            f"got {entity_type!r}"
        )
    eid = (entity_id or "").strip().lower()
    if not eid:
        raise ValueError("entity_id must be non-empty")

    # Fast path — read.
    existing = await _find_matter(
        tenant_id=tenant_id, entity_type=entity_type, entity_id=eid, db=db,
    )
    if existing is not None:
        return existing

    # Slow path — create. The unique constraint
    # ``uq_matter_entity (tenant_id, entity_type, entity_id)`` makes
    # this race-safe: a concurrent caller will trigger IntegrityError
    # below, at which point we re-read.
    row = MatterRow(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        entity_type=entity_type,
        entity_id=eid,
        name=name or eid,
        assigned_agent_id=assigned_agent_id,
        status="active",
        priority="normal",
        async_work_enabled=True,
        proactive_surfacing_enabled=True,
        max_proactive_messages_per_day=3,
    )
    db.add(row)
    try:
        await db.flush()
    except IntegrityError as exc:
        # Another caller won the race. Roll back this savepoint and
        # re-read; the winner's row is what we return.
        await db.rollback()
        logger.debug(
            "matter_resolver_race",
            tenant_id=tenant_id,
            entity_type=entity_type,
            entity_id=eid,
            error=str(exc)[:120],
        )
        existing = await _find_matter(
            tenant_id=tenant_id, entity_type=entity_type, entity_id=eid, db=db,
        )
        if existing is None:
            # Truly broken — the constraint fired but no row is visible.
            # Surface as a hard error rather than silently retrying.
            raise RuntimeError(
                f"Matter resolver race for "
                f"({tenant_id}, {entity_type}, {eid}) — constraint fired "
                "but no row visible on re-read"
            ) from exc
        return existing

    logger.info(
        "matter_created",
        matter_id=row.id,
        tenant_id=tenant_id,
        entity_type=entity_type,
        entity_id=eid,
    )
    return row


async def _find_matter(
    *,
    tenant_id: str,
    entity_type: str,
    entity_id: str,
    db: AsyncSession,
) -> MatterRow | None:
    stmt = (
        select(MatterRow)
        .where(MatterRow.tenant_id == tenant_id)
        .where(MatterRow.entity_type == entity_type)
        .where(MatterRow.entity_id == entity_id)
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def find_matter(
    *,
    tenant_id: str,
    entity_type: str,
    entity_id: str,
    db: AsyncSession,
) -> MatterRow | None:
    """Read-only counterpart to :func:`resolve_matter`. Returns the
    matter for ``(tenant_id, entity_type, entity_id)`` if it exists, or
    ``None``. Never creates.

    Tier-1 fix — used at sites that should not pollute the matters
    list with rows on a typo'd entity_id (the chat persist site that
    just wants to stamp ``matter_revision_at_write``). Validates the
    entity_type the same way ``resolve_matter`` does so callers get a
    clean ``None`` on bad input rather than a silent miss.
    """
    if not tenant_id:
        return None
    if entity_type not in _VALID_ENTITY_TYPES:
        return None
    eid = (entity_id or "").strip().lower()
    if not eid:
        return None
    return await _find_matter(
        tenant_id=tenant_id, entity_type=entity_type, entity_id=eid, db=db,
    )


__all__ = ["resolve_matter", "find_matter"]
