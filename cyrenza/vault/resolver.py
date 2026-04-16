"""Folder → file ID resolution (Tranche 4 rewrite).

Pre-Tranche-4 this module disambiguated three different "folder"
representations (explicit row, implicit text path, deterministic
hash). Tranche 4 made folders first-class via :mod:`cyrenza.vault.folders`
and dropped the dual model — so this module now does exactly one thing:
given one or more ``vault_folders.id`` UUIDs, return the file ids
under any of those folders or their descendants.

Used by the orchestration / batch tools that accept ``folder_id``
inputs and need to expand them into the file list to operate on.
"""

from __future__ import annotations

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings
from cyrenza.models import VaultFileRow, VaultFolderRow

logger = structlog.get_logger(__name__)


async def resolve_folder_to_file_ids(
    folder_ids: list[str],
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
    max_files: int | None = None,
) -> list[str]:
    """Resolve folder IDs → file IDs, recursively into subfolders.

    For each folder_id, walks its subtree (using the materialised
    ``vault_folders.path`` LIKE prefix) and collects every live
    file's id. Soft-deleted files are excluded. Result is
    deduplicated and capped at ``max_files``.
    """
    if not folder_ids:
        return []

    settings = get_settings()
    if max_files is None:
        max_files = settings.vault_folder_file_limit

    # Resolve each folder_id to its row so we have the materialised path.
    folder_rows = (await db.execute(
        select(VaultFolderRow).where(
            VaultFolderRow.id.in_(folder_ids),
            VaultFolderRow.tenant_id == tenant_id,
            VaultFolderRow.workspace_id == workspace_id,
            VaultFolderRow.deleted_at.is_(None),
        )
    )).scalars().all()

    if not folder_rows:
        logger.debug("no_folders_resolved", folder_ids=folder_ids)
        return []

    # Collect all descendant folder ids (including the requested folders
    # themselves) via path-prefix matching on the materialised path.
    descendant_ids: set[str] = {f.id for f in folder_rows}
    for f in folder_rows:
        children = (await db.execute(
            select(VaultFolderRow.id).where(
                VaultFolderRow.workspace_id == workspace_id,
                VaultFolderRow.path.like(f"{f.path}/%"),
                VaultFolderRow.deleted_at.is_(None),
            )
        )).all()
        descendant_ids.update(c[0] for c in children)

    # Now fetch files in any of those folders, capped.
    file_ids: list[str] = []
    stmt = (
        select(VaultFileRow.id)
        .where(
            VaultFileRow.tenant_id == tenant_id,
            VaultFileRow.workspace_id == workspace_id,
            VaultFileRow.folder_id.in_(descendant_ids),
            VaultFileRow.deleted_at.is_(None),
            VaultFileRow.is_latest == True,  # noqa: E712
            VaultFileRow.status == "ready",
        )
        .limit(max_files)
    )
    for (fid,) in (await db.execute(stmt)).all():
        file_ids.append(fid)
        if len(file_ids) >= max_files:
            logger.warning(
                "folder_file_limit_reached",
                limit=max_files, folder_count=len(folder_rows),
            )
            break

    logger.info(
        "folders_resolved",
        folder_count=len(folder_rows),
        descendant_folder_count=len(descendant_ids),
        file_count=len(file_ids),
    )
    return file_ids
