"""Document-event watcher handler (Tranche 9 9B).

Document-event watchers are PUSH-driven, not poll-driven: connector
sync code calls :func:`cyrenza.watchers.engine.push_document_event`
when a meaningful event occurs. The engine tick for this type is a
no-op — see engine.py.

This module exposes a thin helper that the connector sync layer can
import without pulling the whole engine surface.
"""

from __future__ import annotations

from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


async def notify_event(
    *,
    tenant_id: str,
    connector: str,
    event: str,
    payload: dict[str, Any] | None = None,
    db: AsyncSession,
) -> int:
    """Convenience wrapper around :func:`engine.push_document_event`.

    Called from connector sync code. Returns the number of watchers
    that fired on this event.
    """
    from cyrenza.watchers.engine import push_document_event
    return await push_document_event(
        tenant_id=tenant_id, connector=connector, event=event,
        payload=payload or {}, db=db,
    )
