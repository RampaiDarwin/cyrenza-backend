"""Retention and retry-safe erasure of produced documents.

Deleting a display object is not authority to erase accepted or referenced
work. Unknown historical storage provenance defers erasure; it is not guessed.
"""
from __future__ import annotations

from datetime import datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import ArtifactRow, Base, MessageRow
from cyrenza.security.derived_access import evidence_references
from cyrenza.vault.trash import EvidenceRetentionError

logger = structlog.get_logger(__name__)


async def require_artifact_retention_release(
    session: AsyncSession, artifact: ArtifactRow, *,
    deleting_conversation_ids: frozenset[str] = frozenset(),
    deleting_artifact_ids: frozenset[str] = frozenset(),
) -> None:
    """Preserve production links, version lineage and saved result references."""
    from cyrenza.models import ConversationRow, NativeContextRow

    disposable_native_ids = select(NativeContextRow.id).join(
        ConversationRow, ConversationRow.id == NativeContextRow.conversation_id,
    ).where(
        NativeContextRow.tenant_id == artifact.tenant_id,
        ConversationRow.tenant_id == artifact.tenant_id,
        NativeContextRow.owner_id == ConversationRow.user_id,
        ConversationRow.id.in_(deleting_conversation_ids),
    )

    if await session.scalar(select(NativeContextRow.id).where(
        NativeContextRow.tenant_id == artifact.tenant_id,
        NativeContextRow.result_kind == "artifact", NativeContextRow.result_id == artifact.id,
        NativeContextRow.id.not_in(disposable_native_ids),
    ).limit(1)):
        raise EvidenceRetentionError("This document is associated with retained native work")
    for table in Base.metadata.tables.values():
        if table.name == "artifact_provenance":
            continue  # The object's own citation rows are disposable with it.
        for foreign_key in table.foreign_keys:
            if foreign_key.column.table.name != "artifacts":
                continue
            statement = select(foreign_key.parent).where(foreign_key.parent == artifact.id).limit(1)
            if "tenant_id" in table.c:
                statement = statement.where(table.c.tenant_id == artifact.tenant_id)
            if await session.scalar(statement) is not None:
                raise EvidenceRetentionError("This document is linked to retained professional work")
    cursor = ""
    while True:
        rows = (await session.execute(select(
            ArtifactRow.id, ArtifactRow.parent_artifact_id, ArtifactRow.metadata_,
        ).where(
            ArtifactRow.tenant_id == artifact.tenant_id, ArtifactRow.id > cursor,
        ).order_by(ArtifactRow.id).limit(100))).all()
        if not rows:
            break
        for identifier, parent_id, metadata in rows:
            if identifier == artifact.id or identifier in deleting_artifact_ids:
                continue
            if parent_id == artifact.id or ("artifact", artifact.id) in set(evidence_references(metadata)):
                raise EvidenceRetentionError("This document supports another retained output")
        cursor = rows[-1].id
    cursor = ""
    while True:
        rows = (await session.execute(select(
            MessageRow.id, MessageRow.metadata_, MessageRow.tool_calls,
            MessageRow.attachments, MessageRow.citations,
        ).where(
            MessageRow.tenant_id == artifact.tenant_id, MessageRow.id > cursor,
            MessageRow.conversation_id.not_in(deleting_conversation_ids),
        ).order_by(MessageRow.id).limit(100))).all()
        if not rows:
            break
        for _, metadata, calls, attachments, citations in rows:
            if ("artifact", artifact.id) in set(evidence_references([metadata, calls, attachments, citations])):
                raise EvidenceRetentionError("This document supports a retained answer")
        cursor = rows[-1].id


def artifact_storage_backend(artifact: ArtifactRow) -> str:
    """Require a recorded, still-addressable storage location before erasure."""
    from cyrenza.vault.storage import artifact_storage_receipt

    receipt = (artifact.metadata_ or {}).get("storage_receipt")
    if not receipt or receipt != artifact_storage_receipt():
        raise EvidenceRetentionError("Document storage provenance must be resolved before erasure")
    return str(receipt["backend"])


async def delete_artifact_objects(session: AsyncSession, artifact: ArtifactRow) -> None:
    """Delete exact main/preview keys only with a matching storage receipt.

    The caller locks the row and retains it if any deletion fails. Retrying
    already absent objects is supported by the canonical storage adapter.
    """
    from cyrenza.vault.storage import delete_blob

    backend = artifact_storage_backend(artifact)
    duplicate = await session.scalar(select(ArtifactRow.id).where(
        ArtifactRow.tenant_id == artifact.tenant_id,
        ArtifactRow.id != artifact.id,
        ArtifactRow.storage_path == artifact.storage_path,
    ).limit(1))
    if duplicate:
        raise EvidenceRetentionError("Document storage is shared with another retained output")
    paths = [artifact.storage_path]
    # Previews use server-owned, fixed keys, never arbitrary preview URLs.
    paths.extend(f"artifacts/{artifact.tenant_id}/{artifact.id}/preview.{ext}" for ext in ("png", "txt"))
    for path in paths:
        if not await delete_blob(path, backend=backend):
            raise RuntimeError("Document object erasure was not confirmed")


async def purge_expired_artifacts(session: AsyncSession, *, cutoff: datetime) -> dict[str, int]:
    """Bounded, per-object cleanup; failed or retained objects remain retryable."""
    identifiers = list((await session.scalars(select(ArtifactRow.id).where(
        ArtifactRow.deleted_at.is_not(None), ArtifactRow.deleted_at < cutoff,
    ).order_by(ArtifactRow.deleted_at, ArtifactRow.id).limit(100))).all())
    purged = deferred = 0
    for identifier in identifiers:
        try:
            artifact = await session.scalar(select(ArtifactRow).where(
                ArtifactRow.id == identifier, ArtifactRow.deleted_at < cutoff,
            ).with_for_update().execution_options(populate_existing=True))
            if artifact is None:
                await session.rollback()
                continue
            await require_artifact_retention_release(session, artifact)
            await delete_artifact_objects(session, artifact)
            await session.delete(artifact)
            await session.commit()
            purged += 1
        # rationale: storage/DB failures retain the row for retry; one object
        # failure must not abort retention for unrelated eligible documents.
        except Exception as exc:
            await session.rollback()
            deferred += 1
            logger.warning("artifact_erasure_deferred", artifact_id=identifier, error_type=type(exc).__name__)
    return {"purged": purged, "deferred": deferred}
