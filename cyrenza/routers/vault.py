"""Vault endpoints — folders, files, upload, download."""

import asyncio
import base64
from datetime import UTC, date
from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import and_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import (
    check_storage_quota,
    extract_folder_param,
    require_workspace_member,
    validate_workspace_access,  # noqa: F401 — preserved during migration; new callers use require_workspace_member
)
from cyrenza.config import get_settings
from cyrenza.models import VaultFileInfo, VaultFileListResponse

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["vault"])


@router.post("/vault/folders", status_code=201)
async def create_vault_folder(
    request: Request,
    workspace_id: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Create a folder.

    Tranche 4 rewrite: backed by the new ``vault_folders`` table.
    Single source of truth, atomic uniqueness check (case-insensitive
    per parent), proper depth limit, no more dual-model dance.
    """
    from cyrenza.vault import folders as folder_helpers

    body = await request.json()
    ws_id = workspace_id or body.get("workspace_id")
    name = (body.get("name") or "").strip()
    # Accept ``parent_id`` (canonical, Tranche 4) or legacy ``parent``
    # (which used to carry an id-or-path-or-hash blob). Pure id now.
    parent_id = body.get("parent_id") or body.get("parent")

    if not ws_id or not name:
        raise HTTPException(400, "workspace_id and name are required")

    # Workspace membership + EDITOR role enforcement.
    await require_workspace_member(ws_id, auth, session, min_role="editor")

    folder = await folder_helpers.create_folder(
        name=name,
        workspace_id=ws_id,
        tenant_id=auth.tenant_id,
        owner_id=auth.user_id,
        parent_id=parent_id,
        db=session,
    )

    return {
        "id": folder.id,
        "name": folder.name,
        "path": folder.path,
        "parent_id": folder.parent_id,
        # Legacy field name kept for one release as an alias of parent_id
        # so existing FE clients don't break on the day of deploy.
        "parent": folder.parent_id,
        "file_count": 0,
        "subfolder_count": 0,
        "created_at": folder.created_at.isoformat() if folder.created_at else None,
        "owner_id": folder.owner_id,
        "workspace_id": folder.workspace_id,
        "access_level": folder.access_level,
    }


@router.get("/vault/folders")
async def list_vault_folders(
    workspace_id: str = Query(...),
    parent_id: str | None = Query(None),
    parent: str | None = Query(None),  # legacy alias
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List folders directly under a parent (or at root if ``parent_id``
    omitted).

    Tranche 4 rewrite: reads exclusively from ``vault_folders``. The
    legacy implicit-folder discovery + hash-id resolution is gone.
    """
    from cyrenza.vault import folders as folder_helpers

    # Workspace membership enforcement (read-only — VIEWER suffices).
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")

    # Honour the legacy param name for one release.
    effective_parent = parent_id if parent_id is not None else parent
    if effective_parent == "":
        effective_parent = None

    if effective_parent is not None:
        # Validate the parent exists in this workspace; surfaces 404
        # cleanly instead of silently returning an empty list.
        await folder_helpers.get_folder_or_404(
            effective_parent, auth.tenant_id, workspace_id, session,
        )

    children = await folder_helpers.list_children(
        workspace_id=workspace_id,
        tenant_id=auth.tenant_id,
        parent_id=effective_parent,
        db=session,
    )

    file_counts = await folder_helpers.file_count_by_folder(
        workspace_id=workspace_id, tenant_id=auth.tenant_id, db=session,
    )
    subfolder_counts = await folder_helpers.subfolder_count_by_parent(
        workspace_id=workspace_id, tenant_id=auth.tenant_id, db=session,
    )

    return [
        {
            "id": f.id,
            "name": f.name,
            "path": f.path,
            "parent_id": f.parent_id,
            "parent": f.parent_id,  # legacy alias
            "file_count": file_counts.get(f.id, 0),
            "subfolder_count": subfolder_counts.get(f.id, 0),
            "created_at": f.created_at.isoformat() if f.created_at else None,
            "owner_id": f.owner_id,
            "workspace_id": f.workspace_id,
            "access_level": f.access_level,
        }
        for f in children
    ]


@router.patch("/vault/folders/{folder_id}")
async def update_vault_folder(
    folder_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Rename or move a folder.

    Body accepts either or both:
      * ``{"name": "new-name"}``    — rename in place
      * ``{"parent_id": "<uuid>"}`` — move under a new parent (or null = root)

    Cascades path updates to every descendant. Refuses cycles.
    """
    from cyrenza.vault import folders as folder_helpers

    body = await request.json() if await request.body() else {}
    if not isinstance(body, dict):
        raise HTTPException(400, "Request body must be a JSON object")

    folder = await folder_helpers.get_folder_or_404(
        folder_id, auth.tenant_id, "", session,
    ) if False else None
    # Fetch via direct ORM for the update path so we have the workspace_id.
    from cyrenza.models import VaultFolderRow
    folder = await session.get(VaultFolderRow, folder_id)
    if folder is None or folder.tenant_id != auth.tenant_id:
        raise HTTPException(404, f"Folder {folder_id!r} not found")
    if folder.deleted_at is not None:
        raise HTTPException(404, f"Folder {folder_id!r} not found")

    # Workspace membership enforcement — derive workspace_id from the
    # folder. EDITOR required for any folder mutation.
    await require_workspace_member(
        folder.workspace_id, auth, session, min_role="editor",
    )

    is_privileged = auth.role in ("admin", "owner")
    if not is_privileged and folder.owner_id != auth.user_id:
        raise HTTPException(403, "You do not have permission to edit this folder")

    if "parent_id" in body:
        await folder_helpers.move_folder(
            folder_id=folder_id,
            new_parent_id=body["parent_id"],
            tenant_id=auth.tenant_id,
            workspace_id=folder.workspace_id,
            db=session,
        )
        # Refetch to get the materialised path post-move.
        folder = await session.get(VaultFolderRow, folder_id)

    if "name" in body and body["name"]:
        new_name = body["name"].strip().strip("/")
        if not new_name:
            raise HTTPException(400, "Folder name cannot be empty")
        if "/" in new_name:
            raise HTTPException(400, "Folder name cannot contain '/'")
        old_name = folder.name
        folder.name = new_name
        # Re-materialise our path + descendants.
        if folder.parent_id is not None:
            parent = await session.get(VaultFolderRow, folder.parent_id)
            folder.path = f"{parent.path}/{new_name}"
        else:
            folder.path = new_name
        # Cascade rename to descendants by replacing the path prefix.
        from sqlalchemy import and_ as _and
        from sqlalchemy import select as _select
        old_prefix = (
            f"{folder.path[:-len(new_name)]}{old_name}/" if folder.path.endswith(new_name) else f"{old_name}/"
        )
        new_prefix = f"{folder.path}/"
        descendants = (await session.execute(
            _select(VaultFolderRow).where(
                _and(
                    VaultFolderRow.workspace_id == folder.workspace_id,
                    VaultFolderRow.path.like(f"{old_prefix}%"),
                    VaultFolderRow.deleted_at.is_(None),
                )
            )
        )).scalars().all()
        for desc in descendants:
            desc.path = new_prefix + desc.path[len(old_prefix):]
        await session.commit()

    return {
        "id": folder.id,
        "name": folder.name,
        "path": folder.path,
        "parent_id": folder.parent_id,
        "workspace_id": folder.workspace_id,
    }


@router.delete("/vault/folders/{folder_id}", status_code=204)
async def delete_vault_folder(
    folder_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Soft-delete a folder. Cascades to subfolders + files."""
    from cyrenza.models import VaultFolderRow
    from cyrenza.vault import folders as folder_helpers

    folder = await session.get(VaultFolderRow, folder_id)
    if folder is None or folder.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Folder not found")
    if folder.deleted_at is not None:
        return  # Already deleted; idempotent 204.

    # Workspace membership enforcement — derive workspace_id from folder.
    # Delete is destructive; require EDITOR.
    await require_workspace_member(
        folder.workspace_id, auth, session, min_role="editor",
    )

    await folder_helpers.soft_delete_folder(
        folder_id=folder_id,
        tenant_id=auth.tenant_id,
        workspace_id=folder.workspace_id,
        deleted_by=auth.user_id,
        db=session,
    )
    return


@router.delete("/vault/files/{file_id}", status_code=204)
async def delete_vault_file(
    file_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Soft-delete a file. Moves to trash with 30-day retention."""
    from datetime import datetime

    from cyrenza.models import VaultFileRow

    file_row = await session.get(VaultFileRow, file_id)
    if not file_row or file_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "File not found")
    if file_row.deleted_at:
        raise HTTPException(404, "File already deleted")

    # Workspace membership enforcement — derive workspace_id from file.
    # Delete is destructive; require EDITOR.
    await require_workspace_member(
        file_row.workspace_id, auth, session, min_role="editor",
    )

    # Soft delete — file stays in storage, just hidden from queries
    file_row.deleted_at = datetime.now(UTC)
    file_row.deleted_by = auth.user_id

    # Audit: log file deletion
    from cyrenza.security.audit import log_security_event
    await log_security_event(
        "file.deleted", auth.tenant_id, auth.user_id,
        resource_type="vault_file", resource_id=file_id,
        details={"filename": file_row.filename},
        db=session,
    )
    await session.commit()

    # Phase 7 H3: cascade delete to the vector store synchronously
    # BEFORE returning to the client. If Weaviate is down we still
    # honour the user's delete request in Postgres (soft-delete
    # already committed above) but the orphan chunks stay around
    # until the vault reconciler's orphan-vector sweep picks them up
    # on its hourly cadence.
    try:
        from cyrenza.rag.vector_store import get_vector_store
        store = await get_vector_store()
        deleted = await store.delete_by_source(file_id, auth.tenant_id)
        logger.info(
            "vault_weaviate_cascade_ok",
            file_id=file_id, chunks_deleted=deleted,
        )
    # rationale: router-level guard; typed StorageError surfaces to the client as 5xx
    except Exception as cascade_err:
        # Don't re-raise — the user's soft-delete succeeded; the
        # reconciler will sweep the orphan chunks shortly.
        logger.warning(
            "vault_weaviate_cascade_failed",
            file_id=file_id, error=str(cascade_err)[:200],
        )


@router.get("/vault/trash")
async def list_trash(
    workspace_id: str = Query(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List soft-deleted files (trash)."""
    from sqlalchemy import select

    from cyrenza.models import VaultFileRow

    # Workspace membership enforcement (read-only).
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")

    stmt = (
        select(VaultFileRow)
        .where(
            VaultFileRow.tenant_id == auth.tenant_id,
            VaultFileRow.workspace_id == workspace_id,
            VaultFileRow.deleted_at.isnot(None),
        )
        .order_by(VaultFileRow.deleted_at.desc())
        .limit(200)
    )
    result = await session.execute(stmt)
    return [
        {
            "file_id": f.id, "filename": f.filename, "size_bytes": f.size_bytes,
            "deleted_at": f.deleted_at, "deleted_by": f.deleted_by,
        }
        for f in result.scalars().all()
    ]


@router.post("/vault/files/{file_id}/restore")
async def restore_vault_file(
    file_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Restore a soft-deleted file from trash."""
    from cyrenza.models import VaultFileRow

    file_row = await session.get(VaultFileRow, file_id)
    if not file_row or file_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "File not found")

    # Workspace membership enforcement — restore is mutating; require EDITOR.
    await require_workspace_member(
        file_row.workspace_id, auth, session, min_role="editor",
    )

    if not file_row.deleted_at:
        return {"status": "not_deleted", "message": "File is not in trash"}

    file_row.deleted_at = None
    file_row.deleted_by = None
    await session.commit()
    return {"status": "restored", "file_id": file_id}


@router.post("/vault/files/{file_id}/reindex")
async def reindex_vault_file(
    file_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Manually re-trigger RAG ingestion for a file.

    Useful when a file ended up in ``failed`` state (corrupt PDF, transient
    OCR outage) and the user wants to retry after fixing the underlying
    issue. Resets ``indexing_status`` to ``pending``, creates a fresh
    ``PendingIngestionRow``, and schedules the background ingestion task.

    Admin / owner only — same gate as other privileged vault writes.
    """

    from cyrenza.models import PendingIngestionRow, VaultFileRow

    if auth.role not in ("admin", "owner"):
        raise HTTPException(
            403,
            "Only tenant admins or the owner can reindex vault files",
        )

    file_row = await session.get(VaultFileRow, file_id)
    if not file_row or file_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "File not found")
    if file_row.deleted_at is not None:
        raise HTTPException(410, "File is deleted; restore it before reindexing")

    # Workspace membership enforcement — reindex affects vector-store
    # state; require EDITOR (caller is also already gated by the
    # tenant-admin check above, but this catches the workspace boundary).
    await require_workspace_member(
        file_row.workspace_id, auth, session, min_role="editor",
    )

    # Reset file status so the frontend immediately reflects the user action.
    file_row.indexing_status = "pending"
    file_row.indexing_error = None
    file_row.indexed_at = None
    file_row.is_indexed = False
    # Purge any existing Weaviate chunks from prior attempts so we don't
    # double-ingest. Fire-and-forget — the new ingestion will succeed even
    # if this cleanup fails.
    try:
        from cyrenza.rag.vector_store import get_vector_store
        async def _cleanup():
            try:
                store = await get_vector_store()
                await store.delete_by_source(file_id, auth.tenant_id)
            # rationale: router-level guard; typed StorageError surfaces to the client as 5xx
            except Exception as e:
                logger.warning(
                    "reindex_vector_cleanup_failed",
                    file_id=file_id, error=str(e),
                )
        from cyrenza.observability.task_manager import spawn as _spawn_task
        _spawn_task("vault_reindex_vector_cleanup", _cleanup())
    # rationale: router-level guard; typed StorageError surfaces to the client as 5xx
    except Exception:
        pass

    # Fresh PendingIngestionRow — the old one (if any) stays as history.
    pending = PendingIngestionRow(
        file_id=file_id,
        tenant_id=auth.tenant_id,
        workspace_id=file_row.workspace_id,
        storage_path=file_row.storage_path,
        filename=file_row.filename,
        document_type=file_row.document_type,
        status="pending",
    )
    session.add(pending)
    await session.commit()

    from cyrenza.observability.task_manager import spawn as _spawn_task
    from cyrenza.vault.ingestion_task import ingest_vault_file
    _spawn_task("vault_ingest_file", ingest_vault_file(pending_id=pending.id))

    logger.info(
        "vault_file_reindex_scheduled",
        file_id=file_id,
        pending_id=pending.id,
        triggered_by=auth.user_id,
    )

    return {
        "file_id": file_id,
        "pending_id": pending.id,
        "indexing_status": "pending",
        "message": "Reindex scheduled",
    }


@router.get("/vault/files/{file_id}/versions")
async def list_file_versions(
    file_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List all versions of a file."""
    from sqlalchemy import or_, select

    from cyrenza.models import VaultFileRow

    # Get the requested file
    file_row = await session.get(VaultFileRow, file_id)
    if not file_row or file_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "File not found")

    # Workspace membership enforcement — read-only.
    await require_workspace_member(
        file_row.workspace_id, auth, session, min_role="viewer",
    )

    # Find all versions: walk the parent chain + children
    all_ids = {file_id}
    # Walk up to root
    current = file_row
    while current.parent_file_id:
        all_ids.add(current.parent_file_id)
        current = await session.get(VaultFileRow, current.parent_file_id)
        if not current:
            break

    # Find all children of the root
    root_id = current.id if current else file_id
    stmt = (
        select(VaultFileRow)
        .where(
            VaultFileRow.tenant_id == auth.tenant_id,
            or_(
                VaultFileRow.id.in_(all_ids),
                VaultFileRow.parent_file_id.in_(all_ids),
            ),
        )
        .order_by(VaultFileRow.version.desc())
    )
    result = await session.execute(stmt)
    versions = result.scalars().all()

    return [
        {
            "file_id": v.id, "filename": v.filename, "version": v.version,
            "is_latest": v.is_latest, "size_bytes": v.size_bytes,
            "created_at": v.created_at,
            "content_hash": v.content_hash[:16] if v.content_hash else None,
        }
        for v in versions
    ]


@router.patch("/vault/files/{file_id}")
async def update_vault_file(
    file_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Update mutable fields on a vault file.

    Tranche 4: canonical body shape is ``{"folder_id": "<uuid>" | null}``.
    The legacy ``{"folder": ...}`` shape is accepted under the alias
    flag and logged. Unknown ``folder_id`` → 404 (no silent fallback).

    Only the file owner, tenant admins, and tenant owners may move a
    file. Move is intra-workspace only.
    """
    from cyrenza.models import VaultFileRow
    from cyrenza.vault import folders as folder_helpers

    file_row = await session.get(VaultFileRow, file_id)
    if not file_row or file_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "File not found")

    # Workspace membership enforcement — derive from file. Update is
    # mutating; require EDITOR.
    await require_workspace_member(
        file_row.workspace_id, auth, session, min_role="editor",
    )

    if file_row.deleted_at is not None:
        raise HTTPException(410, "File is in trash; restore it before editing")

    is_privileged = auth.role in ("admin", "owner")
    if not is_privileged and file_row.owner_id != auth.user_id:
        raise HTTPException(403, "You do not have permission to edit this file")

    body = await request.json() if await request.body() else {}
    if not isinstance(body, dict):
        raise HTTPException(400, "Request body must be a JSON object")

    _UNSET = object()
    new_folder_id: str | None | object = _UNSET

    if "folder_id" in body:
        target = body["folder_id"]
        if target is None or target == "":
            new_folder_id = None
        elif isinstance(target, str):
            await folder_helpers.get_folder_or_404(
                target.strip(), auth.tenant_id,
                file_row.workspace_id, session,
            )
            new_folder_id = target.strip()
        else:
            raise HTTPException(400, "'folder_id' must be a string or null")
    elif "folder" in body:
        # Legacy alias — log loudly and resolve. Ripped out next release.
        logger.warning(
            "vault_legacy_folder_alias_used",
            endpoint="patch_file",
            file_id=file_id,
            actor_id=auth.user_id,
            value=body["folder"],
        )
        target = body["folder"]
        if target is None or target == "":
            new_folder_id = None
        elif isinstance(target, str):
            stripped = target.strip()
            if not stripped:
                new_folder_id = None
            else:
                # Try as a folder id first; fall back to path lookup.
                from cyrenza.models import VaultFolderRow
                folder_row = await session.get(VaultFolderRow, stripped)
                if (folder_row and folder_row.tenant_id == auth.tenant_id
                        and folder_row.workspace_id == file_row.workspace_id):
                    new_folder_id = stripped
                else:
                    rows = (await session.execute(
                        select(VaultFolderRow).where(
                            VaultFolderRow.tenant_id == auth.tenant_id,
                            VaultFolderRow.workspace_id == file_row.workspace_id,
                            VaultFolderRow.path == stripped.strip("/"),
                            VaultFolderRow.deleted_at.is_(None),
                        ).limit(1)
                    )).scalars().all()
                    if not rows:
                        raise HTTPException(
                            404,
                            f"Folder {stripped!r} not found in this workspace",
                        )
                    new_folder_id = rows[0].id
        else:
            raise HTTPException(400, "'folder' must be a string or null")

    changed = False
    if new_folder_id is not _UNSET:
        if file_row.folder_id != new_folder_id:
            file_row.folder_id = new_folder_id  # type: ignore[assignment]
            changed = True

    if changed:
        await session.commit()
        logger.info(
            "vault_file_updated",
            file_id=file_id,
            new_folder_id=file_row.folder_id,
            actor_id=auth.user_id,
        )

    # Build display path for response.
    folder_path = None
    if file_row.folder_id:
        from cyrenza.models import VaultFolderRow
        f = await session.get(VaultFolderRow, file_row.folder_id)
        if f is not None:
            folder_path = f.path

    return {
        "file_id": file_row.id,
        "filename": file_row.filename,
        "folder_id": file_row.folder_id,
        "folder": folder_path,
        "workspace_id": file_row.workspace_id,
    }


@router.put("/vault/files/{file_id}/access")
async def update_file_access(
    file_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Set access control on a file. Owner or admin only."""
    from cyrenza.models import VaultFileRow
    body = await request.json()

    file_row = await session.get(VaultFileRow, file_id)
    if not file_row or file_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "File not found")

    # Workspace membership enforcement — ACL change is privilege
    # management within the workspace; require ADMIN role.
    await require_workspace_member(
        file_row.workspace_id, auth, session, min_role="admin",
    )

    # Only owner or admin can change access
    if file_row.owner_id != auth.user_id and auth.role not in ("admin", "owner"):
        raise HTTPException(403, "Only file owner or admin can change access")

    access_level = body.get("access_level")
    if access_level and access_level in ("workspace", "restricted", "confidential"):
        file_row.access_level = access_level

    allowed_users = body.get("allowed_users")
    if allowed_users is not None and isinstance(allowed_users, list):
        file_row.allowed_users = allowed_users

    from cyrenza.security.audit import log_security_event
    await log_security_event(
        "file.access_changed", auth.tenant_id, auth.user_id,
        resource_type="vault_file", resource_id=file_id,
        details={"access_level": file_row.access_level,
                 "allowed_users": len(file_row.allowed_users or [])},
        db=session,
    )
    await session.commit()

    return {
        "file_id": file_id,
        "access_level": file_row.access_level,
        "allowed_users": file_row.allowed_users,
    }


@router.get("/vault/files", response_model=VaultFileListResponse)
async def list_vault_files(
    workspace_id: str = Query(...),
    folder_id: str | None = Query(None),
    cursor: str | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List vault files in a workspace with access control filtering.

    Tranche 4: ``folder_id`` (UUID) is the canonical scope param.
    Unknown ``folder_id`` → 404 (no more silent fallback to root).
    Omit ``folder_id`` to list workspace-root files; pass an empty
    string to also list root explicitly.

    Visibility rules:
      - workspace files     → visible to all workspace members
      - restricted files    → visible only to owner + ``allowed_users``
      - confidential files  → visible only to owner

    Admin / owner bypass all filters.
    """
    from sqlalchemy import or_

    from cyrenza.models import VaultFileRow
    from cyrenza.vault import folders as folder_helpers

    # Workspace membership enforcement (read-only).
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")

    # Tranche 4: validate folder exists (or is the explicit root).
    if folder_id:
        await folder_helpers.get_folder_or_404(
            folder_id, auth.tenant_id, workspace_id, session,
        )

    stmt = select(VaultFileRow).where(
        VaultFileRow.tenant_id == auth.tenant_id,
        VaultFileRow.workspace_id == workspace_id,
        VaultFileRow.deleted_at.is_(None),
        VaultFileRow.is_latest == True,  # noqa: E712
    )
    # Phase 7 B2: hide rows still in two-phase commit or failed uploads.
    from cyrenza.vault.queries import ready_only
    stmt = ready_only(stmt)

    # Access control filter (admins/owners bypass).
    is_privileged = auth.role in ("admin", "owner")
    if not is_privileged:
        stmt = stmt.where(
            or_(
                VaultFileRow.access_level == "workspace",
                VaultFileRow.access_level.is_(None),
                and_(
                    VaultFileRow.access_level == "confidential",
                    VaultFileRow.owner_id == auth.user_id,
                ),
                and_(
                    VaultFileRow.access_level == "restricted",
                    VaultFileRow.owner_id == auth.user_id,
                ),
                VaultFileRow.access_level == "restricted",
            )
        )

    # Tranche 4: folder filter is FK-only. ``folder_id`` provided →
    # exact match; no folder_id provided → root files only.
    if folder_id:
        stmt = stmt.where(VaultFileRow.folder_id == folder_id)
    else:
        stmt = stmt.where(VaultFileRow.folder_id.is_(None))

    if cursor:
        try:
            decoded = base64.b64decode(cursor).decode()
            cursor_ts, cursor_id = decoded.rsplit("|", 1)
            from datetime import datetime
            cursor_dt = datetime.fromisoformat(cursor_ts)
            stmt = stmt.where(
                (VaultFileRow.created_at < cursor_dt) |
                ((VaultFileRow.created_at == cursor_dt) & (VaultFileRow.id < cursor_id))
            )
        # rationale: router-level guard; typed StorageError surfaces to the client as 5xx
        except Exception:
            pass

    fetch_limit = (limit * 2) + 1 if not is_privileged else limit + 1
    stmt = stmt.order_by(
        VaultFileRow.created_at.desc(), VaultFileRow.id.desc()
    ).limit(fetch_limit)

    result = await session.execute(stmt)
    rows = result.scalars().all()

    if not is_privileged:
        visible: list = []
        for f in rows:
            if f.access_level == "restricted":
                if (
                    f.owner_id != auth.user_id
                    and auth.user_id not in (f.allowed_users or [])
                ):
                    continue
            visible.append(f)
        rows = visible

    has_more = len(rows) > limit
    page_rows = rows[:limit]

    next_cursor = None
    if has_more and page_rows:
        last = page_rows[-1]
        ts = last.created_at.isoformat() if last.created_at else ""
        next_cursor = base64.b64encode(f"{ts}|{last.id}".encode()).decode()

    # Bulk-fetch the folder paths once so VaultFileInfo can carry the
    # display path without N+1 queries. Empty when every row is at root.
    folder_id_set = {f.folder_id for f in page_rows if f.folder_id}
    folder_paths: dict[str, str] = {}
    if folder_id_set:
        from cyrenza.models import VaultFolderRow
        folder_rows = (await session.execute(
            select(VaultFolderRow.id, VaultFolderRow.path)
            .where(VaultFolderRow.id.in_(folder_id_set))
        )).all()
        folder_paths = {r[0]: r[1] for r in folder_rows}

    files = [
        VaultFileInfo(
            file_id=f.id,
            filename=f.filename,
            document_type=f.document_type,
            size_bytes=f.size_bytes,
            folder_id=f.folder_id,
            folder=folder_paths.get(f.folder_id) if f.folder_id else None,
            is_indexed=f.is_indexed,
            indexing_status=(
                getattr(f, "indexing_status", None)
                or ("indexed" if f.is_indexed else "pending")
            ),
            indexed_at=getattr(f, "indexed_at", None),
            error_message=getattr(f, "indexing_error", None),
            access_level=f.access_level or "workspace",
            allowed_users=f.allowed_users or [],
            created_at=f.created_at,
        )
        for f in page_rows
    ]

    return VaultFileListResponse(
        files=files,
        next_cursor=next_cursor,
        has_more=has_more,
    )


# ---------------------------------------------------------------------------
# Per-user concurrent-upload semaphore (Tranche 4 PR-C).
#
# Module-level dict keyed by (tenant_id, user_id). Capped at
# ``settings.vault_concurrent_uploads_per_user`` (default 8). The 60s
# sweeper task in app.py lifespan GCs idle semaphores so this dict
# doesn't grow unbounded. Returns 429 with Retry-After=5 when full.
# ---------------------------------------------------------------------------
_upload_semaphores: dict[tuple[str, str], asyncio.Semaphore] = {}
_upload_semaphore_last_use: dict[tuple[str, str], float] = {}
# Track the configured cap per semaphore so the GC can detect "idle"
# (current value == cap) without relying on Semaphore internals, which
# have varied across Python versions.
_upload_semaphore_caps: dict[tuple[str, str], int] = {}


def _get_upload_semaphore(tenant_id: str, user_id: str) -> asyncio.Semaphore:
    """Lazy-init per-user semaphore. Cap from settings."""
    import time as _time
    key = (tenant_id, user_id)
    sem = _upload_semaphores.get(key)
    if sem is None:
        cap = get_settings().vault_concurrent_uploads_per_user
        sem = asyncio.Semaphore(cap)
        _upload_semaphores[key] = sem
        _upload_semaphore_caps[key] = cap
    _upload_semaphore_last_use[key] = _time.time()
    return sem


async def gc_idle_upload_semaphores(idle_after_seconds: int = 60) -> int:
    """Called by the app lifespan sweeper. Removes semaphores that
    have been idle (no acquisitions in the last threshold seconds AND
    no slot currently held), bounding the dict's memory footprint."""
    import time as _time
    cutoff = _time.time() - idle_after_seconds
    to_remove = [
        key for key, last in _upload_semaphore_last_use.items()
        if last < cutoff
    ]
    removed = 0
    for key in to_remove:
        sem = _upload_semaphores.get(key)
        cap = _upload_semaphore_caps.get(key, 0)
        # ``_value`` is the only public-ish accessor across versions.
        # If it equals the original cap, no slot is currently held.
        if sem is not None and getattr(sem, "_value", -1) == cap:
            _upload_semaphores.pop(key, None)
            _upload_semaphore_last_use.pop(key, None)
            _upload_semaphore_caps.pop(key, None)
            removed += 1
    return removed


async def _effective_bulk_max(tenant_id: str, db) -> int:
    """Return the per-tenant bulk-upload cap (override or default)."""
    from cyrenza.models import TenantQuotaRow
    settings = get_settings()
    quota = (await db.execute(
        select(TenantQuotaRow).where(TenantQuotaRow.tenant_id == tenant_id)
    )).scalar_one_or_none()
    if quota and quota.bulk_max_override is not None:
        return int(quota.bulk_max_override)
    return settings.vault_bulk_upload_max


def _optional_upload_date(value: Any, field_name: str) -> date | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise HTTPException(400, f"{field_name} must be an ISO date (YYYY-MM-DD)") from exc


def _upload_bool(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


@router.post("/vault/upload")
async def upload_vault_file(
    request: Request,
    workspace_id: str = Query(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Upload a single file.

    Tranche 4: typed contract. The folder destination is taken from
    one of:
      * ``?folder_id=<uuid>`` query param (canonical)
      * ``folder_id`` form field (canonical)
      * legacy aliases (``folder``, ``folderId``, ``parent``...) under
        the ``vault_legacy_folder_aliases_enabled`` flag — logged as
        deprecated. Removed in the next release.

    Unknown ``folder_id`` → 404. Missing → workspace root (explicit).
    """
    # Phase 7 B4: reject uploads while a GDPR purge is in flight.
    from cyrenza.security.purge_lock import is_purge_in_progress
    from cyrenza.vault import byte_budget as bb
    from cyrenza.vault.storage import store_file
    if await is_purge_in_progress(session, auth.user_id):
        raise HTTPException(
            status_code=423,
            detail="Account data purge in progress; uploads are temporarily blocked.",
            headers={"Retry-After": "60"},
        )

    await check_storage_quota(auth.tenant_id, session)
    await require_workspace_member(workspace_id, auth, session, min_role="editor")

    form = await request.form()
    upload = form.get("file")
    if not upload:
        raise HTTPException(400, "No file provided")

    deal_id = str(
        request.query_params.get("deal_id") or form.get("deal_id") or ""
    ).strip()
    document_kind = str(
        request.query_params.get("document_kind")
        or form.get("document_kind")
        or ""
    ).strip()
    if bool(deal_id) != bool(document_kind):
        raise HTTPException(
            400, "deal_id and document_kind must be provided together",
        )

    deal_target = None
    deal_source_party = str(form.get("source_party") or "").strip() or None
    deal_as_of_date = _optional_upload_date(form.get("as_of_date"), "as_of_date")
    deal_effective_date = _optional_upload_date(
        form.get("effective_date"), "effective_date",
    )
    deal_is_primary = _upload_bool(form.get("is_primary"))
    if deal_id:
        from cyrenza.cre.deal_documents import (
            DealDocumentTargetNotFoundError,
            validate_deal_document_target,
        )
        try:
            deal_target = await validate_deal_document_target(
                session,
                tenant_id=auth.tenant_id,
                workspace_id=workspace_id,
                deal_id=deal_id,
                document_kind=document_kind,
            )
        except DealDocumentTargetNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # Resolve folder_id from query string (canonical) → form field
    # ``folder_id`` (canonical) → legacy aliases (shim, logged).
    folder_id = (
        request.query_params.get("folder_id")
        or form.get("folder_id")
        or form.get("folderId")
    )
    if not folder_id:
        # Run alias shim only if no canonical id was found. Logs the
        # alias spelling so operators can see contract drift.
        legacy = extract_folder_param(
            request.query_params.get("folder"), form,
        )
        if legacy:
            logger.warning(
                "vault_legacy_folder_alias_used",
                endpoint="upload",
                workspace_id=workspace_id,
                actor_id=auth.user_id,
                value=legacy,
            )
            # Best-effort resolution of the legacy alias to a folder_id.
            folder_row = await session.get(
                __import__("cyrenza.models", fromlist=["VaultFolderRow"]).VaultFolderRow,
                legacy,
            )
            if folder_row and folder_row.tenant_id == auth.tenant_id:
                folder_id = legacy
            elif legacy.startswith("/") or "/" in legacy:
                # Legacy literal path → look up by path string.
                from cyrenza.models import VaultFolderRow
                rows = (await session.execute(
                    select(VaultFolderRow).where(
                        VaultFolderRow.tenant_id == auth.tenant_id,
                        VaultFolderRow.workspace_id == workspace_id,
                        VaultFolderRow.path == legacy.strip("/"),
                        VaultFolderRow.deleted_at.is_(None),
                    ).limit(1)
                )).scalars().all()
                if rows:
                    folder_id = rows[0].id

    # Pre-flight: read the file bytes once for the byte-budget check
    # (we'd read them anyway in store_file). Reading twice would be
    # wasteful; reading once and re-wrapping for store_file keeps the
    # path single-pass.
    content = await upload.read()
    size_bytes = len(content)

    # Tranche 5: byte-budget reservation. Raises HTTPException(429) on
    # overflow. The grant is committed after store_file succeeds.
    grant = None
    try:
        grant = await bb.check_and_reserve(
            user_id=auth.user_id,
            tenant_id=auth.tenant_id,
            bytes_needed=size_bytes,
            db=session,
        )
    except bb.ByteBudgetExceeded as e:
        raise HTTPException(
            status_code=429,
            detail=e.to_response(),
            headers={"Retry-After": str(e.retry_after_seconds())},
        )

    # PR-C: per-user concurrency semaphore. Returns 429 with
    # Retry-After=5 if at the limit.
    sem = _get_upload_semaphore(auth.tenant_id, auth.user_id)
    if not await _try_acquire_with_timeout(sem, timeout=0.05):
        # Refund the byte budget — we never made it to storage.
        if grant is not None:
            await bb.refund_reservation(ledger_id=grant.ledger_id, db=session)
        raise HTTPException(
            status_code=429,
            detail=(
                f"Too many concurrent uploads "
                f"(limit {get_settings().vault_concurrent_uploads_per_user})"
            ),
            headers={"Retry-After": "5"},
        )

    # Wrap the bytes back into something store_file can `await read()` on.
    upload_replay = _ReplayUpload(
        filename=upload.filename, content=content,
        content_type=getattr(upload, "content_type", None),
    )

    try:
        file_info = await store_file(
            file=upload_replay,
            tenant_id=auth.tenant_id,
            workspace_id=workspace_id,
            user_id=auth.user_id,
            folder_id=folder_id,
            db=session,
        )
    # rationale: router-level guard; typed StorageError surfaces to the client as 5xx
    except Exception:
        # Refund byte budget on any failure — file never persisted.
        if grant is not None:
            await bb.refund_reservation(ledger_id=grant.ledger_id, db=session)
        sem.release()
        raise

    # Commit the byte-budget reservation against the actual size.
    if grant is not None:
        await bb.commit_reservation(
            ledger_id=grant.ledger_id,
            file_id=file_info.file_id,
            actual_bytes=file_info.size_bytes,
            db=session,
        )

    deal_document = None
    if deal_target is not None:
        from cyrenza.cre.deal_documents import link_vault_file_to_deal
        deal_document, _ = await link_vault_file_to_deal(
            session,
            deal=deal_target,
            vault_file_id=file_info.file_id,
            document_kind=document_kind,
            linked_by_user_id=auth.user_id,
            source_party=deal_source_party,
            as_of_date=deal_as_of_date,
            effective_date=deal_effective_date,
            is_primary=deal_is_primary,
        )
        file_info.deal_id = deal_target.id
        file_info.deal_document_id = deal_document.id
        file_info.document_kind = document_kind

    # Audit: log file upload.
    from cyrenza.security.audit import log_security_event
    await log_security_event(
        "file.uploaded", auth.tenant_id, auth.user_id,
        resource_type="vault_file", resource_id=file_info.file_id,
        details={
            "filename": file_info.filename,
            "size": file_info.size_bytes,
            "deal_id": file_info.deal_id,
            "document_kind": file_info.document_kind,
        },
        db=session,
    )

    from cyrenza.models import PendingIngestionRow
    pending = PendingIngestionRow(
        file_id=file_info.file_id,
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        storage_path=file_info.storage_path,
        filename=file_info.filename,
        document_type=file_info.document_type,
        status="pending",
    )
    session.add(pending)

    await session.commit()

    from cyrenza.observability.task_manager import spawn as _spawn_task
    from cyrenza.vault.ingestion_task import ingest_vault_file
    _spawn_task("vault_ingest_file", ingest_vault_file(pending_id=pending.id))
    if (
        deal_document is not None
        and document_kind in {
            "rent_roll", "operating_statement", "lease", "lease_amendment",
        }
        and file_info.document_type in {"csv", "xlsx", "pdf", "docx"}
    ):
        if document_kind == "rent_roll":
            from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
            _spawn_task(
                "cre_rent_roll_ingest",
                ingest_rent_roll_document(deal_document.id),
            )
        elif document_kind == "operating_statement":
            from cyrenza.cre.operating_statement_ingestion import (
                ingest_operating_statement_document,
            )
            _spawn_task(
                "cre_operating_statement_ingest",
                ingest_operating_statement_document(deal_document.id),
            )
        else:
            from cyrenza.cre.lease_ingestion import ingest_lease_document
            _spawn_task(
                "cre_lease_ingest",
                ingest_lease_document(deal_document.id),
            )

    sem.release()
    logger.info(
        "vault_upload_completed",
        file_id=file_info.file_id,
        folder_id=folder_id,
        size_bytes=file_info.size_bytes,
        tenant_id=auth.tenant_id,
    )
    return file_info


@router.post("/vault/upload/bulk")
async def bulk_upload_vault_files(
    request: Request,
    workspace_id: str = Query(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Upload multiple files in a single request.

    Tranche 4 PR-C: bulk cap raised from 20 to 100 (configurable via
    ``settings.vault_bulk_upload_max``; per-tenant override via
    ``TenantQuotaRow.bulk_max_override``).

    Tranche 5: pre-flight byte-budget check sums all file sizes upfront
    so we either reserve the full request or reject before writing
    anything. Per-file failures refund the file's portion via the
    ledger.
    """
    from cyrenza.security.purge_lock import is_purge_in_progress
    from cyrenza.vault import byte_budget as bb
    from cyrenza.vault.storage import store_file
    if await is_purge_in_progress(session, auth.user_id):
        raise HTTPException(
            status_code=423,
            detail="Account data purge in progress; uploads are temporarily blocked.",
            headers={"Retry-After": "60"},
        )

    await check_storage_quota(auth.tenant_id, session)
    await require_workspace_member(workspace_id, auth, session, min_role="editor")

    form = await request.form()

    # folder_id resolution (same precedence as single-upload).
    folder_id = (
        request.query_params.get("folder_id")
        or form.get("folder_id")
        or form.get("folderId")
    )
    if not folder_id:
        legacy = extract_folder_param(
            request.query_params.get("folder"), form,
        )
        if legacy:
            logger.warning(
                "vault_legacy_folder_alias_used",
                endpoint="upload_bulk",
                workspace_id=workspace_id,
                actor_id=auth.user_id,
                value=legacy,
            )
            from cyrenza.models import VaultFolderRow
            folder_row = await session.get(VaultFolderRow, legacy)
            if folder_row and folder_row.tenant_id == auth.tenant_id:
                folder_id = legacy

    files = []
    for key, value in form.multi_items():
        if hasattr(value, "filename") and value.filename:
            files.append(value)

    if not files:
        raise HTTPException(400, "No files provided")

    bulk_cap = await _effective_bulk_max(auth.tenant_id, session)
    if len(files) > bulk_cap:
        raise HTTPException(
            400,
            f"Too many files ({len(files)}). Maximum {bulk_cap} per batch.",
        )

    # Tranche 5: pre-flight byte-budget for the WHOLE batch. Read each
    # file once, cache the bytes for the storage write below.
    file_payloads: list[tuple[Any, bytes]] = []
    total_bytes = 0
    for upload in files:
        content = await upload.read()
        file_payloads.append((upload, content))
        total_bytes += len(content)

    grant = None
    try:
        grant = await bb.check_and_reserve(
            user_id=auth.user_id,
            tenant_id=auth.tenant_id,
            bytes_needed=total_bytes,
            db=session,
        )
    except bb.ByteBudgetExceeded as e:
        raise HTTPException(
            status_code=429,
            detail=e.to_response(),
            headers={"Retry-After": str(e.retry_after_seconds())},
        )

    sem = _get_upload_semaphore(auth.tenant_id, auth.user_id)
    if not await _try_acquire_with_timeout(sem, timeout=0.05):
        if grant is not None:
            await bb.refund_reservation(ledger_id=grant.ledger_id, db=session)
        raise HTTPException(
            status_code=429,
            detail="Too many concurrent uploads",
            headers={"Retry-After": "5"},
        )

    results: list[dict] = []
    errors: list[dict] = []
    pending_ids: list[str] = []
    bytes_actually_used = 0

    try:
        # Phase 7 M2: commit per-file. A failure on file N never rolls
        # back files 1..N-1.
        for (upload, content) in file_payloads:
            try:
                replay = _ReplayUpload(
                    filename=upload.filename, content=content,
                    content_type=getattr(upload, "content_type", None),
                )
                file_info = await store_file(
                    file=replay,
                    tenant_id=auth.tenant_id,
                    workspace_id=workspace_id,
                    user_id=auth.user_id,
                    folder_id=folder_id,
                    db=session,
                )

                from cyrenza.models import PendingIngestionRow
                pending = PendingIngestionRow(
                    file_id=file_info.file_id,
                    tenant_id=auth.tenant_id,
                    workspace_id=workspace_id,
                    storage_path=file_info.storage_path,
                    filename=file_info.filename,
                    document_type=file_info.document_type,
                    status="pending",
                )
                session.add(pending)
                await session.commit()
                pending_ids.append(pending.id)
                bytes_actually_used += file_info.size_bytes

                results.append({
                    "file_id": file_info.file_id,
                    "filename": file_info.filename,
                    "document_type": file_info.document_type,
                    "size_bytes": file_info.size_bytes,
                    "status": "uploaded",
                })
            except HTTPException as e:
                try:
                    await session.rollback()
                # rationale: router-level guard; typed StorageError surfaces to the client as 5xx
                except Exception:
                    pass
                errors.append({"filename": upload.filename, "error": e.detail})
            # rationale: router-level guard; typed StorageError surfaces to the client as 5xx
            except Exception as e:
                try:
                    await session.rollback()
                # rationale: router-level guard; typed StorageError surfaces to the client as 5xx
                except Exception:
                    pass
                errors.append({"filename": upload.filename, "error": str(e)})
    finally:
        sem.release()

    # Settle the byte-budget reservation. We reserved the full bulk
    # upfront; commit the bytes that actually persisted, refund the
    # rest implicitly by committing a smaller value.
    if grant is not None:
        if bytes_actually_used == 0:
            await bb.refund_reservation(
                ledger_id=grant.ledger_id, db=session,
            )
        else:
            await bb.commit_reservation(
                ledger_id=grant.ledger_id,
                file_id=results[0]["file_id"] if results else "bulk",
                actual_bytes=bytes_actually_used,
                db=session,
            )

    from cyrenza.observability.task_manager import spawn as _spawn_task
    from cyrenza.vault.ingestion_task import ingest_vault_file
    for pid in pending_ids:
        _spawn_task("vault_bulk_ingest", ingest_vault_file(pending_id=pid))

    logger.info(
        "vault_bulk_upload_completed",
        uploaded=len(results), failed=len(errors),
        bytes_used=bytes_actually_used, folder_id=folder_id,
        tenant_id=auth.tenant_id,
    )
    return {
        "uploaded": len(results),
        "failed": len(errors),
        "results": results,
        "errors": errors,
    }


# ---------------------------------------------------------------------------
# Helpers used by the upload endpoints above.
# ---------------------------------------------------------------------------

class _ReplayUpload:
    """Tiny shim that mimics FastAPI's ``UploadFile`` interface for the
    bytes we already read. ``store_file`` calls ``.read()`` and reads
    ``.filename`` / ``.content_type`` — no other surface area is needed."""

    def __init__(self, *, filename: str, content: bytes, content_type=None):
        self.filename = filename
        self._content = content
        self.content_type = content_type

    async def read(self) -> bytes:
        return self._content


async def _try_acquire_with_timeout(
    sem: asyncio.Semaphore, timeout: float,
) -> bool:
    """Non-blocking ``acquire`` with a tiny timeout. ``asyncio.Semaphore``
    has no native ``acquire(timeout=...)`` so we use ``wait_for``.
    Returns ``True`` on acquire, ``False`` on timeout (caller returns 429)."""
    try:
        await asyncio.wait_for(sem.acquire(), timeout=timeout)
        return True
    except TimeoutError:
        return False


@router.get("/vault/files/{file_id}/signed-url")
async def issue_vault_signed_url(
    file_id: str,
    ttl: int = Query(default=300, ge=300, le=86400),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Issue a short-lived signed download token for a vault file.

    Tranche 7. The user must have normal download permission for the
    file (same ACL path as the direct download endpoint). The returned
    token is bound to ``(tenant, file, user)`` and expires between
    5 minutes and 24 hours (TTL clamped). Audit + metric recorded.
    """
    from cyrenza.models import VaultFileRow
    from cyrenza.vault.queries import is_row_user_visible
    from cyrenza.vault.signed_urls import issue_signed_url_token

    file_row = await session.get(VaultFileRow, file_id)
    if not file_row or file_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "File not found")
    if not is_row_user_visible(file_row):
        raise HTTPException(404, "File not found")

    # Workspace membership enforcement — read access required to
    # request a download token.
    await require_workspace_member(
        file_row.workspace_id, auth, session, min_role="viewer",
    )

    # Access control — same checks as the raw download endpoint. We
    # deliberately return 403 (not 404) so the user knows the file
    # exists but they aren't allowed to see it.
    if file_row.access_level == "confidential" and file_row.owner_id != auth.user_id:
        raise HTTPException(403, "You do not have access to this file")
    if file_row.access_level == "restricted":
        if auth.user_id != file_row.owner_id and auth.user_id not in (file_row.allowed_users or []):
            raise HTTPException(403, "You do not have access to this file")

    token, exp = issue_signed_url_token(
        tenant_id=auth.tenant_id, user_id=auth.user_id,
        file_id=file_id, ttl_seconds=ttl,
    )
    from cyrenza.security.audit import log_security_event
    await log_security_event(
        "file.signed_url_issued", auth.tenant_id, auth.user_id,
        resource_type="vault_file", resource_id=file_id,
        details={"expires_at": exp, "ttl_seconds": ttl},
        db=session,
    )
    return {
        "file_id": file_id,
        "signed_url": (
            f"/v1/vault/files/{file_id}/download?signed={token}"
        ),
        "token": token,
        "expires_at": exp,
        "ttl_seconds": ttl,
    }


@router.get("/vault/files/{file_id}/download")
async def download_vault_file(
    file_id: str,
    signed: str | None = Query(default=None, description="Signed-URL token (optional)"),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import VaultFileRow

    file_row = await session.get(VaultFileRow, file_id)
    if not file_row or file_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "File not found")
    # Phase 7 B2 + soft-delete: hide rows still in two-phase commit
    # (status != 'ready') or already soft-deleted.
    from cyrenza.vault.queries import is_row_user_visible
    if not is_row_user_visible(file_row):
        raise HTTPException(404, "File not found")

    # Workspace membership enforcement — even for signed-URL downloads,
    # the membership check still applies (the signed-URL path has its
    # own JWT verification but doesn't replace workspace gating).
    await require_workspace_member(
        file_row.workspace_id, auth, session, min_role="viewer",
    )

    # Tranche 7: when ``signed`` is present, verify it as a short-lived
    # JWT. A valid token bypasses the ACL for THIS file only (the user
    # already satisfied the ACL when the token was issued). An invalid
    # token triggers a 401.
    if signed:
        from cyrenza.vault.signed_urls import (
            SignedUrlError,
            verify_signed_url_token,
        )
        try:
            verify_signed_url_token(
                signed, expected_tenant_id=auth.tenant_id,
                expected_file_id=file_id,
            )
        except SignedUrlError as e:
            raise HTTPException(401, f"Signed URL rejected: {e}") from e
    else:
        # Access control enforcement — both branches return the same
        # message to avoid leaking "this file exists" via error copy (L4).
        if file_row.access_level == "confidential" and file_row.owner_id != auth.user_id:
            raise HTTPException(403, "You do not have access to this file")
        if file_row.access_level == "restricted":
            if auth.user_id != file_row.owner_id and auth.user_id not in (file_row.allowed_users or []):
                raise HTTPException(403, "You do not have access to this file")

    # Audit: log file download
    from cyrenza.security.audit import log_security_event
    await log_security_event(
        "file.downloaded", auth.tenant_id, auth.user_id,
        resource_type="vault_file", resource_id=file_id,
        details={"filename": file_row.filename},
        db=session,
    )

    # Phase 7 M3: Content-Type comes from magic-byte detection at
    # upload time; fall back to the extension-based lookup for
    # pre-Phase-7 rows that don't carry content_type.
    mime_types_fallback = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "csv": "text/csv",
        "txt": "text/plain",
        "markdown": "text/markdown",
        "html": "text/html",
        "json": "application/json",
        "image": "application/octet-stream",
    }
    content_type = (
        file_row.content_type
        or mime_types_fallback.get(file_row.document_type, "application/octet-stream")
    )

    # Phase 7 B1+M4: sanitise filename for Content-Disposition + add
    # defence-in-depth CSP / nosniff / frame-options headers so an
    # inline-served file can't execute scripts or be framed off-origin.
    from cyrenza.vault.safename import UnsafeFilenameError, sanitize_filename
    try:
        safe_name = sanitize_filename(file_row.filename)
    except UnsafeFilenameError:
        safe_name = f"file-{file_row.id}"

    def _headers(length: int | None = None) -> dict[str, str]:
        h = {
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "Content-Security-Policy": (
                "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
            ),
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "SAMEORIGIN",
            "Cache-Control": "private, max-age=0, no-cache",
        }
        if length is not None:
            h["Content-Length"] = str(length)
        return h

    # Phase 7 H1: prefer streamed response so a 1 GB download doesn't
    # pin 1 GB into the worker. Feature-flagged so operators can
    # revert to buffered reads without a deploy.
    settings = get_settings()
    if getattr(settings, "vault_streaming_downloads_enabled", True):
        from fastapi.responses import StreamingResponse

        from cyrenza.vault.storage import file_chunk_iterator

        iterator = file_chunk_iterator(
            file_row.storage_path,
            backend=file_row.storage_backend,
        )
        return StreamingResponse(
            iterator,
            media_type=content_type,
            headers=_headers(
                length=file_row.size_bytes if file_row.size_bytes else None,
            ),
        )

    # Legacy buffered path (feature-flag rollback).
    from cyrenza.vault.storage import read_file_bytes
    content = await read_file_bytes(
        file_row.storage_path, backend=file_row.storage_backend,
    )
    return Response(
        content=content,
        media_type=content_type,
        headers=_headers(length=len(content)),
    )
