"""Phase H.6 / H.7 — release incomplete-followup queue items on event.

The chat finalizer queues ``trigger_kind="incomplete_followup"`` items
with a ``claim_after_at`` based on the agent's stated ETA. That ETA is
a best guess; the *real* signal is the actual arrival of the data.

When a connector sync completes, this helper scans the queue for
incomplete-followup items whose ``waiting_on`` payload references that
connector and resets their ``claim_after_at`` to ``now()`` so the next
worker tick claims them immediately. The same mechanism extends
trivially to other event sources (watcher firings, vault uploads).

Match shape (Phase H.6 + H.7):
  * ``waiting_on: "connector:*"`` — any connector, any resource.
  * ``waiting_on: "connector:clio"`` — any clio sync, regardless of
    which resource it touched.
  * ``waiting_on: "connector:clio:*"`` — same as above (explicit wildcard).
  * ``waiting_on: "connector:clio:court_filings"`` — only matches when
    the sync's ``resources_synced`` includes ``court_filings``. Phase H.7
    granularity: agents can scope follow-ups to a specific resource
    type without firing on every clio sync.
  * Anything else is left alone.

The connector emits ``resources_synced`` via ``SyncResult.source_metadata``;
the sync engine forwards the list to this helper. When the connector
doesn't emit resources (older connector or unstructured sync), the
helper degrades gracefully — type-level matches still fire; resource-
specific waits stay queued until the connector starts reporting.
"""
from __future__ import annotations

from datetime import datetime, timezone

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import AsyncWorkQueueRow

logger = structlog.get_logger(__name__)


async def release_incomplete_followups_for_connector(
    *,
    tenant_id: str,
    connector_type: str,
    db: AsyncSession,
    resources_synced: list[str] | None = None,
) -> int:
    """Release any incomplete-followup queue items waiting on
    ``connector_type``. Returns the number of items released.

    "Released" means: ``claim_after_at`` cleared to NULL so the next
    claim cycle picks them up immediately. The item itself stays in
    ``status='queued'`` — the worker tick handles the actual claim.

    Phase H.7 — when ``resources_synced`` is provided, items waiting on
    ``connector:<type>:<resource>`` only fire when ``resource`` is in
    the list. When ``resources_synced`` is None (older connector that
    doesn't report resource granularity), resource-specific waits stay
    queued; type-level + wildcard waits still release.
    """
    # Find candidates. Cheap query; the queue is bounded.
    stmt = (
        select(AsyncWorkQueueRow)
        .where(AsyncWorkQueueRow.tenant_id == tenant_id)
        .where(AsyncWorkQueueRow.trigger_kind == "incomplete_followup")
        .where(AsyncWorkQueueRow.status == "queued")
        .where(AsyncWorkQueueRow.claim_after_at.isnot(None))
    )
    candidates = (await db.execute(stmt)).scalars().all()
    if not candidates:
        return 0

    released_ids: list[str] = []
    for row in candidates:
        waiting_on = (row.trigger_payload or {}).get("waiting_on", "")
        if not _matches(
            waiting_on,
            connector_type=connector_type,
            resources_synced=resources_synced,
        ):
            continue
        released_ids.append(row.id)

    if not released_ids:
        return 0

    await db.execute(
        update(AsyncWorkQueueRow)
        .where(AsyncWorkQueueRow.id.in_(released_ids))
        .values(claim_after_at=None)
    )
    await db.commit()
    logger.debug(
        "phase_h6_followup_release_complete",
        tenant_id=tenant_id,
        connector_type=connector_type,
        resources_synced=resources_synced,
        item_count=len(released_ids),
    )
    return len(released_ids)


def _matches(
    waiting_on: str,
    *,
    connector_type: str,
    resources_synced: list[str] | None,
) -> bool:
    """Return True iff ``waiting_on`` references this connector type
    (and optionally resource). Phase H.7 — supports four shapes:

    * ``connector:*``                              → matches every sync
    * ``connector:<type>``                         → matches every sync of that type
    * ``connector:<type>:*``                       → same
    * ``connector:<type>:<resource>``              → only matches when
      ``resource`` is in ``resources_synced``. When the sync didn't
      report resources (None), the resource-specific wait stays queued
      (caller should not auto-release).
    """
    if not waiting_on:
        return False
    parts = waiting_on.split(":")
    if len(parts) < 2 or parts[0] != "connector":
        return False
    type_token = parts[1]
    if type_token not in ("*", connector_type):
        return False

    # No resource specified — type-level wait always fires.
    if len(parts) == 2:
        return True

    resource_token = parts[2].strip()
    if not resource_token or resource_token == "*":
        return True

    # Resource specified. Without sync-side resource info we can't
    # confirm — keep the item queued until a sync reports resources.
    if resources_synced is None:
        return False
    return resource_token in {r.strip() for r in resources_synced if r}


__all__ = ["release_incomplete_followups_for_connector"]
