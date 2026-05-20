"""Phase H.6 — promote ``memory_type='decision'`` rows scoped to a
matter into the workplan's ``decisions`` array.

The model says:

  * **Memory** — *what's known*. Free-form text, recall-ranked, lives
    on ``MemoryRow``.
  * **Workplan** — *what's committed*. Structured, on
    ``MatterWorkplanRow.decisions``, read on every prompt assembly.

A high-confidence decision-type memory scoped to a matter belongs in
both stores. The memory is the recall surface (text the agent can
search); the workplan entry is the structured surface (the agent reads
it on every turn).

This helper looks at recent ``memory_type='decision'`` rows for a
matter and writes any that aren't already represented in the workplan
into the workplan's ``decisions`` array via the standard
``update_workplan`` path. Idempotent: a `decision_id` derived from the
memory_id is the dedup key, so re-running on the same memories doesn't
double-write.

Called from:
  * the matter's daily scan (low-frequency consolidation), and
  * inline after ``store_memory(memory_type='decision', entity_*)`` when
    the importance is high enough that promotion shouldn't wait for the
    nightly pass.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.matters.workplan import (
    WorkplanConflictError,
    WorkplanUpdate,
    derive_decision_id,
    load_or_create_workplan,
    load_workplan,
    update_workplan,
)
from cyrenza.models import MatterRow, MemoryRow

logger = structlog.get_logger(__name__)


async def promote_decisions_for_matter(
    *,
    matter: MatterRow,
    db: AsyncSession,
    window_days: int = 30,
    min_importance: float = 0.7,
) -> int:
    """Promote any not-yet-promoted ``memory_type='decision'`` rows for
    this matter into the workplan's ``decisions`` array.

    Returns the number of rows newly promoted. Idempotent — a memory
    that's already represented (by ``decision_id == f"mem:{memory.id}"``)
    is skipped.

    The workplan write goes through the standard optimistic-locking
    path; on conflict, retries once.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)

    stmt = (
        select(MemoryRow)
        .where(MemoryRow.tenant_id == matter.tenant_id)
        .where(MemoryRow.entity_type == matter.entity_type)
        .where(MemoryRow.entity_id == matter.entity_id)
        .where(MemoryRow.memory_type == "decision")
        .where(MemoryRow.importance >= min_importance)
        .where(MemoryRow.created_at >= cutoff)
        .order_by(MemoryRow.created_at.asc())
    )
    rows = (await db.execute(stmt)).scalars().all()
    if not rows:
        return 0

    # Make sure the workplan row exists.
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id=matter.tenant_id, db=db,
    )

    promoted = 0
    for mem in rows:
        decision_text = (mem.content or "").strip()[:600]
        if not decision_text:
            continue
        # Tier-1 fix — promoter and agent tool both use the content-
        # hashed decision_id so the same decision text from either path
        # collapses to one workplan row. The ``source_memory_id`` field
        # preserves the link back to the originating memory.
        derived_id = derive_decision_id(decision_text)
        if await _already_promoted_by_id(
            matter_id=matter.id, decision_id=derived_id, db=db,
        ):
            continue

        decision_entry = {
            "decision_id": derived_id,
            "decision": decision_text,
            "rationale": "Promoted from agent memory.",
            "made_at": (mem.created_at or datetime.now(timezone.utc))
                .isoformat(),
            "source_memory_id": mem.id,
        }

        for attempt in (1, 2):
            current = await load_workplan(matter.id, db=db)
            if current is None:
                break
            try:
                await update_workplan(
                    matter_id=matter.id,
                    expected_revision=current.revision,
                    update_payload=WorkplanUpdate(decisions=[decision_entry]),
                    db=db,
                )
                promoted += 1
                break
            except WorkplanConflictError:
                if attempt == 2:
                    logger.warning(
                        "phase_h6_decision_promote_conflict",
                        matter_id=matter.id,
                        memory_id=mem.id,
                    )
                    break
                continue
    return promoted


async def _already_promoted_by_id(
    *, matter_id: str, decision_id: str, db: AsyncSession,
) -> bool:
    """Has a decision with ``decision_id == decision_id`` already been
    written to this matter's workplan?

    Tier-1 fix — keys on the content-derived id so any prior write of
    the same decision (via the agent tool, an earlier promotion run,
    or an inline workplan write) is idempotent against re-promotion.
    """
    workplan = await load_workplan(matter_id, db=db)
    if workplan is None:
        return False
    for d in (workplan.decisions or []):
        if isinstance(d, dict) and d.get("decision_id") == decision_id:
            return True
    return False


__all__ = ["promote_decisions_for_matter"]
