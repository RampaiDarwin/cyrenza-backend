"""CRE property, deal workspace and evidence-foundation API tests."""
from __future__ import annotations

from decimal import Decimal

import pytest

from tests.conftest import auth_headers


def _session_factory_from(test_client):
    return test_client._transport.app.state.session_factory_test


async def _create_property(test_client) -> dict:
    response = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Harbour Exchange",
            "property_code": " hx-001 ",
            "asset_class": "office",
            "address_line_1": "1 Dock Road",
            "city": "Cape Town",
            "country_code": "za",
            "gross_leasable_area": "12500.50",
            "area_unit": "sqm",
            "currency": "zar",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["property"]


async def _create_deal(test_client, property_id: str) -> dict:
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": property_id,
            "name": "Harbour Exchange Acquisition",
            "deal_code": " cape-hx-2026 ",
            "deal_type": "acquisition",
            "currency": "zar",
            "target_price": "385000000.00",
            "as_of_date": "2026-07-10",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["deal"]


@pytest.mark.asyncio
async def test_cre_deal_endpoints_require_auth(test_client) -> None:
    property_response = await test_client.get(
        "/v1/properties", params={"workspace_id": "test-ws-001"},
    )
    deal_response = await test_client.get(
        "/v1/deals", params={"workspace_id": "test-ws-001"},
    )
    assert property_response.status_code in (401, 403)
    assert deal_response.status_code in (401, 403)


@pytest.mark.asyncio
async def test_property_and_deal_workspace_lifecycle(test_client) -> None:
    property_row = await _create_property(test_client)
    assert property_row["property_code"] == "HX-001"
    assert property_row["address"]["country_code"] == "ZA"
    assert property_row["currency"] == "ZAR"

    duplicate = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Duplicate",
            "property_code": "HX-001",
            "asset_class": "office",
        },
    )
    assert duplicate.status_code == 409

    deal = await _create_deal(test_client, property_row["property_id"])
    assert deal["deal_code"] == "CAPE-HX-2026"
    assert deal["stage"] == "intake"
    assert deal["currency"] == "ZAR"

    detail = await test_client.get(
        f"/v1/deals/{deal['deal_id']}", headers=auth_headers(),
    )
    assert detail.status_code == 200
    assert detail.json()["property"]["property_id"] == property_row["property_id"]
    summary = detail.json()["summary"]
    assert summary["document_count"] == 0
    assert summary["open_variance_count"] == 0
    assert summary["deal_data_ready"] is False
    assert summary["table_review"]["rent_roll"] == {
        "total": 0,
        "reviewed": 0,
        "pending": 0,
        "rejected": 0,
    }
    assert summary["latest_underwriting"] is None
    assert summary["final_decision"] is None
    brief = detail.json()["brief"]
    assert brief["headline_metrics"] == {}
    assert brief["evidence_readiness"]["ready"] is False
    assert brief["evidence_readiness"]["missing_evidence"] == [
        "rent_roll", "operating_statement",
    ]
    assert [action["code"] for action in brief["next_actions"]] == [
        "add_missing_evidence", "start_professional_work",
    ]
    assert brief["professional_work"] == []
    focused_brief = await test_client.get(
        f"/v1/deals/{deal['deal_id']}/brief", headers=auth_headers(),
    )
    assert focused_brief.status_code == 200
    assert focused_brief.json()["brief"] == brief
    capabilities = detail.json()["capabilities"]
    assert capabilities["workspace_role"] == "owner"
    assert capabilities["can_review_tables"] is True
    assert capabilities["can_finalize_decision"] is None

    updated = await test_client.patch(
        f"/v1/deals/{deal['deal_id']}",
        headers=auth_headers(),
        json={"stage": "underwriting", "metadata": {"source": "broker"}},
    )
    assert updated.status_code == 200
    assert updated.json()["deal"]["stage"] == "underwriting"
    assert updated.json()["deal"]["metadata"] == {"source": "broker"}

    listed = await test_client.get(
        "/v1/deals",
        params={"workspace_id": "test-ws-001", "stage": "underwriting"},
        headers=auth_headers(),
    )
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["deals"][0]["deal_id"] == deal["deal_id"]
    assert listed.json()["capabilities"]["can_create_deal"] is True


@pytest.mark.asyncio
async def test_deal_openapi_uses_named_response_contracts(test_client) -> None:
    schema = test_client._transport.app.openapi()

    detail_schema = schema["paths"]["/v1/deals/{deal_id}"]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]
    list_schema = schema["paths"]["/v1/deals"]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]

    assert detail_schema["$ref"].endswith("/DealDetailResponse")
    assert list_schema["$ref"].endswith("/DealListResponse")


@pytest.mark.asyncio
async def test_deal_list_is_a_paginated_cre_read_model(test_client) -> None:
    from datetime import date

    from cyrenza.models import (
        DealDiligenceIssueRow,
        DealDocumentRow,
        DealRow,
        DealVarianceRow,
        VaultFileRow,
    )

    property_row = await _create_property(test_client)
    deal = await _create_deal(test_client, property_row["property_id"])
    factory = _session_factory_from(test_client)
    async with factory() as session:
        deal_row = await session.get(DealRow, deal["deal_id"])
        deal_row.assigned_user_id = "test-user-123"
        deal_row.target_close_date = date(2026, 9, 30)
        vault_file = VaultFileRow(
            id="deal-list-pending-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Pending Environmental Report.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path="test/pending-environmental.pdf",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        document = DealDocumentRow(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_row.id,
            vault_file_id=vault_file.id,
            document_kind="environmental",
            extraction_status="pending",
            review_status="unreviewed",
            linked_by_user_id="test-user-123",
        )
        variance = DealVarianceRow(
            tenant_id="test-tenant-456",
            deal_id=deal_row.id,
            category="operating_statement",
            canonical_key="net_operating_income",
            left_label="Reported NOI",
            right_label="Rebuilt NOI",
            left_value={"value": 10_000_000},
            right_value={"value": 9_000_000},
            materiality="material",
            status="open",
        )
        issue = DealDiligenceIssueRow(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_row.id,
            title="Environmental report remains outstanding",
            category="environmental",
            severity="high",
            status="open",
            description="The Phase I environmental report is not available.",
            due_date=date(2026, 8, 15),
        )
        session.add_all([vault_file, document, variance, issue])
        await session.commit()

    listed = await test_client.get(
        "/v1/deals",
        headers=auth_headers(),
        params={
            "workspace_id": "test-ws-001",
            "q": "Harbour Exchange",
            "deal_type": "acquisition",
            "asset_class": "office",
            "owner_user_id": "test-user-123",
            "attention_only": True,
            "critical_from": "2026-08-01",
            "critical_to": "2026-10-01",
            "offset": 0,
            "limit": 1,
        },
    )
    assert listed.status_code == 200, listed.text
    payload = listed.json()
    assert payload["count"] == 1
    assert payload["total"] == 1
    assert payload["offset"] == 0
    assert payload["limit"] == 1
    assert payload["has_more"] is False
    item = payload["deals"][0]
    assert item["property"] == {
        "property_id": property_row["property_id"],
        "name": "Harbour Exchange",
        "asset_class": "office",
        "city": "Cape Town",
        "region": None,
        "country_code": "ZA",
    }
    assert item["owner"]["name"] == "testuser"
    assert item["attention"] == {
        "total": 3,
        "material": 2,
        "open_material_variances": 1,
        "open_diligence_issues": 1,
        "open_blocking_issues": 1,
        "documents_needing_attention": 1,
    }
    assert item["critical_date"] == "2026-08-15"
    assert item["critical_date_kind"] == "diligence_due"
    assert item["latest_activity_at"]

    invalid_period = await test_client.get(
        "/v1/deals",
        headers=auth_headers(),
        params={
            "workspace_id": "test-ws-001",
            "critical_from": "2026-10-01",
            "critical_to": "2026-08-01",
        },
    )
    assert invalid_period.status_code == 422


@pytest.mark.asyncio
async def test_deal_intake_atomically_creates_property_and_deal(test_client) -> None:
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Atlantic Quarter Acquisition",
            "deal_code": "AQ-2026",
            "deal_type": "acquisition",
            "currency": "zar",
            "target_price": "725000000",
            "property": {
                "name": "Atlantic Quarter",
                "property_code": "AQ-CPT",
                "asset_class": "mixed_use",
                "address_line_1": "1 Atlantic Avenue",
                "city": "Cape Town",
                "region": "Western Cape",
                "country_code": "za",
                "gross_leasable_area": "28400",
                "area_unit": "sqm",
            },
        },
    )

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["deal"]["property_id"] == payload["property"]["property_id"]
    assert payload["property"]["property_code"] == "AQ-CPT"
    assert payload["property"]["currency"] == "ZAR"
    assert payload["property"]["address"]["country_code"] == "ZA"

    detail = await test_client.get(
        f"/v1/deals/{payload['deal']['deal_id']}", headers=auth_headers(),
    )
    assert detail.status_code == 200
    assert detail.json()["property"]["name"] == "Atlantic Quarter"
    assert detail.json()["summary"]["deal_data_ready"] is False


@pytest.mark.asyncio
async def test_deal_intake_rejects_ambiguous_property_source(test_client) -> None:
    property_row = await _create_property(test_client)
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Ambiguous Acquisition",
            "deal_type": "acquisition",
            "property_id": property_row["property_id"],
            "property": {
                "name": "Another Property",
                "asset_class": "office",
            },
        },
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_failed_atomic_deal_intake_does_not_leave_orphan_property(test_client) -> None:
    property_row = await _create_property(test_client)
    await _create_deal(test_client, property_row["property_id"])

    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Duplicate Code Acquisition",
            "deal_code": "CAPE-HX-2026",
            "deal_type": "acquisition",
            "property": {
                "name": "Should Not Persist",
                "property_code": "NO-ORPHAN",
                "asset_class": "industrial",
            },
        },
    )
    assert response.status_code == 409

    properties = await test_client.get(
        "/v1/properties",
        params={"workspace_id": "test-ws-001"},
        headers=auth_headers(),
    )
    assert properties.status_code == 200
    assert all(
        row["property_code"] != "NO-ORPHAN"
        for row in properties.json()["properties"]
    )


@pytest.mark.asyncio
async def test_deal_rejects_property_from_another_workspace(test_client) -> None:
    property_row = await _create_property(test_client)
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "not-the-property-workspace",
            "property_id": property_row["property_id"],
            "name": "Invalid Deal",
            "deal_type": "acquisition",
        },
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_deal_document_and_evidence_chain(test_client) -> None:
    from cyrenza.models import (
        DealVarianceRow,
        ExtractedFieldRow,
        ExtractedFieldSourceRow,
        VaultFileRow,
    )

    property_row = await _create_property(test_client)
    deal = await _create_deal(test_client, property_row["property_id"])

    factory = _session_factory_from(test_client)
    async with factory() as session:
        session.add(VaultFileRow(
            id="vault-rent-roll-001",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="harbour-exchange-rent-roll.xlsx",
            document_type="xlsx",
            size_bytes=4096,
            storage_path="test/harbour-exchange-rent-roll.xlsx",
            status="ready",
            owner_id="test-user-123",
            version=1,
            is_latest=True,
        ))
        await session.commit()

    linked = await test_client.post(
        f"/v1/deals/{deal['deal_id']}/documents",
        headers=auth_headers(),
        json={
            "vault_file_id": "vault-rent-roll-001",
            "document_kind": "rent_roll",
            "source_party": "Seller broker",
            "as_of_date": "2026-06-30",
            "is_primary": True,
        },
    )
    assert linked.status_code == 201, linked.text
    document = linked.json()["document"]
    assert document["document_kind"] == "rent_roll"
    assert document["filename"] == "harbour-exchange-rent-roll.xlsx"
    assert document["extraction_status"] == "pending"
    assert document["review_status"] == "unreviewed"

    duplicate = await test_client.post(
        f"/v1/deals/{deal['deal_id']}/documents",
        headers=auth_headers(),
        json={
            "vault_file_id": "vault-rent-roll-001",
            "document_kind": "rent_roll",
        },
    )
    assert duplicate.status_code == 409

    async with factory() as session:
        scheduled_rent = ExtractedFieldRow(
            tenant_id="test-tenant-456",
            deal_id=deal["deal_id"],
            canonical_key="rent_roll.total_scheduled_base_rent",
            value={"amount": "1250000.00"},
            display_value="R1,250,000",
            data_type="money",
            currency="ZAR",
            confidence=0.98,
        )
        collected_rent = ExtractedFieldRow(
            tenant_id="test-tenant-456",
            deal_id=deal["deal_id"],
            canonical_key="operating_statement.total_collected_base_rent",
            value={"amount": "1180000.00"},
            display_value="R1,180,000",
            data_type="money",
            currency="ZAR",
            confidence=0.97,
        )
        session.add_all([scheduled_rent, collected_rent])
        await session.flush()
        session.add(ExtractedFieldSourceRow(
            tenant_id="test-tenant-456",
            deal_id=deal["deal_id"],
            extracted_field_id=scheduled_rent.id,
            deal_document_id=document["document_id"],
            sheet_name="Rent Roll",
            cell_range="H2:H38",
            quoted_text="Total scheduled base rent",
        ))
        session.add(DealVarianceRow(
            tenant_id="test-tenant-456",
            deal_id=deal["deal_id"],
            category="rent_roll_vs_operating_statement",
            canonical_key="base_rent",
            left_field_id=scheduled_rent.id,
            right_field_id=collected_rent.id,
            left_label="Scheduled base rent",
            right_label="Collected base rent",
            left_value={"amount": "1250000.00"},
            right_value={"amount": "1180000.00"},
            difference_amount=Decimal("70000.00"),
            difference_percent=Decimal("5.932203"),
            financial_impact=Decimal("70000.00"),
            currency="ZAR",
            materiality="material",
            status="open",
        ))
        await session.commit()

    documents = await test_client.get(
        f"/v1/deals/{deal['deal_id']}/documents",
        headers=auth_headers(),
    )
    assert documents.status_code == 200
    assert documents.json()["count"] == 1

    detail = await test_client.get(
        f"/v1/deals/{deal['deal_id']}", headers=auth_headers(),
    )
    assert detail.status_code == 200
    summary = detail.json()["summary"]
    assert summary["document_count"] == 1
    assert summary["documents_pending_extraction"] == 1
    assert summary["documents_pending_review"] == 1
    assert summary["open_variance_count"] == 1
    assert summary["deal_data_ready"] is False


@pytest.mark.asyncio
async def test_deal_is_tenant_isolated(test_client) -> None:
    property_row = await _create_property(test_client)
    deal = await _create_deal(test_client, property_row["property_id"])
    response = await test_client.get(
        f"/v1/deals/{deal['deal_id']}",
        headers=auth_headers(tenant_id="different-tenant"),
    )
    assert response.status_code == 404
