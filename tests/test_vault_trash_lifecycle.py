from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.mark.asyncio
async def test_expired_trash_never_deletes_evidence_retained_by_work(test_client, monkeypatch):
    from cyrenza.models import ProfessionalWorkEvidenceRow, ProfessionalWorkRow, VaultFileRow
    from cyrenza.vault.trash import purge_expired_vault_trash

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(VaultFileRow(id="held-file", tenant_id="test-tenant-456", workspace_id="test-ws-001",
            owner_id="test-user-123", filename="held.txt", document_type="txt", storage_path="held.txt",
            size_bytes=20, status="ready", deleted_at=datetime.now(UTC)-timedelta(days=31)))
        db.add(ProfessionalWorkRow(id="held-work", tenant_id="test-tenant-456", workspace_id="test-ws-001",
            title="Retained lease review", purpose="Controlled retention fixture", assignment_type="lease_review",
            created_by_user_id="test-user-123", legal_hold=True))
        await db.flush()
        db.add(ProfessionalWorkEvidenceRow(tenant_id="test-tenant-456", workspace_id="test-ws-001",
            professional_work_id="held-work", vault_file_id="held-file", vault_file_version=1,
            role="primary", admitted_by_user_id="test-user-123"))
        await db.commit()
    blob, vectors = AsyncMock(), AsyncMock()
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", blob)
    monkeypatch.setattr("cyrenza.rag.vector_store.get_vector_store", vectors)
    async with factory() as db:
        result = await purge_expired_vault_trash(db, cutoff=datetime.now(UTC)-timedelta(days=30))
        assert result["files"] == 0
        assert await db.get(VaultFileRow,"held-file") is not None
    blob.assert_not_awaited()
    vectors.assert_not_awaited()


@pytest.mark.asyncio
async def test_expired_vault_purge_removes_blob_vectors_queue_and_folder(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import (
        PendingIngestionRow,
        VaultFileRow,
        VaultFolderRow,
    )
    from cyrenza.vault.trash import purge_expired_vault_trash

    deleted_at = datetime.now(UTC) - timedelta(days=31)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        folder = VaultFolderRow(
            id="expired-trash-folder",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Expired",
            path="Expired",
            owner_id="test-user-123",
            deleted_at=deleted_at,
            deleted_by="test-user-123",
        )
        file_row = VaultFileRow(
            id="expired-trash-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="expired.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path="trusted/expired.pdf",
            storage_backend="local",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            is_indexed=True,
            owner_id="test-user-123",
            folder_id=folder.id,
            deleted_at=deleted_at,
            deleted_by="test-user-123",
        )
        pending = PendingIngestionRow(
            id="expired-trash-pending",
            file_id=file_row.id,
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            storage_path=file_row.storage_path,
            filename=file_row.filename,
            document_type=file_row.document_type,
            status="completed",
        )
        session.add_all([folder, file_row, pending])
        await session.commit()

    delete_blob = AsyncMock(return_value=True)
    delete_vectors = AsyncMock(return_value=3)
    vector_store = SimpleNamespace(delete_by_source=delete_vectors)
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", delete_blob)
    monkeypatch.setattr(
        "cyrenza.rag.vector_store.get_vector_store",
        AsyncMock(return_value=vector_store),
    )

    async with factory() as session:
        result = await purge_expired_vault_trash(
            session, cutoff=datetime.now(UTC) - timedelta(days=30),
        )
    assert result == {"files": 1, "folders": 1, "failed_files": 0}
    delete_blob.assert_awaited_once_with(
        "trusted/expired.pdf", backend="local",
    )
    delete_vectors.assert_awaited_once_with(
        "expired-trash-file", "test-tenant-456",
    )

    async with factory() as session:
        assert await session.get(VaultFileRow, "expired-trash-file") is None
        assert await session.get(VaultFolderRow, "expired-trash-folder") is None
        assert await session.get(PendingIngestionRow, "expired-trash-pending") is None


@pytest.mark.asyncio
async def test_expired_vault_purge_retains_row_when_blob_cleanup_fails(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import VaultFileRow
    from cyrenza.vault.trash import purge_expired_vault_trash

    deleted_at = datetime.now(UTC) - timedelta(days=31)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(VaultFileRow(
            id="failed-trash-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="retain.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path="trusted/retain.pdf",
            storage_backend="local",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            is_indexed=True,
            owner_id="test-user-123",
            deleted_at=deleted_at,
            deleted_by="test-user-123",
        ))
        await session.commit()

    monkeypatch.setattr(
        "cyrenza.vault.storage.delete_blob",
        AsyncMock(side_effect=RuntimeError("object store unavailable")),
    )
    async with factory() as session:
        result = await purge_expired_vault_trash(
            session, cutoff=datetime.now(UTC) - timedelta(days=30),
        )
    assert result == {"files": 0, "folders": 0, "failed_files": 1}
    async with factory() as session:
        assert await session.get(VaultFileRow, "failed-trash-file") is not None


@pytest.mark.asyncio
async def test_expired_vault_purge_preserves_shared_blob_until_last_reference(
    test_client, monkeypatch,
) -> None:
    """Deduplicated rows may share one object; purge it exactly once."""
    from cyrenza.models import VaultFileRow
    from cyrenza.vault.trash import purge_expired_vault_trash

    deleted_at = datetime.now(UTC) - timedelta(days=31)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add_all([
            VaultFileRow(
                id=file_id,
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                filename=f"{file_id}.pdf",
                document_type="pdf",
                size_bytes=100,
                storage_path="trusted/shared-deduplicated.pdf",
                storage_backend="local",
                status="ready",
                security_status="clean",
                indexing_status="indexed",
                is_indexed=True,
                owner_id="test-user-123",
                deleted_at=deleted_at,
                deleted_by="test-user-123",
            )
            for file_id in ("expired-shared-a", "expired-shared-b")
        ])
        await session.commit()

    delete_blob = AsyncMock(return_value=True)
    vector_store = SimpleNamespace(
        delete_by_source=AsyncMock(return_value=1),
    )
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", delete_blob)
    monkeypatch.setattr(
        "cyrenza.rag.vector_store.get_vector_store",
        AsyncMock(return_value=vector_store),
    )

    async with factory() as session:
        result = await purge_expired_vault_trash(
            session,
            cutoff=datetime.now(UTC) - timedelta(days=30),
        )

    assert result == {"files": 2, "folders": 0, "failed_files": 0}
    delete_blob.assert_awaited_once_with(
        "trusted/shared-deduplicated.pdf",
        backend="local",
    )


@pytest.mark.asyncio
async def test_expired_vault_purge_never_deletes_blob_used_by_live_file(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import VaultFileRow
    from cyrenza.vault.trash import purge_expired_vault_trash

    deleted_at = datetime.now(UTC) - timedelta(days=31)
    factory = test_client._transport.app.state.session_factory_test
    common = {
        "tenant_id": "test-tenant-456",
        "workspace_id": "test-ws-001",
        "document_type": "pdf",
        "size_bytes": 100,
        "storage_path": "trusted/shared-live.pdf",
        "storage_backend": "local",
        "status": "ready",
        "security_status": "clean",
        "indexing_status": "indexed",
        "is_indexed": True,
        "owner_id": "test-user-123",
    }
    async with factory() as session:
        session.add_all([
            VaultFileRow(
                id="expired-shared-reference",
                filename="expired.pdf",
                deleted_at=deleted_at,
                deleted_by="test-user-123",
                **common,
            ),
            VaultFileRow(
                id="live-shared-reference",
                filename="live.pdf",
                **common,
            ),
        ])
        await session.commit()

    delete_blob = AsyncMock(return_value=True)
    vector_store = SimpleNamespace(
        delete_by_source=AsyncMock(return_value=1),
    )
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", delete_blob)
    monkeypatch.setattr(
        "cyrenza.rag.vector_store.get_vector_store",
        AsyncMock(return_value=vector_store),
    )

    async with factory() as session:
        result = await purge_expired_vault_trash(
            session,
            cutoff=datetime.now(UTC) - timedelta(days=30),
        )

    assert result == {"files": 1, "folders": 0, "failed_files": 0}
    delete_blob.assert_not_awaited()
    async with factory() as session:
        assert await session.get(VaultFileRow, "expired-shared-reference") is None
        assert await session.get(VaultFileRow, "live-shared-reference") is not None


@pytest.mark.asyncio
async def test_ingestion_cancels_before_processing_deleted_evidence(
    test_client, monkeypatch,
) -> None:
    import cyrenza.db as db_module
    from cyrenza.models import PendingIngestionRow, VaultFileRow
    from cyrenza.vault.ingestion_task import ingest_vault_file

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        file_row = VaultFileRow(
            id="deleted-inflight-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="deleted.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path="trusted/deleted.pdf",
            status="ready",
            security_status="clean",
            indexing_status="pending",
            owner_id="test-user-123",
            deleted_at=datetime.now(UTC),
            deleted_by="test-user-123",
        )
        pending = PendingIngestionRow(
            id="deleted-inflight-pending",
            file_id=file_row.id,
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            storage_path=file_row.storage_path,
            filename=file_row.filename,
            document_type=file_row.document_type,
            status="pending",
        )
        session.add_all([file_row, pending])
        await session.commit()

    extractor = AsyncMock()
    monkeypatch.setattr(db_module, "_worker_session_factory", factory)
    monkeypatch.setattr(
        "cyrenza.vault.parser_boundary.extract_text_isolated", extractor,
    )
    await ingest_vault_file("deleted-inflight-pending")
    extractor.assert_not_awaited()
    async with factory() as session:
        row = await session.get(PendingIngestionRow, "deleted-inflight-pending")
        assert row.status == "cancelled"
        assert row.last_error == "vault_file_deleted"
