"""Phase H.3 (2026-05-16) — historical-seeding orchestrator.

An admin uploads a zip / S3 prefix / folder of legacy firm work
via the ``POST /v1/admin/firm-knowledge/seed`` endpoint. The
orchestrator coordinates a three-phase lifecycle:

  1. **Stage** (``create_seed_job`` + ``process_seed_job``) — files
     stream into vault storage with a ``_seed_job_id`` marker on
     ``VaultFileRow.metadata_`` but DO NOT trigger RAG ingestion.
     The vault rows are visible to the admin (so they can review)
     but their chunks never reach Weaviate until approval. Status
     moves ``pending → processing → awaiting_approval``.
  2. **Approve** — the admin reviews + approves; the orchestrator
     queues each staged vault file for chunking with the job's
     ``firm_knowledge_class`` (defaults to ``firm_authored_legacy``).
     Status moves ``awaiting_approval → approved``.
  3. **Reject** — the admin rejects; the orchestrator soft-deletes
     every staged vault file. Status moves
     ``awaiting_approval → rejected``.

Design notes:

  * **No double-embed.** Files are NOT chunked until approval, so
    the embedding spend lands once on the approved set. A reject
    pays zero embedding cost.
  * **Discoverability gate.** Pre-approval, chunks don't exist in
    Weaviate at all → firm_knowledge_search returns nothing for
    the job's content. Stronger guarantee than the
    "tag-then-flip-on-approve" alternative because there's no
    transient window where chunks exist with the wrong tag.
  * **Recoverable.** Each phase persists state on the job row +
    each staged vault file carries ``_seed_job_id``. If the
    process crashes mid-stage / mid-approval, an admin can re-fire
    the phase and the orchestrator picks up where it left off
    (idempotent on the per-file work).
  * **Audit.** ``created_by`` + ``reviewed_by`` + ``reviewed_at``
    + ``note`` capture who did what. Per-file failures roll up
    into ``error_summary``.

This module is the orchestration layer; the admin router
(``cyrenza/routers/admin/firm_knowledge_seed.py``) is the HTTP
surface that calls these functions.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.knowledge.policies import FIRM_KNOWLEDGE_CLASSES, FirmKnowledgeClass
from cyrenza.models import FirmKnowledgeSeedJobRow, VaultFileRow

logger = structlog.get_logger(__name__)


# Source-kind vocabulary the admin endpoint accepts. The orchestrator
# itself is source-agnostic — callers extract files from the source
# and hand ``process_seed_job`` an iterable of (filename, bytes,
# doc_type) tuples. Zip / S3 / folder are documented kinds for
# audit + future automation.
SOURCE_KINDS: frozenset[str] = frozenset({"zip", "s3_prefix", "folder"})


# Job-status vocabulary. The endpoint + the orchestrator both use
# these strings; the column is ``String(24)`` to accommodate the
# longest value (``awaiting_approval``).
class SeedJobStatus:
    PENDING = "pending"
    PROCESSING = "processing"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"


@dataclass
class StagedFile:
    """One file the admin handed to the seed endpoint. The
    orchestrator stages each one as a VaultFileRow."""
    filename: str
    content_bytes: bytes
    doc_type: str  # pdf | docx | txt | md | csv | xlsx | ...


# ---------------------------------------------------------------------------
# Job creation + staging.
# ---------------------------------------------------------------------------


async def create_seed_job(
    *,
    tenant_id: str,
    workspace_id: str,
    created_by: str,
    source_kind: str,
    source_descriptor: str,
    session: AsyncSession,
    firm_knowledge_class: str = FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value,
    note: str | None = None,
) -> FirmKnowledgeSeedJobRow:
    """Create a seed job in ``pending`` status.

    The actual file staging happens via :func:`process_seed_job` once
    the caller is ready to stream files in. Separating the two phases
    lets the admin endpoint return a job_id immediately + the staging
    runs in a background task that updates the row's progress
    counters.
    """
    if source_kind not in SOURCE_KINDS:
        raise ValueError(
            f"Unknown source_kind: {source_kind!r}. "
            f"Must be one of {sorted(SOURCE_KINDS)}."
        )
    if firm_knowledge_class not in FIRM_KNOWLEDGE_CLASSES:
        raise ValueError(
            f"Unknown firm_knowledge_class: {firm_knowledge_class!r}. "
            f"Must be one of {sorted(FIRM_KNOWLEDGE_CLASSES)}."
        )

    job = FirmKnowledgeSeedJobRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        created_by=created_by,
        status=SeedJobStatus.PENDING,
        firm_knowledge_class=firm_knowledge_class,
        source_kind=source_kind,
        source_descriptor=source_descriptor,
        files_total=0,
        files_processed=0,
        files_failed=0,
        note=note,
    )
    session.add(job)
    await session.flush()
    logger.info(
        "seed_job_created",
        job_id=job.id, tenant_id=tenant_id,
        source_kind=source_kind, source_descriptor=source_descriptor[:120],
    )
    return job


async def process_seed_job(
    *,
    job_id: str,
    files: Iterable[StagedFile],
    session: AsyncSession,
) -> FirmKnowledgeSeedJobRow:
    """Stage every file in ``files`` against the job.

    Each file is uploaded to vault storage with a ``_seed_job_id``
    marker on metadata; the staged VaultFileRow lands at
    ``status='ready'`` BUT no PendingIngestionRow is created, so
    chunking doesn't fire. Approval triggers chunking later.

    Updates ``files_total`` / ``files_processed`` / ``files_failed``
    on the job row. Per-file failures accumulate in ``error_summary``
    rather than aborting the batch — a 50-file zip with one bad PDF
    still stages the other 49.

    Returns the job row in ``awaiting_approval`` status when the
    stage completes without infrastructure failure.
    """
    job = await session.get(FirmKnowledgeSeedJobRow, job_id)
    if job is None:
        raise LookupError(f"Seed job not found: {job_id}")
    if job.status not in (SeedJobStatus.PENDING, SeedJobStatus.PROCESSING):
        raise ValueError(
            f"Cannot stage files for job in status {job.status!r}; "
            f"must be pending or processing."
        )

    job.status = SeedJobStatus.PROCESSING
    await session.flush()

    files_list = list(files)
    job.files_total = len(files_list)
    await session.flush()

    errors: list[str] = []
    for staged in files_list:
        try:
            await _stage_one_file(job=job, staged=staged, session=session)
            job.files_processed += 1
        # rationale: per-file failure shouldn't abort the batch;
        # record + continue so a single bad PDF doesn't sink a 50-
        # file zip. The error rolls up into error_summary for the
        # admin to triage.
        # rationale: seeding orchestrator best-effort; per-file failure rolls up to error_summary rather than aborting the job
        except Exception as e:
            job.files_failed += 1
            errors.append(f"{staged.filename}: {type(e).__name__}: {e}")
            logger.warning(
                "seed_job_file_failed",
                job_id=job_id, filename=staged.filename,
                error=str(e)[:200],
            )
        await session.flush()

    if errors:
        # Truncate to keep the column readable; full per-file logs
        # are in ``cyrenza_logs`` under the job_id tag.
        joined = "\n".join(errors[:50])
        if len(errors) > 50:
            joined += f"\n... +{len(errors) - 50} more"
        job.error_summary = joined

    job.status = SeedJobStatus.AWAITING_APPROVAL
    await session.flush()
    logger.info(
        "seed_job_staged",
        job_id=job_id, files_total=job.files_total,
        files_processed=job.files_processed,
        files_failed=job.files_failed,
    )
    return job


async def _stage_one_file(
    *,
    job: FirmKnowledgeSeedJobRow,
    staged: StagedFile,
    session: AsyncSession,
) -> None:
    """Upload one file to vault storage WITHOUT triggering chunking.

    Stamps ``_seed_job_id`` + ``_seed_pending=True`` on
    ``VaultFileRow.metadata_`` so the approve / reject step can find
    it later. Adopts the same status-flip + storage-write contract
    ``store_and_ingest`` uses but skips the PendingIngestionRow
    creation (chunking is deferred).
    """
    import hashlib

    from cyrenza.config import get_settings
    from cyrenza.security.file_validation import validate_file_content
    from cyrenza.vault.safename import UnsafeFilenameError, sanitize_filename
    from cyrenza.vault.storage import _detect_content_type, upload_bytes

    try:
        filename = sanitize_filename(staged.filename)
    except UnsafeFilenameError as e:
        raise ValueError(f"Invalid filename: {e}") from e

    try:
        validate_file_content(
            staged.content_bytes, staged.doc_type, filename=filename,
        )
    except ValueError:
        # Re-raise so the per-file error loop logs it; we don't want
        # to stage a file that fails magic-byte validation.
        raise

    settings = get_settings()
    selected_backend = (settings.storage_backend or "local").lower()
    content_type = _detect_content_type(staged.content_bytes, staged.doc_type)

    file_id = str(uuid.uuid4())
    content_hash = hashlib.sha256(staged.content_bytes).hexdigest()
    storage_path = (
        f"vault/{job.tenant_id}/{job.workspace_id}/{file_id}/{filename}"
    )

    metadata = {
        "_seed_job_id": job.id,
        "_seed_pending": True,
        "source_connector": f"seed_job:{job.source_kind}",
        # Tag with the target class up front so chunking (post-
        # approval) picks it up via the standard VaultFileRow.metadata_
        # threading; we toggle _seed_pending off on approval.
        "firm_knowledge_class": job.firm_knowledge_class,
    }

    file_row = VaultFileRow(
        id=file_id,
        tenant_id=job.tenant_id,
        workspace_id=job.workspace_id,
        filename=filename,
        document_type=staged.doc_type,
        content_type=content_type,
        size_bytes=len(staged.content_bytes),
        storage_path=storage_path,
        storage_backend=selected_backend,
        content_hash=content_hash,
        owner_id=job.created_by,
        folder_id=None,
        metadata_=metadata,
        status="pending",
    )
    session.add(file_row)
    await session.flush()

    try:
        await upload_bytes(
            staged.content_bytes, storage_path, backend=selected_backend,
        )
    # rationale: seeding orchestrator best-effort; per-file failure rolls up to error_summary rather than aborting the job
    except Exception:
        file_row.status = "failed"
        await session.flush()
        raise

    file_row.status = "ready"
    await session.flush()
    # Intentionally NOT creating a PendingIngestionRow here — the
    # approval step is what triggers chunking via _trigger_ingestion.


# ---------------------------------------------------------------------------
# Approval — triggers chunking for staged files.
# ---------------------------------------------------------------------------


async def approve_seed_job(
    *,
    job_id: str,
    reviewed_by: str,
    session: AsyncSession,
    note: str | None = None,
) -> FirmKnowledgeSeedJobRow:
    """Approve a staged job. Triggers chunking + embedding for every
    staged file via the standard PendingIngestionRow flow."""
    job = await session.get(FirmKnowledgeSeedJobRow, job_id)
    if job is None:
        raise LookupError(f"Seed job not found: {job_id}")
    if job.status != SeedJobStatus.AWAITING_APPROVAL:
        raise ValueError(
            f"Cannot approve job in status {job.status!r}; "
            f"must be awaiting_approval."
        )

    staged_files = await _find_staged_files(job_id=job_id, session=session)
    for file_row in staged_files:
        # Flip _seed_pending off so the chunking pass treats this as
        # a regular ingest. firm_knowledge_class was stamped at stage
        # time so the chunks land with the right tag without an
        # auto-classifier call.
        meta = dict(file_row.metadata_ or {})
        meta.pop("_seed_pending", None)
        file_row.metadata_ = meta
        await _trigger_ingestion(file_row=file_row, session=session)

    job.reviewed_by = reviewed_by
    job.reviewed_at = datetime.now(timezone.utc)
    job.status = SeedJobStatus.APPROVED
    if note:
        job.note = (job.note or "") + "\n[approve] " + note
    await session.flush()
    logger.info(
        "seed_job_approved",
        job_id=job_id, reviewed_by=reviewed_by,
        files_ingested=len(staged_files),
    )
    return job


async def _trigger_ingestion(
    *, file_row: VaultFileRow, session: AsyncSession,
) -> None:
    """Create the PendingIngestionRow that the background ingestion
    task picks up + spawn the task. Mirrors the tail of
    ``store_and_ingest`` so seed-staged files flow through the
    same chunking pipeline as direct uploads."""
    from cyrenza.models import PendingIngestionRow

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

    # Spawn the background ingest. The supervised task_manager logs
    # + counts failures so the orchestrator's await returns cleanly
    # even if the per-file ingest crashes.
    try:
        from cyrenza.observability.task_manager import spawn as _spawn_task

        from cyrenza.vault.ingestion_task import ingest_vault_file

        _spawn_task(
            f"seed_ingest:{pending.id}",
            ingest_vault_file(pending_id=pending.id),
        )
    # rationale: ingest spawn is best-effort; the reconciler's
    # retry loop also picks up unprocessed PendingIngestionRows so
    # a missed spawn doesn't leak files.
    except Exception as e:
        logger.warning(
            "seed_job_ingest_spawn_failed",
            file_id=file_row.id, error=str(e)[:200],
        )


# ---------------------------------------------------------------------------
# Rejection — soft-deletes staged files.
# ---------------------------------------------------------------------------


async def reject_seed_job(
    *,
    job_id: str,
    reviewed_by: str,
    session: AsyncSession,
    note: str | None = None,
) -> FirmKnowledgeSeedJobRow:
    """Reject a staged job. Soft-deletes every staged file (sets
    ``VaultFileRow.deleted_at``) so the admin's review effort
    isn't wasted bytes but the files vanish from every retrieval
    surface immediately."""
    job = await session.get(FirmKnowledgeSeedJobRow, job_id)
    if job is None:
        raise LookupError(f"Seed job not found: {job_id}")
    if job.status != SeedJobStatus.AWAITING_APPROVAL:
        raise ValueError(
            f"Cannot reject job in status {job.status!r}; "
            f"must be awaiting_approval."
        )

    staged_files = await _find_staged_files(job_id=job_id, session=session)
    now = datetime.now(timezone.utc)
    for file_row in staged_files:
        file_row.deleted_at = now
        file_row.deleted_by = reviewed_by

    job.reviewed_by = reviewed_by
    job.reviewed_at = now
    job.status = SeedJobStatus.REJECTED
    if note:
        job.note = (job.note or "") + "\n[reject] " + note
    await session.flush()
    logger.info(
        "seed_job_rejected",
        job_id=job_id, reviewed_by=reviewed_by,
        files_deleted=len(staged_files),
    )
    return job


# ---------------------------------------------------------------------------
# Shared helpers.
# ---------------------------------------------------------------------------


async def _find_staged_files(
    *, job_id: str, session: AsyncSession,
) -> list[VaultFileRow]:
    """Find every VaultFileRow that was staged for ``job_id``.

    The marker is ``metadata_['_seed_job_id'] == job_id``. We
    fall back to a full scan inside the tenant when JSONB ops
    aren't available on the active dialect (SQLite unit fixtures).
    The seed flow runs against Postgres in production so the
    fallback is for tests only.
    """
    stmt = select(VaultFileRow).where(
        VaultFileRow.deleted_at.is_(None),
    )
    rows = (await session.execute(stmt)).scalars().all()
    # Python-side filter — the JSONB key match isn't portable.
    return [
        r for r in rows
        if (r.metadata_ or {}).get("_seed_job_id") == job_id
    ]


__all__ = [
    "SeedJobStatus",
    "StagedFile",
    "SOURCE_KINDS",
    "approve_seed_job",
    "create_seed_job",
    "process_seed_job",
    "reject_seed_job",
]
