"""Vault endpoints — folders, files, upload, download."""

import asyncio
import base64
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import or_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import (
    check_storage_quota,
    extract_folder_param,
    require_workspace_member,
    validate_workspace_access,  # noqa: F401 — preserved during migration; new callers use require_workspace_member
)
from cyrenza.config import get_settings
from cyrenza.models import (
    FolderDetailResponse,
    FolderInfo,
    FolderMutationResponse,
    VaultBulkUploadResponse,
    VaultDealLinkInfo,
    VaultFileAccessResponse,
    VaultFileDetailResponse,
    VaultFileInfo,
    VaultFileListResponse,
    VaultFileMutationResponse,
    VaultFileRestoreResponse,
    VaultFileVersionResponse,
    VaultFolderImportItemRow,
    VaultFolderImportResponse,
    VaultFolderImportRow,
    VaultFolderRestoreResponse,
    VaultReindexResponse,
    VaultSignedURLResponse,
    VaultTrashFileResponse,
    VaultTrashFolderResponse,
    VaultUploadResponse,
)

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["vault"])


def _processing_issue(file_row, auth: AuthContext):
    from cyrenza.models import VaultProcessingIssue

    if file_row.security_status == "rejected":
        reason = (file_row.security_scan_error or "").lower()
        if "encrypt" in reason:
            return VaultProcessingIssue(code="encrypted_document", recovery="replace",
                message="This document is password-protected. Upload an unlocked copy you are authorized to use.")
        if "embedded" in reason:
            return VaultProcessingIssue(code="embedded_content", recovery="replace",
                message="This PDF includes embedded attachments that cannot currently be accepted. Export a copy without attachments, or contact support.")
        return VaultProcessingIssue(code="unsafe_document", recovery="contact_support",
            message="This document did not pass the security checks and remains quarantined. It has not been used as evidence. Contact support or provide a safe replacement.")
    if file_row.indexing_status == "failed":
        return VaultProcessingIssue(code="processing_failed",
            recovery="retry" if auth.role in {"admin", "owner"} else "contact_support",
            message="The file could not finish processing. Its contents are not yet available to the Assistant.")
    return None


class VaultSearchHitResponse(BaseModel):
    file_id: str
    filename: str
    document_type: str
    size_bytes: int | None = None
    folder_id: str | None = None
    folder_path: str | None = None
    match_type: Literal["filename", "semantic", "hybrid"]
    why_matched: str
    snippet: str | None = None
    source_location: dict[str, Any] | None = None
    combined_score: float


class VaultSearchResponse(BaseModel):
    query: str
    count: int
    results: list[VaultSearchHitResponse]
    capabilities: dict[str, bool]
    provenance: dict[str, Any]


class VaultEvidenceInspectionResponse(BaseModel):
    file: VaultFileDetailResponse
    processing: dict[str, Any]
    admitted_facts: list[dict[str, Any]]
    unresolved_evidence: list[dict[str, Any]]
    document_relationships: list[dict[str, Any]]
    professional_work_uses: list[dict[str, Any]]
    decision_uses: list[dict[str, Any]]
    versions: list[VaultFileVersionResponse]
    capabilities: dict[str, bool]
    provenance: dict[str, Any]


@router.post("/vault/folders", status_code=201, response_model=FolderInfo)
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
    if parent_id:
        from cyrenza.vault.acl import authorized_vault_folder

        parent_folder = await authorized_vault_folder(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            folder_id=parent_id,
            db=session,
            tenant_role=auth.role,
        )
        if parent_folder is None or str(parent_folder.workspace_id) != str(ws_id):
            raise HTTPException(404, "Parent folder not found")

    folder = await folder_helpers.create_folder(
        name=name,
        workspace_id=ws_id,
        tenant_id=auth.tenant_id,
        owner_id=auth.user_id,
        parent_id=parent_id,
        db=session,
    )
    await session.commit()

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


@router.get("/vault/folders", response_model=list[FolderInfo])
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
    # Workspace membership enforcement (read-only — VIEWER suffices).
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")

    # Honour the legacy param name for one release.
    effective_parent = parent_id if parent_id is not None else parent
    if effective_parent == "":
        effective_parent = None

    if effective_parent is not None:
        from cyrenza.vault.acl import authorized_vault_folder

        parent_folder = await authorized_vault_folder(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            folder_id=effective_parent,
            db=session,
            tenant_role=auth.role,
        )
        if (
            parent_folder is None
            or str(parent_folder.workspace_id) != str(workspace_id)
        ):
            raise HTTPException(404, "Folder not found")

    from cyrenza.vault.acl import authorized_vault_folders

    children = await authorized_vault_folders(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        user_id=auth.user_id,
        db=session,
        parent_id=effective_parent,
        tenant_role=auth.role,
    )

    file_counts = await _authorized_file_counts_by_folder(
        workspace_id=workspace_id,
        auth=auth,
        session=session,
    )
    subfolder_counts = await _authorized_subfolder_counts_by_parent(
        workspace_id=workspace_id,
        auth=auth,
        session=session,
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


@router.get("/vault/folders/{folder_id}", response_model=FolderDetailResponse)
async def get_vault_folder(
    folder_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return one durable folder plus its complete breadcrumb chain."""
    from cyrenza.models import VaultFolderRow
    from cyrenza.vault.acl import authorized_vault_folder

    folder = await authorized_vault_folder(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        folder_id=folder_id,
        db=session,
        tenant_role=auth.role,
    )
    if folder is None:
        raise HTTPException(404, "Folder not found")
    await require_workspace_member(
        folder.workspace_id, auth, session, min_role="viewer",
    )

    file_counts = await _authorized_file_counts_by_folder(
        workspace_id=folder.workspace_id,
        auth=auth,
        session=session,
    )
    subfolder_counts = await _authorized_subfolder_counts_by_parent(
        workspace_id=folder.workspace_id,
        auth=auth,
        session=session,
    )
    breadcrumbs: list[dict[str, str]] = []
    current: VaultFolderRow | None = folder
    seen: set[str] = set()
    while current is not None and current.id not in seen:
        seen.add(current.id)
        breadcrumbs.append({"folder_id": current.id, "name": current.name})
        current = (
            await session.get(VaultFolderRow, current.parent_id)
            if current.parent_id else None
        )
    breadcrumbs.reverse()

    return {
        "id": folder.id,
        "name": folder.name,
        "path": folder.path,
        "parent_id": folder.parent_id,
        "workspace_id": folder.workspace_id,
        "file_count": file_counts.get(folder.id, 0),
        "subfolder_count": subfolder_counts.get(folder.id, 0),
        "owner_id": folder.owner_id,
        "access_level": folder.access_level or "workspace",
        "created_at": folder.created_at,
        "updated_at": folder.updated_at,
        "breadcrumbs": breadcrumbs,
    }


def _canonical_vault_work_uses(
    canonical_rows: list[Any],
) -> list[dict[str, Any]]:
    uses = [{
        "professional_work_id": row.id,
        "deal_id": row.deal_context_id,
        "title": row.title,
        "assignment_type": row.assignment_type,
        "status": row.status,
    } for row in canonical_rows]
    return sorted(uses, key=lambda item: (item["title"], item["professional_work_id"]))


async def _authorized_file_counts_by_folder(
    *,
    workspace_id: str,
    auth: AuthContext,
    session: Any,
) -> dict[str | None, int]:
    """Count only files the current caller may actually retrieve.

    Folder metadata must not become a side channel for confidential files or
    Deal evidence hidden behind an ethical wall.  Reusing the canonical Vault
    resolver also keeps the count's readiness/deletion/version semantics
    aligned with the file list.
    """
    from cyrenza.vault.acl import authorized_vault_files

    rows = await authorized_vault_files(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        user_id=auth.user_id,
        db=session,
        latest_only=True,
        tenant_role=auth.role,
    )
    counts: dict[str | None, int] = {}
    for row in rows:
        counts[row.folder_id] = counts.get(row.folder_id, 0) + 1
    return counts


async def _authorized_subfolder_counts_by_parent(
    *,
    workspace_id: str,
    auth: AuthContext,
    session: Any,
) -> dict[str | None, int]:
    """Count only folder metadata the current caller is allowed to know."""
    from cyrenza.vault.acl import authorized_vault_folders

    rows = await authorized_vault_folders(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        user_id=auth.user_id,
        db=session,
        tenant_role=auth.role,
    )
    counts: dict[str | None, int] = {}
    for row in rows:
        counts[row.parent_id] = counts.get(row.parent_id, 0) + 1
    return counts


@router.patch(
    "/vault/folders/{folder_id}", response_model=FolderMutationResponse,
)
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

    from cyrenza.models import VaultFolderRow
    from cyrenza.vault.acl import authorized_vault_folder

    folder = await authorized_vault_folder(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        folder_id=folder_id,
        db=session,
        tenant_role=auth.role,
    )
    if folder is None:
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
        if body["parent_id"]:
            parent_folder = await authorized_vault_folder(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                folder_id=body["parent_id"],
                db=session,
                tenant_role=auth.role,
            )
            if (
                parent_folder is None
                or str(parent_folder.workspace_id) != str(folder.workspace_id)
            ):
                raise HTTPException(404, "Parent folder not found")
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
    from cyrenza.models import VaultFileRow, VaultFolderRow
    from cyrenza.vault import folders as folder_helpers
    from cyrenza.vault.acl import authorized_vault_folder

    folder = await authorized_vault_folder(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        folder_id=folder_id,
        db=session,
        include_deleted=True,
        tenant_role=auth.role,
    )
    if folder is None:
        raise HTTPException(404, "Folder not found")
    if folder.deleted_at is not None:
        return

    # Workspace membership enforcement — derive workspace_id from folder.
    # Delete is destructive; require EDITOR.
    await require_workspace_member(
        folder.workspace_id, auth, session, min_role="editor",
    )
    if auth.role not in ("admin", "owner") and folder.owner_id != auth.user_id:
        raise HTTPException(403, "You do not have permission to delete this folder")

    subtree_ids = list((await session.scalars(
        select(VaultFolderRow.id).where(
            VaultFolderRow.tenant_id == auth.tenant_id,
            VaultFolderRow.workspace_id == folder.workspace_id,
            VaultFolderRow.deleted_at.is_(None),
            (VaultFolderRow.id == folder.id)
            | (VaultFolderRow.path.like(f"{folder.path}/%")),
        )
    )).all())
    affected_files = list((await session.scalars(
        select(VaultFileRow).where(
            VaultFileRow.tenant_id == auth.tenant_id,
            VaultFileRow.workspace_id == folder.workspace_id,
            VaultFileRow.folder_id.in_(subtree_ids),
            VaultFileRow.deleted_at.is_(None),
        )
    )).all())
    from cyrenza.vault.acl import authorized_vault_files

    authorized_files = await authorized_vault_files(
        tenant_id=auth.tenant_id,
        workspace_id=folder.workspace_id,
        user_id=auth.user_id,
        db=session,
        requested_ids=[str(row.id) for row in affected_files],
        latest_only=False,
        include_pending=True,
        tenant_role=auth.role,
    )
    if {str(row.id) for row in authorized_files} != {
        str(row.id) for row in affected_files
    }:
        # Never partially delete a hierarchy: that would reveal which child
        # crossed a confidentiality boundary and leave a corrupt folder tree.
        raise HTTPException(404, "Folder not found")
    affected_file_ids = [str(row.id) for row in authorized_files]

    await folder_helpers.soft_delete_folder(
        folder_id=folder_id,
        tenant_id=auth.tenant_id,
        workspace_id=folder.workspace_id,
        deleted_by=auth.user_id,
        db=session,
    )
    await _delete_vault_vectors(
        affected_file_ids, tenant_id=auth.tenant_id,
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

    from cyrenza.vault.acl import authorized_vault_file

    file_row = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=file_id,
        db=session,
        latest_only=False,
        include_pending=True,
        tenant_role=auth.role,
    )
    if file_row is None:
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
    await _delete_vault_vectors([file_id], tenant_id=auth.tenant_id)


async def _delete_vault_vectors(
    file_ids: list[str], *, tenant_id: str,
) -> None:
    """Remove searchable derivatives for soft-deleted evidence.

    PostgreSQL remains the deletion authority. Vector cleanup is best-effort;
    the reconciler's orphan sweep is the durable fallback when the vector
    store is unavailable.
    """
    if not file_ids:
        return
    try:
        from cyrenza.rag.vector_store import get_vector_store
        store = await get_vector_store()
        for file_id in file_ids:
            deleted = await store.delete_by_source(file_id, tenant_id)
            logger.info(
                "vault_weaviate_cascade_ok",
                file_id=file_id, chunks_deleted=deleted,
            )
    # rationale: soft delete must remain available during vector-store outages
    except Exception as cascade_err:
        logger.warning(
            "vault_weaviate_cascade_failed",
            file_count=len(file_ids), error=str(cascade_err)[:200],
        )


@router.get("/vault/trash", response_model=list[VaultTrashFileResponse])
async def list_trash(
    workspace_id: str = Query(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List soft-deleted files (trash)."""
    from sqlalchemy import select

    from cyrenza.models import VaultFileRow
    from cyrenza.vault.acl import apply_vault_acl_with_walls
    from cyrenza.vault.queries import folder_paths_for_ids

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
    stmt, visible_row = await apply_vault_acl_with_walls(
        stmt,
        auth,
        session,
        include_deleted=True,
        include_pending=True,
    )
    result = await session.execute(stmt)
    files = [row for row in result.scalars().all() if visible_row(row)]
    folder_ids = {file_row.folder_id for file_row in files if file_row.folder_id}
    folder_paths = await folder_paths_for_ids(session, folder_ids)
    return [
        {
            "file_id": file_row.id,
            "filename": file_row.filename,
            "size_bytes": file_row.size_bytes,
            "folder_id": file_row.folder_id,
            "folder": folder_paths.get(file_row.folder_id),
            "deleted_at": file_row.deleted_at,
            "deleted_by": file_row.deleted_by,
            "purge_at": (
                file_row.deleted_at + timedelta(days=30)
                if file_row.deleted_at else None
            ),
        }
        for file_row in files
    ]


@router.get(
    "/vault/trash/folders",
    response_model=list[VaultTrashFolderResponse],
)
async def list_trashed_folders(
    workspace_id: str = Query(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List recoverable folder subtrees in workspace Trash.

    Only the root of each deleted subtree is returned. Descendant folders and
    files are represented by retained counts and are restored atomically with
    the root. This keeps a cascade delete reversible without flooding Trash
    with every nested folder.
    """
    from cyrenza.models import VaultFileRow

    await require_workspace_member(
        workspace_id, auth, session, min_role="viewer",
    )
    from cyrenza.vault.acl import authorized_vault_folders

    deleted_folders = [
        row for row in await authorized_vault_folders(
            tenant_id=auth.tenant_id,
            workspace_id=workspace_id,
            user_id=auth.user_id,
            db=session,
            include_deleted=True,
            tenant_role=auth.role,
        )
        if row.deleted_at is not None
    ]
    deleted_folders.sort(
        key=lambda row: row.deleted_at or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    if not deleted_folders:
        return []

    deleted_by_id = {row.id: row for row in deleted_folders}
    roots = [
        row for row in deleted_folders
        if row.parent_id is None or row.parent_id not in deleted_by_id
    ]
    from cyrenza.vault.acl import apply_vault_acl_with_walls
    deleted_file_stmt = select(VaultFileRow).where(
            VaultFileRow.tenant_id == auth.tenant_id,
            VaultFileRow.workspace_id == workspace_id,
            VaultFileRow.deleted_at.is_not(None),
        )
    deleted_file_stmt, visible_row = await apply_vault_acl_with_walls(
        deleted_file_stmt,
        auth,
        session,
        include_deleted=True,
        include_pending=True,
    )
    deleted_files = [
        row for row in (await session.scalars(deleted_file_stmt)).all()
        if visible_row(row)
    ]
    response: list[dict[str, Any]] = []
    for root in roots:
        subtree = [
            row for row in deleted_folders
            if row.id == root.id or row.path.startswith(f"{root.path}/")
        ]
        subtree_ids = {row.id for row in subtree}
        retained_files = sum(
            file_row.folder_id in subtree_ids for file_row in deleted_files
        )
        deleted_at = root.deleted_at
        assert deleted_at is not None
        response.append({
            "folder_id": root.id,
            "name": root.name,
            "path": root.path,
            "parent_id": root.parent_id,
            "deleted_at": root.deleted_at,
            "deleted_by": root.deleted_by,
            "purge_at": deleted_at + timedelta(days=30),
            "retained_folder_count": len(subtree),
            "retained_file_count": retained_files,
        })
    return response


async def _prepare_restored_file_ingestions(
    session,
    files: list[Any],
) -> list[str]:
    """Return durable ingestion ids needed after evidence is restored.

    Soft deletion removes vector derivatives immediately. Restoring only the
    PostgreSQL row would therefore leave a file claiming to be indexed while
    search could not find it. Restores explicitly return the file to the
    durable ingestion state machine.
    """
    from cyrenza.models import PendingIngestionRow

    file_ids = [row.id for row in files]
    if not file_ids:
        return []
    active_rows = list((await session.scalars(
        select(PendingIngestionRow).where(
            PendingIngestionRow.file_id.in_(file_ids),
            PendingIngestionRow.status.in_(("pending", "processing", "retrying")),
        )
    )).all())
    active_file_ids = {row.file_id for row in active_rows}
    pending_ids = [row.id for row in active_rows]
    for file_row in files:
        file_row.indexing_status = "pending"
        file_row.indexing_error = None
        file_row.indexed_at = None
        file_row.is_indexed = False
        if file_row.id in active_file_ids:
            continue
        pending = PendingIngestionRow(
            file_id=file_row.id,
            tenant_id=file_row.tenant_id,
            workspace_id=file_row.workspace_id,
            storage_path=file_row.storage_path,
            filename=file_row.filename,
            document_type=file_row.document_type,
            status="pending",
        )
        session.add(pending)
        await session.flush()
        pending_ids.append(pending.id)
    return pending_ids


def _spawn_restored_file_ingestions(pending_ids: list[str]) -> None:
    from cyrenza.observability.task_manager import spawn
    from cyrenza.vault.ingestion_task import ingest_vault_file

    for pending_id in pending_ids:
        spawn(
            "vault_restore_ingest",
            ingest_vault_file(pending_id=pending_id),
        )


@router.post(
    "/vault/files/{file_id}/restore", response_model=VaultFileRestoreResponse,
)
async def restore_vault_file(
    file_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Restore a soft-deleted file from trash."""
    from cyrenza.vault.acl import authorized_vault_file

    file_row = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=file_id,
        db=session,
        latest_only=False,
        include_deleted=True,
        include_pending=True,
        tenant_role=auth.role,
    )
    if file_row is None:
        raise HTTPException(404, "File not found")

    # Workspace membership enforcement — restore is mutating; require EDITOR.
    await require_workspace_member(
        file_row.workspace_id, auth, session, min_role="editor",
    )

    if not file_row.deleted_at:
        return {"status": "not_deleted", "message": "File is not in trash"}

    restored_to_root = False
    if file_row.folder_id:
        from cyrenza.vault.acl import authorized_vault_folder

        folder = await authorized_vault_folder(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            folder_id=file_row.folder_id,
            db=session,
            tenant_role=auth.role,
        )
        if folder is None:
            file_row.folder_id = None
            restored_to_root = True
    file_row.deleted_at = None
    file_row.deleted_by = None
    pending_ids = await _prepare_restored_file_ingestions(session, [file_row])
    await session.commit()
    _spawn_restored_file_ingestions(pending_ids)
    return {
        "status": "restored",
        "file_id": file_id,
        "folder_id": file_row.folder_id,
        "restored_to_root": restored_to_root,
    }


@router.post(
    "/vault/folders/{folder_id}/restore",
    response_model=VaultFolderRestoreResponse,
)
async def restore_vault_folder(
    folder_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Restore a soft-deleted folder subtree and its retained files."""
    from cyrenza.models import VaultFileRow, VaultFolderRow
    from cyrenza.vault.acl import authorized_vault_folder, authorized_vault_folders

    folder = await authorized_vault_folder(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        folder_id=folder_id,
        db=session,
        include_deleted=True,
        tenant_role=auth.role,
    )
    if folder is None:
        raise HTTPException(404, "Folder not found")
    await require_workspace_member(
        folder.workspace_id, auth, session, min_role="editor",
    )
    if folder.deleted_at is None:
        return {"status": "not_deleted", "message": "Folder is not in trash"}
    restored_to_root = False
    original_path = folder.path
    if folder.parent_id:
        parent = await session.get(VaultFolderRow, folder.parent_id)
        if parent is None or parent.deleted_at is not None:
            folder.parent_id = None
            restored_to_root = True
    candidate_subtree = list((await session.scalars(
        select(VaultFolderRow).where(
            VaultFolderRow.tenant_id == auth.tenant_id,
            VaultFolderRow.workspace_id == folder.workspace_id,
            (VaultFolderRow.id == folder.id)
            | (VaultFolderRow.path.like(f"{folder.path}/%")),
        )
    )).all())
    subtree = await authorized_vault_folders(
        tenant_id=auth.tenant_id,
        workspace_id=folder.workspace_id,
        user_id=auth.user_id,
        db=session,
        requested_ids=[str(row.id) for row in candidate_subtree],
        include_deleted=True,
        tenant_role=auth.role,
    )
    if {str(row.id) for row in subtree} != {
        str(row.id) for row in candidate_subtree
    }:
        raise HTTPException(404, "Folder not found")
    subtree_ids = [row.id for row in subtree]
    candidate_files = list((await session.scalars(
        select(VaultFileRow).where(
            VaultFileRow.tenant_id == auth.tenant_id,
            VaultFileRow.workspace_id == folder.workspace_id,
            VaultFileRow.folder_id.in_(subtree_ids),
            VaultFileRow.deleted_at.is_not(None),
        )
    )).all())
    from cyrenza.vault.acl import authorized_vault_files
    files = await authorized_vault_files(
        tenant_id=auth.tenant_id,
        workspace_id=folder.workspace_id,
        user_id=auth.user_id,
        db=session,
        requested_ids=[str(row.id) for row in candidate_files],
        latest_only=False,
        include_deleted=True,
        include_pending=True,
        tenant_role=auth.role,
    )
    if {str(row.id) for row in files} != {
        str(row.id) for row in candidate_files
    }:
        raise HTTPException(404, "Folder not found")
    for row in subtree:
        row.deleted_at = None
        row.deleted_by = None
    for file_row in files:
        file_row.deleted_at = None
        file_row.deleted_by = None
    if restored_to_root:
        folder.path = folder.name
        for row in subtree:
            if row.id != folder.id and row.path.startswith(f"{original_path}/"):
                row.path = folder.path + row.path[len(original_path):]
    pending_ids = await _prepare_restored_file_ingestions(session, files)
    await session.commit()
    _spawn_restored_file_ingestions(pending_ids)
    return {
        "status": "restored",
        "folder_id": folder.id,
        "restored_folder_count": len(subtree),
        "restored_file_count": len(files),
        "restored_to_root": restored_to_root,
    }


@router.post("/vault/files/{file_id}/reindex")
async def reindex_vault_file(
    file_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> VaultReindexResponse:
    """Manually re-trigger RAG ingestion for a file.

    Useful when a file ended up in ``failed`` state (corrupt PDF, transient
    OCR outage) and the user wants to retry after fixing the underlying
    issue. Resets ``indexing_status`` to ``pending``, creates a fresh
    ``PendingIngestionRow``, and schedules the background ingestion task.

    Admin / owner only — same gate as other privileged vault writes.
    """

    from cyrenza.models import PendingIngestionRow
    from cyrenza.vault.acl import authorized_vault_file

    if auth.role not in ("admin", "owner"):
        raise HTTPException(
            403,
            "Only tenant admins or the owner can reindex vault files",
        )

    file_row = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=file_id,
        db=session,
        latest_only=False,
        include_pending=True,
        tenant_role=auth.role,
    )
    if file_row is None:
        raise HTTPException(404, "File not found")
    if file_row.deleted_at is not None:
        raise HTTPException(410, "File is deleted; restore it before reindexing")

    # Workspace membership enforcement — reindex affects vector-store
    # state; require EDITOR (caller is also already gated by the
    # tenant-admin check above, but this catches the workspace boundary).
    await require_workspace_member(
        file_row.workspace_id, auth, session, min_role="editor",
    )

    # Serialize retries for this exact source. Do not create another worker
    # while one already owns it, and do not clear security until it is rescanned.
    await session.refresh(file_row, with_for_update=True)
    if file_row.deleted_at is not None:
        raise HTTPException(410, "File is deleted; restore it before reindexing")
    pending = await session.scalar(select(PendingIngestionRow).where(
        PendingIngestionRow.file_id == file_id,
        PendingIngestionRow.tenant_id == auth.tenant_id,
        PendingIngestionRow.status.in_(("pending", "processing", "retrying")),
    ).order_by(PendingIngestionRow.created_at.desc()).limit(1))
    if pending is not None:
        await session.commit()
        return VaultReindexResponse(
            file_id=file_id, pending_id=pending.id,
            indexing_status=file_row.indexing_status,
            message="File processing is already scheduled",
        )

    # Reset file status so the frontend immediately reflects the user action.
    file_row.indexing_status = "pending"
    file_row.indexing_error = None
    file_row.indexed_at = None
    file_row.is_indexed = False
    if file_row.security_status != "clean":
        file_row.status = "quarantined"
        file_row.security_status = "pending"
        file_row.security_scan_error = None
    # The ingestion service deletes old chunks immediately before storing the
    # replacement. An independent cleanup task could delete the NEW chunks.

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

    return VaultReindexResponse(
        file_id=file_id,
        pending_id=pending.id,
        indexing_status="pending",
        message="Reindex scheduled",
    )


@router.get(
    "/vault/files/{file_id}/versions",
    response_model=list[VaultFileVersionResponse],
)
async def list_file_versions(
    file_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List all versions of a file."""
    from sqlalchemy import or_, select

    from cyrenza.models import VaultFileRow
    from cyrenza.vault.acl import authorized_vault_file, authorized_vault_files

    file_row = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=file_id,
        db=session,
        latest_only=False,
        tenant_role=auth.role,
    )
    if file_row is None:
        raise HTTPException(404, "File not found")
    await require_workspace_member(
        file_row.workspace_id,
        auth,
        session,
        min_role="viewer",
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
    candidate_versions = result.scalars().all()
    versions = await authorized_vault_files(
        tenant_id=auth.tenant_id,
        workspace_id=file_row.workspace_id,
        user_id=auth.user_id,
        db=session,
        requested_ids=[str(row.id) for row in candidate_versions],
        latest_only=False,
        tenant_role=auth.role,
    )
    versions.sort(key=lambda row: row.version, reverse=True)

    return [
        {
            "file_id": v.id, "filename": v.filename, "version": v.version,
            "is_latest": v.is_latest, "size_bytes": v.size_bytes,
            "created_at": v.created_at,
            "content_hash": v.content_hash[:16] if v.content_hash else None,
        }
        for v in versions
    ]


@router.get("/vault/files/{file_id}", response_model=VaultFileDetailResponse)
async def get_vault_file(
    file_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return canonical file metadata and every CRE Deal link."""
    from cyrenza.models import VaultFolderRow
    from cyrenza.vault.acl import authorized_vault_file
    from cyrenza.vault.queries import deal_links_for_file

    file_row = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=file_id,
        db=session,
        latest_only=False,
        include_pending=True,
        tenant_role=auth.role,
    )
    if file_row is None or (file_row.status != "ready" and file_row.owner_id != auth.user_id):
        raise HTTPException(404, "File not found")
    shared_read = False
    try:
        await require_workspace_member(file_row.workspace_id, auth, session, min_role="viewer")
    except HTTPException as exc:
        if exc.status_code not in {403, 404}:
            raise
        # The exact file has already passed the composed Deal-share/ACL/wall
        # check. Do not disclose the owner's folder or unrelated Deal links.
        shared_read = True

    folder = (
        await session.get(VaultFolderRow, file_row.folder_id)
        if file_row.folder_id and not shared_read else None
    )
    links = [] if shared_read else await deal_links_for_file(
        session,
        tenant_id=auth.tenant_id,
        workspace_id=file_row.workspace_id,
        file_id=file_row.id,
    )

    return {
        "file_id": file_row.id,
        "filename": file_row.filename,
        "document_type": file_row.document_type,
        "content_type": file_row.content_type,
        "size_bytes": file_row.size_bytes,
        "folder_id": None if shared_read else file_row.folder_id,
        "folder": folder.path if folder else None,
        "workspace_id": file_row.workspace_id,
        "owner_id": file_row.owner_id,
        "status": file_row.status,
        "indexing_status": file_row.indexing_status,
        "indexed_at": file_row.indexed_at,
        "error_message": file_row.indexing_error,
        "security_status": file_row.security_status,
        "processing_issue": _processing_issue(file_row, auth),
        "access_level": file_row.access_level or "workspace",
        "allowed_users": [] if shared_read else file_row.allowed_users or [],
        "version": file_row.version,
        "is_latest": file_row.is_latest,
        "metadata": {} if shared_read else file_row.metadata_ or {},
        "entity_type": None if shared_read else file_row.entity_type,
        "entity_id": None if shared_read else file_row.entity_id,
        "created_at": file_row.created_at,
        "updated_at": file_row.updated_at,
        "deal_links": [
            {
                "deal_document_id": document.id,
                "deal_id": deal.id,
                "deal_name": deal.name,
                "deal_type": deal.deal_type,
                "property_id": property_row.id if property_row else None,
                "property_name": property_row.name if property_row else None,
                "document_kind": document.document_kind,
                "source_party": document.source_party,
                "as_of_date": document.as_of_date,
                "effective_date": document.effective_date,
                "is_primary": document.is_primary,
                "extraction_status": document.extraction_status,
                "review_status": document.review_status,
            }
            for document, deal, property_row in links
        ],
    }


@router.get("/vault/search", response_model=VaultSearchResponse)
async def search_vault(
    workspace_id: str = Query(..., min_length=1, max_length=36),
    q: str = Query(..., min_length=3, max_length=300),
    folder_id: str | None = Query(None, max_length=36),
    document_type: str | None = Query(None, max_length=32),
    deal_id: str | None = Query(None, max_length=36),
    semantic_only: bool = Query(False),
    limit: int = Query(20, ge=1, le=50),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Authenticated hybrid Vault search with source-opening coordinates."""
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    from cyrenza.tools.vault.hybrid_search import hybrid_search

    results = await hybrid_search(
        query=q.strip(),
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        db=session,
        scope_folder_id=folder_id,
        document_type=document_type,
        limit=limit,
        semantic=semantic_only,
        auth=auth,
        entity_type="deal" if deal_id else None,
        entity_id=deal_id,
    )
    serialized = []
    for row in results:
        location = {
            key: row.get(key)
            for key in (
                "chunk_id", "page", "section_path", "sheet_name",
                "cell_range", "bounding_box",
            )
            if row.get(key) is not None
        } or None
        match_type = str(row.get("match_type") or "filename")
        if match_type == "filename":
            why = "Filename or folder matched"
        elif match_type == "semantic":
            why = "Document content matched"
        else:
            why = "Filename and document content matched"
        serialized.append({
            "file_id": row["file_id"],
            "filename": row["filename"],
            "document_type": row.get("document_type") or "other",
            "size_bytes": row.get("size_bytes"),
            "folder_id": row.get("folder_id"),
            "folder_path": row.get("folder_path") or row.get("folder"),
            "match_type": match_type,
            "why_matched": why,
            "snippet": row.get("snippet"),
            "source_location": location,
            "combined_score": float(row.get("combined_score") or 0),
        })
    return {
        "query": q.strip(),
        "count": len(serialized),
        "results": serialized,
        "capabilities": {"can_search": True, "can_open_source": True},
        "provenance": {
            "scope": "deal" if deal_id else "workspace",
            "deal_id": deal_id,
            "search_method": "hybrid",
            "retrieval_state":getattr(results,"retrieval_state","found" if results else "empty"),
            "attention":getattr(results,"detail",None),
        },
    }


@router.get(
    "/vault/files/{file_id}/evidence",
    response_model=VaultEvidenceInspectionResponse,
    include_in_schema=False,
)
async def inspect_vault_evidence(
    file_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Canonical evidence inspection shared by Vault, Deals, Work and Decisions."""
    file_detail = await get_vault_file(file_id, auth=auth, session=session)
    await require_workspace_member(
        file_detail["workspace_id"], auth, session, min_role="viewer",
    )
    from cyrenza.models import (
        DealDecisionPackageRow,
        DealDocumentInterpretationRunRow,
        DealDocumentRelationshipRow,
        DealDocumentRow,
        DealProductionExceptionRow,
        DocumentCandidateFactRow,
        DocumentCandidateFactSourceRow,
        ProfessionalWorkCandidateFactRow,
        ProfessionalWorkCandidateFactSourceRow,
        ProfessionalWorkDocumentInterpretationRunRow,
        ProfessionalWorkDocumentRelationshipRow,
        ProfessionalWorkEvidenceRow,
    )

    documents = list((await session.scalars(select(DealDocumentRow).where(
        DealDocumentRow.tenant_id == auth.tenant_id,
        DealDocumentRow.vault_file_id == file_id,
    ))).all())
    document_ids = [row.id for row in documents]
    runs = list((await session.scalars(select(DealDocumentInterpretationRunRow).where(
        DealDocumentInterpretationRunRow.tenant_id == auth.tenant_id,
        DealDocumentInterpretationRunRow.deal_document_id.in_(document_ids),
    ).order_by(
        DealDocumentInterpretationRunRow.deal_document_id,
        DealDocumentInterpretationRunRow.created_at.desc(),
    ))).all()) if document_ids else []
    latest_runs: dict[str, Any] = {}
    for run in runs:
        latest_runs.setdefault(run.deal_document_id, run)

    candidates = list((await session.scalars(select(DocumentCandidateFactRow).where(
        DocumentCandidateFactRow.tenant_id == auth.tenant_id,
        DocumentCandidateFactRow.deal_document_id.in_(document_ids),
    ).order_by(DocumentCandidateFactRow.canonical_key))).all()) if document_ids else []
    candidate_ids = [row.id for row in candidates]
    source_rows = list((await session.scalars(
        select(DocumentCandidateFactSourceRow).where(
            DocumentCandidateFactSourceRow.tenant_id == auth.tenant_id,
            DocumentCandidateFactSourceRow.candidate_fact_id.in_(candidate_ids),
        ).order_by(DocumentCandidateFactSourceRow.created_at),
    )).all()) if candidate_ids else []
    sources_by_candidate: dict[str, list[dict[str, Any]]] = {}
    for source in source_rows:
        sources_by_candidate.setdefault(source.candidate_fact_id, []).append({
            "deal_document_id": source.deal_document_id,
            "page_number": source.page_number,
            "sheet_name": source.sheet_name,
            "table_name": source.table_name,
            "row_label": source.row_label,
            "column_label": source.column_label,
            "cell_range": source.cell_range,
            "bounding_box": source.bounding_box,
            "source_locator": source.source_locator or {},
            "quoted_text": source.quoted_text,
            "source_hash": source.source_hash,
        })

    work_evidence = list((await session.scalars(
        select(ProfessionalWorkEvidenceRow).where(
            ProfessionalWorkEvidenceRow.tenant_id == auth.tenant_id,
            ProfessionalWorkEvidenceRow.workspace_id == file_detail["workspace_id"],
            ProfessionalWorkEvidenceRow.vault_file_id == file_id,
        ).order_by(ProfessionalWorkEvidenceRow.admitted_at),
    )).all())
    candidate_work_ids = sorted({row.professional_work_id for row in work_evidence})
    canonical_work_rows: list[Any] = []
    from cyrenza.cre.work_authority import (
        WorkAuthorityNotFoundError,
        WorkEvidenceAccessError,
        get_authorized_work,
    )

    async def authorized_work(work_id: str) -> Any | None:
        try:
            work = await get_authorized_work(
                session,
                work_id=work_id,
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                caller_role=auth.role,
            )
        except (WorkAuthorityNotFoundError, WorkEvidenceAccessError):
            return None
        if str(work.workspace_id) != str(file_detail["workspace_id"]):
            return None
        return work

    for work_id in candidate_work_ids:
        work = await authorized_work(work_id)
        if work is not None:
            canonical_work_rows.append(work)
    canonical_work_ids = {str(row.id) for row in canonical_work_rows}
    work_evidence = [
        row for row in work_evidence
        if str(row.professional_work_id) in canonical_work_ids
    ]
    work_evidence_ids = [row.id for row in work_evidence]
    work_runs = list((await session.scalars(
        select(ProfessionalWorkDocumentInterpretationRunRow).where(
            ProfessionalWorkDocumentInterpretationRunRow.work_evidence_id.in_(
                work_evidence_ids,
            ),
        ).order_by(
            ProfessionalWorkDocumentInterpretationRunRow.work_evidence_id,
            ProfessionalWorkDocumentInterpretationRunRow.created_at.desc(),
        )
    )).all()) if work_evidence_ids else []
    latest_work_runs: dict[str, Any] = {}
    for run in work_runs:
        latest_work_runs.setdefault(run.work_evidence_id, run)
    work_candidates = list((await session.scalars(
        select(ProfessionalWorkCandidateFactRow).where(
            ProfessionalWorkCandidateFactRow.work_evidence_id.in_(work_evidence_ids),
        ).order_by(ProfessionalWorkCandidateFactRow.canonical_key)
    )).all()) if work_evidence_ids else []
    work_candidate_ids = [row.id for row in work_candidates]
    work_candidate_source_rows = list((await session.scalars(
        select(ProfessionalWorkCandidateFactSourceRow).where(
            ProfessionalWorkCandidateFactSourceRow.candidate_fact_id.in_(
                work_candidate_ids,
            ),
        ).order_by(ProfessionalWorkCandidateFactSourceRow.created_at)
    )).all()) if work_candidate_ids else []
    work_sources_by_candidate: dict[str, list[dict[str, Any]]] = {}
    for source in work_candidate_source_rows:
        work_sources_by_candidate.setdefault(source.candidate_fact_id, []).append({
            "work_evidence_id": source.work_evidence_id,
            "canonical_node_id": source.canonical_node_id,
            "source_locator": source.source_locator or {},
            "quoted_text": source.quoted_text,
            "source_hash": source.source_hash,
        })

    relationships = list((await session.scalars(select(DealDocumentRelationshipRow).where(
        DealDocumentRelationshipRow.tenant_id == auth.tenant_id,
        or_(
            DealDocumentRelationshipRow.from_document_id.in_(document_ids),
            DealDocumentRelationshipRow.to_document_id.in_(document_ids),
        ),
    ))).all()) if document_ids else []
    work_relationships = list((await session.scalars(
        select(ProfessionalWorkDocumentRelationshipRow).where(
            ProfessionalWorkDocumentRelationshipRow.tenant_id == auth.tenant_id,
            or_(
                ProfessionalWorkDocumentRelationshipRow.from_work_evidence_id.in_(
                    work_evidence_ids,
                ),
                ProfessionalWorkDocumentRelationshipRow.to_work_evidence_id.in_(
                    work_evidence_ids,
                ),
            ),
        )
    )).all()) if work_evidence_ids else []
    packages = list((await session.scalars(select(DealDecisionPackageRow).where(
        DealDecisionPackageRow.tenant_id == auth.tenant_id,
        DealDecisionPackageRow.deal_id.in_({row.deal_id for row in documents}),
    ))).all()) if documents else []
    packages = [
        row for row in packages
        if set(row.supporting_deal_document_ids or []) & set(document_ids)
    ]
    exceptions = list((await session.scalars(select(DealProductionExceptionRow).where(
        DealProductionExceptionRow.tenant_id == auth.tenant_id,
        DealProductionExceptionRow.deal_document_id.in_(document_ids),
        DealProductionExceptionRow.status == "open",
    ))).all()) if document_ids else []

    def fact(row: Any) -> dict[str, Any]:
        return {
            "candidate_fact_id": row.id,
            "deal_id": row.deal_id,
            "deal_document_id": row.deal_document_id,
            "canonical_key": row.canonical_key,
            "scope_type": row.scope_type,
            "scope_id": row.scope_id,
            "value": row.value,
            "display_value": row.display_value,
            "data_type": row.data_type,
            "unit": row.unit,
            "currency": row.currency,
            "effective_date": row.effective_date,
            "period": row.period or {},
            "definition": row.definition,
            "validation_status": row.validation_status,
            "admission_status": row.admission_status,
            "sources": sources_by_candidate.get(row.id, []),
        }

    def work_fact(row: Any) -> dict[str, Any]:
        return {
            "candidate_fact_id": row.id,
            "professional_work_id": row.professional_work_id,
            "work_evidence_id": row.work_evidence_id,
            "canonical_key": row.canonical_key,
            "scope_type": row.scope_type,
            "scope_id": row.scope_id,
            "value": row.value,
            "display_value": row.display_value,
            "data_type": row.data_type,
            "unit": row.unit,
            "currency": row.currency,
            "effective_date": row.effective_date,
            "period": row.period or {},
            "definition": row.definition,
            "validation_status": row.validation_status,
            "admission_status": row.admission_status,
            "sources": work_sources_by_candidate.get(row.id, []),
        }

    unresolved = [fact(row) for row in candidates if row.admission_status not in {"admitted", "rejected"}]
    unresolved.extend(
        work_fact(row)
        for row in work_candidates
        if row.admission_status not in {"admitted", "rejected"}
    )
    unresolved.extend({
        "production_exception_id": row.id,
        "deal_id": row.deal_id,
        "deal_document_id": row.deal_document_id,
        "category": row.category,
        "route": row.route,
        "severity": row.severity,
        "title": row.title,
        "detail": row.detail,
        "expected_actor_user_id": row.assigned_user_id,
    } for row in exceptions)
    versions = await list_file_versions(file_id, auth=auth, session=session)
    return {
        "file": file_detail,
        "processing": {
            "indexing_status": file_detail["indexing_status"],
            "deal_documents": [{
                "deal_document_id": row.id,
                "deal_id": row.deal_id,
                "document_kind": row.document_kind,
                "extraction_status": row.extraction_status,
                "review_status": row.review_status,
                "latest_interpretation": ({
                    "interpretation_run_id": latest_runs[row.id].id,
                    "status": latest_runs[row.id].status,
                    "outcome": latest_runs[row.id].outcome,
                    "error": latest_runs[row.id].error,
                    "completed_at": latest_runs[row.id].completed_at,
                } if row.id in latest_runs else None),
            } for row in documents],
            "professional_work_evidence": [{
                "work_evidence_id": row.id,
                "professional_work_id": row.professional_work_id,
                "vault_file_version": row.vault_file_version,
                "content_hash": row.content_hash,
                "role": row.role,
                "declared_document_kind": row.declared_document_kind,
                "latest_interpretation": ({
                    "interpretation_run_id": latest_work_runs[row.id].id,
                    "status": latest_work_runs[row.id].status,
                    "outcome": latest_work_runs[row.id].outcome,
                    "error": latest_work_runs[row.id].error,
                    "completed_at": latest_work_runs[row.id].completed_at,
                } if row.id in latest_work_runs else None),
            } for row in work_evidence],
        },
        "admitted_facts": [
            *[fact(row) for row in candidates if row.admission_status == "admitted"],
            *[
                work_fact(row)
                for row in work_candidates
                if row.admission_status == "admitted"
            ],
        ],
        "unresolved_evidence": unresolved,
        "document_relationships": [{
            "relationship_id": row.id,
            "deal_id": row.deal_id,
            "from_document_id": row.from_document_id,
            "to_document_id": row.to_document_id,
            "relationship_type": row.relationship_type,
            "status": row.status,
            "effective_date": row.effective_date,
            "rationale": row.rationale,
            "scope": "deal",
        } for row in relationships] + [{
            "relationship_id": row.id,
            "professional_work_id": row.professional_work_id,
            "from_work_evidence_id": row.from_work_evidence_id,
            "to_work_evidence_id": row.to_work_evidence_id,
            "relationship_type": row.relationship_type,
            "status": row.status,
            "effective_date": row.effective_date,
            "rationale": row.rationale,
            "scope": "professional_work",
        } for row in work_relationships],
        "professional_work_uses": _canonical_vault_work_uses(canonical_work_rows),
        "decision_uses": [{
            "decision_package_id": row.id,
            "deal_id": row.deal_id,
            "decision_gate_type": row.decision_gate_type,
            "status": row.status,
        } for row in packages],
        "versions": versions,
        "capabilities": {
            "can_open_source": True,
            "can_download": True,
            "can_manage": auth.role in {"editor", "admin", "owner"},
        },
        "provenance": {
            "canonical_file_id": file_id,
            "deal_document_ids": document_ids,
            "field_source_level": "exact_location",
        },
    }


@router.patch(
    "/vault/files/{file_id}", response_model=VaultFileMutationResponse,
)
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
    from cyrenza.vault.acl import authorized_vault_file

    file_row = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=file_id,
        db=session,
        latest_only=False,
        include_pending=True,
        tenant_role=auth.role,
    )
    if file_row is None:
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

    folder_update_requested = False
    new_folder_id: str | None = file_row.folder_id

    if "folder_id" in body:
        folder_update_requested = True
        target = body["folder_id"]
        if target is None or target == "":
            new_folder_id = None
        elif isinstance(target, str):
            from cyrenza.vault.acl import authorized_vault_folder

            target_folder = await authorized_vault_folder(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                folder_id=target.strip(),
                db=session,
                tenant_role=auth.role,
            )
            if (
                target_folder is None
                or str(target_folder.workspace_id) != str(file_row.workspace_id)
            ):
                raise HTTPException(404, "Folder not found")
            new_folder_id = target.strip()
        else:
            raise HTTPException(400, "'folder_id' must be a string or null")
    elif "folder" in body:
        folder_update_requested = True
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
                # Try as an authorized folder id first; fall back to an
                # authorized path lookup. A known path is not access.
                from cyrenza.vault.acl import (
                    authorized_vault_folder,
                    authorized_vault_folders,
                )
                folder_row = await authorized_vault_folder(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    folder_id=stripped,
                    db=session,
                    tenant_role=auth.role,
                )
                if (
                    folder_row is not None
                    and str(folder_row.workspace_id) == str(file_row.workspace_id)
                ):
                    new_folder_id = stripped
                else:
                    rows = [
                        row for row in await authorized_vault_folders(
                            tenant_id=auth.tenant_id,
                            workspace_id=file_row.workspace_id,
                            user_id=auth.user_id,
                            db=session,
                            tenant_role=auth.role,
                        )
                        if row.path == stripped.strip("/")
                    ]
                    if not rows:
                        raise HTTPException(
                            404,
                            f"Folder {stripped!r} not found in this workspace",
                        )
                    new_folder_id = rows[0].id
        else:
            raise HTTPException(400, "'folder' must be a string or null")

    changed = False
    if folder_update_requested:
        if file_row.folder_id != new_folder_id:
            file_row.folder_id = new_folder_id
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


@router.put(
    "/vault/files/{file_id}/access", response_model=VaultFileAccessResponse,
)
async def update_file_access(
    file_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Set access control on a file. Owner or admin only."""
    from cyrenza.vault.acl import authorized_vault_file
    body = await request.json()

    file_row = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=file_id,
        db=session,
        latest_only=False,
        include_pending=True,
        tenant_role=auth.role,
    )
    if file_row is None:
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
        "allowed_users": file_row.allowed_users or [],
    }


@router.get("/vault/files", response_model=VaultFileListResponse)
async def list_vault_files(
    workspace_id: str = Query(...),
    folder_id: str | None = Query(None),
    search: str | None = Query(None, min_length=2, max_length=200),
    view: Literal[
        "recently_added", "needs_attention", "needs_review", "unassigned",
    ] | None = Query(None),
    deal_id: str | None = Query(None),
    property_id: str | None = Query(None),
    document_kind: str | None = Query(None, max_length=48),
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
    from sqlalchemy import String, cast, exists, or_

    from cyrenza.models import DealDocumentRow, DealRow, PropertyRow, VaultFileRow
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
    # Owners must be able to see and recover their own failed uploads. Only
    # metadata is exposed here; content/retrieval still require a clean file.
    stmt = stmt.where(or_(VaultFileRow.status == "ready", VaultFileRow.owner_id == auth.user_id))

    # Canonical file ACL plus scalar and relationship-aware ethical walls.
    # Applying this before pagination prevents hidden rows from consuming a
    # page slot or leaking through Deal metadata below.
    from cyrenza.vault.acl import apply_vault_acl_with_walls
    stmt, visible_row = await apply_vault_acl_with_walls(stmt, auth, session, include_pending=True)

    # Access control filter (tenant admins/owners bypass file ACL, never walls).
    is_privileged = auth.role in ("admin", "owner")

    deal_document_exists = select(DealDocumentRow.id).where(
        DealDocumentRow.tenant_id == auth.tenant_id,
        DealDocumentRow.workspace_id == workspace_id,
        DealDocumentRow.vault_file_id == VaultFileRow.id,
    )
    if view in {"needs_attention", "needs_review"}:
        stmt = stmt.where(or_(
            VaultFileRow.indexing_status.in_({"failed", "unsupported"}),
            exists(deal_document_exists.where(or_(
                DealDocumentRow.review_status.in_({"unreviewed", "needs_review", "rejected"}),
                DealDocumentRow.extraction_status.in_({"pending", "processing", "failed"}),
            ))),
        ))
    elif view == "unassigned":
        stmt = stmt.where(
            ~exists(deal_document_exists),
            VaultFileRow.entity_type.is_(None),
        )

    if deal_id:
        stmt = stmt.where(exists(deal_document_exists.where(
            DealDocumentRow.deal_id == deal_id,
        )))
    if document_kind:
        stmt = stmt.where(exists(deal_document_exists.where(
            DealDocumentRow.document_kind == document_kind,
        )))
    if property_id:
        property_link = (
            select(DealDocumentRow.id)
            .join(DealRow, DealRow.id == DealDocumentRow.deal_id)
            .where(
                DealDocumentRow.tenant_id == auth.tenant_id,
                DealDocumentRow.workspace_id == workspace_id,
                DealDocumentRow.vault_file_id == VaultFileRow.id,
                DealRow.property_id == property_id,
            )
        )
        stmt = stmt.where(exists(property_link))

    if search:
        pattern = f"%{search.strip()}%"
        linked_search = (
            select(DealDocumentRow.id)
            .join(DealRow, DealRow.id == DealDocumentRow.deal_id)
            .outerjoin(PropertyRow, PropertyRow.id == DealRow.property_id)
            .where(
                DealDocumentRow.tenant_id == auth.tenant_id,
                DealDocumentRow.workspace_id == workspace_id,
                DealDocumentRow.vault_file_id == VaultFileRow.id,
                or_(
                    DealDocumentRow.document_kind.ilike(pattern),
                    DealDocumentRow.source_party.ilike(pattern),
                    DealRow.name.ilike(pattern),
                    PropertyRow.name.ilike(pattern),
                ),
            )
        )
        stmt = stmt.where(or_(
            VaultFileRow.filename.ilike(pattern),
            cast(VaultFileRow.metadata_, String).ilike(pattern),
            exists(linked_search),
        ))

    # Browse requests stay inside one folder. Search, smart views, and CRE
    # filters intentionally span the workspace without moving canonical files.
    global_scope = bool(search or view or deal_id or property_id or document_kind)
    if not global_scope:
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
        except (ValueError, UnicodeDecodeError) as exc:
            raise HTTPException(422, "Invalid Vault cursor") from exc

    order = (VaultFileRow.created_at.desc(), VaultFileRow.id.desc())
    if is_privileged:
        rows = list((await session.scalars(
            stmt.order_by(*order).limit(limit + 1)
        )).all())
    else:
        # ``allowed_users`` is stored as JSON because SQLite powers the
        # hermetic suite while PostgreSQL powers production. JSON membership
        # has different SQL semantics across those dialects, so the final
        # restricted-file check stays in Python. Scan by keyset until we have
        # one full *visible* page: limiting before the ACL check can otherwise
        # return an empty page when inaccessible restricted rows sort ahead of
        # files the caller may see.
        rows = []
        scan_stmt = stmt
        scan_limit = min(max((limit * 2) + 1, 50), 500)
        while len(rows) <= limit:
            batch = list((await session.scalars(
                scan_stmt.order_by(*order).limit(scan_limit)
            )).all())
            if not batch:
                break
            for file_row in batch:
                if not visible_row(file_row):
                    continue
                rows.append(file_row)
                if len(rows) > limit:
                    break
            if len(rows) > limit or len(batch) < scan_limit:
                break
            last_scanned = batch[-1]
            scan_stmt = scan_stmt.where(
                (VaultFileRow.created_at < last_scanned.created_at)
                | (
                    (VaultFileRow.created_at == last_scanned.created_at)
                    & (VaultFileRow.id < last_scanned.id)
                )
            )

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
    from cyrenza.vault.queries import folder_paths_for_ids

    folder_paths = await folder_paths_for_ids(session, folder_id_set)

    deal_links_by_file: dict[str, list[VaultDealLinkInfo]] = {}
    page_file_ids = [file_row.id for file_row in page_rows]
    if page_file_ids:
        from cyrenza.vault.queries import deal_links_for_files

        link_rows = await deal_links_for_files(
            session,
            tenant_id=auth.tenant_id,
            workspace_id=workspace_id,
            file_ids=page_file_ids,
        )
        for document, deal, property_row in link_rows:
            deal_links_by_file.setdefault(document.vault_file_id, []).append(VaultDealLinkInfo(
                deal_document_id=document.id,
                deal_id=deal.id,
                deal_name=deal.name,
                deal_type=deal.deal_type,
                property_id=property_row.id if property_row else None,
                property_name=property_row.name if property_row else None,
                document_kind=document.document_kind,
                source_party=document.source_party,
                as_of_date=document.as_of_date,
                effective_date=document.effective_date,
                is_primary=document.is_primary,
                extraction_status=document.extraction_status,
                review_status=document.review_status,
            ))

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
            security_status=f.security_status,
            security_scanned_at=f.security_scanned_at,
            indexed_at=getattr(f, "indexed_at", None),
            error_message=getattr(f, "indexing_error", None),
            processing_issue=_processing_issue(f, auth),
            access_level=f.access_level or "workspace",
            allowed_users=f.allowed_users or [],
            metadata=f.metadata_ or {},
            entity_type=f.entity_type,
            entity_id=f.entity_id,
            deal_links=deal_links_by_file.get(f.id, []),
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


async def _close_multipart_uploads(request: Request):
    """Close every Starlette UploadFile after an upload request completes."""
    try:
        yield
    finally:
        await request.close()


@router.post("/vault/upload", response_model=VaultUploadResponse)
async def upload_vault_file(
    request: Request,
    workspace_id: str = Query(...),
    collection_id: str | None = Query(None, min_length=1, max_length=36),
    _close_uploads=Depends(_close_multipart_uploads),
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
    from cyrenza.vault.storage import stage_upload, store_staged_file
    if await is_purge_in_progress(
        session, auth.user_id, tenant_id=auth.tenant_id,
    ):
        raise HTTPException(
            status_code=423,
            detail="Account data purge in progress; uploads are temporarily blocked.",
            headers={"Retry-After": "60"},
        )

    await check_storage_quota(auth.tenant_id, session)
    await require_workspace_member(workspace_id, auth, session, min_role="editor")

    collection = None
    if collection_id:
        from cyrenza.collections import require_collection

        collection = await require_collection(collection_id, auth=auth, session=session,
            workspace_id=workspace_id, min_role="editor")

    form = await request.form(max_files=1,max_fields=20,max_part_size=1024*1024)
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
        from cyrenza.security.deal_access import require_deal_access
        try:
            await require_deal_access(
                deal_id=deal_id,
                auth=auth,
                session=session,
                min_role="editor",
                allow_archived=False,
                expected_workspace_id=workspace_id,
            )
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
    raw_folder_id = (
        request.query_params.get("folder_id")
        or form.get("folder_id")
        or form.get("folderId")
    )
    folder_id = str(raw_folder_id) if raw_folder_id is not None else None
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

    staged = await stage_upload(upload)
    size_bytes = staged.size_bytes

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
        await staged.cleanup()
        raise HTTPException(
            status_code=429,
            detail=e.to_response(),
            headers={"Retry-After": str(e.retry_after_seconds())},
        ) from e

    # PR-C: per-user concurrency semaphore. Returns 429 with
    # Retry-After=5 if at the limit.
    sem = _get_upload_semaphore(auth.tenant_id, auth.user_id)
    if not await _try_acquire_with_timeout(sem, timeout=0.05):
        # Refund the byte budget — we never made it to storage.
        if grant is not None:
            await bb.refund_reservation(ledger_id=grant.ledger_id, db=session)
        await staged.cleanup()
        raise HTTPException(
            status_code=429,
            detail=(
                f"Too many concurrent uploads "
                f"(limit {get_settings().vault_concurrent_uploads_per_user})"
            ),
            headers={"Retry-After": "5"},
        )

    try:
        try:
            file_info = await store_staged_file(
                staged=staged,
                tenant_id=auth.tenant_id,
                workspace_id=workspace_id,
                user_id=auth.user_id,
                folder_id=folder_id,
                db=session,
                **({"collection_id": collection.id} if collection is not None else {}),
            )
        # rationale: router-level guard; typed StorageError surfaces to the client as 5xx
        except Exception:
            # The object was not durably persisted, so the reservation can be
            # returned. The outer finally still releases the concurrency slot.
            if grant is not None:
                await bb.refund_reservation(
                    ledger_id=grant.ledger_id,
                    db=session,
                )
            raise

        # The recovery row is the first durable post-storage action. Any later
        # budget, Deal-link, audit or task-dispatch failure can then be
        # reclaimed by the ingestion scheduler instead of stranding a clean
        # object in quarantine with no retry handle.
        from cyrenza.vault.storage import ensure_upload_ingestion
        pending = await ensure_upload_ingestion(session, file_info.file_id)
        session.add(pending)
        await session.commit()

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
                linked_by_tenant_role=auth.role,
                source_party=deal_source_party,
                as_of_date=deal_as_of_date,
                effective_date=deal_effective_date,
                is_primary=deal_is_primary,
                allow_quarantined=True,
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
        await session.commit()

        from cyrenza.observability.task_manager import spawn as _spawn_task
        from cyrenza.vault.ingestion_task import ingest_vault_file
        _spawn_task(
            "vault_ingest_file",
            ingest_vault_file(pending_id=pending.id),
        )
        logger.info(
            "vault_upload_completed",
            file_id=file_info.file_id,
            folder_id=folder_id,
            size_bytes=file_info.size_bytes,
            tenant_id=auth.tenant_id,
        )
        return file_info
    finally:
        sem.release()
        await staged.cleanup()


@router.post("/vault/upload/folder", response_model=VaultFolderImportResponse)
async def upload_vault_folder(
    request: Request,
    workspace_id: str = Query(...),
    root_folder_id: str | None = Query(None),
    collection_id: str | None = Query(None, min_length=1, max_length=36),
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=160),
    _close_uploads=Depends(_close_multipart_uploads),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Durably import a nested local folder without flattening its files.

    The ordered JSON ``manifest`` form field owns relative paths. Repeating the
    same request with the same Idempotency-Key returns the existing completed
    import or retries only failed items. A key cannot be reused with a changed
    manifest or destination.
    """

    import uuid

    from cyrenza.security.purge_lock import is_purge_in_progress
    from cyrenza.vault import byte_budget as bb
    from cyrenza.vault.folder_imports import (
        get_or_create_folder_import,
        parse_folder_manifest,
        refresh_import_status,
        resolve_import_destination,
        serialize_folder_import,
    )
    from cyrenza.vault.storage import stage_upload, store_staged_file

    if await is_purge_in_progress(session, auth.user_id, tenant_id=auth.tenant_id):
        raise HTTPException(
            status_code=423,
            detail="Account data purge in progress; uploads are temporarily blocked.",
            headers={"Retry-After": "60"},
        )
    await check_storage_quota(auth.tenant_id, session)
    await require_workspace_member(workspace_id, auth, session, min_role="editor")

    if collection_id:
        from cyrenza.collections import require_collection

        await require_collection(collection_id, auth=auth, session=session,
                                 workspace_id=workspace_id, min_role="editor")

    bulk_cap = await _effective_bulk_max(auth.tenant_id,session)
    form = await request.form(max_files=bulk_cap,max_fields=4,max_part_size=1024*1024)
    files = [
        value for _key, value in form.multi_items()
        if hasattr(value, "filename") and value.filename
    ]
    if not files:
        raise HTTPException(400, "No files provided")
    bulk_cap = await _effective_bulk_max(auth.tenant_id, session)
    entries, source_label, manifest_hash = parse_folder_manifest(
        form.get("manifest"),
        upload_filenames=[str(upload.filename) for upload in files],
        max_files=bulk_cap,
    )
    if collection_id:
        import hashlib

        # The same key cannot redirect a previously admitted import to another
        # Collection. Existing unbound import identities remain unchanged.
        manifest_hash = hashlib.sha256(f"{manifest_hash}:{collection_id}".encode()).hexdigest()
    import_row, items, _created = await get_or_create_folder_import(
        session,
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        root_folder_id=root_folder_id,
        user_id=auth.user_id,
        idempotency_key=idempotency_key.strip(),
        manifest_hash=manifest_hash,
        source_label=source_label,
        entries=entries,
    )
    if import_row.status == "completed":
        return serialize_folder_import(import_row, items)

    item_by_path = {item.relative_path: item for item in items}
    staged_payloads: list[tuple[Any, Any, Any, dict[str, Any]]] = []
    for upload, entry in zip(files, entries, strict=True):
        item = item_by_path[entry["relative_path"]]
        if item.status == "uploaded":
            continue
        try:
            staged = await stage_upload(upload)
            item.status = "pending"
            item.content_hash = staged.content_hash
            item.size_bytes = staged.size_bytes
            item.error = None
            staged_payloads.append((upload, staged, item, entry))
        # rationale: one malformed upload must become a durable per-item failure without aborting the folder manifest
        except Exception as exc:
            item.status = "failed"
            item.error = str(getattr(exc, "detail", exc))[:2000]
    await session.commit()

    if not staged_payloads:
        await refresh_import_status(session, import_row)
        items = list((await session.scalars(
            select(VaultFolderImportItemRow)
            .where(VaultFolderImportItemRow.import_id == import_row.id)
            .order_by(VaultFolderImportItemRow.position)
        )).all())
        return serialize_folder_import(import_row, items)

    total_bytes = sum(staged.size_bytes for _, staged, _, _ in staged_payloads)
    try:
        grant = await bb.check_and_reserve(
            user_id=auth.user_id,
            tenant_id=auth.tenant_id,
            bytes_needed=total_bytes,
            db=session,
        )
    except bb.ByteBudgetExceeded as exc:
        for _, staged, _, _ in staged_payloads:
            await staged.cleanup()
        raise HTTPException(
            status_code=429,
            detail=exc.to_response(),
            headers={"Retry-After": str(exc.retry_after_seconds())},
        ) from exc

    sem = _get_upload_semaphore(auth.tenant_id, auth.user_id)
    if not await _try_acquire_with_timeout(sem, timeout=0.05):
        await bb.refund_reservation(ledger_id=grant.ledger_id, db=session)
        for _, staged, _, _ in staged_payloads:
            await staged.cleanup()
        raise HTTPException(429, "Too many concurrent uploads", headers={"Retry-After": "5"})

    import_row.status = "processing"
    import_row.started_at = import_row.started_at or datetime.now(UTC)
    await session.commit()
    pending_ids: list[str] = []
    persisted_file_ids: list[str] = []
    bytes_used = 0
    import_id = import_row.id
    staged_item_ids = [item.id for _, _, item, _ in staged_payloads]
    try:
        for item_id, (_upload, staged, _item, entry) in zip(staged_item_ids,staged_payloads,strict=True):
            try:
                item = await session.get(VaultFolderImportItemRow,item_id)
                if item is None:
                    raise HTTPException(409,"Import item is no longer available")
                destination_id = await resolve_import_destination(
                    session,
                    tenant_id=auth.tenant_id,
                    workspace_id=workspace_id,
                    owner_id=auth.user_id,
                    root_folder_id=root_folder_id,
                    directory_parts=entry["directory_parts"],
                )
                file_info = await store_staged_file(
                    staged=staged,
                    tenant_id=auth.tenant_id,
                    workspace_id=workspace_id,
                    user_id=auth.user_id,
                    folder_id=destination_id,
                    db=session,
                    reservation_id=str(uuid.uuid5(uuid.NAMESPACE_URL,f"cyrenza-folder-import:{item.id}")),
                    **({"collection_id": collection_id} if collection_id else {}),
                )
                from cyrenza.vault.storage import ensure_upload_ingestion
                pending = await ensure_upload_ingestion(session, file_info.file_id)
                session.add(pending)
                await session.flush()
                item.status = "uploaded"
                item.folder_id = destination_id
                item.vault_file_id = file_info.file_id
                item.pending_ingestion_id = pending.id
                item.error = None
                await session.commit()
                pending_ids.append(pending.id)
                persisted_file_ids.append(file_info.file_id)
                bytes_used += file_info.size_bytes
            # rationale: storage and provider failures are isolated per manifest item and persisted for explicit retry
            except Exception as exc:
                await session.rollback()
                item = await session.get(VaultFolderImportItemRow, item_id)
                if item is not None:
                    item.status = "failed"
                    item.error = str(getattr(exc, "detail", exc))[:2000]
                    await session.commit()
    finally:
        sem.release()
        for _, staged, _, _ in staged_payloads:
            await staged.cleanup()

    if bytes_used:
        await bb.commit_reservation(
            ledger_id=grant.ledger_id,
            file_id=persisted_file_ids[0],
            actual_bytes=bytes_used,
            db=session,
        )
    else:
        await bb.refund_reservation(ledger_id=grant.ledger_id, db=session)

    import_row = await session.get(VaultFolderImportRow, import_id)
    await refresh_import_status(session, import_row)
    from cyrenza.observability.task_manager import spawn as _spawn_task
    from cyrenza.vault.ingestion_task import ingest_vault_file
    for pending_id in pending_ids:
        _spawn_task("vault_folder_import_ingest", ingest_vault_file(pending_id=pending_id))

    items = list((await session.scalars(
        select(VaultFolderImportItemRow)
        .where(VaultFolderImportItemRow.import_id == import_row.id)
        .order_by(VaultFolderImportItemRow.position)
    )).all())
    logger.info(
        "vault_folder_import_completed",
        import_id=import_row.id,
        uploaded=import_row.uploaded_files,
        failed=import_row.failed_files,
        tenant_id=auth.tenant_id,
    )
    return serialize_folder_import(import_row, items)


@router.get(
    "/vault/upload/folder/{import_id}", response_model=VaultFolderImportResponse,
)
async def get_vault_folder_import(
    import_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.vault.folder_imports import serialize_folder_import

    import_row = await session.get(VaultFolderImportRow, import_id)
    if import_row is None or import_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Folder import not found")
    await require_workspace_member(
        import_row.workspace_id, auth, session, min_role="viewer",
    )
    items = list((await session.scalars(
        select(VaultFolderImportItemRow)
        .where(VaultFolderImportItemRow.import_id == import_row.id)
        .order_by(VaultFolderImportItemRow.position)
    )).all())
    return serialize_folder_import(import_row, items)


@router.post("/vault/upload/bulk", response_model=VaultBulkUploadResponse)
async def bulk_upload_vault_files(
    request: Request,
    workspace_id: str = Query(...),
    collection_id: str | None = Query(None, min_length=1, max_length=36),
    _close_uploads=Depends(_close_multipart_uploads),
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
    from cyrenza.vault.storage import stage_upload, store_staged_file
    if await is_purge_in_progress(
        session, auth.user_id, tenant_id=auth.tenant_id,
    ):
        raise HTTPException(
            status_code=423,
            detail="Account data purge in progress; uploads are temporarily blocked.",
            headers={"Retry-After": "60"},
        )

    await check_storage_quota(auth.tenant_id, session)
    await require_workspace_member(workspace_id, auth, session, min_role="editor")
    if collection_id:
        from cyrenza.collections import require_collection

        await require_collection(collection_id, auth=auth, session=session,
                                 workspace_id=workspace_id, min_role="editor")

    bulk_cap = await _effective_bulk_max(auth.tenant_id,session)
    form = await request.form(max_files=bulk_cap,max_fields=8,max_part_size=1024*1024)

    # folder_id resolution (same precedence as single-upload).
    raw_folder_id = (
        request.query_params.get("folder_id")
        or form.get("folder_id")
        or form.get("folderId")
    )
    folder_id = str(raw_folder_id) if raw_folder_id is not None else None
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
    for _key, value in form.multi_items():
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

    # Stage each upload to bounded disk storage. The batch can be large,
    # but API-worker memory remains bounded by one stream chunk.
    file_payloads: list[tuple[Any, Any]] = []
    total_bytes = 0
    try:
        for upload in files:
            staged = await stage_upload(upload)
            file_payloads.append((upload, staged))
            total_bytes += staged.size_bytes
    except BaseException:
        for _, staged in file_payloads:
            await staged.cleanup()
        raise

    grant = None
    try:
        grant = await bb.check_and_reserve(
            user_id=auth.user_id,
            tenant_id=auth.tenant_id,
            bytes_needed=total_bytes,
            db=session,
        )
    except bb.ByteBudgetExceeded as e:
        for _, staged in file_payloads:
            await staged.cleanup()
        raise HTTPException(
            status_code=429,
            detail=e.to_response(),
            headers={"Retry-After": str(e.retry_after_seconds())},
        ) from e

    sem = _get_upload_semaphore(auth.tenant_id, auth.user_id)
    if not await _try_acquire_with_timeout(sem, timeout=0.05):
        if grant is not None:
            await bb.refund_reservation(ledger_id=grant.ledger_id, db=session)
        for _, staged in file_payloads:
            await staged.cleanup()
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
        for upload, staged in file_payloads:
            try:
                file_info = await store_staged_file(
                    staged=staged,
                    tenant_id=auth.tenant_id,
                    workspace_id=workspace_id,
                    user_id=auth.user_id,
                    folder_id=folder_id,
                    db=session,
                    **({"collection_id": collection_id} if collection_id else {}),
                )

                from cyrenza.vault.storage import ensure_upload_ingestion
                pending = await ensure_upload_ingestion(session, file_info.file_id)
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
        for _, staged in file_payloads:
            await staged.cleanup()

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


@router.get(
    "/vault/files/{file_id}/signed-url", response_model=VaultSignedURLResponse,
)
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
    from cyrenza.vault.acl import authorized_vault_file
    from cyrenza.vault.signed_urls import issue_signed_url_token

    file_row = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=file_id,
        db=session,
        latest_only=False,
        tenant_role=auth.role,
    )
    if file_row is None:
        raise HTTPException(404, "File not found")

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
    from cyrenza.vault.acl import authorized_vault_file

    file_row = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=file_id,
        db=session,
        latest_only=False,
        tenant_role=auth.role,
    )
    if file_row is None:
        raise HTTPException(404, "File not found")

    # Tranche 7: when ``signed`` is present, verify it as a short-lived
    # JWT bound to the current user. Membership, ACL and walls were already
    # re-evaluated above, so revoking access also revokes an outstanding URL.
    # An invalid token triggers a 401.
    if signed:
        from cyrenza.vault.signed_urls import (
            SignedUrlError,
            verify_signed_url_token,
        )
        try:
            verify_signed_url_token(
                signed, expected_tenant_id=auth.tenant_id,
                expected_file_id=file_id,
                expected_user_id=auth.user_id,
            )
        except SignedUrlError as e:
            raise HTTPException(401, f"Signed URL rejected: {e}") from e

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
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "csv": "text/csv",
        "txt": "text/plain",
        "markdown": "text/markdown",
        "html": "text/html",
        "json": "application/json",
        "eml": "message/rfc822",
        "image": "application/octet-stream",
    }
    content_type = (
        file_row.content_type
        or mime_types_fallback.get(file_row.document_type, "application/octet-stream")
    )

    # Phase 7 B1+M4: sanitise filename for Content-Disposition + add
    # defence-in-depth CSP / nosniff / frame-options headers so an
    # inline-served file can't execute scripts or be framed off-origin.
    from cyrenza.vault.safename import (
        UnsafeFilenameError,
        content_disposition,
        sanitize_filename,
    )
    try:
        safe_name = sanitize_filename(file_row.filename)
    except UnsafeFilenameError:
        safe_name = f"file-{file_row.id}"

    def _headers(length: int | None = None) -> dict[str, str]:
        h = {
            "Content-Disposition": content_disposition("attachment", safe_name),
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
