"""CRE-native Review table contracts and API behavior."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from cyrenza.cre.native_review_tables import (
    native_table_definition,
    native_table_names,
    validate_native_values,
)
from tests.conftest import auth_headers


def test_native_table_registry_covers_transaction_and_specialist_asset_work() -> None:
    assert set(native_table_names()) >= {
        "debt-terms",
        "development-budget",
        "development-programme",
        "draw-schedule",
        "development-absorption",
        "lease-proposals",
        "disposition-bids",
        "workout-covenants",
        "workout-remedies",
        "asset-performance",
        "capital-plan",
        "multifamily-unit-mix",
        "hospitality-performance",
        "storage-performance",
        "data-centre-capacity",
    }
    for table_name in native_table_names():
        definition = native_table_definition(table_name)
        assert definition["label"]
        assert definition["columns"]
        assert definition["document_kinds"]


def test_native_table_values_are_typed_and_reject_unknown_fields() -> None:
    values = validate_native_values("lease-proposals", {
        "tenant": "Anchor Tenant",
        "rentable_area": "1200.5",
        "term_months": "60",
        "base_rent_monthly": "120000",
        "annual_escalation_rate": "0.05",
    })
    assert values == {
        "tenant": "Anchor Tenant",
        "rentable_area": 1200.5,
        "term_months": 60,
        "base_rent_monthly": 120000.0,
        "annual_escalation_rate": 0.05,
    }
    with pytest.raises(ValueError, match="Unsupported lease-proposals field"):
        validate_native_values("lease-proposals", {
            **values,
            "generic_project_field": "invalid",
        })


@pytest.mark.asyncio
async def test_lease_review_table_replace_filter_correct_and_bulk_review(
    test_client,
) -> None:
    from cyrenza.models import VaultFileRow

    property_response = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Sandton Office Tower",
            "asset_class": "office",
            "city": "Johannesburg",
        },
    )
    deal_response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": property_response.json()["property"]["property_id"],
            "name": "Anchor Tenant Renewal",
            "deal_type": "lease_transaction",
            "currency": "ZAR",
        },
    )
    assert deal_response.status_code == 201, deal_response.text
    deal_id = deal_response.json()["deal"]["deal_id"]
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(VaultFileRow(
            id="lease-proposal-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="anchor-lease-proposal.xlsx",
            document_type="xlsx",
            size_bytes=128,
            storage_path="test/anchor-lease-proposal.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        ))
        await session.commit()
    link = await test_client.post(
        f"/v1/deals/{deal_id}/documents",
        headers=auth_headers(),
        json={
            "vault_file_id": "lease-proposal-file",
            "document_kind": "lease_proposal",
            "is_primary": True,
        },
    )
    assert link.status_code == 201, link.text
    document_id = link.json()["document"]["document_id"]

    schema = await test_client.get(
        f"/v1/deals/{deal_id}/review-schema",
        headers=auth_headers(),
    )
    assert schema.status_code == 200
    assert [view["id"] for view in schema.json()["views"]] == [
        "documents", "lease-proposals", "leases", "reconciliation", "diligence",
    ]

    replaced = await test_client.put(
        f"/v1/deals/{deal_id}/review-tables/lease-proposals",
        headers=auth_headers(),
        json={
            "deal_document_id": document_id,
            "rows": [
                {
                    "record_key": "anchor-base",
                    "values": {
                        "tenant": "Anchor Tenant",
                        "space": "Level 3",
                        "rentable_area": 1200,
                        "term_months": 60,
                        "base_rent_monthly": 120000,
                        "annual_escalation_rate": 0.05,
                        "free_rent_months": 3,
                        "tenant_improvement_allowance": 500000,
                        "proposal_status": "landlord draft",
                    },
                    "source_locator": {"sheet": "Terms", "row": 8},
                    "confidence": 0.96,
                },
                {
                    "record_key": "anchor-counter",
                    "values": {
                        "tenant": "Anchor Tenant",
                        "space": "Level 3",
                        "rentable_area": 1200,
                        "term_months": 60,
                        "base_rent_monthly": 112000,
                        "free_rent_months": 5,
                        "proposal_status": "tenant counter",
                    },
                    "source_locator": {"sheet": "Terms", "row": 16},
                    "confidence": 0.91,
                },
            ],
        },
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["row_count"] == 2

    listed = await test_client.get(
        f"/v1/deals/{deal_id}/review-tables/lease-proposals",
        headers=auth_headers(),
        params={"q": "tenant counter", "sort": "base_rent_monthly", "order": "desc"},
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    counter = listed.json()["rows"][0]
    assert counter["base_rent_monthly"] == 112000.0
    assert counter["source_locator"] == {"sheet": "Terms", "row": 16}

    corrected = await test_client.patch(
        f"/v1/deals/{deal_id}/review-tables/lease-proposals/{counter['row_id']}",
        headers=auth_headers(),
        json={
            "review_status": "corrected",
            "values": {"base_rent_monthly": 115000},
        },
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["row"]["base_rent_monthly"] == 115000.0
    assert corrected.json()["row"]["review_status"] == "corrected"

    remaining = next(
        row for row in replaced.json()["rows"]
        if row["row_id"] != counter["row_id"]
    )
    approved = await test_client.post(
        f"/v1/deals/{deal_id}/review-tables/lease-proposals/review",
        headers=auth_headers(),
        json={"row_ids": [remaining["row_id"]], "review_status": "approved"},
    )
    assert approved.status_code == 200, approved.text

    summary = await test_client.get(
        f"/v1/deals/{deal_id}", headers=auth_headers(),
    )
    assert summary.status_code == 200, summary.text
    assert summary.json()["summary"]["table_review"]["lease-proposals"] == {
        "total": 2,
        "reviewed": 2,
        "human_reviewed": 2,
        "system_validated": 0,
        "pending": 0,
        "rejected": 0,
    }


@pytest.mark.asyncio
async def test_native_table_cannot_be_used_by_the_wrong_deal_type(test_client) -> None:
    property_response = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Wrong Table Property",
            "asset_class": "office",
        },
    )
    deal_response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": property_response.json()["property"]["property_id"],
            "name": "Wrong Table Acquisition",
            "deal_type": "acquisition",
        },
    )
    response = await test_client.get(
        f"/v1/deals/{deal_response.json()['deal']['deal_id']}/review-tables/workout-remedies",
        headers=auth_headers(),
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_native_document_ingestion_builds_source_linked_development_budget(
    test_client, monkeypatch,
) -> None:
    from unittest.mock import AsyncMock

    from cyrenza.cre.native_table_ingestion import ingest_native_review_document
    from cyrenza.models import (
        DealDocumentRow,
        DealReviewTableRow,
        DealRow,
        PropertyRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="property-native-budget",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Rosebank Development",
            asset_class="mixed_use",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-native-budget",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Rosebank Development",
            deal_type="development",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        vault_file = VaultFileRow(
            id="file-native-budget",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="rosebank-development-budget.xlsx",
            document_type="xlsx",
            size_bytes=2048,
            storage_path="test/rosebank-development-budget.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        document = DealDocumentRow(
            id="document-native-budget",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=vault_file.id,
            document_kind="construction_budget",
            linked_by_user_id="test-user-123",
        )
        session.add_all([property_row, deal, vault_file, document])
        await session.commit()

    candidate = {
        "headers": [],
        "rows": [],
        "sheet": "Cost Plan",
        "normalized": {
            "headers": [
                "Cost Category", "Line Item", "Original Budget",
                "Approved Changes", "Revised Budget", "Committed",
                "Paid to Date", "Cost to Complete", "Forecast Final Cost",
            ],
            "rows": [
                ["Land", "Site acquisition", "90000000", "0", "90000000", "90000000", "90000000", "0", "90000000"],
                ["Hard costs", "Main works", "250000000", "10000000", "260000000", "220000000", "125000000", "135000000", "264000000"],
            ],
        },
    }
    monkeypatch.setattr(
        "cyrenza.cre.native_table_ingestion.read_cre_table_candidates",
        AsyncMock(return_value=[candidate]),
    )

    result = await ingest_native_review_document(
        "document-native-budget", session_factory=factory,
    )
    assert result.status == "extracted"
    assert result.tables == {"development-budget": 2}

    async with factory() as session:
        rows = list((await session.scalars(
            select(DealReviewTableRow).where(
                DealReviewTableRow.deal_id == "deal-native-budget",
                DealReviewTableRow.table_name == "development-budget",
            ).order_by(DealReviewTableRow.record_key)
        )).all())
        assert len(rows) == 2
        assert rows[0].deal_document_id == "document-native-budget"
        assert {row.source_locator["row"] for row in rows} == {2, 3}
        assert all(
            row.source_locator["sheet"] == "Cost Plan" for row in rows
        )
        assert all(row.validation_status == "passed" for row in rows)
        assert all(row.validation_findings == [] for row in rows)
        main_works = next(
            row for row in rows if row.values["line_item"] == "Main works"
        )
        assert main_works.values["revised_budget"] == 260000000.0
        document = await session.get(
            DealDocumentRow, "document-native-budget",
        )
        assert document.extraction_status == "extracted"
        assert document.review_status == "system_validated"
        assert document.metadata_["cre_native_table_counts"] == {
            "development-budget": 2,
        }


def test_native_document_schedules_durable_document_processing(monkeypatch) -> None:
    from cyrenza.cre.deal_documents import schedule_deal_document_ingestion
    from cyrenza.models import DealDocumentRow, VaultFileRow

    scheduled: list[str] = []

    def _capture(name, coroutine):
        scheduled.append(name)
        coroutine.close()

    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", _capture)
    document = DealDocumentRow(
        id="document-native-schedule",
        tenant_id="test-tenant-456",
        workspace_id="test-ws-001",
        deal_id="deal-native-schedule",
        vault_file_id="file-native-schedule",
        document_kind="construction_budget",
    )
    vault_file = VaultFileRow(
        id="file-native-schedule",
        tenant_id="test-tenant-456",
        workspace_id="test-ws-001",
        filename="budget.xlsx",
        document_type="xlsx",
        size_bytes=128,
        storage_path="test/budget.xlsx",
        status="ready",
        security_status="clean",
        owner_id="test-user-123",
    )

    schedule_deal_document_ingestion(document, vault_file)
    assert scheduled == [
        "cre_document_enqueue:document-native-schedule",
    ]
