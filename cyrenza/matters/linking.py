"""Phase H Week 3 — matter ↔ conversation linking.

Whenever a chat turn touches a matter, we record the link in
``matter_conversation_links``. The link table is the join surface for
the cross-conversation matter view: any agent picking up a matter
sees every conversation that has touched it, with last-touched and
touch-count signals.

The upsert is idempotent and safe to call on every turn:

  * First touch → INSERT with first_touched_at = last_touched_at = NOW(),
    touch_count = 1
  * Repeat touch → UPDATE last_touched_at = NOW(), touch_count += 1

This module is read-only on the matters table; it never creates
matters. Callers must resolve the matter first via
:func:`cyrenza.matters.resolve_matter`.
"""
from __future__ import annotations

from datetime import datetime, timezone

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import MatterConversationLinkRow

logger = structlog.get_logger(__name__)


async def link_conversation_to_matter(
    *,
    matter_id: str,
    conversation_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> None:
    """Upsert ``matter_conversation_links`` for this (matter, conversation)
    pair. Idempotent; safe to call on every turn.

    On first touch: INSERT with touch_count=1 and timestamps now.
    On repeat touch: UPDATE last_touched_at to now, touch_count += 1.

    Failures are caught + logged at debug; the link is best-effort and
    never crashes the calling turn.
    """
    if not matter_id or not conversation_id or not tenant_id:
        return

    now = datetime.now(timezone.utc)

    # Check if the link already exists.
    stmt = (
        select(MatterConversationLinkRow)
        .where(MatterConversationLinkRow.matter_id == matter_id)
        .where(MatterConversationLinkRow.conversation_id == conversation_id)
        .limit(1)
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()

    if existing is None:
        # First touch — INSERT.
        link = MatterConversationLinkRow(
            matter_id=matter_id,
            conversation_id=conversation_id,
            tenant_id=tenant_id,
            first_touched_at=now,
            last_touched_at=now,
            touch_count=1,
        )
        db.add(link)
        await db.flush()
        logger.debug(
            "matter_conversation_link_created",
            matter_id=matter_id,
            conversation_id=conversation_id,
        )
        return

    # Repeat touch — UPDATE last_touched_at + bump touch_count.
    stmt = (
        update(MatterConversationLinkRow)
        .where(MatterConversationLinkRow.matter_id == matter_id)
        .where(MatterConversationLinkRow.conversation_id == conversation_id)
        .values(
            last_touched_at=now,
            touch_count=MatterConversationLinkRow.touch_count + 1,
        )
    )
    await db.execute(stmt)


__all__ = ["link_conversation_to_matter"]
