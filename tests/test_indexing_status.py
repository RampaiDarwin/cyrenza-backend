"""Phase 4 — vault indexing-status state machine.

Exercises the end-to-end state transitions on ``VaultFileRow.indexing_status``
and the richer ``PendingIngestionRow`` instrumentation. The ingestion task
is driven directly (bypassing the HTTP layer) to avoid coupling these unit
tests to the full app lifespan.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza import models as _models  # noqa: F401 — ensure tables register


async def _seed_file(db_session, *, tenant="t1", ws="w1", user="u1"):
    from cyrenza.models import PendingIngestionRow, VaultFileRow

    file_id = str(uuid.uuid4())
    file_row = VaultFileRow(
        id=file_id,
        tenant_id=tenant,
        workspace_id=ws,
        filename="report.pdf",
        document_type="pdf",
        size_bytes=1024,
        storage_path=f"vault/{tenant}/{ws}/{file_id}/report.pdf",
        owner_id=user,
        security_status="clean",
        status="ready",
    )
    db_session.add(file_row)
    pending = PendingIngestionRow(
        file_id=file_id,
        tenant_id=tenant,
        workspace_id=ws,
        storage_path=file_row.storage_path,
        filename=file_row.filename,
        document_type="pdf",
        status="pending",
    )
    db_session.add(pending)
    await db_session.commit()
    return file_row, pending


def _patch_session_factory(db_session):
    """Return a context manager that replaces the module-level session
    factory used inside ``ingest_vault_file`` with one that yields the
    test's in-memory session."""

    class _Factory:
        def __call__(self, *a, **kw):
            return self

        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *exc):
            return False

    return patch("cyrenza.db._worker_session_factory", _Factory())


def _isolated_result(text: str):
    from cyrenza.vault.parser_boundary import IsolatedTextResult

    return IsolatedTextResult(
        text=text,
        extraction_method="digital",
        ocr_used=False,
        pages=(),
    )


class TestStatusTransitions:
    @pytest.mark.asyncio
    async def test_new_row_defaults_pending(self, db_session):
        file_row, _ = await _seed_file(db_session)
        assert file_row.indexing_status == "pending"
        assert file_row.is_indexed is False
        assert file_row.security_status == "clean"

    @pytest.mark.asyncio
    async def test_transitions_to_indexed_on_success(self, db_session):
        from cyrenza.vault.ingestion_task import ingest_vault_file

        _, pending = await _seed_file(db_session)

        with _patch_session_factory(db_session), \
             patch(
                "cyrenza.vault.parser_boundary.extract_text_isolated",
                new=AsyncMock(return_value=_isolated_result(
                    "real extracted content " * 50,
                )),
             ), \
             patch(
                "cyrenza.rag.ingestion.ingest_document",
                new=AsyncMock(return_value=12),
             ):
            await ingest_vault_file(pending.id)

        await db_session.refresh(pending)
        from cyrenza.models import VaultFileRow
        file_row = await db_session.get(VaultFileRow, pending.file_id)
        assert file_row.indexing_status == "indexed"
        assert file_row.is_indexed is True
        assert file_row.indexed_at is not None
        assert file_row.chunk_count == 12
        assert pending.status == "completed"
        assert pending.started_at is not None
        assert pending.completed_at is not None

    @pytest.mark.asyncio
    async def test_transitions_to_failed_on_vault_read_error(self, db_session):
        """VaultReadError = broken file; Phase 7 M7 routes it to
        ``dead_letter`` so the admin DLQ surfaces it with the error
        detail rather than silently sitting at ``failed``."""
        from cyrenza.vault.ingestion_task import ingest_vault_file
        from cyrenza.vault.parser_boundary import ParserBoundaryError

        _, pending = await _seed_file(db_session)

        with _patch_session_factory(db_session), \
             patch(
                "cyrenza.vault.parser_boundary.extract_text_isolated",
                new=AsyncMock(side_effect=ParserBoundaryError(
                    "extract_failed_pdf: bogus",
                )),
             ):
            await ingest_vault_file(pending.id)

        await db_session.refresh(pending)
        from cyrenza.models import VaultFileRow
        file_row = await db_session.get(VaultFileRow, pending.file_id)
        # User-facing indexing_status stays "failed" — unchanged.
        assert file_row.indexing_status == "failed"
        assert file_row.is_indexed is False
        assert "extract_failed_pdf" in (file_row.indexing_error or "")
        # PendingIngestionRow.status routes to the admin DLQ (M7).
        assert pending.status == "dead_letter"
        assert pending.last_error_detail is not None

    @pytest.mark.asyncio
    async def test_status_unsupported_when_no_extractable_content(self, db_session):
        from cyrenza.vault.ingestion_task import ingest_vault_file

        _, pending = await _seed_file(db_session)

        with _patch_session_factory(db_session), \
             patch(
                "cyrenza.vault.parser_boundary.extract_text_isolated",
                new=AsyncMock(return_value=_isolated_result("    ")),
             ):
            await ingest_vault_file(pending.id)

        from cyrenza.models import VaultFileRow
        file_row = await db_session.get(VaultFileRow, pending.file_id)
        assert file_row.indexing_status == "unsupported"
        assert file_row.is_indexed is False
        assert "no extractable content" in (file_row.indexing_error or "")

    @pytest.mark.asyncio
    async def test_vector_unavailable_keeps_pending(self, db_session):
        """Infrastructure errors don't burn a retry attempt. Phase 7 M7:
        transitions to ``retrying`` with a scheduled ``next_retry_at``
        instead of leaving as ``pending`` — same net behaviour (row
        stays eligible for future execution) but the state is visible
        to operators via the new DLQ admin view."""
        from cyrenza.rag.vector_store import VectorStoreUnavailable
        from cyrenza.vault.ingestion_task import ingest_vault_file

        _, pending = await _seed_file(db_session)

        with _patch_session_factory(db_session), \
             patch(
                "cyrenza.vault.parser_boundary.extract_text_isolated",
                new=AsyncMock(return_value=_isolated_result(
                    "real content " * 50,
                )),
             ), \
             patch(
                "cyrenza.rag.ingestion.ingest_document",
                new=AsyncMock(side_effect=VectorStoreUnavailable("breaker open")),
             ):
            await ingest_vault_file(pending.id)

        await db_session.refresh(pending)
        # Phase 7 M7: 'retrying' with backoff — NOT a dead_letter and
        # NOT an attempts increment.
        assert pending.status == "retrying"
        assert pending.attempts == 0, (
            "attempts should be reset when the failure is infra, not per-file"
        )
        assert pending.next_retry_at is not None, (
            "retrying rows must carry a scheduled retry time"
        )
        from cyrenza.models import VaultFileRow
        file_row = await db_session.get(VaultFileRow, pending.file_id)
        assert file_row.indexing_status != "failed"


class TestVaultFileInfoResponse:
    def test_response_model_includes_status_fields(self):

        from cyrenza.models import VaultFileInfo

        info = VaultFileInfo(
            file_id="f1", filename="x.pdf", document_type="pdf",
            size_bytes=10,
            indexing_status="indexed",
            indexed_at=datetime.now(UTC),
            error_message=None,
            created_at=datetime.now(UTC),
        )
        as_dict = info.model_dump()
        assert as_dict["indexing_status"] == "indexed"
        assert "indexed_at" in as_dict
        assert "error_message" in as_dict
