"""End-to-end contract for durable, hierarchy-aware Vault folder imports."""

from __future__ import annotations

import io
import json

import pytest
from sqlalchemy import func, select

from cyrenza.models import VaultFileRow, VaultFolderRow
from tests.conftest import auth_headers


def _folder_files() -> list[tuple[str, tuple[str, io.BytesIO, str]]]:
    return [
        ("files", ("OM.pdf", io.BytesIO(b"%PDF-1.4\nOM"), "application/pdf")),
        ("files", ("T12.pdf", io.BytesIO(b"%PDF-1.4\nT12"), "application/pdf")),
    ]


def _manifest(*, t12_path: str = "Package/Financials/T12.pdf") -> str:
    return json.dumps({
        "source_label": "Northbank data room",
        "files": [
            {"relative_path": "Package/OM.pdf"},
            {"relative_path": t12_path},
        ],
    })


@pytest.mark.asyncio
async def test_folder_import_preserves_hierarchy_and_is_idempotent(test_client):
    headers = {**auth_headers(), "Idempotency-Key": "folder-import-northbank-001"}
    response = await test_client.post(
        "/v1/vault/upload/folder?workspace_id=test-ws-001",
        headers=headers,
        data={"manifest": _manifest()},
        files=_folder_files(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert body["uploaded_files"] == 2
    assert body["failed_files"] == 0
    assert [item["relative_path"] for item in body["items"]] == [
        "Package/OM.pdf", "Package/Financials/T12.pdf",
    ]
    assert all(item["pending_ingestion_id"] for item in body["items"])

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        folders = list((await session.scalars(
            select(VaultFolderRow)
            .where(VaultFolderRow.workspace_id == "test-ws-001")
            .order_by(VaultFolderRow.path)
        )).all())
        assert [folder.path for folder in folders] == ["Package", "Package/Financials"]
        initial_file_count = int(await session.scalar(
            select(func.count()).select_from(VaultFileRow).where(
                VaultFileRow.workspace_id == "test-ws-001",
            )
        ) or 0)

    repeated = await test_client.post(
        "/v1/vault/upload/folder?workspace_id=test-ws-001",
        headers=headers,
        data={"manifest": _manifest()},
        files=_folder_files(),
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["import_id"] == body["import_id"]
    assert repeated.json()["uploaded_files"] == 2
    async with factory() as session:
        repeated_count = int(await session.scalar(
            select(func.count()).select_from(VaultFileRow).where(
                VaultFileRow.workspace_id == "test-ws-001",
            )
        ) or 0)
    assert repeated_count == initial_file_count


@pytest.mark.asyncio
async def test_folder_import_rejects_changed_or_unsafe_manifest(test_client):
    headers = {**auth_headers(), "Idempotency-Key": "folder-import-conflict-001"}
    first = await test_client.post(
        "/v1/vault/upload/folder?workspace_id=test-ws-001",
        headers=headers,
        data={"manifest": _manifest()},
        files=_folder_files(),
    )
    assert first.status_code == 200, first.text

    changed = await test_client.post(
        "/v1/vault/upload/folder?workspace_id=test-ws-001",
        headers=headers,
        data={"manifest": _manifest(t12_path="Package/Updated/T12.pdf")},
        files=_folder_files(),
    )
    assert changed.status_code == 409

    unsafe_headers = {**auth_headers(), "Idempotency-Key": "folder-import-unsafe-001"}
    unsafe = await test_client.post(
        "/v1/vault/upload/folder?workspace_id=test-ws-001",
        headers=unsafe_headers,
        data={"manifest": json.dumps({
            "files": [
                {"relative_path": "../OM.pdf"},
                {"relative_path": "Package/T12.pdf"},
            ],
        })},
        files=_folder_files(),
    )
    assert unsafe.status_code == 400
    assert "Unsafe relative path" in unsafe.json()["detail"]


@pytest.mark.asyncio
async def test_partial_folder_import_retry_keeps_each_reserved_file(test_client,monkeypatch):
    from unittest.mock import AsyncMock

    from cyrenza.models import PendingIngestionRow

    upload=AsyncMock(side_effect=[None,RuntimeError("controlled second upload failure")])
    monkeypatch.setattr("cyrenza.vault.storage._store_local_file",upload)
    monkeypatch.setattr("cyrenza.observability.task_manager.spawn",lambda name,coro:coro.close())
    headers={**auth_headers(),"Idempotency-Key":"controlled-partial-folder"}
    first=await test_client.post("/v1/vault/upload/folder?workspace_id=test-ws-001",
        headers=headers,data={"manifest":_manifest()},files=_folder_files())
    assert first.status_code==200, first.text
    assert first.json()["status"]=="partial"
    factory=test_client._transport.app.state.session_factory_test
    async with factory() as db:
        before={row.filename:row.id for row in (await db.scalars(select(VaultFileRow))).all()}
        assert len(before)==2
    upload.side_effect=None
    repeated=await test_client.post("/v1/vault/upload/folder?workspace_id=test-ws-001",
        headers=headers,data={"manifest":_manifest()},files=_folder_files())
    assert repeated.status_code==200,repeated.text
    assert repeated.json()["status"]=="completed"
    async with factory() as db:
        after={row.filename:row.id for row in (await db.scalars(select(VaultFileRow))).all()}
        assert after==before
        assert await db.scalar(select(func.count()).select_from(PendingIngestionRow))==2
    assert upload.await_count==3


@pytest.mark.asyncio
async def test_failure_after_storage_commit_still_has_one_processing_receipt(test_client,monkeypatch):
    from cyrenza.models import PendingIngestionRow
    from cyrenza.vault import storage

    original=storage.store_staged_file
    fail=True
    async def stored_then_failed(**kwargs):
        result=await original(**kwargs)
        if fail:
            raise RuntimeError("controlled lost response after storage commit")
        return result
    monkeypatch.setattr(storage,"store_staged_file",stored_then_failed)
    monkeypatch.setattr("cyrenza.observability.task_manager.spawn",lambda name,coro:coro.close())
    headers={**auth_headers(),"Idempotency-Key":"controlled-post-storage-loss"}
    first=await test_client.post("/v1/vault/upload/folder?workspace_id=test-ws-001",
        headers=headers,data={"manifest":_manifest()},files=_folder_files())
    assert first.status_code==200,first.text
    assert first.json()["status"]=="failed"
    factory=test_client._transport.app.state.session_factory_test
    async with factory() as db:
        ids=set((await db.scalars(select(VaultFileRow.id))).all())
        assert len(ids)==2
        assert await db.scalar(select(func.count()).select_from(PendingIngestionRow))==2
    fail=False
    repeated=await test_client.post("/v1/vault/upload/folder?workspace_id=test-ws-001",
        headers=headers,data={"manifest":_manifest()},files=_folder_files())
    assert repeated.status_code==200,repeated.text
    assert repeated.json()["status"]=="completed"
    async with factory() as db:
        assert set((await db.scalars(select(VaultFileRow.id))).all())==ids
        assert await db.scalar(select(func.count()).select_from(PendingIngestionRow))==2
