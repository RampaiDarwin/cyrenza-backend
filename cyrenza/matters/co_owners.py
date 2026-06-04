"""Phase I (D) — multi-agent co-ownership.

Phase H.5 made one specialist primary on each matter
(``MatterRow.assigned_agent_id``). For genuinely cross-domain matters
(M&A, CRE acquisitions, insurance subro), this module adds peer
co-owners through a sidecar table (``MatterOwnerRow``).

Roles:
  * ``primary``  — mirrors ``MatterRow.assigned_agent_id`` (one per matter).
  * ``co_owner`` — peer of primary; chat routing prefers primary by
    default but co-owners can be addressed explicitly via
    ``ChatRequest.agent_id``; both run their own async cycles when
    triggered.
  * ``observer`` — reads matter state through firm-knowledge surfaces
    (cross-matter intelligence, daily brief), but doesn't run async
    cycles.

The chat-routing override (Phase H.5 step 2.5) keeps pinning to
``MatterRow.assigned_agent_id`` by default — the primary owner. That's
correct: when a user opens a chat scoped to a matter without
specifying an agent, the matter's identity is the primary owner. The
co-owner story shows up in three places:

  1. **Explicit per-turn switch** — the user passes
     ``ChatRequest.agent_id=<co-owner agent id>``; the routing
     cascade's step 1 (explicit agent) honors it. Existing path,
     no change needed.
  2. **Async cycles** — when an external trigger fires for the matter
     (vault upload, watcher firing, etc.), the loop should run a
     cycle for EACH active owner (primary + co_owners), not just the
     primary. Each gets to maintain workplan state from its own
     domain perspective. Implemented in
     :func:`active_owner_agents_for_matter`.
  3. **Daily brief / surfacing** — surfaces from the matter go to the
     workspace (already workspace-scoped). Owners are still resolved
     for audit + KPI splits.
"""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Iterable

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import MatterOwnerRow, MatterRow

logger = structlog.get_logger(__name__)


_VALID_ROLES = frozenset({"primary", "co_owner", "observer"})


@dataclass
class MatterOwner:
    """A row from the matter-owner sidecar."""
    agent_id: str
    role: str  # primary | co_owner | observer


async def list_matter_owners(
    *, matter_id: str, db: AsyncSession,
) -> list[MatterOwner]:
    """Every owner of ``matter_id`` (primary + co_owner + observer).

    The primary owner is reflected here as a row when explicitly added
    via :func:`add_matter_owner`; for legacy matters that only have
    ``MatterRow.assigned_agent_id`` set, the resolver returns the
    primary as a synthetic row so callers don't have to special-case
    them.
    """
    stmt = (
        select(MatterOwnerRow)
        .where(MatterOwnerRow.matter_id == matter_id)
    )
    rows = (await db.execute(stmt)).scalars().all()

    if rows:
        return [MatterOwner(agent_id=r.agent_id, role=r.role) for r in rows]

    # Fallback — no sidecar rows yet, but the matter has a primary.
    matter = await db.get(MatterRow, matter_id)
    if matter is None or not matter.assigned_agent_id:
        return []
    return [MatterOwner(
        agent_id=matter.assigned_agent_id, role="primary",
    )]


async def active_owner_agents_for_matter(
    *, matter_id: str, db: AsyncSession,
) -> list[str]:
    """Agent IDs that should run cycles when an async trigger fires
    for ``matter_id``: primary + every co_owner. Observers are
    excluded — they read but don't act.

    Phase H.5 single-owner matters (no sidecar rows): returns
    ``[matter.assigned_agent_id]`` so the existing async loop keeps
    working unchanged.
    """
    owners = await list_matter_owners(matter_id=matter_id, db=db)
    return [
        o.agent_id for o in owners
        if o.role in ("primary", "co_owner") and o.agent_id
    ]


async def add_matter_owner(
    *,
    matter: MatterRow,
    agent_id: str,
    role: str,
    db: AsyncSession,
) -> MatterOwnerRow:
    """Add (or upgrade) an owner on a matter. Idempotent — adding the
    same agent twice updates the role."""
    if role not in _VALID_ROLES:
        raise ValueError(
            f"role must be one of {sorted(_VALID_ROLES)}; got {role!r}"
        )

    # Upsert via read-modify-write to stay portable across SQLite + Postgres.
    stmt = (
        select(MatterOwnerRow)
        .where(MatterOwnerRow.matter_id == matter.id)
        .where(MatterOwnerRow.agent_id == agent_id)
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing is not None:
        if existing.role != role:
            existing.role = role
            await db.flush()
        return existing

    row = MatterOwnerRow(
        tenant_id=matter.tenant_id,
        matter_id=matter.id,
        agent_id=agent_id,
        role=role,
    )
    db.add(row)
    await db.flush()
    logger.info(
        "matter_owner_added",
        matter_id=matter.id, agent_id=agent_id, role=role,
    )

    # If we're adding a primary and the matter row's
    # assigned_agent_id is unset (or stale), sync it. Primary on
    # MatterRow + sidecar agree by design.
    if role == "primary" and matter.assigned_agent_id != agent_id:
        matter.assigned_agent_id = agent_id
        await db.flush()
    return row


async def remove_matter_owner(
    *, matter_id: str, agent_id: str, db: AsyncSession,
) -> bool:
    """Remove a co_owner / observer. Returns False when the row
    doesn't exist or when removal would orphan the matter (last
    primary owner). Removing the primary requires reassignment via
    ``PATCH /v1/matters/{id}`` first."""
    stmt = (
        select(MatterOwnerRow)
        .where(MatterOwnerRow.matter_id == matter_id)
        .where(MatterOwnerRow.agent_id == agent_id)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return False
    if row.role == "primary":
        # Refuse — primary is changed via PATCH /v1/matters/{id} which
        # handles the assigned_agent_id sync atomically.
        return False
    await db.delete(row)
    await db.flush()
    logger.info(
        "matter_owner_removed",
        matter_id=matter_id, agent_id=agent_id, role=row.role,
    )
    return True


__all__ = [
    "MatterOwner",
    "list_matter_owners",
    "active_owner_agents_for_matter",
    "add_matter_owner",
    "remove_matter_owner",
]
