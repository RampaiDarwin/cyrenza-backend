"""Vault hierarchy, canonical detail, and CRE smart-view contracts."""
from __future__ import annotations

import pytest

from tests.conftest import auth_headers


def _session_factory_from(test_client):
    return test_client._transport.app.state.session_factory_test


@pytest.mark.asyncio
async def test_vault_folder_detail_and_cre_file_views(test_client) -> None:
    from cyrenza.models import (
        DealDocumentRow,
        DealRow,
        PropertyRow,
        VaultFileRow,
        VaultFolderRow,
    )

    factory = _session_factory_from(test_client)
    async with factory() as session:
        root = VaultFolderRow(
            id="vault-cre-root",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Properties",
            path="Properties",
            owner_id="test-user-123",
        )
        child = VaultFolderRow(
            id="vault-cre-child",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            parent_id=root.id,
            name="Atlantic Quarter",
            path="Properties/Atlantic Quarter",
            owner_id="test-user-123",
        )
        property_row = PropertyRow(
            id="vault-cre-property",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Atlantic Quarter",
            asset_class="retail",
            status="active",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="vault-cre-deal",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Atlantic Quarter Acquisition",
            deal_type="acquisition",
            stage="diligence",
            status="active",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        linked_file = VaultFileRow(
            id="vault-cre-linked-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="June Rent Roll.xlsx",
            document_type="xlsx",
            size_bytes=100,
            storage_path="test/june-rent-roll.xlsx",
            content_hash="1" * 64,
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            is_indexed=True,
            owner_id="test-user-123",
            folder_id=child.id,
            metadata_={"source_party": "Seller"},
        )
        unassigned_file = VaultFileRow(
            id="vault-cre-unassigned-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Unassigned Survey.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path="test/unassigned-survey.pdf",
            content_hash="2" * 64,
            status="ready",
            security_status="clean",
            indexing_status="unsupported",
            is_indexed=False,
            owner_id="test-user-123",
        )
        session.add_all([root, child, property_row, deal, linked_file, unassigned_file])
        await session.flush()
        session.add(DealDocumentRow(
            id="vault-cre-deal-document",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=linked_file.id,
            document_kind="rent_roll",
            source_party="Seller",
            extraction_status="completed",
            review_status="unreviewed",
            linked_by_user_id="test-user-123",
        ))
        await session.commit()

    folder = await test_client.get(
        "/v1/vault/folders/vault-cre-child", headers=auth_headers(),
    )
    assert folder.status_code == 200, folder.text
    assert folder.json()["breadcrumbs"] == [
        {"folder_id": "vault-cre-root", "name": "Properties"},
        {"folder_id": "vault-cre-child", "name": "Atlantic Quarter"},
    ]

    detail = await test_client.get(
        "/v1/vault/files/vault-cre-linked-file", headers=auth_headers(),
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["folder"] == "Properties/Atlantic Quarter"
    assert detail.json()["deal_links"][0] == {
        "deal_document_id": "vault-cre-deal-document",
        "deal_id": "vault-cre-deal",
        "deal_name": "Atlantic Quarter Acquisition",
        "deal_type": "acquisition",
        "property_id": "vault-cre-property",
        "property_name": "Atlantic Quarter",
        "document_kind": "rent_roll",
        "source_party": "Seller",
        "as_of_date": None,
        "effective_date": None,
        "is_primary": False,
        "extraction_status": "completed",
        "review_status": "unreviewed",
    }

    needs_review = await test_client.get(
        "/v1/vault/files?workspace_id=test-ws-001&view=needs_attention",
        headers=auth_headers(),
    )
    assert needs_review.status_code == 200, needs_review.text
    assert {row["file_id"] for row in needs_review.json()["files"]} == {
        "vault-cre-linked-file", "vault-cre-unassigned-file",
    }

    unassigned = await test_client.get(
        "/v1/vault/files?workspace_id=test-ws-001&view=unassigned",
        headers=auth_headers(),
    )
    assert unassigned.status_code == 200, unassigned.text
    assert "vault-cre-unassigned-file" in {
        row["file_id"] for row in unassigned.json()["files"]
    }
    assert "vault-cre-linked-file" not in {
        row["file_id"] for row in unassigned.json()["files"]
    }

    property_search = await test_client.get(
        "/v1/vault/files?workspace_id=test-ws-001&search=Atlantic%20Quarter",
        headers=auth_headers(),
    )
    assert property_search.status_code == 200, property_search.text
    assert [row["file_id"] for row in property_search.json()["files"]] == [
        "vault-cre-linked-file",
    ]
    assert property_search.json()["files"][0]["deal_links"][0]["document_kind"] == "rent_roll"

    evidence = await test_client.get(
        "/v1/vault/files/vault-cre-linked-file/evidence",
        headers=auth_headers(),
    )
    assert evidence.status_code == 200, evidence.text
    evidence_payload = evidence.json()
    assert evidence_payload["file"]["file_id"] == "vault-cre-linked-file"
    assert evidence_payload["processing"]["deal_documents"][0]["document_kind"] == "rent_roll"
    assert evidence_payload["admitted_facts"] == []
    assert evidence_payload["unresolved_evidence"] == []
    assert evidence_payload["capabilities"]["can_open_source"] is True
    assert evidence_payload["provenance"]["canonical_file_id"] == "vault-cre-linked-file"


@pytest.mark.asyncio
async def test_vault_rejects_unknown_smart_view(test_client) -> None:
    response = await test_client.get(
        "/v1/vault/files?workspace_id=test-ws-001&view=generic_projects",
        headers=auth_headers(),
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_file_from_removed_folder_restores_safely_to_vault_root(
    test_client, monkeypatch,
) -> None:
    from datetime import UTC, datetime

    from cyrenza.models import VaultFileRow, VaultFolderRow

    monkeypatch.setattr(
        "cyrenza.observability.task_manager.spawn",
        lambda _name, coroutine: coroutine.close(),
    )

    factory = _session_factory_from(test_client)
    async with factory() as session:
        deleted_at = datetime.now(UTC)
        folder = VaultFolderRow(
            id="deleted-vault-folder",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Removed Diligence",
            path="Removed Diligence",
            owner_id="test-user-123",
            deleted_at=deleted_at,
            deleted_by="test-user-123",
        )
        file_row = VaultFileRow(
            id="deleted-vault-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Phase I Environmental.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path="test/deleted-environmental.pdf",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            is_indexed=True,
            owner_id="test-user-123",
            folder_id=folder.id,
            deleted_at=deleted_at,
            deleted_by="test-user-123",
        )
        session.add_all([folder, file_row])
        await session.commit()

    trash = await test_client.get(
        "/v1/vault/trash?workspace_id=test-ws-001", headers=auth_headers(),
    )
    assert trash.status_code == 200, trash.text
    trashed = next(row for row in trash.json() if row["file_id"] == "deleted-vault-file")
    assert trashed["folder"] == "Removed Diligence"
    assert trashed["purge_at"] is not None

    restored = await test_client.post(
        "/v1/vault/files/deleted-vault-file/restore", headers=auth_headers(),
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["folder_id"] is None
    assert restored.json()["restored_to_root"] is True

    async with factory() as session:
        restored_row = await session.get(VaultFileRow, "deleted-vault-file")
        assert restored_row.indexing_status == "pending"
        assert restored_row.is_indexed is False

    root = await test_client.get(
        "/v1/vault/files?workspace_id=test-ws-001", headers=auth_headers(),
    )
    assert "deleted-vault-file" in {row["file_id"] for row in root.json()["files"]}
