"""Scoped recall of explicit Assistant corrections only."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from cyrenza.models import MemoryRow


async def recall_for_system_prompt(
    tenant_id: str,
    user_id: str,
    workspace_id: str,
    conversation_id: str | None,
    query: str,
    db: AsyncSession,
    top_n: int = 5,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> str:
    """Return explicit corrections relevant to the current user and Deal."""
    del query
    now = datetime.now(UTC)
    scope_clause = or_(
        MemoryRow.scope == "tenant",
        and_(MemoryRow.scope == "workspace", MemoryRow.workspace_id == workspace_id),
        and_(
            MemoryRow.scope == "conversation",
            MemoryRow.conversation_id == conversation_id,
        ),
    )
    entity_clause: ColumnElement[bool] = MemoryRow.entity_type.is_(None)
    if entity_type and entity_id:
        entity_clause = or_(
            MemoryRow.entity_type.is_(None),
            and_(
                MemoryRow.entity_type == entity_type,
                MemoryRow.entity_id == entity_id,
            ),
        )
    stmt = (
        select(MemoryRow)
        .where(
            MemoryRow.tenant_id == tenant_id,
            MemoryRow.user_id == user_id,
            MemoryRow.memory_type == "user_correction",
            or_(MemoryRow.expires_at.is_(None), MemoryRow.expires_at > now),
            scope_clause,
            entity_clause,
        )
        .order_by(MemoryRow.importance.desc(), MemoryRow.created_at.desc())
        .limit(max(1, top_n))
    )
    corrections = list((await db.execute(stmt)).scalars().all())
    return "\n".join(
        f"- {correction.content.strip()}"[:700]
        for correction in corrections
        if correction.content.strip()
    )


__all__ = ["recall_for_system_prompt"]
