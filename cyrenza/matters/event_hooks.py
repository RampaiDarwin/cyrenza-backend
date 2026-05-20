"""Phase H Week 6 — event hooks that fire async-work triggers.

Single, idempotent entry points used by event sources around the
codebase to fire matter-scoped async-work triggers without each call
site reimplementing the matter-resolution + enqueue glue.

  * ``maybe_enqueue_for_vault_file`` — called from vault upload paths
  * ``maybe_enqueue_for_watcher_firing`` — called from watcher engine
  * ``maybe_enqueue_for_deadline_proximity`` — called from the daily
    deadline scan
  * ``maybe_enqueue_for_delegation_complete`` — called when an
    in-flight delegation lands

Every helper:
  * Is async and idempotent (caller may call multiple times)
  * Resolves the matter via :func:`cyrenza.matters.resolve_matter`
  * Drops silently when the matter is not in scope (no entity ids,
    matter not found, async disabled) — never raises
  * Logs at debug for the no-op path so operators can see why a
    trigger didn't fire
"""
from __future__ import annotations

from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.matters import resolve_matter
from cyrenza.workers import TriggerKind, enqueue_trigger

logger = structlog.get_logger(__name__)


async def maybe_enqueue_for_vault_file(
    *,
    tenant_id: str,
    entity_type: str | None,
    entity_id: str | None,
    file_id: str,
    filename: str,
    workspace_id: str | None,
    db: AsyncSession,
) -> None:
    """When a vault file is uploaded to a matter-scoped folder, fire
    a vault_upload trigger so the worker can decide whether the new
    document changes anything material on the matter."""
    if not entity_type or not entity_id:
        return  # not matter-scoped; no trigger
    try:
        matter = await resolve_matter(
            tenant_id=tenant_id,
            entity_type=entity_type,
            entity_id=entity_id,
            db=db,
            workspace_id=workspace_id,
        )
        await enqueue_trigger(
            matter=matter,
            trigger_kind=TriggerKind.VAULT_UPLOAD,
            trigger_payload={
                "file_id": file_id,
                "filename": filename[:200],
            },
            db=db,
        )
    # rationale: event hooks are best-effort; failures must not crash the upload path
    except Exception as exc:
        logger.debug(
            "phase_h_event_hook_vault_failed",
            tenant_id=tenant_id, file_id=file_id,
            error=str(exc)[:200],
        )


async def maybe_enqueue_for_watcher_firing(
    *,
    tenant_id: str,
    entity_type: str | None,
    entity_id: str | None,
    watcher_id: str,
    firing_id: str,
    db: AsyncSession,
) -> None:
    """When a watcher fires for a matter-scoped entity, enqueue a
    watcher_firing trigger so the worker can decide whether to update
    the workplan and/or surface to the user."""
    if not entity_type or not entity_id:
        return
    try:
        matter = await resolve_matter(
            tenant_id=tenant_id,
            entity_type=entity_type,
            entity_id=entity_id,
            db=db,
        )
        await enqueue_trigger(
            matter=matter,
            trigger_kind=TriggerKind.WATCHER_FIRING,
            trigger_payload={
                "watcher_id": watcher_id,
                "firing_id": firing_id,
            },
            db=db,
        )
    # rationale: matter helper best-effort; degraded data is acceptable when alternate sources fill the gap
    except Exception as exc:
        logger.debug(
            "phase_h_event_hook_watcher_failed",
            tenant_id=tenant_id, watcher_id=watcher_id,
            error=str(exc)[:200],
        )


async def maybe_enqueue_for_deadline_proximity(
    *,
    tenant_id: str,
    entity_type: str,
    entity_id: str,
    deadline_id: str,
    when_utc: str,
    db: AsyncSession,
) -> None:
    """When a deadline falls within the proximity threshold (48h),
    enqueue a deadline_proximity trigger."""
    try:
        matter = await resolve_matter(
            tenant_id=tenant_id,
            entity_type=entity_type,
            entity_id=entity_id,
            db=db,
        )
        await enqueue_trigger(
            matter=matter,
            trigger_kind=TriggerKind.DEADLINE_PROXIMITY,
            trigger_payload={
                "deadline_id": deadline_id,
                "when_utc": when_utc,
            },
            db=db,
        )
    # rationale: matter helper best-effort; degraded data is acceptable when alternate sources fill the gap
    except Exception as exc:
        logger.debug(
            "phase_h_event_hook_deadline_failed",
            tenant_id=tenant_id, deadline_id=deadline_id,
            error=str(exc)[:200],
        )


async def maybe_enqueue_for_delegation_complete(
    *,
    tenant_id: str,
    entity_type: str | None,
    entity_id: str | None,
    delegation_id: str,
    from_agent: str,
    to_agent: str,
    db: AsyncSession,
) -> None:
    """When an in-flight delegation lands, enqueue a delegation_complete
    trigger on the parent matter so the worker can roll the answer
    back into the workplan and decide whether to surface."""
    if not entity_type or not entity_id:
        return
    try:
        matter = await resolve_matter(
            tenant_id=tenant_id,
            entity_type=entity_type,
            entity_id=entity_id,
            db=db,
        )
        await enqueue_trigger(
            matter=matter,
            trigger_kind=TriggerKind.DELEGATION_COMPLETE,
            trigger_payload={
                "delegation_id": delegation_id,
                "from_agent": from_agent,
                "to_agent": to_agent,
            },
            db=db,
        )
    # rationale: matter helper best-effort; degraded data is acceptable when alternate sources fill the gap
    except Exception as exc:
        logger.debug(
            "phase_h_event_hook_delegation_failed",
            tenant_id=tenant_id, delegation_id=delegation_id,
            error=str(exc)[:200],
        )


__all__ = [
    "maybe_enqueue_for_vault_file",
    "maybe_enqueue_for_watcher_firing",
    "maybe_enqueue_for_deadline_proximity",
    "maybe_enqueue_for_delegation_complete",
]
