"""Phase H Week 5 — trigger enqueue API.

Public function callers use to add work items to the matter async
queue. Triggers fire from:

  * Vault upload to a matter folder            → ``vault_upload``
  * Connector sync delivers new data           → ``connector_sync``
  * Watcher firing for a matter                → ``watcher_firing``
  * Deadline within proximity threshold        → ``deadline_proximity``
  * Cross-agent delegation completes           → ``delegation_complete``
  * Time-based daily check on stale matters    → ``time_based``
  * Cross-conversation event                   → ``cross_conversation``

The function is fire-and-forget: it inserts an ``AsyncWorkQueueRow``
with ``status='queued'`` and returns. The ``run_async_worker_tick``
loop claims items via Redis and processes each.

Per-matter rate limit (1 cycle / 5 min) is enforced by the worker
tick at claim time, not here — we want all triggers logged in the
queue even if the worker debounces them. This makes the audit trail
honest about what happened and why work didn't run.
"""
from __future__ import annotations

import uuid
from enum import Enum
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import AsyncWorkQueueRow, MatterRow

logger = structlog.get_logger(__name__)


class TriggerKind(str, Enum):
    """Documented kinds of triggers that produce async work."""
    VAULT_UPLOAD = "vault_upload"
    CONNECTOR_SYNC = "connector_sync"
    WATCHER_FIRING = "watcher_firing"
    DEADLINE_PROXIMITY = "deadline_proximity"
    DELEGATION_COMPLETE = "delegation_complete"
    TIME_BASED = "time_based"
    CROSS_CONVERSATION = "cross_conversation"


async def enqueue_trigger(
    *,
    matter: MatterRow,
    trigger_kind: TriggerKind | str,
    trigger_payload: dict[str, Any] | None = None,
    db: AsyncSession,
) -> AsyncWorkQueueRow | None:
    """Add an async-work item to the queue for ``matter``.

    Args:
      matter:           The matter the work is scoped to.
      trigger_kind:     One of :class:`TriggerKind` (or its str value).
      trigger_payload:  Free-form dict of context for the worker —
                        e.g. ``{"file_id": "f-123"}`` for a vault upload,
                        ``{"deadline_id": "..."}`` for proximity, etc.
                        Capped at ~4KB practically; not enforced.
      db:               AsyncSession scoped to the caller.

    Returns:
      The inserted :class:`AsyncWorkQueueRow`, or ``None`` if the
      matter has ``async_work_enabled=False`` (in which case nothing
      is enqueued — the caller's trigger is silently dropped, with a
      debug log).

    Raises:
      ValueError: if ``trigger_kind`` isn't a valid kind.
    """
    if not matter.async_work_enabled:
        logger.debug(
            "phase_h_trigger_dropped_async_disabled",
            matter_id=matter.id,
            tenant_id=matter.tenant_id,
            trigger_kind=str(trigger_kind),
        )
        return None

    # Normalise enum vs string.
    if isinstance(trigger_kind, TriggerKind):
        kind_str = trigger_kind.value
    else:
        kind_str = str(trigger_kind)
        if kind_str not in {t.value for t in TriggerKind}:
            raise ValueError(
                f"Unknown trigger_kind: {kind_str!r}. Expected one of "
                f"{[t.value for t in TriggerKind]}"
            )

    # Phase I (D) — co-owners. When the matter has additional active
    # owners (sidecar rows with role='primary' or 'co_owner'), enqueue
    # one cycle per active owner so each maintains workplan state from
    # its own domain perspective. Single-owner matters still queue
    # exactly one item — the legacy path is preserved.
    from cyrenza.matters.co_owners import active_owner_agents_for_matter
    active_owners = await active_owner_agents_for_matter(
        matter_id=matter.id, db=db,
    )
    # Fallback: if no sidecar rows AND assigned_agent_id is unset, we
    # still enqueue one item with empty agent_id (the worker tick will
    # warn-and-skip). Matches the pre-Phase-I behaviour.
    if not active_owners:
        active_owners = [matter.assigned_agent_id or ""]

    rows: list[AsyncWorkQueueRow] = []
    for owner_agent_id in active_owners:
        row = AsyncWorkQueueRow(
            id=str(uuid.uuid4()),
            tenant_id=matter.tenant_id,
            matter_id=matter.id,
            agent_id=owner_agent_id,
            trigger_kind=kind_str,
            trigger_payload=trigger_payload or {},
            status="queued",
            attempts=0,
            max_attempts=3,
        )
        db.add(row)
        rows.append(row)
    await db.flush()
    # Maintain legacy contract — return the first row; co-owner
    # enqueue is internal to the trigger plumbing.
    row = rows[0]

    logger.info(
        "phase_h_trigger_enqueued",
        async_work_id=row.id,
        matter_id=matter.id,
        tenant_id=matter.tenant_id,
        agent_id=row.agent_id,
        owners_enqueued=len(rows),
        trigger_kind=kind_str,
    )
    return row


__all__ = ["TriggerKind", "enqueue_trigger"]
