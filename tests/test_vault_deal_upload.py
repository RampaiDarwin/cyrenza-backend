"""Deal-aware Vault upload contract tests."""
from __future__ import annotations

import io

import pytest

from tests.conftest import auth_headers


async def _create_deal(test_client) -> str:
    property_response = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Dockside Logistics Park",
            "asset_class": "logistics",
        },
    )
    property_id = property_response.json()["property"]["property_id"]
    deal_response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": property_id,
            "name": "Dockside Acquisition",
            "deal_type": "acquisition",
        },
    )
    assert deal_response.status_code == 201
    return deal_response.json()["deal"]["deal_id"]


@pytest.mark.asyncio
async def test_upload_links_exact_file_to_deal(test_client) -> None:
    from cyrenza.models import VaultFileRow

    deal_id = await _create_deal(test_client)
    response = await test_client.post(
        "/v1/vault/upload?workspace_id=test-ws-001",
        headers=auth_headers(),
        files={
            "file": (
                "dockside-om.pdf",
                io.BytesIO(b"%PDF-1.4\nDockside offering memorandum"),
                "application/pdf",
            )
        },
        data={
            "deal_id": deal_id,
            "document_kind": "offering_memorandum",
            "source_party": "Seller broker",
            "as_of_date": "2026-06-30",
            "is_primary": "true",
        },
    )
    assert response.status_code == 200, response.text
    uploaded = response.json()
    assert uploaded["deal_id"] == deal_id
    assert uploaded["document_kind"] == "offering_memorandum"
    assert uploaded["deal_document_id"]

    documents = await test_client.get(
        f"/v1/deals/{deal_id}/documents", headers=auth_headers(),
    )
    assert documents.status_code == 200
    assert documents.json()["count"] == 1
    document = documents.json()["documents"][0]
    assert document["vault_file_id"] == uploaded["file_id"]
    assert document["as_of_date"] == "2026-06-30"
    assert document["is_primary"] is True

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        vault_file = await session.get(VaultFileRow, uploaded["file_id"])
        assert vault_file.entity_type == "deal"
        assert vault_file.entity_id == deal_id


@pytest.mark.asyncio
async def test_deal_upload_metadata_is_validated_before_storage(test_client) -> None:
    deal_id = await _create_deal(test_client)
    missing_kind = await test_client.post(
        "/v1/vault/upload?workspace_id=test-ws-001",
        headers=auth_headers(),
        files={"file": ("x.pdf", io.BytesIO(b"%PDF-1.4\nx"), "application/pdf")},
        data={"deal_id": deal_id},
    )
    assert missing_kind.status_code == 400

    invalid_kind = await test_client.post(
        "/v1/vault/upload?workspace_id=test-ws-001",
        headers=auth_headers(),
        files={"file": ("y.pdf", io.BytesIO(b"%PDF-1.4\ny"), "application/pdf")},
        data={"deal_id": deal_id, "document_kind": "legal_brief"},
    )
    assert invalid_kind.status_code == 400

    unknown_deal = await test_client.post(
        "/v1/vault/upload?workspace_id=test-ws-001",
        headers=auth_headers(),
        files={"file": ("z.pdf", io.BytesIO(b"%PDF-1.4\nz"), "application/pdf")},
        data={"deal_id": "not-a-deal", "document_kind": "rent_roll"},
    )
    assert unknown_deal.status_code == 404


@pytest.mark.asyncio
async def test_tabular_rent_roll_upload_defers_extraction_until_security_clearance(
    test_client, monkeypatch,
) -> None:
    scheduled: list[str] = []

    def _capture(name, coroutine):
        scheduled.append(name)
        coroutine.close()

    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", _capture)
    deal_id = await _create_deal(test_client)
    response = await test_client.post(
        "/v1/vault/upload?workspace_id=test-ws-001",
        headers=auth_headers(),
        files={
            "file": (
                "dockside-rent-roll.csv",
                io.BytesIO(b"Suite,Tenant,Monthly Rent\n100,Anchor Tenant,450000\n"),
                "text/csv",
            )
        },
        data={"deal_id": deal_id, "document_kind": "rent_roll"},
    )
    assert response.status_code == 200, response.text
    assert "vault_ingest_file" in scheduled
    assert "cre_rent_roll_ingest" not in scheduled
    assert response.json()["security_status"] == "pending"


@pytest.mark.asyncio
async def test_tabular_t12_upload_defers_extraction_until_security_clearance(
    test_client, monkeypatch,
) -> None:
    scheduled: list[str] = []

    def _capture(name, coroutine):
        scheduled.append(name)
        coroutine.close()

    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", _capture)
    deal_id = await _create_deal(test_client)
    response = await test_client.post(
        "/v1/vault/upload?workspace_id=test-ws-001",
        headers=auth_headers(),
        files={
            "file": (
                "dockside-t12.csv",
                io.BytesIO(b"Account,Jan,Total\nRental Income,100,100\n"),
                "text/csv",
            )
        },
        data={"deal_id": deal_id, "document_kind": "operating_statement"},
    )
    assert response.status_code == 200, response.text
    assert "vault_ingest_file" in scheduled
    assert "cre_operating_statement_ingest" not in scheduled
    assert response.json()["security_status"] == "pending"


@pytest.mark.asyncio
async def test_tabular_lease_upload_defers_extraction_until_security_clearance(
    test_client, monkeypatch,
) -> None:
    scheduled: list[str] = []

    def _capture(name, coroutine):
        scheduled.append(name)
        coroutine.close()

    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", _capture)
    deal_id = await _create_deal(test_client)
    response = await test_client.post(
        "/v1/vault/upload?workspace_id=test-ws-001",
        headers=auth_headers(),
        files={
            "file": (
                "dockside-lease-abstract.csv",
                io.BytesIO(b"Suite,Tenant,Monthly Rent\n100,Anchor Tenant,450000\n"),
                "text/csv",
            )
        },
        data={"deal_id": deal_id, "document_kind": "lease"},
    )
    assert response.status_code == 200, response.text
    assert "vault_ingest_file" in scheduled
    assert "cre_lease_ingest" not in scheduled
    assert response.json()["security_status"] == "pending"


@pytest.mark.asyncio
async def test_pdf_lease_is_quarantined_before_cre_extraction(
    test_client, monkeypatch,
) -> None:
    scheduled: list[str] = []

    def _capture(name, coroutine):
        scheduled.append(name)
        coroutine.close()

    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", _capture)
    deal_id = await _create_deal(test_client)
    response = await test_client.post(
        "/v1/vault/upload?workspace_id=test-ws-001",
        headers=auth_headers(),
        files={
            "file": (
                "dockside-anchor-lease.pdf",
                io.BytesIO(b"%PDF-1.4\nAnchor lease"),
                "application/pdf",
            )
        },
        data={"deal_id": deal_id, "document_kind": "lease"},
    )
    assert response.status_code == 200, response.text
    documents = await test_client.get(
        f"/v1/deals/{deal_id}/documents", headers=auth_headers(),
    )
    assert documents.status_code == 200
    assert documents.json()["documents"][0]["extraction_status"] == "quarantined"
    assert "cre_lease_ingest" not in scheduled
