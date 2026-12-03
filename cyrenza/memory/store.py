"""Persist explicit user corrections for the Assistant.

Cyrenza does not infer a shadow memory of facts, preferences or tasks from
conversation text. Deal facts belong to Deals and institutional standards
belong to Firm Intelligence. This module stores only a user's explicit
correction, with tenant, workspace, conversation and optional Deal scope.
"""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import MemoryRow

logger = structlog.get_logger(__name__)

MEMORY_TYPES: tuple[str, ...] = ("user_correction",)
MEMORY_SCOPES: tuple[str, ...] = ("conversation",)
MEMORY_TRIGGERS: tuple[str, ...] = ("user_correction",)


async def store_correction(
    *,
    detection: Any,
    tenant_id: str,
    user_id: str,
    workspace_id: str,
    conversation_id: str | None,
    agent_id: str | None,
    user_role: str = "member",
    entity_type: str | None = None,
    entity_id: str | None = None,
    db: AsyncSession | None = None,
) -> str | None:
    """Persist a high-confidence explicit correction and return its ID."""
    if not getattr(detection, "is_correction", False):
        return None
    content = getattr(detection, "correct_fact", "") or getattr(
        detection, "summarised", lambda: "",
    )()
    content = str(content or "").strip()
    if len(content) < 3:
        return None
    confidence = float(getattr(detection, "confidence", 0.0) or 0.0)
    if confidence < 0.3:
        return None
    if db is None:
        raise ValueError("Correction storage requires the active database session")

    del user_role
    # This function is invoked by the automatic correction detector. Automatic
    # observations can repair the current conversation, but they cannot silently
    # become cross-conversation, cross-workspace, or institutional memory.
    scope = "conversation"
    if not conversation_id:
        return None

    from cyrenza.models import ConversationRow
    from cyrenza.security.purge_lock import require_account_write_access

    await require_account_write_access(db,user_id,tenant_id=tenant_id)
    conversation = await db.get(ConversationRow,conversation_id)
    if conversation is None or (
        conversation.tenant_id,conversation.workspace_id,conversation.user_id
    ) != (tenant_id,workspace_id,user_id):
        raise PermissionError("A correction must belong to the users authorized conversation")

    from cyrenza.memory.entities import validate_entity_pair

    entity_type, entity_id = validate_entity_pair(entity_type, entity_id)
    memory_id = str(uuid.uuid4())
    db.add(MemoryRow(
        id=memory_id,
        tenant_id=tenant_id,
        user_id=user_id,
        workspace_id=workspace_id,
        agent_id=agent_id,
        content=content,
        memory_type="user_correction",
        importance=0.9,
        entities=[],
        conversation_id=conversation_id,
        scope=scope,
        trigger="user_correction",
        auto_generated=True,
        entity_type=entity_type,
        entity_id=entity_id,
    ))
    await db.flush()
    try:
        from cyrenza.observability.metrics import record_correction_memory_saved

        record_correction_memory_saved(tenant_id=tenant_id, scope=scope)
    # rationale: correction telemetry is optional and must never rollback an otherwise valid explicit correction
    except Exception:
        pass
    logger.info(
        "user_correction_stored",
        tenant_id=tenant_id,
        memory_id=memory_id,
        scope=scope,
        confidence=round(confidence, 3),
    )
    return memory_id


__all__ = [
    "MEMORY_SCOPES",
    "MEMORY_TRIGGERS",
    "MEMORY_TYPES",
    "store_correction",
]
