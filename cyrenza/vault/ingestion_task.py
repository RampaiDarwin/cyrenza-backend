"""Shared ingestion task — extracted from app.py so both vault upload and
connector sync can trigger background RAG ingestion without circular
imports.

Phase 7 Tranche 3 additions (M7 + L1):

* Exponential backoff retry: failure sets ``status='retrying'`` and
  schedules ``next_retry_at = now + min(60 * 2**retry_count, 3600)``.
  Rows whose backoff has elapsed are re-fired by
  :func:`requeue_stuck_ingestions`, which the vault reconciler runs on
  its 15-minute cadence (plus :func:`retry_pending_ingestions` once at
  boot). 2026-06-12: before the reconciler hook existed, NOTHING
  re-fired an elapsed-backoff row — a single provider outage (live
  case: embedding 429s) parked every in-flight ingestion until the
  next app restart. After ``max_attempts`` the row transitions to
  ``status='dead_letter'`` — admin endpoints under
  ``/v1/admin/vault/ingestion-dlq`` surface the failure + offer a
  manual retry.

* Top-level exception handler: every ``asyncio.create_task(...)``
  spawning an ingestion wraps the body in a try/except that logs the
  failure and best-effort marks the PendingIngestionRow as failed.
  Replaces the fire-and-forget pattern where a bug in the task body
  would silently die.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import uuid
from datetime import UTC, datetime, timedelta

import structlog

logger = structlog.get_logger(__name__)


# Phase 7 M7 — exponential backoff caps.
_BACKOFF_BASE_SECONDS: int = 60       # First retry waits ~1 minute.
_BACKOFF_MAX_SECONDS: int = 3600      # Clamp retries at 1 hour.
INGESTION_LEASE_SECONDS: int = 900


class IngestionLeaseLostError(RuntimeError):
    """A newer worker owns the ingestion and this worker must stop."""


def _ingestion_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4()}"


async def _claim_ingestion(session, *, pending_id: str, worker_id: str):
    """Atomically acquire one due queue row and increment its fence."""
    from sqlalchemy import and_, func, or_, update

    from cyrenza.models import PendingIngestionRow

    now = datetime.now(UTC)
    claimed = await session.execute(
        update(PendingIngestionRow)
        .where(
            PendingIngestionRow.id == pending_id,
            PendingIngestionRow.attempts < PendingIngestionRow.max_attempts,
            or_(
                PendingIngestionRow.status == "pending",
                and_(
                    PendingIngestionRow.status == "retrying",
                    or_(
                        PendingIngestionRow.next_retry_at.is_(None),
                        PendingIngestionRow.next_retry_at <= now,
                    ),
                ),
                and_(
                    PendingIngestionRow.status == "processing",
                    PendingIngestionRow.lease_expires_at.is_not(None),
                    PendingIngestionRow.lease_expires_at <= now,
                ),
            ),
        )
        .values(
            status="processing",
            attempts=PendingIngestionRow.attempts + 1,
            started_at=func.coalesce(PendingIngestionRow.started_at, now),
            lease_owner_id=worker_id,
            lease_generation=PendingIngestionRow.lease_generation + 1,
            lease_expires_at=now + timedelta(seconds=INGESTION_LEASE_SECONDS),
            heartbeat_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    if int(getattr(claimed, "rowcount", 0) or 0) != 1:
        return None
    row = await session.get(PendingIngestionRow, pending_id)
    if row is not None:
        await session.refresh(row)
    return row


async def _renew_ingestion_lease(
    session,
    *,
    pending_id: str,
    worker_id: str,
    lease_generation: int,
) -> None:
    """Commit current stage only while this worker still owns the fence."""
    from sqlalchemy import update

    from cyrenza.models import PendingIngestionRow

    now = datetime.now(UTC)
    renewed = await session.execute(
        update(PendingIngestionRow)
        .where(
            PendingIngestionRow.id == pending_id,
            PendingIngestionRow.status == "processing",
            PendingIngestionRow.lease_owner_id == worker_id,
            PendingIngestionRow.lease_generation == lease_generation,
        )
        .values(
            heartbeat_at=now,
            lease_expires_at=now + timedelta(seconds=INGESTION_LEASE_SECONDS),
        )
        .execution_options(synchronize_session=False)
    )
    if int(getattr(renewed, "rowcount", 0) or 0) != 1:
        await session.rollback()
        raise IngestionLeaseLostError(pending_id)
    await session.commit()


async def _lock_ingestion_lease(
    session,
    *,
    pending_id: str,
    worker_id: str,
    lease_generation: int,
):
    """Lock and verify the worker fence before any terminal transition."""
    from sqlalchemy import select

    from cyrenza.models import PendingIngestionRow

    row = await session.scalar(
        select(PendingIngestionRow)
        .where(
            PendingIngestionRow.id == pending_id,
            PendingIngestionRow.status == "processing",
            PendingIngestionRow.lease_owner_id == worker_id,
            PendingIngestionRow.lease_generation == lease_generation,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        await session.rollback()
        raise IngestionLeaseLostError(pending_id)
    return row


def _release_ingestion_lease(pending) -> None:
    pending.lease_owner_id = None
    pending.lease_expires_at = None
    pending.heartbeat_at = datetime.now(UTC)


def _compute_next_retry_at(retry_count: int) -> datetime:
    """Return ``now + min(60 * 2**retry_count, 3600)`` in UTC."""
    delay = min(
        _BACKOFF_BASE_SECONDS * (2 ** max(0, retry_count)),
        _BACKOFF_MAX_SECONDS,
    )
    return datetime.now(UTC) + timedelta(seconds=delay)


def _needs_high_fidelity_retry(
    document_type: str,
    pages: tuple[dict, ...],
) -> bool:
    """Retry image-based evidence with any unsafe or incomplete page."""

    return document_type in {"pdf", "image"} and any(
        page.get("state") not in {"native_text", "ocr_complete"}
        or page.get("truncated")
        for page in pages
    )


def _unsafe_page_spec(pages: tuple[dict, ...]) -> str | None:
    unsafe = sorted({
        int(page.get("page_number") or 0)
        for page in pages
        if (
            page.get("state") not in {"native_text", "ocr_complete"}
            or page.get("truncated")
        )
        and int(page.get("page_number") or 0) > 0
    })
    return ",".join(str(page_number) for page_number in unsafe) or None


def _page_recovery_score(pages: tuple[dict, ...]) -> tuple[int, int, float]:
    safe = sum(
        page.get("state") in {"native_text", "ocr_complete"}
        and not page.get("truncated") for page in pages
    )
    unsafe = len(pages) - safe
    minimum_confidence = min(
        (float(page.get("confidence") or 0) for page in pages),
        default=0.0,
    )
    return safe, -unsafe, minimum_confidence


def _pages_safe_for_indexing(pages: tuple[dict, ...]) -> bool:
    return bool(pages) and all(
        page.get("state") in {"native_text", "ocr_complete"}
        and not page.get("truncated")
        for page in pages
    )


def _merge_page_recoveries(primary, retry):
    """Select the strongest extraction independently for every page."""
    from cyrenza.vault.parser_boundary import IsolatedTextResult

    if not primary.pages or not retry.pages:
        return (
            retry
            if _page_recovery_score(retry.pages) > _page_recovery_score(
                primary.pages,
            )
            else primary
        )
    primary_by_page = {
        int(page.get("page_number") or position): page
        for position, page in enumerate(primary.pages, start=1)
    }
    retry_by_page = {
        int(page.get("page_number") or position): page
        for position, page in enumerate(retry.pages, start=1)
    }
    selected: list[dict] = []
    sources: list[str] = []
    for page_number in sorted(set(primary_by_page) | set(retry_by_page)):
        original = primary_by_page.get(page_number)
        recovered = retry_by_page.get(page_number)
        if original is None:
            chosen, source = recovered, "retry"
        elif recovered is None:
            chosen, source = original, "primary"
        elif _individual_page_score(recovered) > _individual_page_score(original):
            chosen, source = recovered, "retry"
        else:
            chosen, source = original, "primary"
        if chosen is not None:
            selected.append(dict(chosen))
            sources.append(source)
    if not selected:
        return primary
    text = "\n\n".join(
        str(page.get("text") or "").strip()
        for page in selected if str(page.get("text") or "").strip()
    )
    if not text:
        return primary
    source_set = set(sources)
    if source_set == {"primary"}:
        return primary
    if source_set == {"retry"}:
        return retry
    return IsolatedTextResult(
        text=text,
        extraction_method="pagewise_high_fidelity_merge",
        ocr_used=bool(primary.ocr_used or retry.ocr_used),
        pages=tuple(selected),
    )


def _individual_page_score(page: dict) -> tuple[int, int, int, float, int]:
    state = str(page.get("state") or "")
    state_rank = {
        "native_text": 5,
        "ocr_complete": 4,
        "native_low_confidence": 3,
        "ocr_low_confidence": 2,
        "ocr_required": 1,
        "unreadable": 0,
    }.get(state, 0)
    safe = state in {"native_text", "ocr_complete"}
    return (
        int(safe and not page.get("truncated")),
        int(not page.get("truncated")),
        state_rank,
        float(page.get("confidence") or 0),
        len(str(page.get("text") or "")),
    )


async def ingest_vault_file(
    pending_id: str,
    *,
    worker_id: str | None = None,
) -> None:
    """Background task: process a pending ingestion record.

    Wrapped in a top-level try/except (Phase 7 L1) so bugs inside the
    body can't vanish silently — any uncaught exception is logged AND
    best-effort recorded on the PendingIngestionRow so the admin
    dead-letter view surfaces it.
    """
    active_worker_id = worker_id or _ingestion_worker_id()
    try:
        await _ingest_vault_file_inner(
            pending_id,
            worker_id=active_worker_id,
        )
    except IngestionLeaseLostError:
        logger.info(
            "ingestion_worker_fenced",
            pending_id=pending_id,
            worker_id=active_worker_id,
        )
    # rationale: ingestion is background + retriable; log + defer to the retry path
    except Exception as e:
        # Catch-all for bugs the worker body missed. Record on the row
        # if we can so it surfaces in the DLQ — otherwise at least the
        # structlog trail captures it.
        logger.exception(
            "ingestion_task_unhandled_exception",
            pending_id=pending_id, error=str(e),
        )
        try:
            from cyrenza.db import _worker_session_factory
            from cyrenza.models import PendingIngestionRow
            if _worker_session_factory:
                async with _worker_session_factory() as session:
                    from sqlalchemy import update

                    updated = await session.execute(
                        update(PendingIngestionRow)
                        .where(
                            PendingIngestionRow.id == pending_id,
                            PendingIngestionRow.lease_owner_id == active_worker_id,
                        )
                        .values(
                            status="dead_letter",
                            last_error=f"unhandled: {str(e)[:200]}",
                            last_error_detail=str(e),
                            completed_at=datetime.now(UTC),
                            lease_owner_id=None,
                            lease_expires_at=None,
                        )
                    )
                    if int(getattr(updated, "rowcount", 0) or 0):
                        await session.commit()
                    else:
                        await session.rollback()
        # rationale: ingestion is background + retriable; log + defer to the retry path
        except Exception:
            # Truly last resort — the logger.exception above has the
            # full context.
            pass


async def _ingest_vault_file_inner(
    pending_id: str,
    *,
    worker_id: str,
) -> None:
    """Core ingestion body. See module docstring for the state machine
    and the wrapping exception handler in :func:`ingest_vault_file`."""
    from cyrenza.db import _worker_session_factory
    from cyrenza.models import VaultFileRow
    from cyrenza.rag.ingestion import ingest_document
    from cyrenza.rag.vector_store import VectorStoreUnavailable
    from cyrenza.vault.parser_boundary import (
        ParserBoundaryError,
        extract_text_isolated,
    )

    if not _worker_session_factory:
        return

    async with _worker_session_factory() as session:
        pending = await _claim_ingestion(
            session,
            pending_id=pending_id,
            worker_id=worker_id,
        )
        if not pending:
            return
        lease_generation = int(pending.lease_generation)
        now = datetime.now(UTC)

        file_row_entry = await session.get(VaultFileRow, pending.file_id)
        if file_row_entry is None or file_row_entry.deleted_at is not None:
            pending = await _lock_ingestion_lease(
                session,
                pending_id=pending.id,
                worker_id=worker_id,
                lease_generation=lease_generation,
            )
            pending.status = "cancelled"
            pending.completed_at = now
            pending.next_retry_at = None
            pending.last_error = (
                "vault_file_missing" if file_row_entry is None
                else "vault_file_deleted"
            )
            _release_ingestion_lease(pending)
            await session.commit()
            return
        if file_row_entry and file_row_entry.security_status == "clean":
            file_row_entry.indexing_status = "processing"
        await _renew_ingestion_lease(
            session,
            pending_id=pending.id,
            worker_id=worker_id,
            lease_generation=lease_generation,
        )

        try:
            if file_row_entry and file_row_entry.security_status != "clean":
                from sqlalchemy import select

                from cyrenza.models import DealDocumentRow
                from cyrenza.vault.malware import (
                    MalwareScannerUnavailableError,
                    UnsafeVaultFileError,
                    scan_vault_object,
                )
                from cyrenza.vault.storage import promote_quarantined_file

                file_row_entry.security_status = "scanning"
                await _renew_ingestion_lease(
                    session,
                    pending_id=pending.id,
                    worker_id=worker_id,
                    lease_generation=lease_generation,
                )
                try:
                    scan = await scan_vault_object(
                        pending.storage_path,
                        pending.document_type,
                        backend=file_row_entry.storage_backend,
                    )
                except UnsafeVaultFileError as unsafe:
                    message = str(unsafe)[:1000]
                    pending = await _lock_ingestion_lease(
                        session,
                        pending_id=pending.id,
                        worker_id=worker_id,
                        lease_generation=lease_generation,
                    )
                    file_row_entry.status = "rejected"
                    file_row_entry.security_status = "rejected"
                    file_row_entry.security_scan_error = message
                    file_row_entry.security_scanned_at = datetime.now(UTC)
                    file_row_entry.indexing_status = "failed"
                    file_row_entry.indexing_error = "File rejected by security scan"
                    pending.status = "dead_letter"
                    pending.last_error = "security_rejected"
                    pending.last_error_detail = message
                    pending.completed_at = datetime.now(UTC)
                    _release_ingestion_lease(pending)
                    deal_documents = (
                        await session.execute(
                            select(DealDocumentRow).where(
                                DealDocumentRow.vault_file_id == file_row_entry.id,
                            )
                        )
                    ).scalars().all()
                    for document in deal_documents:
                        document.extraction_status = "rejected"
                    await session.commit()
                    logger.warning(
                        "vault_security_rejected",
                        file_id=pending.file_id,
                        reason=message,
                    )
                    return
                except MalwareScannerUnavailableError:
                    file_row_entry.security_status = "pending"
                    raise

                # Verify ownership before the external promotion, not only
                # when persisting the result. Keep the lease row locked until
                # the trusted location and scan result commit together.
                pending = await _lock_ingestion_lease(
                    session, pending_id=pending.id, worker_id=worker_id,
                    lease_generation=lease_generation,
                )
                quarantine_path = file_row_entry.storage_path
                trusted_path = await promote_quarantined_file(
                    file_row_entry.storage_path,
                    backend=file_row_entry.storage_backend,
                )
                file_row_entry.storage_path = trusted_path
                pending.storage_path = trusted_path
                file_row_entry.status = "ready"
                file_row_entry.security_status = "clean"
                file_row_entry.security_scan_engine = scan.engine
                file_row_entry.security_scan_error = None
                file_row_entry.security_scanned_at = datetime.now(UTC)
                file_row_entry.indexing_status = "processing"
                await _promote_latest_clean_version(session, file_row_entry)
                deal_documents = (
                    await session.execute(
                        select(DealDocumentRow).where(
                            DealDocumentRow.vault_file_id == file_row_entry.id,
                            DealDocumentRow.extraction_status.in_(("quarantined", "rejected")),
                        )
                    )
                ).scalars().all()
                for document in deal_documents:
                    document.extraction_status = "pending"
                await _renew_ingestion_lease(
                    session,
                    pending_id=pending.id,
                    worker_id=worker_id,
                    lease_generation=lease_generation,
                )
                if quarantine_path != trusted_path:
                    from cyrenza.vault.storage import delete_blob
                    try:
                        await delete_blob(
                            quarantine_path,
                            backend=file_row_entry.storage_backend,
                        )
                    # rationale: cleanup spans local, GCS, and S3 SDK errors;
                    # the trusted commit must remain successful if cleanup fails
                    except Exception as cleanup_error:
                        logger.warning(
                            "vault_quarantine_cleanup_failed",
                            file_id=file_row_entry.id,
                            error=str(cleanup_error)[:200],
                        )
                await _schedule_cre_document_extraction(
                    session, deal_documents, file_row_entry,
                )

            try:
                isolated = await extract_text_isolated(
                    pending.storage_path,
                    pending.document_type,
                    backend=file_row_entry.storage_backend if file_row_entry else None,
                )
                if _needs_high_fidelity_retry(
                    pending.document_type,
                    isolated.pages,
                ):
                    try:
                        retry = await extract_text_isolated(
                            pending.storage_path,
                            pending.document_type,
                            backend=(
                                file_row_entry.storage_backend
                                if file_row_entry else None
                            ),
                            pages=_unsafe_page_spec(isolated.pages),
                            strategy="hi_fi",
                        )
                        merged = _merge_page_recoveries(isolated, retry)
                        if merged is not isolated:
                            isolated = merged
                            logger.info(
                                "ingestion_high_fidelity_retry_recovered",
                                file_id=pending.file_id,
                                extraction_method=isolated.extraction_method,
                            )
                    except ParserBoundaryError as retry_error:
                        logger.warning(
                            "ingestion_high_fidelity_retry_failed",
                            file_id=pending.file_id,
                            error=str(retry_error)[:200],
                        )
                content = isolated.text
                extraction_method = isolated.extraction_method
                if file_row_entry and isolated.pages:
                    from cyrenza.vault.page_states import replace_page_states
                    await replace_page_states(
                        session,
                        file_row=file_row_entry,
                        extraction_method=extraction_method,
                        pages=isolated.pages,
                    )
                    await session.flush()
                await _renew_ingestion_lease(
                    session,
                    pending_id=pending.id,
                    worker_id=worker_id,
                    lease_generation=lease_generation,
                )
            except ParserBoundaryError as read_err:
                # Broken file — straight to dead_letter (no retry helps
                # a corrupt payload).
                msg = str(read_err)[:1000]
                logger.warning(
                    "ingestion_vault_read_error",
                    file_id=pending.file_id,
                    filename=pending.filename,
                    error=msg,
                )
                pending = await _lock_ingestion_lease(
                    session,
                    pending_id=pending.id,
                    worker_id=worker_id,
                    lease_generation=lease_generation,
                )
                pending.last_error = msg
                pending.last_error_detail = str(read_err)
                pending.status = "dead_letter"
                pending.completed_at = datetime.now(UTC)
                _release_ingestion_lease(pending)
                if file_row_entry:
                    file_row_entry.indexing_status = "failed"
                    file_row_entry.indexing_error = msg
                    file_row_entry.is_indexed = False
                await session.commit()
                return

            # Empty / unextractable content — record, don't retry.
            if not content or len(content.strip()) < 10:
                pending = await _lock_ingestion_lease(
                    session,
                    pending_id=pending.id,
                    worker_id=worker_id,
                    lease_generation=lease_generation,
                )
                pending.status = "completed"
                pending.completed_at = datetime.now(UTC)
                _release_ingestion_lease(pending)
                if file_row_entry:
                    file_row_entry.indexing_status = "unsupported"
                    file_row_entry.indexing_error = "no extractable content"
                    file_row_entry.is_indexed = False
                await session.commit()
                logger.info(
                    "ingestion_unsupported",
                    file_id=pending.file_id,
                    filename=pending.filename,
                )
                return

            if isolated.pages and not _pages_safe_for_indexing(isolated.pages):
                unsafe_pages = [
                    int(page.get("page_number") or 0)
                    for page in isolated.pages
                    if page.get("state") not in {"native_text", "ocr_complete"}
                    or page.get("truncated")
                ]
                pending = await _lock_ingestion_lease(
                    session,
                    pending_id=pending.id,
                    worker_id=worker_id,
                    lease_generation=lease_generation,
                )
                pending.status = "completed"
                pending.completed_at = datetime.now(UTC)
                _release_ingestion_lease(pending)
                if file_row_entry:
                    file_row_entry.indexing_status = "failed"
                    file_row_entry.indexing_error = (
                        "OCR quality gate blocked indexing; unsafe page(s): "
                        + ", ".join(str(page) for page in unsafe_pages[:100])
                    )
                    file_row_entry.is_indexed = False
                await session.commit()
                logger.warning(
                    "ingestion_ocr_quality_blocked",
                    file_id=pending.file_id,
                    unsafe_pages=unsafe_pages,
                )
                return

            domain = "commercial_real_estate"

            # Phase H — thread the two-column classification through.
            # The connector / seeding caller stamped the classification
            # on VaultFileRow.metadata_ via store_and_ingest; pluck
            # them out (or None) and let ingest_document apply its
            # safe defaults.
            _vmeta = (file_row_entry.metadata_ or {}) if file_row_entry else {}
            _prov_source = _vmeta.get("provenance_source")
            _firm_class = _vmeta.get("firm_knowledge_class")

            # Phase H.2 — auto-classify when the caller didn't supply
            # a class (or supplied 'unclassified'). The classifier is
            # fail-open: outage → 'unclassified' + safe default.
            # We persist the result back to the vault row's metadata
            # so a re-ingest doesn't re-burn an LLM call.
            from cyrenza.knowledge.policies import FirmKnowledgeClass
            _needs_classify = (
                not _firm_class
                or _firm_class == FirmKnowledgeClass.UNCLASSIFIED.value
            )
            if _needs_classify and content and file_row_entry:
                try:
                    from cyrenza.knowledge.auto_classifier import (
                        classify_document,
                    )
                    _cls = await classify_document(
                        content=content,
                        source_name=pending.filename,
                    )
                    _firm_class = _cls.firm_knowledge_class
                    # Persist the result + the confidence on the vault
                    # row's metadata so re-ingests reuse it.
                    new_meta = dict(file_row_entry.metadata_ or {})
                    new_meta["firm_knowledge_class"] = _firm_class
                    new_meta["firm_knowledge_class_confidence"] = (
                        _cls.confidence
                    )
                    new_meta["firm_knowledge_class_reason"] = _cls.reason
                    file_row_entry.metadata_ = new_meta
                # rationale: auto-classifier failure shouldn't block
                # ingest — fall through with the safe default.
                except Exception as _classify_err:
                    logger.warning(
                        "auto_classifier_path_failed",
                        file_id=pending.file_id,
                        error=str(_classify_err)[:200],
                    )
            try:
                # Index replacement is an effect, not a harmless read. A
                # successor must not be admitted while this worker replaces
                # the source's vectors; a stale worker must stop beforehand.
                pending = await _lock_ingestion_lease(
                    session, pending_id=pending.id, worker_id=worker_id,
                    lease_generation=lease_generation,
                )
                chunk_count = await ingest_document(
                    content=content,
                    source_id=pending.file_id,
                    source_name=pending.filename,
                    tenant_id=pending.tenant_id,
                    domain=domain,
                    db=session,
                    provenance_source=_prov_source,
                    firm_knowledge_class=_firm_class,
                )
            except VectorStoreUnavailable as vsu:
                # Infrastructure — schedule a backoff retry instead of
                # burning an attempt. Re-entered by the boot-time
                # retry_pending_ingestions and the reconciler's
                # requeue_stuck_ingestions once next_retry_at elapses.
                logger.warning(
                    "ingestion_vector_unavailable",
                    file_id=pending.file_id,
                    error=str(vsu),
                )
                pending = await _lock_ingestion_lease(
                    session,
                    pending_id=pending.id,
                    worker_id=worker_id,
                    lease_generation=lease_generation,
                )
                pending.attempts = max(0, pending.attempts - 1)
                pending.retry_count = (pending.retry_count or 0) + 1
                pending.next_retry_at = _compute_next_retry_at(pending.retry_count)
                pending.status = "retrying"
                pending.last_error = f"vector_store_unavailable: {str(vsu)[:200]}"
                _release_ingestion_lease(pending)
                await session.commit()
                return

            await _renew_ingestion_lease(
                session,
                pending_id=pending.id,
                worker_id=worker_id,
                lease_generation=lease_generation,
            )

            # A user may move evidence to Trash while OCR or embedding is in
            # flight. Never resurrect searchable derivatives for a deleted
            # file after the delete endpoint already removed them.
            if file_row_entry:
                await session.refresh(file_row_entry)
                if file_row_entry.deleted_at is not None:
                    try:
                        from cyrenza.rag.vector_store import get_vector_store
                        store = await get_vector_store()
                        await store.delete_by_source(
                            pending.file_id, pending.tenant_id,
                        )
                    # rationale: deletion cleanup spans the configured vector
                    # backend and is best-effort after the file was trashed.
                    except Exception as cleanup_error:
                        logger.warning(
                            "deleted_file_post_ingestion_cleanup_failed",
                            file_id=pending.file_id,
                            error=str(cleanup_error)[:200],
                        )
                    pending = await _lock_ingestion_lease(
                        session,
                        pending_id=pending.id,
                        worker_id=worker_id,
                        lease_generation=lease_generation,
                    )
                    pending.status = "cancelled"
                    pending.completed_at = datetime.now(UTC)
                    pending.next_retry_at = None
                    pending.last_error = "vault_file_deleted_during_ingestion"
                    _release_ingestion_lease(pending)
                    await session.commit()
                    return

            # Success — flip statuses.
            pending = await _lock_ingestion_lease(
                session,
                pending_id=pending.id,
                worker_id=worker_id,
                lease_generation=lease_generation,
            )
            if file_row_entry:
                file_row_entry.is_indexed = True
                file_row_entry.chunk_count = chunk_count
                file_row_entry.indexing_status = "indexed"
                file_row_entry.indexed_at = datetime.now(UTC)
                if isinstance(extraction_method, str) and extraction_method.endswith("_partial"):
                    file_row_entry.indexing_error = (
                        f"partial: {extraction_method} — content truncated at OCR budget"
                    )
                else:
                    file_row_entry.indexing_error = None

                # Tier C1 — entity-graph extraction. Regex pre-filter
                # short-circuits docs with no obvious entity surface;
                # classifier is Haiku-tier + best-effort so failures
                # never block ingest.
                try:
                    from cyrenza.knowledge.document_graph import (
                        extract_and_store_entities,
                    )
                    await extract_and_store_entities(
                        file_row=file_row_entry,
                        content=content, db=session,
                    )
                # rationale: entity extraction is best-effort; log + defer
                except Exception as _ee_err:
                    logger.debug(
                        "entity_extraction_skipped",
                        file_id=pending.file_id,
                        error=str(_ee_err)[:200],
                    )

            pending.status = "completed"
            pending.completed_at = datetime.now(UTC)
            pending.next_retry_at = None
            _release_ingestion_lease(pending)
            parent_id_for_cleanup = (
                file_row_entry.parent_file_id if file_row_entry else None
            )
            await session.commit()
            logger.info(
                "ingestion_complete",
                file_id=pending.file_id,
                filename=pending.filename,
                chunks=chunk_count,
            )

            if parent_id_for_cleanup:
                _schedule_old_version_cleanup(
                    parent_id=parent_id_for_cleanup,
                    tenant_id=pending.tenant_id,
                )

        # rationale: ingestion is background + retriable; log + defer to the retry path
        except Exception as e:
            await session.rollback()
            try:
                pending = await _lock_ingestion_lease(
                    session,
                    pending_id=pending_id,
                    worker_id=worker_id,
                    lease_generation=lease_generation,
                )
            except IngestionLeaseLostError:
                return
            file_row_entry = await session.get(VaultFileRow, pending.file_id)
            logger.error(
                "ingestion_failed",
                file_id=pending.file_id,
                filename=pending.filename,
                attempt=pending.attempts,
                error=str(e),
            )
            pending.last_error = str(e)[:1000]
            pending.last_error_detail = str(e)
            if pending.attempts >= pending.max_attempts:
                # Phase 7 M7: terminal failure becomes ``dead_letter``
                # instead of ``failed`` so the admin DLQ view can
                # surface it with full error detail and offer manual
                # retry. (Old ``failed`` is kept for anything already
                # classified before Phase 7.)
                pending.status = "dead_letter"
                pending.completed_at = datetime.now(UTC)
                pending.next_retry_at = None
                if file_row_entry:
                    file_row_entry.indexing_status = "failed"
                    file_row_entry.indexing_error = str(e)[:1000]
                    file_row_entry.is_indexed = False
            else:
                # Phase 7 M7: exponential-backoff retry.
                pending.retry_count = (pending.retry_count or 0) + 1
                pending.next_retry_at = _compute_next_retry_at(
                    pending.retry_count,
                )
                pending.status = "retrying"
            _release_ingestion_lease(pending)
            await session.commit()


async def _schedule_cre_document_extraction(
    session, deal_documents, vault_file,
) -> None:
    """Commit durable CRE work only after the Vault source is clean."""
    from cyrenza.cre.deal_documents import schedule_deal_document_ingestion
    from cyrenza.cre.document_processing import enqueue_ready_deal_document

    scheduled = []
    for document in deal_documents:
        run = await enqueue_ready_deal_document(
            session, document=document, vault_file=vault_file,
        )
        if run is not None:
            scheduled.append((document, run.id))
    await session.commit()
    for document, run_id in scheduled:
        schedule_deal_document_ingestion(
            document, vault_file, run_id=run_id,
        )


def _schedule_old_version_cleanup(*, parent_id: str, tenant_id: str) -> None:
    """Schedule an asyncio task that removes the parent version's
    Weaviate chunks.

    Phase 7 L1: the cleanup body is wrapped in try/except so a bug
    can't kill the task silently. Logged at ``warning`` because the
    cleanup is best-effort — the orphan-vector reconciler sweeps any
    stragglers on its 15-minute cadence.
    """
    async def _cleanup() -> None:
        try:
            from cyrenza.rag.vector_store import get_vector_store
            store = await get_vector_store()
            deleted = await store.delete_by_source(parent_id, tenant_id)
            logger.info(
                "vault_old_version_chunks_deleted",
                parent_file_id=parent_id, chunks_deleted=deleted,
            )
        # rationale: ingestion is background + retriable; log + defer to the retry path
        except Exception as e:
            logger.warning(
                "vault_old_version_cleanup_failed",
                parent_file_id=parent_id, error=str(e),
            )

    async def _wrapped() -> None:
        try:
            await _cleanup()
        # rationale: ingestion is background + retriable; log + defer to the retry path
        except Exception as e:
            # Shouldn't reach — _cleanup swallows. Belt + braces.
            logger.exception(
                "vault_old_version_cleanup_unhandled",
                parent_file_id=parent_id, error=str(e),
            )

    from cyrenza.observability.task_manager import spawn as _spawn_task
    _spawn_task(f"vault_old_version_cleanup:{parent_id}", _wrapped())


async def retry_pending_ingestions() -> None:
    """On startup, retry any ingestions that were pending or interrupted.

    Phase 7 M7: filters ``next_retry_at <= now`` so rows scheduled for
    future retry aren't fired prematurely at boot. Dead-letter rows
    are never re-fired from here — they require manual admin action.
    """
    from sqlalchemy import select

    from cyrenza.db import _worker_session_factory
    from cyrenza.models import PendingIngestionRow

    if not _worker_session_factory:
        return

    async with _worker_session_factory() as session:
        now = datetime.now(UTC)
        stmt = select(PendingIngestionRow).where(
            PendingIngestionRow.status.in_(["pending", "processing", "retrying"]),
            PendingIngestionRow.attempts < PendingIngestionRow.max_attempts,
        )
        result = await session.execute(stmt)
        pending_rows = result.scalars().all()

        # In Python we apply the next_retry_at gate — SQLite drops tz
        # info so we normalise here.
        def _ready(row) -> bool:
            if row.next_retry_at is None:
                return True
            retry_at = row.next_retry_at
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)
            return retry_at <= now

        ready = [r for r in pending_rows if _ready(r)]

        if ready:
            logger.info(f"Retrying {len(ready)} pending ingestions from prior run")
            from cyrenza.observability.task_manager import spawn as _spawn_task
            for row in ready:
                _spawn_task(
                    f"vault_ingest_retry:{row.id}",
                    ingest_vault_file(pending_id=row.id),
                )


def _ingestion_row_is_stuck(row, *, now: datetime, stuck_before: datetime) -> bool:
    """Should a PERIODIC re-drain re-fire this row?

    Unlike the boot-time :func:`retry_pending_ingestions` (which re-fires every
    ready row once), the scheduler ticks every 60s, so it must NOT re-spawn an
    ingest that is still in flight — that would double-ingest a file mid-index.
    A row is only "stuck" (worth re-firing) when:

      * ``retrying`` — its ``next_retry_at`` backoff has elapsed (explicitly
        scheduled for another attempt), or
      * ``processing`` — its ``started_at`` is older than ``stuck_before`` (a
        crashed / abandoned in-flight ingest, e.g. a pod restart), or
      * ``pending`` — its ``created_at`` is older than ``stuck_before`` (the
        immediate upload-time spawn never picked it up).

    Fresh ``pending`` / ``processing`` rows (recent timestamps) are skipped so a
    file that is actively indexing is never re-fired.
    """
    if row.status == "retrying":
        ra = row.next_retry_at
        if ra is None:
            return True
        if ra.tzinfo is None:
            ra = ra.replace(tzinfo=UTC)
        return ra <= now
    ref = row.started_at if row.status == "processing" else row.created_at
    if ref is None:
        return row.status == "pending"
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    return ref < stuck_before


async def retry_stuck_ingestions(*, stuck_after_minutes: int = 15) -> int:
    """Periodic re-drain of STUCK vault ingestions, for the scheduler tick.

    The boot-time :func:`retry_pending_ingestions` only ran once at startup, so a
    ``PendingIngestionRow`` that failed or stalled AFTER boot (transient embed
    error, pod restart mid-ingest) was never retried until the next deploy. This
    ticks it like the firm-knowledge drainer, but with a staleness guard
    (:func:`_ingestion_row_is_stuck`) so a 60s cadence can't double-ingest a file
    that is still indexing. Self-contained on the worker database identity.
    Returns the number of rows re-fired.
    """
    from datetime import timedelta

    from sqlalchemy import select

    from cyrenza.db import _worker_session_factory
    from cyrenza.models import PendingIngestionRow

    if not _worker_session_factory:
        return 0

    now = datetime.now(UTC)
    stuck_before = now - timedelta(minutes=stuck_after_minutes)
    async with _worker_session_factory() as session:
        rows = (
            await session.execute(
                select(PendingIngestionRow).where(
                    PendingIngestionRow.status.in_(["pending", "processing", "retrying"]),
                    PendingIngestionRow.attempts < PendingIngestionRow.max_attempts,
                )
            )
        ).scalars().all()

        ready = [r for r in rows if _ingestion_row_is_stuck(r, now=now, stuck_before=stuck_before)]
        if ready:
            from cyrenza.observability.task_manager import spawn as _spawn_task
            for row in ready:
                _spawn_task(
                    f"vault_ingest_stuck_retry:{row.id}",
                    ingest_vault_file(pending_id=row.id),
                )
            logger.info("vault_stuck_ingestions_redrained", count=len(ready))
        return len(ready)


async def _promote_latest_clean_version(session, candidate) -> None:
    """Serialize one version chain; slow older scans cannot become current."""
    from sqlalchemy import select, update

    from cyrenza.cre.deal_documents import invalidate_replaced_vault_evidence
    from cyrenza.models import VaultFileRow

    if candidate.status != "ready" or candidate.security_status != "clean":
        raise ValueError("Only a clean stored version can become current")
    # Do not flush a candidate before the chain lock: two candidate-row locks
    # acquired in opposing order would deadlock when updating currentness.
    with session.no_autoflush:
        root_id = candidate.id
        parent_id = candidate.parent_file_id
        ancestors = {root_id}
        while parent_id:
            if parent_id in ancestors or len(ancestors) >= 1000:
                raise ValueError("Document version lineage is cyclic or exceeds its safety bound")
            ancestor = (await session.execute(select(
                VaultFileRow.id, VaultFileRow.parent_file_id,
            ).where(
                VaultFileRow.id == parent_id, VaultFileRow.tenant_id == candidate.tenant_id,
                VaultFileRow.workspace_id == candidate.workspace_id,
            ))).one_or_none()
            if ancestor is None:
                raise ValueError("Document version lineage is incomplete")
            root_id, parent_id = ancestor
            ancestors.add(root_id)
        await session.scalar(select(VaultFileRow.id).where(
            VaultFileRow.id == root_id, VaultFileRow.tenant_id == candidate.tenant_id,
        ).with_for_update())
        ids, frontier = {root_id}, {root_id}
        while frontier:
            children = set((await session.scalars(select(VaultFileRow.id).where(
                VaultFileRow.tenant_id == candidate.tenant_id,
                VaultFileRow.workspace_id == candidate.workspace_id,
                VaultFileRow.parent_file_id.in_(frontier),
            ).limit(1001))).all())
            frontier = children-ids
            ids.update(children)
            if len(ids) > 1000:
                raise ValueError("Document version lineage exceeds its safety bound")
        records = (await session.execute(select(
            VaultFileRow.id, VaultFileRow.version, VaultFileRow.status,
            VaultFileRow.security_status, VaultFileRow.deleted_at,
            VaultFileRow.is_latest, VaultFileRow.content_hash,
        ).where(VaultFileRow.id.in_(ids), VaultFileRow.tenant_id == candidate.tenant_id))).all()
    clean = [record for record in records if record.deleted_at is None and (
        record.id == candidate.id or (record.status == "ready" and record.security_status == "clean")
    )]
    if not clean:
        raise ValueError("No accessible clean document version remains")
    winner = max(clean, key=lambda record: record.version)
    if sum(record.version == winner.version for record in clean) != 1:
        raise ValueError("Document lineage contains conflicting version numbers")
    old_current = [record.id for record in records if record.is_latest and record.id != winner.id]
    await session.execute(update(VaultFileRow).where(
        VaultFileRow.id.in_(ids), VaultFileRow.tenant_id == candidate.tenant_id,
    ).values(is_latest=(VaultFileRow.id == winner.id)).execution_options(synchronize_session="fetch"))
    for previous_id in old_current:
        from cyrenza.collections import carry_collection_replacement

        await carry_collection_replacement(session=session, previous_file_id=previous_id,
                                          replacement_file_id=winner.id)
        await invalidate_replaced_vault_evidence(
            session, previous_file_id=previous_id, replacement_file_id=winner.id,
            replacement_hash=winner.content_hash,
        )


async def store_and_ingest(
    filename: str,
    content_bytes: bytes,
    doc_type: str,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    folder: str | None,
    session,
    source_connector: str | None = None,
    source_connector_id: str | None = None,
    source_reference: str | None = None,
    source_path: str | None = None,
    *,
    provenance_source: str | None = None,
    firm_knowledge_class: str | None = None,
    source_lineage: str | None = None,
) -> str:
    """Store a file in Vault and trigger background RAG ingestion.

    Convenience function for connectors: handles VaultFileRow creation,
    PendingIngestionRow, commit, and background task in one call.

    Phase 7 Tranche 1 parity: sanitises filename, validates magic
    bytes, pins ``storage_backend`` / ``content_type`` on the row,
    two-phase commit. Mirrors the guarantees of
    ``cyrenza.vault.storage.store_file``.

    Phase H (2026-05-16) — connector implementations pass their
    per-resource classification through:

      * Deal memos             → firm_knowledge_class='firm_generated'
      * Legacy underwriting    → firm_knowledge_class='firm_authored_legacy'
      * SEC filings/appraisals → firm_knowledge_class='external_reference'

    Default values match the safe ``user_upload`` /
    ``unclassified`` pair so callers that haven't been updated
    keep working unchanged. The pending-ingestion task stores both
    values on the PendingIngestionRow metadata + threads them into
    ``ingest_document`` when the background task picks the file up.

    ``source_lineage`` is an internal native-capture identity, resolved by an
    authorized host binding rather than inferred from a filename. It reuses
    this same quarantine and version chain without pretending to be a source
    connector. Callers must authorize that identity before invoking intake.

    Returns the file_id.
    """
    from sqlalchemy import select

    from cyrenza.config import get_settings
    from cyrenza.models import VaultFileRow, VaultFolderRow
    from cyrenza.security.file_validation import validate_file_content
    from cyrenza.security.purge_lock import require_account_write_access
    from cyrenza.vault.safename import UnsafeFilenameError, sanitize_filename
    from cyrenza.vault.storage import _detect_content_type, ensure_upload_ingestion, upload_bytes

    if source_lineage is not None:
        if (
            not isinstance(source_lineage, str)
            or not source_lineage.strip()
            or len(source_lineage) > 200
            or source_lineage != source_lineage.strip()
            or any(ord(character) < 32 for character in source_lineage)
        ):
            raise ValueError("Native source lineage must be a nonempty bounded identity")
        if any(value is not None for value in (source_connector, source_connector_id, source_reference)):
            raise ValueError("Native source lineage cannot impersonate a source connector")

    await require_account_write_access(session, user_id, tenant_id=tenant_id)
    # B1: sanitise filename before interpolation into the storage path.
    try:
        filename = sanitize_filename(filename)
    except UnsafeFilenameError as e:
        raise ValueError(f"Invalid filename: {e}") from e

    # H5: magic-byte content validation.
    try:
        validate_file_content(content_bytes, doc_type, filename=filename)
    except ValueError:
        # Re-raise unchanged — the caller (connector sync) decides how
        # to surface.
        raise

    settings = get_settings()
    selected_backend = (settings.storage_backend or "local").lower()
    content_type = _detect_content_type(content_bytes, doc_type)

    content_hash = hashlib.sha256(content_bytes).hexdigest()
    versioned_source = source_lineage is not None or bool(source_connector_id and source_reference)
    if versioned_source and session.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text

        # Serialize source-version reservation, including the first insert
        # where there is no file row to lock yet. This uses the existing DB;
        # no extra queue, source store or user-facing workflow is introduced.
        source_key = json.dumps([
            "native_vault_source", tenant_id, workspace_id, user_id, source_lineage,
        ] if source_lineage is not None else [
            "connector_vault_source", tenant_id, workspace_id,
            source_connector_id, source_reference,
        ])
        lock_key = int.from_bytes(
            hashlib.sha256(source_key.encode()).digest()[:8], "big", signed=True,
        )
        await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})
    resolved_folder_id: str | None = None
    if folder:
        folder_row = await session.get(VaultFolderRow, folder)
        if (
            folder_row is not None
            and folder_row.tenant_id == tenant_id
            and folder_row.workspace_id == workspace_id
            and folder_row.deleted_at is None
        ):
            resolved_folder_id = folder_row.id
        else:
            from cyrenza.vault.folders import ensure_folder_path
            resolved_folder_id = (await ensure_folder_path(
                path=folder,
                workspace_id=workspace_id,
                tenant_id=tenant_id,
                owner_id=user_id,
                db=session,
            )).id

    previous_version: VaultFileRow | None = None
    if versioned_source:
        source_conditions = [
            VaultFileRow.metadata_["source_lineage"].as_string() == source_lineage,
            VaultFileRow.owner_id == user_id,
        ] if source_lineage is not None else [
            VaultFileRow.metadata_["source_connector_id"].as_string() == source_connector_id,
            VaultFileRow.metadata_["source_reference"].as_string() == source_reference,
        ]
        previous_version = await session.scalar(
            select(VaultFileRow).where(
                VaultFileRow.tenant_id == tenant_id,
                VaultFileRow.workspace_id == workspace_id,
                VaultFileRow.deleted_at.is_(None),
                *source_conditions,
            ).order_by(
                VaultFileRow.version.desc(), VaultFileRow.created_at.desc(), VaultFileRow.id,
            ).limit(1).with_for_update().execution_options(populate_existing=True)
        )
        if (
            previous_version and previous_version.content_hash == content_hash
            and previous_version.status in {"ready", "quarantined", "rejected"}
        ):
            if previous_version.status=="quarantined":
                await ensure_upload_ingestion(session,previous_version.id)
            logger.info(
                "native_source_unchanged" if source_lineage is not None else "connector_source_unchanged",
                connector_id=source_connector_id,
                source_reference=source_reference,
                file_id=previous_version.id,
            )
            await session.commit()  # Release the reservation lock on the unchanged-source path.
            return previous_version.id

    file_id = str(uuid.uuid4())
    storage_path = (
        f"quarantine/vault/{tenant_id}/{workspace_id}/{file_id}/{filename}"
    )

    metadata = {}
    if source_lineage is not None:
        metadata["source_lineage"] = source_lineage
    if source_connector:
        metadata["source_connector"] = source_connector
    if source_connector_id:
        metadata["source_connector_id"] = source_connector_id
    if source_reference:
        metadata["source_reference"] = source_reference
    if source_path:
        metadata["source_path"] = source_path

    # Phase H.2 — folder-classification lookup. When an admin has
    # tagged the destination folder, every new upload inherits the
    # tag (skipping the per-file LLM classifier call for trusted
    # folders). The caller-supplied kwargs win when explicitly
    # provided; folder defaults fill in the gaps.
    _folder_prov: str | None = None
    _folder_class: str | None = None
    if resolved_folder_id:
        try:
            from sqlalchemy import select as _select

            from cyrenza.models import FolderClassificationRow
            _fc_stmt = _select(FolderClassificationRow).where(
                FolderClassificationRow.tenant_id == tenant_id,
                FolderClassificationRow.folder_id == resolved_folder_id,
            )
            _fc_row = (await session.execute(_fc_stmt)).scalar_one_or_none()
            if _fc_row:
                _folder_class = _fc_row.firm_knowledge_class
                _folder_prov = _fc_row.provenance_source
        # rationale: folder-classification lookup is best-effort; on
        # DB blip we fall through to caller-supplied / auto-classifier
        # path so ingest never fails on a tag-lookup hiccup.
        except Exception:
            pass

    # Phase H (2026-05-16) — stamp the two-column classification on
    # the vault row's metadata so the background ingestion task can
    # read it back when the file gets processed. We don't add new
    # columns to PendingIngestionRow because the data is per-file (not
    # per-attempt) and VaultFileRow.metadata_ JSONB already exists.
    # Precedence: caller-supplied > folder-tag > ingest_document
    # default (= user_upload + unclassified).
    _resolved_prov = provenance_source or _folder_prov
    _resolved_class = firm_knowledge_class or _folder_class
    if _resolved_prov:
        metadata["provenance_source"] = _resolved_prov
    if _resolved_class:
        metadata["firm_knowledge_class"] = _resolved_class

    # Reserve the identity before storage; retries keep the same object key.
    reuse_failed_upload = bool(
        previous_version and previous_version.content_hash == content_hash
        and previous_version.status in {"pending", "failed"}
    )
    file_row = previous_version if reuse_failed_upload else VaultFileRow(
        id=file_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        filename=filename,
        document_type=doc_type,
        content_type=content_type,
        size_bytes=len(content_bytes),
        storage_path=storage_path,
        storage_backend=selected_backend,
        content_hash=content_hash,
        owner_id=user_id,
        # Phase H.2 (2026-05-16) — VaultFileRow's column is
        # ``folder_id`` (FK to vault_folders), not ``folder``. The
        # pre-Phase-H call site passed ``folder=folder`` which the
        # ORM rejected as an unknown kwarg — silently fine when the
        # caller passed ``folder=None`` (most upload paths), but
        # broken the moment a connector or test threaded a real
        # folder id through. Now corrected.
        folder_id=resolved_folder_id,
        metadata_=metadata,
        status="pending",
        version=(previous_version.version + 1) if previous_version else 1,
        parent_file_id=previous_version.id if previous_version else None,
        is_latest=previous_version is None,
    )
    assert file_row is not None
    if reuse_failed_upload:
        file_id, storage_path = file_row.id, file_row.storage_path
        selected_backend = file_row.storage_backend or selected_backend
        file_row.status = "pending"
        file_row.security_status = "pending"
        file_row.indexing_error = None
    session.add(file_row)
    await session.commit()

    try:
        await require_account_write_access(session, user_id, tenant_id=tenant_id)
        # Two retries may target the same pending reservation. Only one writes
        # its bytes; the next observes the completed quarantine handoff.
        await session.refresh(file_row, with_for_update=True)
        if file_row.status in {"ready", "quarantined", "rejected"}:
            if file_row.status=="quarantined":
                await ensure_upload_ingestion(session,file_row.id)
            await session.commit()
            return file_row.id
        await upload_bytes(
            content_bytes, storage_path, backend=selected_backend,
        )
    # rationale: ingestion is background + retriable; log + defer to the retry path
    except Exception:
        file_row.status = "failed"
        await session.commit()
        raise

    file_row.status = "quarantined"
    file_row.security_status = "pending"
    file_row.indexing_status = "quarantined"

    # Quarantine status and its ingestion receipt commit together. A crash
    # before this commit leaves the pending reservation available for retry.
    pending = await ensure_upload_ingestion(session,file_id)
    await session.commit()

    from cyrenza.observability.task_manager import spawn as _spawn_task
    _spawn_task(
        f"vault_ingest:{pending.id}",
        ingest_vault_file(pending_id=pending.id),
    )

    return file_id


async def requeue_stuck_ingestions(
    *,
    stale_after_minutes: int = 30,
    batch_cap: int = 50,
) -> int:
    """Re-fire due rows only after their worker lease is reclaimable.

      * ``retrying`` whose ``next_retry_at`` has elapsed — the failure
        paths set the backoff and return; no live worker re-enters on
        its own (the pre-2026-06-12 "next-tick pickup" never existed).
      * ``pending`` rows older than ``stale_after_minutes``.
      * ``processing`` rows whose renewable lease expired.

    A processing row with an active lease is never scheduled. Legacy
    processing rows without a lease are reset to pending only after the old
    staleness threshold. The atomic claim still decides which worker runs.
    Dead-letter and attempt-exhausted rows stay manual, same as the
    boot-time drain. ``batch_cap`` bounds the spawn burst after a long
    outage; the next sweep picks up the remainder. Returns the count
    re-fired.
    """
    from sqlalchemy import select

    from cyrenza.db import _worker_session_factory
    from cyrenza.models import PendingIngestionRow

    if not _worker_session_factory:
        return 0

    now = datetime.now(UTC)

    def _aware(dt: datetime | None) -> datetime | None:
        if dt is None:
            return None
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)

    stale_cutoff = now - timedelta(minutes=stale_after_minutes)

    async with _worker_session_factory() as session:
        stmt = select(PendingIngestionRow).where(
            PendingIngestionRow.status.in_(["pending", "processing", "retrying"]),
            PendingIngestionRow.attempts < PendingIngestionRow.max_attempts,
        )
        rows = (await session.execute(stmt)).scalars().all()

        ready: list[PendingIngestionRow] = []
        for row in rows:
            if row.status == "retrying":
                retry_at = _aware(row.next_retry_at)
                if retry_at is None or retry_at <= now:
                    ready.append(row)
            elif row.status == "pending":
                anchor = _aware(row.started_at) or _aware(row.created_at)
                if anchor is not None and anchor <= stale_cutoff:
                    ready.append(row)
            else:
                lease_expires = _aware(row.lease_expires_at)
                if lease_expires is not None and lease_expires <= now:
                    ready.append(row)
                elif lease_expires is None:
                    # One-time recovery for rows created before leased workers.
                    anchor = _aware(row.heartbeat_at) or _aware(
                        row.started_at
                    ) or _aware(row.updated_at)
                    if anchor is not None and anchor <= stale_cutoff:
                        row.status = "pending"
                        ready.append(row)

        ready = ready[:batch_cap]
        if not ready:
            return 0

        await session.commit()

        logger.info(
            "ingestion_requeue_stuck",
            count=len(ready),
            statuses=sorted({r.status for r in ready}),
        )
        from cyrenza.observability.task_manager import spawn as _spawn_task
        for row in ready:
            _spawn_task(
                f"vault_ingest_requeue:{row.id}",
                ingest_vault_file(pending_id=row.id),
            )
        return len(ready)
