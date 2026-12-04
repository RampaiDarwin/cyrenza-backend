"""Folder operations — single source of truth (Tranche 4).

Replaces the old triple-headed model where a folder could be:
  * a ``VaultFileRow`` with ``document_type='folder'``,
  * an implicit text path on file rows' ``folder`` column, or
  * a deterministic SHA-256 hash of ``tenant:workspace:path``.

After Tranche 4 there is exactly one concept: a row in the
``vault_folders`` table identified by its UUID. Files reference it via
:attr:`cyrenza.models.VaultFileRow.folder_id`. ``folder_id IS NULL``
means workspace root — explicit, single meaning.

Public API:

* :func:`get_folder_or_404` — fetch by id, raise 404 if missing /
  wrong tenant / soft-deleted. Use this on any read path.
* :func:`create_folder` — atomic create with case-insensitive
  unique-name-per-parent enforcement.
* :func:`move_folder` — change parent + re-materialise paths for the
  whole subtree. Refuses cycles.
* :func:`soft_delete_folder` — cascades to subfolders + files.
* :func:`materialise_path` — derive ``"a/b/c"`` from a parent chain.
* :func:`list_children` — folders directly under a parent.
* :func:`folder_path_or_root` — convenience for response builders to
  display "/" when ``folder_id IS NULL``.

All helpers raise :class:`fastapi.HTTPException` on user-facing errors
so call sites stay thin.
"""

from __future__ import annotations

import uuid
from datetime import UTC

import structlog
from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import VaultFileRow, VaultFolderRow, WorkspaceRow

logger = structlog.get_logger(__name__)


# Maximum folder-tree depth. Prevents pathological nesting that would
# blow the materialised path column or stack-overflow recursive walks.
MAX_FOLDER_DEPTH = 32


class FolderNotFound(HTTPException):
    def __init__(self, folder_id: str):
        super().__init__(
            status_code=404,
            detail=f"Folder {folder_id!r} not found",
        )


class FolderNameConflict(HTTPException):
    def __init__(self, name: str, parent_id: str | None):
        scope = f"in parent {parent_id!r}" if parent_id else "at workspace root"
        super().__init__(
            status_code=409,
            detail=(
                f"A folder named {name!r} already exists {scope} "
                f"(case-insensitive match)"
            ),
        )


class FolderCycle(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=400,
            detail="Cannot move a folder into its own descendant (would create a cycle)",
        )


class FolderDepthExceeded(HTTPException):
    def __init__(self, depth: int):
        super().__init__(
            status_code=400,
            detail=(
                f"Folder depth {depth} exceeds maximum allowed ({MAX_FOLDER_DEPTH}). "
                f"Consider flattening the structure."
            ),
        )


# ---------------------------------------------------------------------------
# Lookups
# ---------------------------------------------------------------------------

async def get_folder_or_404(
    folder_id: str,
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
) -> VaultFolderRow:
    """Fetch a folder by id; raise 404 if missing / cross-tenant /
    cross-workspace / soft-deleted.

    This is the single resolution path used by every endpoint that
    accepts a ``folder_id``. It is intentionally strict: we return 404
    rather than fall back to root, because silent fallback was the
    actual bug that motivated this whole tranche.
    """
    if not folder_id:
        raise FolderNotFound(folder_id)

    folder = await db.get(VaultFolderRow, folder_id)
    if folder is None:
        raise FolderNotFound(folder_id)
    if folder.tenant_id != tenant_id:
        # Don't leak existence across tenants — same shape as missing.
        raise FolderNotFound(folder_id)
    if folder.workspace_id != workspace_id:
        raise FolderNotFound(folder_id)
    if folder.deleted_at is not None:
        raise FolderNotFound(folder_id)
    return folder


async def get_folder_or_none(
    folder_id: str | None,
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
) -> VaultFolderRow | None:
    """Same as :func:`get_folder_or_404` but returns ``None`` when
    ``folder_id`` is ``None`` (the explicit "root" case). Useful for
    upload paths where the folder is optional.
    """
    if folder_id is None:
        return None
    return await get_folder_or_404(folder_id, tenant_id, workspace_id, db)


def folder_path_or_root(folder: VaultFolderRow | None) -> str:
    """Display path for response builders. Root → ``"/"``."""
    return folder.path if folder is not None else "/"


# ---------------------------------------------------------------------------
# Path materialisation
# ---------------------------------------------------------------------------

async def materialise_path(
    name: str, parent: VaultFolderRow | None,
) -> str:
    """Compute the ``path`` field for a folder being created/moved.

    Root folder → ``name``. Nested folder → ``parent.path + "/" + name``.
    """
    name = name.strip().strip("/")
    if not name:
        raise HTTPException(400, "Folder name cannot be empty")
    if parent is None:
        return name
    return f"{parent.path}/{name}"


async def _depth(folder: VaultFolderRow, db: AsyncSession) -> int:
    """Walk parent chain to compute depth. Caps at MAX_FOLDER_DEPTH+1
    to protect against malformed cycles in legacy data (defence in
    depth — :func:`move_folder` already prevents new cycles)."""
    depth = 0
    current = folder
    seen = {current.id}
    while current.parent_id is not None and depth <= MAX_FOLDER_DEPTH:
        if current.parent_id in seen:
            logger.error(
                "folder_cycle_detected",
                folder_id=folder.id, chain=list(seen),
            )
            return MAX_FOLDER_DEPTH + 1
        seen.add(current.parent_id)
        parent: VaultFolderRow | None = await db.get(VaultFolderRow, current.parent_id)
        if parent is None:
            return depth
        current = parent
        depth += 1
    return depth


# ---------------------------------------------------------------------------
# Mutations
# ---------------------------------------------------------------------------

async def _lock_folder_namespace(
    db: AsyncSession, *, tenant_id: str, workspace_id: str, owner_id: str,
) -> None:
    """Serialize folder creation until the caller commits its complete write."""
    from cyrenza.security.purge_lock import require_account_write_access

    # Match account cleanup's account -> workspace lock order, including
    # folder imports that resume after earlier commits in the same request.
    await require_account_write_access(db, owner_id, tenant_id=tenant_id)
    workspace = await db.scalar(
        select(WorkspaceRow).where(
            WorkspaceRow.id == workspace_id,
            WorkspaceRow.tenant_id == tenant_id,
        ).with_for_update()
    )
    if workspace is None:
        raise HTTPException(404, "Workspace not found")


async def create_folder(
    *,
    name: str,
    workspace_id: str,
    tenant_id: str,
    owner_id: str,
    parent_id: str | None,
    db: AsyncSession,
    access_level: str = "workspace",
    allowed_users: list[str] | None = None,
) -> VaultFolderRow:
    """Create and flush a folder; the caller owns the transaction.

    Concurrent creates share a workspace row lock on PostgreSQL. Name
    conflicts raise :class:`FolderNameConflict` (HTTP 409) before insert.
    Do not commit here: imports must preserve their reservation and account
    locks until their file record is durably reserved as well.
    """
    name = (name or "").strip().strip("/")
    if not name:
        raise HTTPException(400, "Folder name cannot be empty")
    if "/" in name:
        raise HTTPException(
            400,
            "Folder name cannot contain '/' — use nested folders via parent_id",
        )

    await _lock_folder_namespace(
        db, tenant_id=tenant_id, workspace_id=workspace_id, owner_id=owner_id,
    )
    parent: VaultFolderRow | None = None
    if parent_id:
        parent = await get_folder_or_404(
            parent_id, tenant_id, workspace_id, db,
        )
        # Depth check (parent depth + 1 must fit).
        parent_depth = await _depth(parent, db)
        if parent_depth + 1 >= MAX_FOLDER_DEPTH:
            raise FolderDepthExceeded(parent_depth + 1)

    # Name conflict check (case-insensitive within this parent).
    conflict_stmt = select(VaultFolderRow).where(
        and_(
            VaultFolderRow.tenant_id == tenant_id,
            VaultFolderRow.workspace_id == workspace_id,
            VaultFolderRow.parent_id == parent_id,
            func.lower(VaultFolderRow.name) == name.lower(),
            VaultFolderRow.deleted_at.is_(None),
        )
    ).limit(1)
    if (await db.execute(conflict_stmt)).scalar_one_or_none():
        raise FolderNameConflict(name, parent_id)

    path = await materialise_path(name, parent)
    folder = VaultFolderRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        parent_id=parent_id,
        name=name,
        path=path,
        owner_id=owner_id,
        access_level=access_level,
        allowed_users=allowed_users or [],
    )
    db.add(folder)
    await db.flush()
    logger.info(
        "vault_folder_created",
        folder_id=folder.id, path=path, parent_id=parent_id,
        owner_id=owner_id,
    )
    return folder


async def ensure_folder_path(
    *,
    path: str,
    workspace_id: str,
    tenant_id: str,
    owner_id: str,
    db: AsyncSession,
    root_folder_id: str | None = None,
) -> VaultFolderRow:
    """Resolve or create a canonical folder hierarchy from a display path.

    Connector providers naturally return paths, while Vault files require a
    real ``vault_folders.id``. This adapter prevents provider paths from ever
    being written into the foreign-key column and makes repeated syncs reuse
    the same hierarchy. Flushes only; the caller owns commit or rollback.
    """
    components = [part.strip() for part in path.strip("/").split("/") if part.strip()]
    if not components:
        raise HTTPException(400, "Folder path cannot be empty")
    if len(components) >= MAX_FOLDER_DEPTH:
        raise FolderDepthExceeded(len(components))

    await _lock_folder_namespace(
        db, tenant_id=tenant_id, workspace_id=workspace_id, owner_id=owner_id,
    )
    if root_folder_id:
        await get_folder_or_404(root_folder_id, tenant_id, workspace_id, db)
    parent_id: str | None = root_folder_id
    current: VaultFolderRow | None = None
    for component in components:
        current = (await db.execute(
            select(VaultFolderRow).where(
                VaultFolderRow.tenant_id == tenant_id,
                VaultFolderRow.workspace_id == workspace_id,
                VaultFolderRow.parent_id == parent_id,
                func.lower(VaultFolderRow.name) == component.lower(),
                VaultFolderRow.deleted_at.is_(None),
            ).limit(1)
        )).scalar_one_or_none()
        if current is None:
            current = await create_folder(
                name=component,
                workspace_id=workspace_id,
                tenant_id=tenant_id,
                owner_id=owner_id,
                parent_id=parent_id,
                db=db,
            )
        parent_id = current.id
    assert current is not None
    return current


async def move_folder(
    *,
    folder_id: str,
    new_parent_id: str | None,
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
) -> VaultFolderRow:
    """Move a folder under a new parent. Re-materialises the path of
    the moved folder AND every descendant so breadcrumbs stay correct.

    Refuses to move a folder into its own descendant (cycle) or to a
    parent that would push depth past :data:`MAX_FOLDER_DEPTH`.
    """
    folder = await get_folder_or_404(
        folder_id, tenant_id, workspace_id, db,
    )

    # Cycle check: walk the candidate parent's chain; the moved folder
    # must not appear.
    if new_parent_id is not None:
        if new_parent_id == folder_id:
            raise FolderCycle()
        new_parent = await get_folder_or_404(
            new_parent_id, tenant_id, workspace_id, db,
        )
        cursor = new_parent
        seen = {cursor.id}
        while cursor.parent_id is not None:
            if cursor.parent_id == folder_id:
                raise FolderCycle()
            if cursor.parent_id in seen:
                # Pre-existing cycle in legacy data — refuse rather than
                # potentially loop forever.
                raise FolderCycle()
            seen.add(cursor.parent_id)
            parent_cursor: VaultFolderRow | None = await db.get(VaultFolderRow, cursor.parent_id)
            if parent_cursor is None:
                break
            cursor = parent_cursor
    else:
        new_parent = None

    new_base_path = await materialise_path(folder.name, new_parent)
    if new_parent is not None:
        # Depth: moved folder + its tallest descendant must fit.
        descendants_max = await _max_subtree_depth(folder, db)
        new_total_depth = (
            await _depth(new_parent, db) + 1 + descendants_max
        )
        if new_total_depth >= MAX_FOLDER_DEPTH:
            raise FolderDepthExceeded(new_total_depth)

    old_path = folder.path
    folder.parent_id = new_parent_id
    folder.path = new_base_path

    # Re-materialise descendants. Walk by `LIKE old_path/%` and replace
    # the prefix.
    descendants_stmt = select(VaultFolderRow).where(
        and_(
            VaultFolderRow.workspace_id == workspace_id,
            VaultFolderRow.path.like(f"{old_path}/%"),
            VaultFolderRow.deleted_at.is_(None),
        )
    )
    for desc in (await db.execute(descendants_stmt)).scalars().all():
        desc.path = new_base_path + desc.path[len(old_path):]

    await db.commit()
    logger.info(
        "vault_folder_moved",
        folder_id=folder_id, old_path=old_path, new_path=new_base_path,
    )
    return folder


async def _max_subtree_depth(
    folder: VaultFolderRow, db: AsyncSession,
) -> int:
    """Return the max depth (in path-component count) of any descendant
    relative to this folder. Used by :func:`move_folder` to validate
    the destination won't push past MAX_FOLDER_DEPTH."""
    stmt = select(VaultFolderRow.path).where(
        and_(
            VaultFolderRow.workspace_id == folder.workspace_id,
            VaultFolderRow.path.like(f"{folder.path}/%"),
            VaultFolderRow.deleted_at.is_(None),
        )
    )
    paths = [r[0] for r in (await db.execute(stmt)).all()]
    if not paths:
        return 0
    base_components = len(folder.path.split("/"))
    return max(len(p.split("/")) - base_components for p in paths)


async def soft_delete_folder(
    *,
    folder_id: str,
    tenant_id: str,
    workspace_id: str,
    deleted_by: str,
    db: AsyncSession,
) -> int:
    """Cascade soft-delete: marks the folder + every descendant folder
    + every file under any of those folders as deleted.

    Returns the number of files affected (folders are included in the
    audit log but not the return value).
    """
    from datetime import datetime

    folder = await get_folder_or_404(
        folder_id, tenant_id, workspace_id, db,
    )
    now = datetime.now(UTC)

    # Collect every folder in the subtree (including the root).
    subtree_stmt = select(VaultFolderRow).where(
        and_(
            VaultFolderRow.workspace_id == workspace_id,
            VaultFolderRow.deleted_at.is_(None),
            (VaultFolderRow.id == folder_id)
            | (VaultFolderRow.path.like(f"{folder.path}/%")),
        )
    )
    subtree = (await db.execute(subtree_stmt)).scalars().all()
    folder_ids = [f.id for f in subtree]

    for f in subtree:
        f.deleted_at = now
        f.deleted_by = deleted_by

    # Cascade to files (soft delete, same retention window as a normal
    # file delete — the daily purge handles hard delete after 30 days).
    files_stmt = select(VaultFileRow).where(
        and_(
            VaultFileRow.workspace_id == workspace_id,
            VaultFileRow.folder_id.in_(folder_ids),
            VaultFileRow.deleted_at.is_(None),
        )
    )
    files = (await db.execute(files_stmt)).scalars().all()
    for file_row in files:
        file_row.deleted_at = now
        file_row.deleted_by = deleted_by

    await db.commit()
    logger.info(
        "vault_folder_cascade_deleted",
        folder_id=folder_id,
        subfolders=len(folder_ids) - 1,
        files=len(files),
        deleted_by=deleted_by,
    )
    return len(files)


# ---------------------------------------------------------------------------
# Listing
# ---------------------------------------------------------------------------

async def list_children(
    *,
    workspace_id: str,
    tenant_id: str,
    parent_id: str | None,
    db: AsyncSession,
) -> list[VaultFolderRow]:
    """Folders whose ``parent_id`` matches. Root = ``parent_id=None``.
    Soft-deleted folders are excluded.
    """
    stmt = select(VaultFolderRow).where(
        and_(
            VaultFolderRow.tenant_id == tenant_id,
            VaultFolderRow.workspace_id == workspace_id,
            VaultFolderRow.parent_id == parent_id,
            VaultFolderRow.deleted_at.is_(None),
        )
    ).order_by(VaultFolderRow.name)
    return list((await db.execute(stmt)).scalars().all())


async def file_count_by_folder(
    *,
    workspace_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> dict[str | None, int]:
    """Map of ``folder_id → live file count``. Used by the folder-list
    endpoint to render counts without N+1 queries.
    """
    stmt = (
        select(VaultFileRow.folder_id, func.count(VaultFileRow.id))
        .where(
            and_(
                VaultFileRow.tenant_id == tenant_id,
                VaultFileRow.workspace_id == workspace_id,
                VaultFileRow.deleted_at.is_(None),
                VaultFileRow.is_latest == True,  # noqa: E712
                VaultFileRow.status == "ready",
            )
        )
        .group_by(VaultFileRow.folder_id)
    )
    result = await db.execute(stmt)
    return {row[0]: row[1] for row in result.all()}


async def subfolder_count_by_parent(
    *,
    workspace_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> dict[str | None, int]:
    """Map of ``parent_id → live subfolder count``."""
    stmt = (
        select(VaultFolderRow.parent_id, func.count(VaultFolderRow.id))
        .where(
            and_(
                VaultFolderRow.tenant_id == tenant_id,
                VaultFolderRow.workspace_id == workspace_id,
                VaultFolderRow.deleted_at.is_(None),
            )
        )
        .group_by(VaultFolderRow.parent_id)
    )
    return {row[0]: row[1] for row in (await db.execute(stmt)).all()}
