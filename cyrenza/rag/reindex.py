"""Re-indexing management — re-ingest all documents with the current
chunking strategy.

Phase 7 Tranche 3 (M8 + M9):

* Per-file transactional boundary: each file reindex commits on
  success OR rolls back on failure. A mid-batch failure no longer
  leaves ``chunk_count`` half-updated for the rest of the batch.
* Soft-deleted files are excluded from the select so trash rows
  don't get re-embedded (wasted spend + they'd re-surface in search
  until the 30-day hard delete).
* Pre-remediation the code referenced ``file_row.domain`` which does
  not exist on ``VaultFileRow``; the domain is carried on
  ``WorkspaceRow``. Fixed here alongside the reliability work.
"""

from __future__ import annotations

from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import VaultFileRow
from cyrenza.vault.storage import read_file_bytes

logger = structlog.get_logger(__name__)


async def _resolve_workspace_domain(
    workspace_id: str, db: AsyncSession,
) -> str:
    """Lookup the domain / industry for a workspace. Returns "" when
    the workspace has no industry set or the row is missing."""
    try:
        from cyrenza.models import WorkspaceRow
        ws = await db.get(WorkspaceRow, workspace_id)
        return (ws.industry or "") if ws else ""
    # rationale: reindex best-effort; partial reindex better than aborted sweep
    except Exception:
        return ""


async def reindex_all_documents(
    tenant_id: str,
    db: AsyncSession,
    batch_size: int = 50,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """Re-ingest all indexed documents for a tenant.

    Returns a summary ``{total_files, success, failed, skipped,
    total_chunks}``. Individual file failures are captured in the
    ``failed`` count + structlog trail; they never block other files.
    """
    from cyrenza.rag.ingestion import ingest_document

    filters = [
        VaultFileRow.tenant_id == tenant_id,
        VaultFileRow.is_indexed == True,  # noqa: E712
        # Phase 7 M9: exclude soft-deleted rows from reindex so trash
        # content doesn't get re-embedded (or re-surface in search
        # until the 30-day hard delete).
        VaultFileRow.deleted_at.is_(None),
        # Phase 7 B2: only readied rows — PENDING/FAILED are transients.
        VaultFileRow.status == "ready",
    ]
    if workspace_id:
        filters.append(VaultFileRow.workspace_id == workspace_id)

    stmt = select(VaultFileRow).where(*filters).order_by(VaultFileRow.created_at)
    result = await db.execute(stmt)
    files = result.scalars().all()

    total = len(files)
    success = 0
    failed = 0
    skipped = 0
    total_chunks = 0

    logger.info("reindex_started", tenant_id=tenant_id, total_files=total)

    # Cache workspace → domain lookups so we don't round-trip per file.
    domain_cache: dict[str, str] = {}

    for i in range(0, total, batch_size):
        batch = files[i : i + batch_size]
        for file_row in batch:
            try:
                # Phase 7 M8: per-file transactional boundary. Only the
                # current file's chunk_count update rolls back on
                # failure — files 1..N-1 stay committed.
                ws_id = file_row.workspace_id
                if ws_id not in domain_cache:
                    domain_cache[ws_id] = await _resolve_workspace_domain(
                        ws_id, db,
                    )
                domain = domain_cache[ws_id]

                content_bytes = await read_file_bytes(
                    file_row.storage_path,
                    backend=file_row.storage_backend,
                )
                content = content_bytes.decode("utf-8", errors="replace")

                chunks = await ingest_document(
                    content=content,
                    source_id=file_row.id,
                    source_name=file_row.filename,
                    tenant_id=tenant_id,
                    domain=domain,
                    use_hierarchical=True,
                    db=db,
                )

                file_row.chunk_count = chunks
                total_chunks += chunks
                success += 1
                # Commit per file so a later failure doesn't unwind
                # successful reindexes.
                await db.commit()

            # rationale: reindex best-effort; partial reindex better than aborted sweep
            except Exception as e:
                # Roll back anything uncommitted for this file and
                # continue to the next one.
                try:
                    await db.rollback()
                # rationale: reindex best-effort; partial reindex better than aborted sweep
                except Exception:
                    pass
                logger.error(
                    "reindex_file_failed",
                    file_id=file_row.id,
                    filename=file_row.filename,
                    error=str(e),
                )
                failed += 1

        logger.info(
            "reindex_batch_complete",
            progress=f"{min(i + batch_size, total)}/{total}",
        )

    summary = {
        "total_files": total,
        "success": success,
        "failed": failed,
        "skipped": skipped,
        "total_chunks": total_chunks,
    }
    logger.info("reindex_complete", **summary)
    return summary
