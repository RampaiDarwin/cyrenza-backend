from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select


@pytest.mark.asyncio
async def test_connector_import_reuses_folder_and_source_identity(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import VaultFileRow, VaultFolderRow
    from cyrenza.vault.ingestion_task import store_and_ingest

    factory = test_client._transport.app.state.session_factory_test
    upload = AsyncMock()
    monkeypatch.setattr("cyrenza.vault.storage.upload_bytes", upload)
    monkeypatch.setattr(
        "cyrenza.observability.task_manager.spawn",
        lambda _name, coroutine: coroutine.close(),
    )

    async with factory() as session:
        first_id = await store_and_ingest(
            filename="Investment memo.txt",
            content_bytes=b"Authoritative connected source version one.",
            doc_type="txt",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            folder="_connectors/google_drive/Investment Committee",
            session=session,
            source_connector="google_drive",
            source_connector_id="connector-google-drive",
            source_reference="provider-file-123",
            source_path="Investment Committee",
        )
        unchanged_id = await store_and_ingest(
            filename="Investment memo.txt",
            content_bytes=b"Authoritative connected source version one.",
            doc_type="txt",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            folder="_connectors/google_drive/Investment Committee",
            session=session,
            source_connector="google_drive",
            source_connector_id="connector-google-drive",
            source_reference="provider-file-123",
            source_path="Investment Committee",
        )
        assert unchanged_id == first_id

        second_id = await store_and_ingest(
            filename="Investment memo.txt",
            content_bytes=b"Authoritative connected source version two.",
            doc_type="txt",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            folder="_connectors/google_drive/Investment Committee",
            session=session,
            source_connector="google_drive",
            source_connector_id="connector-google-drive",
            source_reference="provider-file-123",
            source_path="Investment Committee",
        )
        retry_id = await store_and_ingest(
            filename="Investment memo.txt", content_bytes=b"Authoritative connected source version two.",
            doc_type="txt", tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123",
            folder="_connectors/google_drive/Investment Committee", session=session,
            source_connector="google_drive", source_connector_id="connector-google-drive",
            source_reference="provider-file-123", source_path="Investment Committee",
        )
        assert retry_id == second_id  # Version two is still quarantined, not yet latest/clean.

    assert second_id != first_id
    assert upload.await_count == 2
    async with factory() as session:
        folders = list((await session.scalars(
            select(VaultFolderRow).where(
                VaultFolderRow.workspace_id == "test-ws-001",
                VaultFolderRow.path.like("_connectors%"),
            )
        )).all())
        assert {folder.path for folder in folders} == {
            "_connectors",
            "_connectors/google_drive",
            "_connectors/google_drive/Investment Committee",
        }
        files = list((await session.scalars(
            select(VaultFileRow).where(
                VaultFileRow.id.in_((first_id, second_id)),
            )
        )).all())
        by_id = {row.id: row for row in files}
        assert by_id[first_id].is_latest is True
        assert by_id[second_id].is_latest is False
        assert by_id[second_id].parent_file_id == first_id
        assert by_id[second_id].version == 2
        assert by_id[second_id].status == "quarantined"
        assert by_id[second_id].metadata_["source_reference"] == "provider-file-123"
        assert by_id[second_id].folder_id in {folder.id for folder in folders}


@pytest.mark.asyncio
async def test_connector_failed_upload_retries_the_same_file_and_one_ingestion(test_client,monkeypatch):
    from sqlalchemy import func

    from cyrenza.models import PendingIngestionRow, VaultFileRow
    from cyrenza.vault.ingestion_task import store_and_ingest

    factory = test_client._transport.app.state.session_factory_test
    upload = AsyncMock(side_effect=RuntimeError("synthetic upload outage"))
    monkeypatch.setattr("cyrenza.vault.storage.upload_bytes",upload)
    monkeypatch.setattr("cyrenza.observability.task_manager.spawn",lambda name,coro:coro.close())
    kwargs=dict(filename="Retry.txt",content_bytes=b"Controlled source",doc_type="txt",
        tenant_id="test-tenant-456",workspace_id="test-ws-001",user_id="test-user-123",folder=None,
        source_connector="google_drive",source_connector_id="controlled-connector",source_reference="source-a")
    async with factory() as session:
        with pytest.raises(RuntimeError,match="upload outage"):
            await store_and_ingest(session=session,**kwargs)
        failed = await session.scalar(select(VaultFileRow))
        identifier = failed.id
        assert failed.status == "failed"
    upload.side_effect = None
    async with factory() as session:
        assert await store_and_ingest(session=session,**kwargs) == identifier
        assert await store_and_ingest(session=session,**kwargs) == identifier
        assert await session.scalar(select(func.count()).select_from(VaultFileRow)) == 1
        assert await session.scalar(select(func.count()).select_from(PendingIngestionRow)) == 1


def test_empty_incremental_connector_sync_is_successful() -> None:
    from cyrenza.connectors.base import SyncResult

    assert SyncResult().status == "success"


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", ["upload_cancelled", "receipt_commit_failed"])
async def test_connector_interruption_resumes_reserved_identity(
    test_client, monkeypatch, interruption,
) -> None:
    import asyncio

    from sqlalchemy import func

    from cyrenza.models import PendingIngestionRow, VaultFileRow
    from cyrenza.vault.ingestion_task import store_and_ingest

    factory = test_client._transport.app.state.session_factory_test
    upload = AsyncMock()
    monkeypatch.setattr("cyrenza.vault.storage.upload_bytes", upload)
    monkeypatch.setattr(
        "cyrenza.observability.task_manager.spawn", lambda name, coro: coro.close(),
    )
    kwargs = dict(
        filename="Terms.txt", content_bytes=b"Controlled interruption source", doc_type="txt",
        tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123",
        folder="Connected/Proposals", source_connector="google_drive",
        source_connector_id="controlled-connector", source_reference="interrupted-source",
    )
    async with factory() as session:
        if interruption == "upload_cancelled":
            upload.side_effect = asyncio.CancelledError
            with pytest.raises(asyncio.CancelledError):
                await store_and_ingest(session=session, **kwargs)
        else:
            commit = session.commit
            calls = 0

            async def interrupted_commit():
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise RuntimeError("synthetic receipt commit failure")
                await commit()

            monkeypatch.setattr(session, "commit", interrupted_commit)
            with pytest.raises(RuntimeError, match="receipt commit failure"):
                await store_and_ingest(session=session, **kwargs)

    async with factory() as session:
        reserved = await session.scalar(select(VaultFileRow))
        reserved_id = reserved.id
        assert reserved.status == "pending"
        assert await session.scalar(select(func.count()).select_from(PendingIngestionRow)) == 0
    first_key = upload.call_args.args[1]
    upload.side_effect = None
    async with factory() as session:
        assert await store_and_ingest(session=session, **kwargs) == reserved_id
        assert await store_and_ingest(session=session, **kwargs) == reserved_id
        assert await session.scalar(select(func.count()).select_from(VaultFileRow)) == 1
        assert await session.scalar(select(func.count()).select_from(PendingIngestionRow)) == 1
    assert upload.await_count == 2
    assert upload.call_args.args[1] == first_key


@pytest.mark.asyncio
async def test_connector_retry_cannot_reopen_rejected_bytes(test_client, monkeypatch):
    from cyrenza.models import VaultFileRow
    from cyrenza.vault.ingestion_task import store_and_ingest

    factory = test_client._transport.app.state.session_factory_test
    upload = AsyncMock()
    monkeypatch.setattr("cyrenza.vault.storage.upload_bytes", upload)
    monkeypatch.setattr(
        "cyrenza.observability.task_manager.spawn", lambda name, coro: coro.close(),
    )
    kwargs = dict(
        filename="Rejected.txt", content_bytes=b"Synthetic rejection fixture", doc_type="txt",
        tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123",
        folder=None, source_connector="google_drive", source_connector_id="controlled-connector",
        source_reference="rejected-source",
    )
    async with factory() as session:
        identifier = await store_and_ingest(session=session, **kwargs)
        row = await session.get(VaultFileRow, identifier)
        row.status = "rejected"
        row.security_status = "rejected"
        await session.commit()
        assert await store_and_ingest(session=session, **kwargs) == identifier
        assert row.status == "rejected" and row.security_status == "rejected"
    assert upload.await_count == 1


@pytest.mark.asyncio
async def test_folder_resolution_does_not_commit_callers_transaction(test_client):
    from sqlalchemy import func

    from cyrenza.models import VaultFolderRow
    from cyrenza.vault.folder_imports import resolve_import_destination

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        await resolve_import_destination(
            session, tenant_id="test-tenant-456", workspace_id="test-ws-001",
            owner_id="test-user-123", root_folder_id=None,
            directory_parts=["Rollback", "Nested"],
        )
        assert await session.scalar(select(func.count()).select_from(VaultFolderRow)) == 2
        await session.rollback()
    async with factory() as session:
        assert await session.scalar(select(func.count()).select_from(VaultFolderRow)) == 0


@pytest.mark.asyncio
async def test_selected_connector_import_is_persisted_before_worker_spawn(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import ConnectorConfigRow, ConnectorSyncLogRow
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(ConnectorConfigRow(
            id="vault-import-connector",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            connector_type="google_drive",
            display_name="Google Drive",
            is_active=True,
            created_by="test-user-123",
        ))
        await session.commit()

    monkeypatch.setattr(
        "cyrenza.connectors.sync_engine._acquire_sync_lock",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        "cyrenza.observability.task_manager.spawn",
        lambda _name, coroutine: coroutine.close(),
    )
    response = await test_client.post(
        "/v1/connectors/vault-import-connector/imports",
        headers=auth_headers(),
        json={"resource_ids": ["file-1", "file-1", "folder-2"]},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["sync_started"] is True
    assert payload["sync_id"]

    async with factory() as session:
        sync_log = await session.get(ConnectorSyncLogRow, payload["sync_id"])
        assert sync_log.status == "queued"
        assert sync_log.metadata_["trigger"] == "vault_import"
        assert sync_log.metadata_["resource_ids"] == ["file-1", "folder-2"]
