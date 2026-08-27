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


def test_empty_incremental_connector_sync_is_successful() -> None:
    from cyrenza.connectors.base import SyncResult

    assert SyncResult().status == "success"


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
