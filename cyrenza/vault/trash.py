"""Durable Vault Trash retention and permanent purge operations."""

from __future__ import annotations

from datetime import datetime

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import PendingIngestionRow, VaultFileRow, VaultFolderRow

logger = structlog.get_logger(__name__)


class EvidenceRetentionError(RuntimeError):
    """An evidence reference must be resolved before its original can be purged."""


async def require_unreferenced_vault_file(
    session: AsyncSession, file: VaultFileRow, *,
    deleting_native_context_ids: frozenset[str] = frozenset(),
) -> None:
    """A SQL cascade or SET NULL is not authority to erase professional evidence."""
    from cyrenza.models import ArtifactProvenanceRow, Base, MessageRow, NativeContextRow
    from cyrenza.security.derived_access import evidence_references

    disposable_derivatives = {"vault_document_structures", "vault_document_pages", "document_entity_mentions",
                              "vault_folder_import_items"}
    # Account cleanup may remove its own native transport associations. The
    # explicit set does not exempt another owner's or another firm's binding,
    # and ordinary Trash never supplies it. All production/source references
    # remain subject to the existing checks below.
    deleting_native_ids = frozenset((await session.scalars(select(NativeContextRow.id).where(
        NativeContextRow.id.in_(deleting_native_context_ids),
        NativeContextRow.tenant_id == file.tenant_id,
        NativeContextRow.owner_id == file.owner_id,
    ))).all()) if deleting_native_context_ids else frozenset()
    for table in Base.metadata.tables.values():
        if table.name in disposable_derivatives:
            continue
        for foreign_key in table.foreign_keys:
            if foreign_key.column.table.name != "vault_files":
                continue
            query = select(foreign_key.parent).where(foreign_key.parent == file.id).limit(1)
            if "tenant_id" in table.c:
                query = query.where(table.c.tenant_id == file.tenant_id)
            if deleting_native_ids and table.name == "assistant_native_contexts":
                query = query.where(table.c.id.not_in(deleting_native_ids))
            elif deleting_native_ids and table.name == "assistant_native_edits":
                query = query.where(table.c.context_id.not_in(deleting_native_ids))
            if await session.scalar(query) is not None:
                raise EvidenceRetentionError("Evidence is still referenced by a retained record")
    if await session.scalar(select(ArtifactProvenanceRow.id).where(
        ArtifactProvenanceRow.tenant_id == file.tenant_id, ArtifactProvenanceRow.source_file_id == file.id).limit(1)):
        raise EvidenceRetentionError("Evidence supports a retained output")
    # Persisted answer receipts are references too, despite not being SQL FKs.
    # Bound memory use for this infrequent destructive check; do not log text.
    cursor = ""
    while True:
        rows = (await session.execute(select(MessageRow.id, MessageRow.metadata_, MessageRow.tool_calls).where(
            MessageRow.tenant_id == file.tenant_id, MessageRow.id > cursor).order_by(MessageRow.id).limit(100))).all()
        if not rows:
            break
        for _identifier, metadata, calls in rows:
            if ("vault", file.id) in set(evidence_references([metadata, calls])):
                raise EvidenceRetentionError("Evidence supports a retained answer")
        cursor = rows[-1][0]


async def purge_expired_vault_trash(
    session: AsyncSession,
    *,
    cutoff: datetime,
) -> dict[str, int]:
    """Permanently remove expired evidence and its derivatives.

    A row is deleted only after both the original blob and searchable vector
    derivatives are gone. Failures remain in Trash for the next retention
    run; deleting the database row first would orphan customer evidence in
    storage while falsely reporting that it had been purged.
    """
    from cyrenza.rag.vector_store import get_vector_store
    from cyrenza.vault.storage import delete_vault_blob_if_unreferenced

    expired_files = list((await session.scalars(
        select(VaultFileRow).where(
            VaultFileRow.deleted_at.is_not(None),
            VaultFileRow.deleted_at < cutoff,
        ).order_by(VaultFileRow.deleted_at)
    )).all())
    purged_files = 0
    failed_files = 0
    for file_row in expired_files:
        file_id = file_row.id
        try:
            locked_file = await session.scalar(select(VaultFileRow).where(
                VaultFileRow.id==file_id, VaultFileRow.deleted_at.is_not(None),
                VaultFileRow.deleted_at<cutoff,
            ).with_for_update().execution_options(populate_existing=True))
            if locked_file is None:
                await session.rollback()
                continue  # Restored after enumeration; never purge live evidence.
            file_row = locked_file
            await require_unreferenced_vault_file(session, file_row)
            await delete_vault_blob_if_unreferenced(
                session,
                file_row.storage_path,
                backend=file_row.storage_backend,
                excluding_file_ids={file_id},
            )
            store = await get_vector_store()
            await store.delete_by_source(file_id, file_row.tenant_id)
            await session.execute(
                delete(PendingIngestionRow).where(
                    PendingIngestionRow.file_id == file_id,
                )
            )
            await session.delete(file_row)
            await session.commit()
            purged_files += 1
        # rationale: a purge crosses object storage, vector storage, and the
        # database; every provider failure must preserve the recoverable row.
        except Exception as error:
            await session.rollback()
            failed_files += 1
            logger.warning(
                "vault_expired_file_purge_failed",
                file_id=file_id,
                error=str(error)[:500],
            )

    # Folder rows carry no external blob. Delete only expired, now-empty
    # folders, deepest first, so RESTRICT parent and file references remain
    # meaningful and a failed file purge preserves the recoverable tree.
    expired_folders = list((await session.scalars(
        select(VaultFolderRow).where(
            VaultFolderRow.deleted_at.is_not(None),
            VaultFolderRow.deleted_at < cutoff,
        )
    )).all())
    expired_folders.sort(
        key=lambda folder: len(folder.path.split("/")), reverse=True,
    )
    purged_folders = 0
    for folder in expired_folders:
        locked_folder = await session.scalar(select(VaultFolderRow).where(
            VaultFolderRow.id==folder.id, VaultFolderRow.deleted_at.is_not(None),
            VaultFolderRow.deleted_at<cutoff,
        ).with_for_update().execution_options(populate_existing=True))
        if locked_folder is None:
            await session.rollback()
            continue
        folder = locked_folder
        has_file = await session.scalar(
            select(VaultFileRow.id).where(
                VaultFileRow.folder_id == folder.id,
            ).limit(1)
        )
        has_child = await session.scalar(
            select(VaultFolderRow.id).where(
                VaultFolderRow.parent_id == folder.id,
            ).limit(1)
        )
        if has_file or has_child:
            continue
        await session.delete(folder)
        await session.commit()
        purged_folders += 1

    return {
        "files": purged_files,
        "folders": purged_folders,
        "failed_files": failed_files,
    }
