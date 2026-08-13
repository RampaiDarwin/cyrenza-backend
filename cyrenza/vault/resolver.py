"""Folder → file ID resolution (Tranche 4 rewrite).

Pre-Tranche-4 this module disambiguated three different "folder"
representations (explicit row, implicit text path, deterministic
hash). Tranche 4 made folders first-class via :mod:`cyrenza.vault.folders`
and dropped the dual model — so this module now does exactly one thing:
given one or more ``vault_folders.id`` UUIDs, return the file ids
under any of those folders or their descendants.

Used by the orchestration / batch tools that accept ``folder_id``
inputs and need to expand them into the file list to operate on.

PR2.B1: every caller MUST pass ``auth`` so :func:`apply_vault_acl` can
strip ``confidential`` / ``restricted`` files the caller doesn't own.
Without ACL applied here, vault_analyze_folder / vault_analyze_corpus /
vault_search was exposing files the per-tool ACL would have hidden.
"""

from __future__ import annotations

from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings
from cyrenza.models import VaultFileRow, VaultFolderRow
from cyrenza.vault.acl import apply_vault_acl

logger = structlog.get_logger(__name__)


async def resolve_folder_to_file_ids(
    folder_ids: list[str],
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
    *,
    auth: Any,
    max_files: int | None = None,
) -> list[str]:
    """Resolve folder IDs → file IDs, recursively into subfolders.

    For each folder_id, walks its subtree (using the materialised
    ``vault_folders.path`` LIKE prefix) and collects every live
    file's id. Soft-deleted files are excluded. Result is
    deduplicated and capped at ``max_files``.

    The ``auth`` argument is keyword-only and required: it is threaded
    into :func:`apply_vault_acl` so that confidential and restricted
    files the caller cannot read are stripped before their IDs are
    returned. Background / system callers without a user identity must
    construct an explicit ``_AclCaller`` (see hybrid_search for the
    pattern) rather than skip the parameter.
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

    # Build the file selection through apply_vault_acl so confidential
    # / restricted files are filtered before their IDs leave this
    # function. Tenant + workspace + soft-delete filters come from the
    # ACL helper too — keeps a single source of truth for vault read
    # policy.
    base = (
        select(VaultFileRow)
        .where(VaultFileRow.folder_id.in_(descendant_ids))
        .where(VaultFileRow.is_latest == True)  # noqa: E712
    )
    stmt, py_acl_filter = apply_vault_acl(base, auth)
    file_ids: list[str] = []
    scan_stmt = stmt
    scan_limit = min(max((max_files * 2) + 1, 50), 500)
    while len(file_ids) < max_files:
        batch = list((await db.scalars(
            scan_stmt.order_by(
                VaultFileRow.created_at.desc(), VaultFileRow.id.desc(),
            ).limit(scan_limit)
        )).all())
        if not batch:
            break
        for row in batch:
            if not py_acl_filter(row):
                continue
            file_ids.append(row.id)
            if len(file_ids) >= max_files:
                logger.warning(
                    "folder_file_limit_reached",
                    limit=max_files, folder_count=len(folder_rows),
                )
                break
        if len(file_ids) >= max_files or len(batch) < scan_limit:
            break
        last_scanned = batch[-1]
        scan_stmt = scan_stmt.where(
            (VaultFileRow.created_at < last_scanned.created_at)
            | (
                (VaultFileRow.created_at == last_scanned.created_at)
                & (VaultFileRow.id < last_scanned.id)
            )
        )

    logger.info(
        "folders_resolved",
        folder_count=len(folder_rows),
        descendant_folder_count=len(descendant_ids),
        file_count=len(file_ids),
    )
    return file_ids
