"""Durable relative-path manifests for Vault folder imports."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    VaultFolderImportItemRow,
    VaultFolderImportRow,
    VaultFolderRow,
)
from cyrenza.vault.folders import MAX_FOLDER_DEPTH, create_folder, get_folder_or_404

MAX_IMPORT_PATH_LENGTH = 2000


def parse_folder_manifest(
    raw: Any,
    *,
    upload_filenames: list[str],
    max_files: int,
) -> tuple[list[dict[str, Any]], str | None, str]:
    """Validate and canonically hash a client folder manifest."""

    try:
        value = json.loads(str(raw or ""))
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, "manifest must be valid JSON") from exc
    if not isinstance(value, dict) or not isinstance(value.get("files"), list):
        raise HTTPException(400, "manifest.files must be an ordered array")
    raw_files = value["files"]
    if not raw_files or len(raw_files) != len(upload_filenames):
        raise HTTPException(400, "manifest.files must describe every uploaded file once")
    if len(raw_files) > max_files:
        raise HTTPException(400, f"Too many files ({len(raw_files)}). Maximum {max_files} per import.")

    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for position, (raw_entry, upload_filename) in enumerate(zip(raw_files, upload_filenames, strict=True)):
        if not isinstance(raw_entry, dict):
            raise HTTPException(400, f"manifest.files[{position}] must be an object")
        relative_path = _normalize_relative_path(raw_entry.get("relative_path"), position)
        key = relative_path.casefold()
        if key in seen:
            raise HTTPException(400, f"Duplicate relative path: {relative_path}")
        seen.add(key)
        expected_name = PurePosixPath(relative_path).name
        received_name = PurePosixPath(str(upload_filename or "").replace("\\", "/")).name
        if expected_name != received_name:
            raise HTTPException(
                400,
                f"manifest path {relative_path!r} does not match uploaded file {received_name!r}",
            )
        entries.append({
            "relative_path": relative_path,
            "filename": expected_name,
            "position": position,
            "directory_parts": list(PurePosixPath(relative_path).parts[:-1]),
        })

    source_label = str(value.get("source_label") or "").strip()[:500] or None
    canonical = {
        "version": 1,
        "source_label": source_label,
        "files": [entry["relative_path"] for entry in entries],
    }
    manifest_hash = hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode(),
    ).hexdigest()
    return entries, source_label, manifest_hash


async def get_or_create_folder_import(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    root_folder_id: str | None,
    user_id: str,
    idempotency_key: str,
    manifest_hash: str,
    source_label: str | None,
    entries: list[dict[str, Any]],
) -> tuple[VaultFolderImportRow, list[VaultFolderImportItemRow], bool]:
    """Return the durable import for an idempotency key or create it."""

    existing = await session.scalar(select(VaultFolderImportRow).where(
        VaultFolderImportRow.tenant_id == tenant_id,
        VaultFolderImportRow.workspace_id == workspace_id,
        VaultFolderImportRow.created_by_user_id == user_id,
        VaultFolderImportRow.idempotency_key == idempotency_key,
    ))
    if existing:
        if existing.manifest_hash != manifest_hash or existing.root_folder_id != root_folder_id:
            raise HTTPException(
                409,
                "Idempotency-Key was already used with a different folder manifest or destination",
            )
        items = list((await session.scalars(
            select(VaultFolderImportItemRow)
            .where(VaultFolderImportItemRow.import_id == existing.id)
            .order_by(VaultFolderImportItemRow.position)
        )).all())
        return existing, items, False

    if root_folder_id:
        await get_folder_or_404(root_folder_id, tenant_id, workspace_id, session)
    row = VaultFolderImportRow(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        root_folder_id=root_folder_id,
        idempotency_key=idempotency_key,
        manifest_hash=manifest_hash,
        source_label=source_label,
        status="pending",
        total_files=len(entries),
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    items = [VaultFolderImportItemRow(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        import_id=row.id,
        relative_path=entry["relative_path"],
        filename=entry["filename"],
        position=entry["position"],
        status="pending",
    ) for entry in entries]
    session.add_all(items)
    await session.commit()
    return row, items, True


async def resolve_import_destination(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    owner_id: str,
    root_folder_id: str | None,
    directory_parts: list[str],
) -> str | None:
    """Resolve or create a nested directory chain below the chosen root."""

    if len(directory_parts) >= MAX_FOLDER_DEPTH:
        raise HTTPException(400, f"Folder depth exceeds maximum allowed ({MAX_FOLDER_DEPTH})")
    parent_id = root_folder_id
    for name in directory_parts:
        existing = await session.scalar(select(VaultFolderRow).where(
            VaultFolderRow.tenant_id == tenant_id,
            VaultFolderRow.workspace_id == workspace_id,
            VaultFolderRow.parent_id == parent_id,
            func.lower(VaultFolderRow.name) == name.lower(),
            VaultFolderRow.deleted_at.is_(None),
        ))
        if existing is None:
            existing = await create_folder(
                name=name,
                workspace_id=workspace_id,
                tenant_id=tenant_id,
                owner_id=owner_id,
                parent_id=parent_id,
                db=session,
            )
        parent_id = existing.id
    return parent_id


async def refresh_import_status(
    session: AsyncSession,
    import_row: VaultFolderImportRow,
) -> None:
    items = list((await session.scalars(select(VaultFolderImportItemRow).where(
        VaultFolderImportItemRow.import_id == import_row.id,
    ))).all())
    uploaded = sum(1 for item in items if item.status == "uploaded")
    failed = sum(1 for item in items if item.status == "failed")
    import_row.uploaded_files = uploaded
    import_row.failed_files = failed
    if uploaded == import_row.total_files:
        import_row.status = "completed"
        import_row.completed_at = datetime.now(UTC)
        import_row.error = None
    elif failed:
        import_row.status = "partial" if uploaded else "failed"
        import_row.completed_at = datetime.now(UTC)
        import_row.error = f"{failed} of {import_row.total_files} files failed"
    else:
        import_row.status = "processing"
        import_row.completed_at = None
    await session.commit()


def serialize_folder_import(
    import_row: VaultFolderImportRow,
    items: list[VaultFolderImportItemRow],
) -> dict[str, Any]:
    return {
        "import_id": import_row.id,
        "workspace_id": import_row.workspace_id,
        "root_folder_id": import_row.root_folder_id,
        "status": import_row.status,
        "total_files": import_row.total_files,
        "uploaded_files": import_row.uploaded_files,
        "failed_files": import_row.failed_files,
        "can_retry": import_row.status in {"partial", "failed"},
        "created_at": import_row.created_at,
        "completed_at": import_row.completed_at,
        "items": [{
            "item_id": item.id,
            "relative_path": item.relative_path,
            "filename": item.filename,
            "status": item.status,
            "size_bytes": item.size_bytes,
            "folder_id": item.folder_id,
            "vault_file_id": item.vault_file_id,
            "pending_ingestion_id": item.pending_ingestion_id,
            "error": item.error,
        } for item in sorted(items, key=lambda entry: entry.position)],
    }


def _normalize_relative_path(value: Any, position: int) -> str:
    raw = str(value or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or len(raw) > MAX_IMPORT_PATH_LENGTH:
        raise HTTPException(400, f"Invalid relative path at manifest.files[{position}]")
    parts = raw.split("/")
    if any(not part or part in {".", ".."} for part in parts):
        raise HTTPException(400, f"Unsafe relative path at manifest.files[{position}]")
    if any(any(ord(char) < 32 for char in part) for part in parts):
        raise HTTPException(400, f"Invalid control character at manifest.files[{position}]")
    if len(parts) - 1 >= MAX_FOLDER_DEPTH:
        raise HTTPException(400, f"Folder depth exceeds maximum allowed ({MAX_FOLDER_DEPTH})")
    return "/".join(parts)


__all__ = [
    "get_or_create_folder_import",
    "parse_folder_manifest",
    "refresh_import_status",
    "resolve_import_destination",
    "serialize_folder_import",
]
