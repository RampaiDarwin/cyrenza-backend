"""Phase 4 — re-upload window. Old version's chunks get cleaned up AFTER
the new version's chunks are live, eliminating the search gap that existed
pre-Phase 4 (where deleting v1 before ingesting v2 left a moment with
neither version searchable).
"""

from __future__ import annotations

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza import models as _models  # noqa: F401


async def _seed_versioned_pair(db_session):
    """Create a v1 → v2 pair. Returns (v1_file, v2_file, v2_pending)."""
    from cyrenza.models import PendingIngestionRow, VaultFileRow

    v1_id = str(uuid.uuid4())
    v2_id = str(uuid.uuid4())
    tenant = "t1"
    ws = "w1"
    user = "u1"

    v1 = VaultFileRow(
        id=v1_id, tenant_id=tenant, workspace_id=ws,
        filename="report.pdf", document_type="pdf",
        size_bytes=1024, storage_path=f"vault/{tenant}/{ws}/{v1_id}/report.pdf",
        owner_id=user, version=1, is_latest=False,
        is_indexed=True, indexing_status="indexed", chunk_count=10,
    )
    v2 = VaultFileRow(
        id=v2_id, tenant_id=tenant, workspace_id=ws,
        filename="report.pdf", document_type="pdf",
        size_bytes=1536, storage_path=f"vault/{tenant}/{ws}/{v2_id}/report.pdf",
        owner_id=user, version=2, is_latest=True,
        parent_file_id=v1_id,
        status="ready", security_status="clean",
    )
    pending = PendingIngestionRow(
        file_id=v2_id, tenant_id=tenant, workspace_id=ws,
        storage_path=v2.storage_path, filename="report.pdf",
        document_type="pdf", status="pending",
    )
    db_session.add_all([v1, v2, pending])
    await db_session.commit()
    return v1, v2, pending


def _patch_session_factory(db_session):
    class _Factory:
        def __call__(self, *a, **kw):
            return self

        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *exc):
            return False

    return patch("cyrenza.db._worker_session_factory", _Factory())


class TestReuploadCleanup:
    @pytest.mark.asyncio
    async def test_v2_ingestion_schedules_old_version_cleanup(self, db_session):
        """Successful v2 ingestion should schedule a task that calls
        ``delete_by_source(v1_id, tenant)``."""
        from cyrenza.vault.ingestion_task import ingest_vault_file

        v1, v2, pending = await _seed_versioned_pair(db_session)

        delete_calls: list[tuple[str, str]] = []

        # Replace the helper that schedules the cleanup task so we can
        # observe the call without the asyncio.create_task race.
        async def _fake_get_store():
            fake = MagicMock()

            async def _delete(source_id, tenant_id):
                delete_calls.append((source_id, tenant_id))
                return 10

            fake.delete_by_source = _delete
            return fake

        with _patch_session_factory(db_session), \
             patch(
                "cyrenza.vault.parser_boundary.extract_text_isolated",
                new=AsyncMock(return_value=__import__(
                    "cyrenza.vault.parser_boundary", fromlist=["IsolatedTextResult"],
                ).IsolatedTextResult(
                    text="v2 content " * 50,
                    extraction_method="digital",
                    ocr_used=False,
                    pages=(),
                )),
             ), \
             patch(
                "cyrenza.rag.ingestion.ingest_document",
                new=AsyncMock(return_value=15),
             ), \
             patch(
                "cyrenza.rag.vector_store.get_vector_store",
                new=_fake_get_store,
             ):
            await ingest_vault_file(pending.id)
            # The cleanup is fire-and-forget — drain the event loop so the
            # scheduled task runs.
            await asyncio.sleep(0.05)

        assert delete_calls, "cleanup of v1 chunks was not scheduled"
        assert delete_calls[0] == (v1.id, v1.tenant_id)

    @pytest.mark.asyncio
    async def test_v2_fails_no_cleanup_scheduled(self, db_session):
        """If v2 indexing fails, v1 chunks must remain untouched."""
        from cyrenza.vault.ingestion_task import ingest_vault_file
        from cyrenza.vault.reader import VaultReadError

        v1, _, pending = await _seed_versioned_pair(db_session)

        delete_calls: list[tuple[str, str]] = []

        async def _fake_get_store():
            fake = MagicMock()

            async def _delete(source_id, tenant_id):
                delete_calls.append((source_id, tenant_id))
                return 10

            fake.delete_by_source = _delete
            return fake

        with _patch_session_factory(db_session), \
             patch(
                "cyrenza.vault.reader.read_file_content",
                new=AsyncMock(side_effect=VaultReadError("extract_failed_pdf: bad bytes")),
             ), \
             patch(
                "cyrenza.rag.vector_store.get_vector_store",
                new=_fake_get_store,
             ):
            await ingest_vault_file(pending.id)
            await asyncio.sleep(0.05)

        assert not delete_calls, (
            "v1 chunks were deleted despite v2 failing — this creates a "
            "search gap and violates Phase 4's invariants"
        )
