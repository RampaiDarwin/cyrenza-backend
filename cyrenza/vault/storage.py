"""
Vault file storage — GCS, S3, or local filesystem.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings
from cyrenza.models import VaultFileRow
from cyrenza.vault.models import FileUploadResult

logger = structlog.get_logger(__name__)

# File type detection
EXTENSION_TO_TYPE = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "doc",
    ".pptx": "pptx",
    ".xlsx": "xlsx",
    ".xls": "xls",
    ".csv": "csv",
    ".txt": "txt",
    ".md": "markdown",
    ".markdown": "markdown",
    ".html": "html",
    ".htm": "html",
    ".json": "json",
    ".eml": "eml",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".gif": "image",
    ".webp": "image",
}

_QUARANTINE_PREFIX = "quarantine/"
_TRUSTED_PREFIX = "trusted/"


@dataclass(frozen=True)
class StagedUpload:
    """An untrusted upload staged on disk with bounded process memory."""

    filename: str
    path: Path
    size_bytes: int
    content_hash: str
    content_head: bytes
    content_type: str | None = None

    async def cleanup(self) -> None:
        try:
            await asyncio.to_thread(self.path.unlink)
        except FileNotFoundError:
            pass


async def stage_upload(file: Any) -> StagedUpload:
    """Stream an UploadFile into a private temporary file.

    Size enforcement and hashing happen incrementally. The complete payload is
    never materialised in the API worker's memory.
    """
    from fastapi import HTTPException

    from cyrenza.vault.safename import UnsafeFilenameError, sanitize_filename

    settings = get_settings()
    try:
        filename = sanitize_filename(file.filename or "untitled")
    except UnsafeFilenameError as exc:
        raise HTTPException(400, f"Invalid filename: {exc}") from exc

    staging_root = Path(tempfile.gettempdir()) / "cyrenza-vault-quarantine"
    await asyncio.to_thread(staging_root.mkdir, parents=True, exist_ok=True, mode=0o700)
    fd, raw_path = tempfile.mkstemp(prefix="upload-", dir=staging_root)
    os.close(fd)
    path = Path(raw_path)
    max_bytes = settings.max_file_size_mb * 1024 * 1024
    configured_chunk_size = getattr(settings, "vault_stream_chunk_bytes", 1 << 20)
    chunk_size = (
        configured_chunk_size
        if isinstance(configured_chunk_size, int) and configured_chunk_size > 0
        else 1 << 20
    )
    digest = hashlib.sha256()
    head = bytearray()
    size_bytes = 0

    try:
        import aiofiles

        async with aiofiles.open(path, "wb") as staged:
            while True:
                chunk = await file.read(chunk_size)
                if not chunk:
                    break
                size_bytes += len(chunk)
                if size_bytes > max_bytes:
                    raise HTTPException(
                        413,
                        f"File exceeds maximum size of {settings.max_file_size_mb}MB",
                    )
                if len(head) < 8192:
                    head.extend(chunk[: 8192 - len(head)])
                digest.update(chunk)
                await staged.write(chunk)
                if len(chunk) < chunk_size:
                    break
        return StagedUpload(
            filename=filename,
            path=path,
            size_bytes=size_bytes,
            content_hash=digest.hexdigest(),
            content_head=bytes(head),
            content_type=getattr(file, "content_type", None),
        )
    except BaseException:
        try:
            await asyncio.to_thread(path.unlink)
        except FileNotFoundError:
            pass
        raise


async def store_file(
    file: Any,  # UploadFile from FastAPI
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    folder_id: str | None,
    db: AsyncSession,
) -> FileUploadResult:
    """Compatibility wrapper for callers that still provide UploadFile."""
    staged = await stage_upload(file)
    try:
        return await store_staged_file(
            staged=staged,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            user_id=user_id,
            folder_id=folder_id,
            db=db,
        )
    finally:
        await staged.cleanup()


async def store_staged_file(
    staged: StagedUpload,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    folder_id: str | None,
    db: AsyncSession,
    *, reservation_id: str | None = None, collection_id: str | None = None,
) -> FileUploadResult:
    """Store an uploaded file and create a vault record.

    Two-phase commit (Phase 7 remediation B2): the DB row is inserted with
    ``status='pending'`` first; the blob is then written; on success the
    row is flipped to ``status='ready'``. If the storage write fails the
    row is left at ``status='failed'`` and the exception propagates. The
    vault reconciler (``cyrenza.vault.reconciler``) sweeps old PENDING
    rows and orphan blobs on a 15-minute cadence.

    Also enforces (Phase 7 remediation):
      * **B1** — filename sanitisation via ``sanitize_filename``.
      * **H5** — magic-byte content validation via ``validate_file_content``.
      * **M6** — per-file ``storage_backend`` pin so env-var flips stay safe.

    **Tranche 4**: takes a typed ``folder_id`` (UUID or None). The folder
    is validated against ``vault_folders`` before any storage write —
    unknown folder_id raises HTTPException(404). ``None`` means
    workspace root (the explicit, single-meaning case).

    Supports versioning (same name in same folder → new version) and
    content-hash deduplication (identical bytes share a storage_path).
    """
    from fastapi import HTTPException
    from sqlalchemy import and_, select

    from cyrenza.security.file_validation import validate_file_content
    from cyrenza.security.purge_lock import require_account_write_access
    from cyrenza.vault.folders import get_folder_or_none
    settings = get_settings()

    # Tranche 4: validate folder exists BEFORE any expensive work
    # (read, hash, magic-byte check, storage write). Fail-fast keeps
    # the user-visible error close to the cause and avoids burning
    # I/O on a request that can never succeed.
    await require_account_write_access(db, user_id, tenant_id=tenant_id)
    collection = None
    if collection_id:
        from cyrenza.auth.middleware import AuthContext
        from cyrenza.collections import require_collection

        collection = await require_collection(collection_id,
            auth=AuthContext(tenant_id=tenant_id, user_id=user_id), session=db,
            workspace_id=workspace_id, min_role="editor")
    folder = await get_folder_or_none(folder_id, tenant_id, workspace_id, db)

    # --- Phase 7 B1: filename sanitisation ---
    filename = staged.filename
    size_bytes = staged.size_bytes

    # Detect document type from extension (legacy heuristic — H5 validates
    # the actual bytes against this claim).
    ext = Path(filename).suffix.lower()
    doc_type = EXTENSION_TO_TYPE.get(ext, "txt")

    # --- Phase 7 H5: magic-byte content validation ---
    try:
        validate_file_content(staged.content_head, doc_type, filename=filename)
    except ValueError as e:
        # Mismatch between declared extension and actual content bytes.
        raise HTTPException(400, str(e)) from e

    # Detected MIME — carried on the DB row so downloads set Content-Type
    # from trusted data (M3). For text-like or unsupported types fall back
    # to an extension-driven lookup.
    content_type = _detect_content_type(staged.content_head, doc_type)

    # Compute content hash for deduplication
    content_hash = staged.content_hash

    if db.get_bind().dialect.name=="postgresql":
        import json

        from sqlalchemy import text
        identity=json.dumps(["vault_upload",tenant_id,workspace_id,folder_id,filename])
        key=int.from_bytes(hashlib.sha256(identity.encode()).digest()[:8],"big",signed=True)
        await db.execute(text("SELECT pg_advisory_xact_lock(:key)"),{"key":key})
    reserved = await db.get(VaultFileRow,reservation_id) if reservation_id else None
    if reserved is not None:
        if (reserved.tenant_id,reserved.workspace_id,reserved.owner_id,reserved.filename,reserved.folder_id,reserved.content_hash) != (
            tenant_id,workspace_id,user_id,filename,folder_id,content_hash,
        ) or reserved.deleted_at is not None:
            raise HTTPException(409,"Upload retry does not match its reserved file")
        if reserved.status in {"quarantined","ready","rejected"}:
            if reserved.status!="rejected":
                await ensure_upload_ingestion(db,reserved.id)
            await db.commit()
            return _upload_result(reserved,folder)
        if reserved.status not in {"pending","failed"}:
            raise HTTPException(409,"Upload cannot resume in its current state")

    file_id = reservation_id or str(uuid.uuid4())
    storage_path = f"{_QUARANTINE_PREFIX}vault/{tenant_id}/{workspace_id}/{file_id}/{filename}"

    # --- Deduplication check: same content already stored? ---
    dedup_stmt = select(VaultFileRow).where(and_(
        VaultFileRow.tenant_id == tenant_id,
        VaultFileRow.workspace_id == workspace_id,
        VaultFileRow.content_hash == content_hash,
        VaultFileRow.deleted_at.is_(None),
        VaultFileRow.status == "ready",  # never dedup against in-flight or failed rows
    )).limit(1)
    dedup_result = await db.execute(dedup_stmt)
    existing_dedup = dedup_result.scalar_one_or_none()

    dedup_hit = False
    if existing_dedup:
        # Same content exists — share storage path, skip the blob write.
        storage_path = existing_dedup.storage_path
        dedup_hit = True
        logger.info(
            "vault_dedup_hit",
            content_hash=content_hash[:16],
            existing_file=existing_dedup.id,
        )

    # --- Versioning: check for existing file with same name in same folder ---
    # SELECT FOR UPDATE (M1) — serialises concurrent same-name uploads so
    # we never end up with two rows both claiming is_latest=True.
    # Tranche 4: folder match is now FK-based (folder_id), not the
    # legacy text-path comparison.
    version = 1
    parent_file_id = None

    existing_stmt = select(VaultFileRow).where(and_(
        VaultFileRow.tenant_id == tenant_id,
        VaultFileRow.workspace_id == workspace_id,
        VaultFileRow.filename == filename,
        VaultFileRow.folder_id.is_(None) if folder_id is None
        else VaultFileRow.folder_id == folder_id,
        VaultFileRow.deleted_at.is_(None),
    )).order_by(VaultFileRow.version.desc(),VaultFileRow.created_at.desc()).limit(1).with_for_update(skip_locked=False)
    from cyrenza.models import CollectionFileRow
    if collection is not None:
        # Same filename in an unrelated Collection is not a replacement.
        # Physical blob deduplication above remains independent of meaning.
        existing_stmt = existing_stmt.where(VaultFileRow.id.in_(select(CollectionFileRow.vault_file_id).where(
            CollectionFileRow.collection_id == collection.id,
            CollectionFileRow.tenant_id == tenant_id,
        )))
    else:
        # An unbound upload must not silently replace another continuing
        # assignment's material just because both files have the same name.
        existing_stmt = existing_stmt.where(VaultFileRow.id.not_in(select(CollectionFileRow.vault_file_id).where(
            CollectionFileRow.tenant_id == tenant_id,
        )))
    existing_result = await db.execute(existing_stmt)
    previous_version = existing_result.scalar_one_or_none()

    if previous_version and reserved is None:
        parent_file_id = previous_version.id
        version = previous_version.version + 1
        logger.info(
            "vault_new_version",
            filename=filename, version=version, parent=parent_file_id,
        )

    # --- Phase 7 B2 Step 1: insert with status='pending' and commit. ---
    # If the process crashes between here and Step 3 the reconciler will
    # sweep this row after an hour. Pinning `storage_backend` at insert
    # time (M6) ensures reads dispatch to the backend this upload used,
    # even if the settings flip later.
    selected_backend = (settings.storage_backend or "local").lower()
    if existing_dedup is not None:
        selected_backend=existing_dedup.storage_backend or selected_backend
    if reserved is not None:
        selected_backend=reserved.storage_backend or selected_backend
        storage_path=reserved.storage_path
        dedup_hit=False
    vault_file = reserved or VaultFileRow(
        id=file_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        filename=filename,
        document_type=doc_type,
        content_type=content_type,
        size_bytes=size_bytes,
        storage_path=storage_path,
        storage_backend=selected_backend,
        content_hash=content_hash,
        owner_id=user_id,
        folder_id=folder_id,
        version=version,
        parent_file_id=parent_file_id,
        # The prior clean version stays authoritative until this object passes
        # security scanning. The ingestion worker performs the atomic handoff.
        is_latest=previous_version is None,
        status="pending",
    )
    db.add(vault_file)
    if collection is not None:
        from cyrenza.auth.middleware import AuthContext
        from cyrenza.collections import add_collection_files

        await db.flush()
        await add_collection_files(collection=collection, file_ids=[vault_file.id],
            auth=AuthContext(tenant_id=tenant_id, user_id=user_id), session=db)
    await db.commit()

    # --- Phase 7 B2 Step 2: write the blob (skipped on dedup). ---
    await require_account_write_access(db,user_id,tenant_id=tenant_id)
    await db.refresh(vault_file,with_for_update=True)
    if vault_file.status in {"quarantined","ready","rejected"}:
        if vault_file.status!="rejected":
            await ensure_upload_ingestion(db,vault_file.id)
        await db.commit()
        return _upload_result(vault_file,folder)
    if not dedup_hit:
        try:
            if selected_backend == "gcs":
                await _store_gcs_file(storage_path, staged.path, settings)
            elif selected_backend == "s3":
                await _store_s3_file(storage_path, staged.path, settings)
            else:
                await _store_local_file(storage_path, staged.path, settings)
        # rationale: storage operation guard; typed StorageError raised at the outer boundary
        except Exception as e:
            # Flip status to 'failed'; don't delete the row — the
            # reconciler will surface failures to the admin DLQ path.
            vault_file.status = "failed"
            await db.commit()
            logger.error(
                "vault_blob_write_failed",
                file_id=file_id, error=str(e)[:200],
            )
            raise

    # The durable object remains unavailable until the ingestion worker records
    # a clean malware decision. No read, OCR, extraction, or indexing path may
    # treat ``quarantined`` as user-visible.
    vault_file.status = "quarantined"
    vault_file.security_status = "pending"
    vault_file.indexing_status = "quarantined"
    await ensure_upload_ingestion(db,vault_file.id)
    await db.commit()

    return _upload_result(vault_file,folder)


def _upload_result(vault_file,folder) -> FileUploadResult:
    return FileUploadResult(
        file_id=vault_file.id,
        filename=vault_file.filename,
        document_type=vault_file.document_type,
        size_bytes=vault_file.size_bytes,
        storage_path=vault_file.storage_path,
        folder_id=vault_file.folder_id,
        folder=folder.path if folder is not None else None,
        created_at=vault_file.created_at,
        security_status=vault_file.security_status,
    )


async def ensure_upload_ingestion(db: AsyncSession,file_id: str):
    """One initial upload handoff, atomically persisted with quarantine.

    Explicit reindex attempts remain separate. Caller owns commit/rollback.
    """
    from sqlalchemy import select

    from cyrenza.models import PendingIngestionRow

    file=await db.scalar(select(VaultFileRow).where(VaultFileRow.id==file_id).with_for_update())
    if file is None or file.deleted_at is not None:
        raise ValueError("Upload identity is unavailable")
    pending=await db.scalar(select(PendingIngestionRow).where(
        PendingIngestionRow.file_id==file.id,PendingIngestionRow.tenant_id==file.tenant_id,
    ).order_by(PendingIngestionRow.created_at.desc()).limit(1))
    if pending is None:
        pending=PendingIngestionRow(file_id=file.id,tenant_id=file.tenant_id,workspace_id=file.workspace_id,
            storage_path=file.storage_path,filename=file.filename,document_type=file.document_type,status="pending")
        db.add(pending)
        await db.flush()
    return pending


def _detect_content_type(content: bytes, doc_type: str) -> str:
    """Return the MIME type to store on ``VaultFileRow.content_type``.

    Preference order:
      1. Magic-byte prefix match → exact MIME.
      2. Extension-driven fallback via the document type.
      3. ``application/octet-stream`` if everything fails.
    """
    # Magic byte short-circuits.
    if content[:4] == b"%PDF":
        return "application/pdf"
    if content[:4] == b"PK\x03\x04":
        # Zip container — used by DOCX, XLSX, PPTX. Disambiguate via
        # claimed doc_type which was validated against the extension.
        mapping = {
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        }
        return mapping.get(doc_type, "application/zip")
    if content[:4] == b"\xd0\xcf\x11\xe0":
        return {
            "doc": "application/msword",
            "xls": "application/vnd.ms-excel",
        }.get(doc_type, "application/x-ole-storage")
    if content[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if content[:4] == b"\x89PNG":
        return "image/png"
    if content[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    # Text-ish types by extension.
    text_mimes = {
        "txt": "text/plain",
        "csv": "text/csv",
        "markdown": "text/markdown",
        "html": "text/html",
        "json": "application/json",
        "eml": "message/rfc822",
        "image": "application/octet-stream",
    }
    return text_mimes.get(doc_type, "application/octet-stream")


def artifact_storage_receipt() -> dict[str, str]:
    """Pin the configured object location without exposing paths or credentials."""
    import hashlib
    import json

    settings = get_settings()
    backend = (settings.storage_backend or "local").lower()
    location = {
        "local": [str(Path(settings.local_storage_path).resolve())],
        "gcs": [settings.gcs_bucket],
        "s3": [settings.s3_bucket, settings.s3_region, _configured_string(settings, "s3_endpoint_url")],
    }.get(backend)
    if location is None:
        raise ValueError("Unsupported artifact storage backend")
    return {"backend": backend, "location_fingerprint": hashlib.sha256(json.dumps(location).encode()).hexdigest()}


async def store_artifact(
    artifact_id: str,
    filename: str,
    content: bytes,
    tenant_id: str,
) -> tuple[str, str]:
    """Store an artifact and return (storage_path, download_url)."""
    from fastapi import HTTPException

    from cyrenza.vault.safename import UnsafeFilenameError, sanitize_filename

    # Phase 7 B1: sanitise before interpolating into storage path.
    try:
        filename = sanitize_filename(filename)
    except UnsafeFilenameError as e:
        raise HTTPException(400, f"Invalid artifact filename: {e}") from e

    settings = get_settings()
    storage_path = f"artifacts/{tenant_id}/{artifact_id}/{filename}"

    if settings.storage_backend == "gcs":
        await _store_gcs(storage_path, content, settings)
    elif settings.storage_backend == "s3":
        await _store_s3(storage_path, content, settings)
    else:
        await _store_local(storage_path, content, settings)

    # Storage is internal. Every output uses the same authenticated, currently
    # authorized download path; never advertise a direct bucket URL as a result.
    return storage_path, f"/v1/artifacts/{artifact_id}/download"


def _resolve_backend(backend: str | None) -> str:
    """Normalise a backend hint into one of local/gcs/s3.

    ``None`` means "use the process default" — used on the write path
    and on reads for pre-Phase-7 rows that don't carry a pinned backend.
    Post-Phase-7 row reads always pass the row's ``storage_backend``
    so settings flips don't orphan data (M6).
    """
    if backend is None:
        backend = (get_settings().storage_backend or "local").lower()
    return backend.lower()


def _configured_string(settings: Any, name: str) -> str:
    value = getattr(settings, name, "")
    return value.strip() if isinstance(value, str) else ""


def _gcs_location(path: str, settings: Any) -> tuple[str, str]:
    if path.startswith(_QUARANTINE_PREFIX):
        bucket = _configured_string(settings, "gcs_quarantine_bucket")
        if bucket:
            return bucket, path[len(_QUARANTINE_PREFIX):]
    if path.startswith(_TRUSTED_PREFIX):
        bucket = _configured_string(settings, "gcs_trusted_bucket")
        if bucket:
            return bucket, path[len(_TRUSTED_PREFIX):]
    return settings.gcs_bucket, path


def _s3_location(path: str, settings: Any) -> tuple[str, str]:
    if path.startswith(_QUARANTINE_PREFIX):
        bucket = _configured_string(settings, "s3_quarantine_bucket")
        if bucket:
            return bucket, path[len(_QUARANTINE_PREFIX):]
    if path.startswith(_TRUSTED_PREFIX):
        bucket = _configured_string(settings, "s3_trusted_bucket")
        if bucket:
            return bucket, path[len(_TRUSTED_PREFIX):]
    return settings.s3_bucket, path


def _s3_client(settings: Any):
    import boto3

    kwargs: dict[str, Any] = {
        "region_name": settings.s3_region,
        "aws_access_key_id": settings.s3_access_key,
        "aws_secret_access_key": settings.s3_secret_key,
    }
    endpoint = _configured_string(settings, "s3_endpoint_url")
    if endpoint:
        from botocore.config import Config

        kwargs["endpoint_url"] = endpoint
        kwargs["config"] = Config(s3={"addressing_style": "path"})
    return boto3.client("s3", **kwargs)


def _local_full_path(path: str, settings: Any) -> Path:
    if path.startswith(_QUARANTINE_PREFIX):
        root = _configured_string(settings, "local_quarantine_storage_path")
        if root:
            return Path(root) / path[len(_QUARANTINE_PREFIX):]
    if path.startswith(_TRUSTED_PREFIX):
        root = _configured_string(settings, "local_trusted_storage_path")
        if root:
            return Path(root) / path[len(_TRUSTED_PREFIX):]
    return Path(settings.local_storage_path) / path


async def get_download_url(
    storage_path: str, *, backend: str | None = None,
) -> str:
    """Generate a presigned/public download URL.

    Phase 7 M6: callers that hold a ``VaultFileRow`` pass
    ``backend=row.storage_backend`` so this dispatches to the backend
    the upload actually used — even after an env-var flip.
    """
    settings = get_settings()
    resolved = _resolve_backend(backend)

    if resolved == "gcs":
        return await _gcs_signed_url(storage_path, settings)
    elif resolved == "s3":
        return await _s3_signed_url(storage_path, settings)
    else:
        # Local: return a path-based URL
        return f"/v1/vault/download?path={storage_path}"


async def upload_bytes(
    content: bytes, storage_path: str, *, backend: str | None = None,
) -> None:
    """Upload raw bytes to the configured (or overridden) backend."""
    settings = get_settings()
    resolved = _resolve_backend(backend)
    if resolved == "gcs":
        await _store_gcs(storage_path, content, settings)
    elif resolved == "s3":
        await _store_s3(storage_path, content, settings)
    else:
        await _store_local(storage_path, content, settings)


async def read_file_bytes(
    storage_path: str, *, backend: str | None = None,
) -> bytes:
    """Read raw bytes. Phase 7 M6: pass ``backend`` to read from the
    backend the upload actually used."""
    settings = get_settings()
    resolved = _resolve_backend(backend)

    if resolved == "gcs":
        return await _read_gcs(storage_path, settings)
    elif resolved == "s3":
        return await _read_s3(storage_path, settings)
    else:
        return await _read_local(storage_path, settings)


async def delete_blob(
    storage_path: str, *, backend: str | None = None,
) -> bool:
    """Phase 7 H7: delete a blob from its pinned backend.

    Returns True on success (or when the blob was already gone — we
    treat missing as a no-op since the goal is idempotent clean-up).
    Raises on real errors (auth failure, network partition) so the
    caller can decide whether to retry or log-and-continue.
    """
    settings = get_settings()
    resolved = _resolve_backend(backend)

    if resolved == "gcs":
        return await _delete_gcs(storage_path, settings)
    elif resolved == "s3":
        return await _delete_s3(storage_path, settings)
    else:
        return await _delete_local(storage_path, settings)


async def delete_vault_blob_if_unreferenced(
    db: AsyncSession,
    storage_path: str,
    *,
    backend: str | None = None,
    excluding_file_ids: set[str] | None = None,
) -> bool:
    """Delete a Vault blob only when no surviving file row references it.

    Vault content-hash deduplication deliberately lets several
    :class:`VaultFileRow` records share one physical object.  A row purge must
    therefore never delete the object merely because *that row* is being
    removed.  ``excluding_file_ids`` identifies the rows being deleted by the
    current transaction; any reference outside that exact set keeps the blob
    alive.

    ``True`` means the object was deleted. ``False`` means it was retained
    because another durable row still owns it.  The database row is not
    mutated here, so callers can fail closed when the object-store operation
    raises.
    """
    from sqlalchemy import select

    excluded = set(excluding_file_ids or ())
    # The path is the physical identity. Older rows may not have a pinned
    # backend even though they refer to the same object, so filtering by the
    # nullable backend column could turn a shared object into a false orphan.
    stmt = select(VaultFileRow.id).where(
        VaultFileRow.storage_path == storage_path,
    )
    if excluded:
        stmt = stmt.where(VaultFileRow.id.not_in(excluded))

    surviving_reference = await db.scalar(stmt.limit(1))
    if surviving_reference is not None:
        logger.info(
            "vault_shared_blob_retained",
            storage_path=storage_path,
            surviving_file_id=surviving_reference,
        )
        return False

    await delete_blob(storage_path, backend=backend)
    return True


async def promote_quarantined_file(
    storage_path: str, *, backend: str | None = None,
) -> str:
    """Move a clean object from the quarantine namespace to trusted storage."""
    if storage_path.startswith(_TRUSTED_PREFIX):
        return storage_path
    if not storage_path.startswith(_QUARANTINE_PREFIX):
        raise ValueError("Vault object is outside the quarantine namespace")

    trusted_path = _TRUSTED_PREFIX + storage_path[len(_QUARANTINE_PREFIX):]
    settings = get_settings()
    resolved = _resolve_backend(backend)
    if resolved == "gcs":
        await _promote_gcs(storage_path, trusted_path, settings)
    elif resolved == "s3":
        await _promote_s3(storage_path, trusted_path, settings)
    else:
        await _promote_local(storage_path, trusted_path, settings)
    return trusted_path


# ---------------------------------------------------------------------------
# Storage backends — all I/O is non-blocking via asyncio.to_thread / aiofiles
# ---------------------------------------------------------------------------

async def _store_gcs(path: str, content: bytes, settings: Any) -> None:
    def _sync():
        from google.cloud import storage as gcs
        client = gcs.Client()
        bucket_name, key = _gcs_location(path, settings)
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(key)
        blob.upload_from_string(content)
    await asyncio.to_thread(_sync)


async def _store_s3(path: str, content: bytes, settings: Any) -> None:
    def _sync():
        s3 = _s3_client(settings)
        bucket, key = _s3_location(path, settings)
        s3.put_object(Bucket=bucket, Key=key, Body=content)
    await asyncio.to_thread(_sync)


async def _store_local(path: str, content: bytes, settings: Any) -> None:
    import aiofiles
    import aiofiles.os
    full_path = _local_full_path(path, settings)
    await aiofiles.os.makedirs(str(full_path.parent), exist_ok=True)
    async with aiofiles.open(str(full_path), "wb") as f:
        await f.write(content)


async def _store_gcs_file(path: str, source: Path, settings: Any) -> None:
    def _sync() -> None:
        from google.cloud import storage as gcs
        client = gcs.Client()
        bucket_name, key = _gcs_location(path, settings)
        bucket = client.bucket(bucket_name)
        bucket.blob(key).upload_from_filename(str(source))
    await asyncio.to_thread(_sync)


async def _store_s3_file(path: str, source: Path, settings: Any) -> None:
    def _sync() -> None:
        s3 = _s3_client(settings)
        bucket, key = _s3_location(path, settings)
        s3.upload_file(str(source), bucket, key)
    await asyncio.to_thread(_sync)


async def _store_local_file(path: str, source: Path, settings: Any) -> None:
    destination = _local_full_path(path, settings)
    await asyncio.to_thread(destination.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(shutil.copyfile, source, destination)


async def _promote_gcs(source: str, destination: str, settings: Any) -> None:
    def _sync() -> None:
        from google.cloud import storage as gcs
        client = gcs.Client()
        source_bucket_name, source_key = _gcs_location(source, settings)
        destination_bucket_name, destination_key = _gcs_location(destination, settings)
        source_bucket = client.bucket(source_bucket_name)
        destination_bucket = client.bucket(destination_bucket_name)
        source_blob = source_bucket.blob(source_key)
        source_bucket.copy_blob(source_blob, destination_bucket, destination_key)
    await asyncio.to_thread(_sync)


async def _promote_s3(source: str, destination: str, settings: Any) -> None:
    def _sync() -> None:
        s3 = _s3_client(settings)
        source_bucket, source_key = _s3_location(source, settings)
        destination_bucket, destination_key = _s3_location(destination, settings)
        s3.copy_object(
            Bucket=destination_bucket,
            CopySource={"Bucket": source_bucket, "Key": source_key},
            Key=destination_key,
        )
    await asyncio.to_thread(_sync)


async def _promote_local(source: str, destination: str, settings: Any) -> None:
    source_path = _local_full_path(source, settings)
    destination_path = _local_full_path(destination, settings)
    await asyncio.to_thread(destination_path.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(shutil.copyfile, source_path, destination_path)


async def _read_gcs(path: str, settings: Any) -> bytes:
    def _sync():
        from google.cloud import storage as gcs
        client = gcs.Client()
        bucket_name, key = _gcs_location(path, settings)
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(key)
        return blob.download_as_bytes()
    return await asyncio.to_thread(_sync)


async def _read_s3(path: str, settings: Any) -> bytes:
    def _sync():
        s3 = _s3_client(settings)
        bucket, key = _s3_location(path, settings)
        response = s3.get_object(Bucket=bucket, Key=key)
        return response["Body"].read()
    return await asyncio.to_thread(_sync)


async def _read_local(path: str, settings: Any) -> bytes:
    import aiofiles
    full_path = _local_full_path(path, settings)
    async with aiofiles.open(str(full_path), "rb") as f:
        return await f.read()


# ---------------------------------------------------------------------------
# Delete paths (Phase 7 H7) — idempotent; missing blob returns False
# ---------------------------------------------------------------------------


async def _delete_gcs(path: str, settings: Any) -> bool:
    def _sync() -> bool:
        from google.api_core.exceptions import NotFound
        from google.cloud import storage as gcs
        client = gcs.Client()
        bucket_name, key = _gcs_location(path, settings)
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(key)
        try:
            blob.delete()
            return True
        except NotFound:
            return False
    return await asyncio.to_thread(_sync)


async def _delete_s3(path: str, settings: Any) -> bool:
    def _sync() -> bool:
        from botocore.exceptions import ClientError
        s3 = _s3_client(settings)
        try:
            bucket, key = _s3_location(path, settings)
            s3.delete_object(Bucket=bucket, Key=key)
            return True
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") == "NoSuchKey":
                return False
            raise
    return await asyncio.to_thread(_sync)


async def _delete_local(path: str, settings: Any) -> bool:
    import aiofiles.os
    full_path = _local_full_path(path, settings)
    try:
        await aiofiles.os.remove(str(full_path))
        return True
    except FileNotFoundError:
        return False


# ---------------------------------------------------------------------------
# Streaming iterators (Phase 7 H1) — yield chunks, not the full blob
# ---------------------------------------------------------------------------


async def file_chunk_iterator(
    storage_path: str,
    *,
    backend: str | None = None,
    chunk_size: int | None = None,
):
    """Async generator yielding ``chunk_size`` byte slices of a file.

    Backed by the pinned-per-file backend so env-var flips don't break
    reads (M6). Used by the streaming download path (H1) so a 1 GB
    download doesn't pin 1 GB into the worker process.

    * Local backend: aiofiles async iteration with explicit chunk
      reads (the default aiofiles line iterator isn't binary-safe).
    * GCS: ``Blob.download_as_bytes`` doesn't support range reads
      ergonomically via the official SDK's async surface; we fall back
      to offset-based ranged reads in a threadpool to bound memory.
    * S3: ``get_object`` returns a ``StreamingBody``; we read it in
      ``chunk_size`` slices via ``asyncio.to_thread``.
    """
    settings = get_settings()
    resolved = _resolve_backend(backend)
    cs = chunk_size or int(getattr(settings, "vault_stream_chunk_bytes", 1 << 20))

    if resolved == "local":
        import aiofiles
        full_path = _local_full_path(storage_path, settings)
        async with aiofiles.open(str(full_path), "rb") as f:
            while True:
                chunk = await f.read(cs)
                if not chunk:
                    break
                yield chunk
        return

    if resolved == "gcs":
        from google.cloud import storage as gcs
        client = gcs.Client()
        bucket_name, key = _gcs_location(storage_path, settings)
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(key)

        # Materialise blob size to drive the range-read loop. Small
        # overhead vs. one large download.
        def _size():
            blob.reload()
            return blob.size or 0
        total = await asyncio.to_thread(_size)
        start = 0
        while start < total:
            end = min(start + cs - 1, total - 1)

            def _range(s=start, e=end):
                return blob.download_as_bytes(start=s, end=e)
            data = await asyncio.to_thread(_range)
            if not data:
                break
            yield data
            start += cs
        return

    if resolved == "s3":
        def _open():
            s3 = _s3_client(settings)
            bucket, key = _s3_location(storage_path, settings)
            return s3.get_object(Bucket=bucket, Key=key)

        response = await asyncio.to_thread(_open)
        body = response["Body"]

        try:
            while True:
                chunk = await asyncio.to_thread(body.read, cs)
                if not chunk:
                    break
                yield chunk
        finally:
            # boto3's StreamingBody needs explicit close to return the
            # underlying socket to the pool.
            try:
                body.close()
            # rationale: storage operation guard; typed StorageError raised at the outer boundary
            except Exception:
                pass
        return

    raise ValueError(f"unknown storage backend {resolved!r}")


async def _gcs_signed_url(path: str, settings: Any) -> str:
    # Phase 7 H2: TTL driven by settings so ops can tune per
    # deployment. Default 300s (5 min) limits how long a copied URL
    # remains valid outside the authenticated session.
    ttl = int(getattr(settings, "signed_url_ttl_seconds", 300) or 300)

    def _sync():
        from datetime import timedelta

        from google.cloud import storage as gcs
        client = gcs.Client()
        bucket_name, key = _gcs_location(path, settings)
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(key)
        return blob.generate_signed_url(expiration=timedelta(seconds=ttl))
    return await asyncio.to_thread(_sync)


async def _s3_signed_url(path: str, settings: Any) -> str:
    # Phase 7 H2: same configurable TTL as the GCS path.
    ttl = int(getattr(settings, "signed_url_ttl_seconds", 300) or 300)

    def _sync():
        s3 = _s3_client(settings)
        bucket, key = _s3_location(path, settings)
        return s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=ttl,
        )
    return await asyncio.to_thread(_sync)
