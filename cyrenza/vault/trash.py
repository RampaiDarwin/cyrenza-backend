"""Durable Vault Trash retention and permanent purge operations."""

from __future__ import annotations

from datetime import datetime

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import PendingIngestionRow, VaultFileRow, VaultFolderRow

logger = structlog.get_logger(__name__)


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
