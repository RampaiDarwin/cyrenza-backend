"""Authorized discovery of artifacts in an account storage boundary."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.auth.middleware import AuthContext
from cyrenza.models import ArtifactRow, ConversationRow


async def persist_conversation_pin(db: AsyncSession, conversation: ConversationRow, *, is_pinned: bool) -> None:
    """Navigation preferences do not advance professional activity time."""
    await db.execute(update(ConversationRow).where(ConversationRow.id == conversation.id)
        .values(metadata_={**(conversation.metadata_ or {}), "is_pinned": is_pinned},
                updated_at=conversation.updated_at))


async def list_workspace_artifact_rows(
    db: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    artifact_type: str | None = None,
    audience: str | None = None,
    format: str | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
    limit: int,
    offset: int,
    auth: AuthContext | None = None,
) -> tuple[list[ArtifactRow], int]:
    """Return the paginated, authoritative workspace artifact catalog."""
    conditions = [
        or_(
            ArtifactRow.workspace_id == workspace_id,
            ConversationRow.workspace_id == workspace_id,
        ),
        ArtifactRow.tenant_id == tenant_id,
        ArtifactRow.deleted_at.is_(None),
        ArtifactRow.is_latest.is_(True),
    ]
    if artifact_type is not None:
        conditions.append(ArtifactRow.artifact_type == artifact_type)
    if audience is not None:
        conditions.append(ArtifactRow.audience == audience)
    if format is not None:
        conditions.append(ArtifactRow.format == format)
    if created_after is not None:
        conditions.append(ArtifactRow.created_at >= created_after)
    if created_before is not None:
        conditions.append(ArtifactRow.created_at <= created_before)

    catalog = (
        select(ArtifactRow)
        .outerjoin(ConversationRow, ArtifactRow.conversation_id == ConversationRow.id)
        .where(*conditions)
        .order_by(ArtifactRow.created_at.desc())
    )
    count = (
        select(func.count(ArtifactRow.id))
        .outerjoin(ConversationRow, ArtifactRow.conversation_id == ConversationRow.id)
        .where(*conditions)
    )
    if auth is not None:
        from cyrenza.security.derived_access import visible_artifacts

        rows = []
        total = 0
        scanned = 0
        while True:
            batch = list((await db.scalars(catalog.offset(scanned).limit(200))).all())
            allowed = await visible_artifacts(batch, auth=auth, session=db)
            for row in allowed:
                if offset <= total < offset + limit:
                    rows.append(row)
                total += 1
            if len(batch) < 200:
                return rows, total
            scanned += len(batch)
    rows = list((await db.execute(catalog.limit(limit).offset(offset))).scalars().all())
    total = int((await db.execute(count)).scalar_one())
    return list(rows), total



__all__ = ["list_workspace_artifact_rows"]
