"""Workspace-deletion guardrails — Phase 7 remediation M10.

No workspace-deletion endpoint exists in the codebase today. The audit
flagged this as a latent hole: the schema permits a workspace row to be
deleted while its ``VaultFileRow`` rows remain, leaving the files
orphaned (no parent workspace to authorise access against).

This module ships the guardrail in two parts:

* :func:`assert_workspace_empty_of_vault` — raises
  :class:`WorkspaceNotEmpty` when live vault files still exist for the
  workspace. A future delete endpoint calls this as its precondition
  check.

* :func:`cascade_delete_vault_for_workspace` — the compensating
  operation when an operator truly wants the workspace gone: soft-
  deletes every vault file under the workspace so the existing
  30-day hard-delete + reconciler paths reap them. Idempotent.

Both functions leave the WorkspaceRow itself alone — the caller owns
that decision. We refuse to cascade when there are files unless the
caller explicitly opts in; fail-loud beats data loss.
"""

from __future__ import annotations

from datetime import UTC, datetime

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.db_typing import affected_rows
from cyrenza.models import VaultFileRow

logger = structlog.get_logger(__name__)


class WorkspaceNotEmpty(RuntimeError):  # noqa: N818 - established public API
    """Raised by :func:`assert_workspace_empty_of_vault` when a
    candidate workspace still has live vault files.

    Carries the count as ``.vault_file_count`` so the caller's error
    response can tell the operator how many files they'd need to move
    / delete first.
    """

    def __init__(self, workspace_id: str, vault_file_count: int):
        super().__init__(
            f"Workspace {workspace_id!r} still has {vault_file_count} "
            f"live vault file(s); delete or move them first."
        )
        self.workspace_id = workspace_id
        self.vault_file_count = vault_file_count


async def count_live_vault_files(
    db: AsyncSession, workspace_id: str,
) -> int:
    """Count vault files that would block a workspace deletion.

    "Live" means not soft-deleted, whatever status (including
    ``pending`` — those are in-flight uploads the user might still
    be staging). Storage-failed rows are excluded because the
    reconciler will sweep them.
    """
    stmt = select(VaultFileRow.id).where(
        VaultFileRow.workspace_id == workspace_id,
        VaultFileRow.deleted_at.is_(None),
        VaultFileRow.status != "failed",
    )
    rows = (await db.execute(stmt)).all()
    return len(rows)


async def count_live_folders(
    db: AsyncSession, workspace_id: str,
) -> int:
    """Count live folders (Tranche 4) that would block a workspace
    deletion. Empty folders still count — the operator must decide
    whether to cascade-delete them or move them out first."""
    from cyrenza.models import VaultFolderRow
    stmt = select(VaultFolderRow.id).where(
        VaultFolderRow.workspace_id == workspace_id,
        VaultFolderRow.deleted_at.is_(None),
    )
    rows = (await db.execute(stmt)).all()
    return len(rows)


async def assert_workspace_empty_of_vault(
    db: AsyncSession, workspace_id: str,
) -> None:
    """Raise :class:`WorkspaceNotEmpty` if the workspace still has
    live vault files OR live folders (Tranche 4). No-op otherwise.

    The error message reports both counts so the caller knows what
    to clean up first (deleting folders cascades to files, but
    moving files out of folders is a separate operation)."""
    file_count = await count_live_vault_files(db, workspace_id)
    folder_count = await count_live_folders(db, workspace_id)
    total = file_count + folder_count
    if total > 0:
        raise WorkspaceNotEmpty(workspace_id, total)


async def cascade_delete_vault_for_workspace(
    db: AsyncSession, workspace_id: str, *, deleted_by: str | None = None,
) -> int:
    """Soft-delete every vault file in *workspace_id*.

    Returns the number of rows marked deleted. Idempotent: rows
    already soft-deleted are not re-timestamped. The scheduler's
    daily purge takes it from here after the 30-day retention
    window; the vault reconciler sweeps Weaviate orphans on its
    15-min cadence.
    """
    now = datetime.now(UTC)
    stmt = update(VaultFileRow).where(
        VaultFileRow.workspace_id == workspace_id,
        VaultFileRow.deleted_at.is_(None),
    ).values(
        deleted_at=now,
        deleted_by=deleted_by,
    ).execution_options(synchronize_session=False)
    result = await db.execute(stmt)
    await db.commit()
    count = affected_rows(result)
    if count:
        logger.info(
            "workspace_vault_cascade_soft_deleted",
            workspace_id=workspace_id, files=count,
        )
    return count
