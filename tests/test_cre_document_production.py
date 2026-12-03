"""Governed mapping reuse, extraction coverage, and production routing."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from tests.conftest import auth_headers


async def _seed_document(
    test_client,
    *,
    suffix: str,
    deal_type: str,
    document_kind: str,
) -> tuple[str, str]:
    from cyrenza.models import (
        DealDocumentRow,
        DealRow,
        PropertyRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id=f"property-{suffix}",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name=f"{suffix.title()} Property",
            asset_class="mixed_use" if deal_type == "development" else "office",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id=f"deal-{suffix}",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name=f"{suffix.title()} Deal",
            deal_type=deal_type,
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        vault_file = VaultFileRow(
            id=f"file-{suffix}",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename=f"{suffix}.xlsx",
            document_type="xlsx",
            size_bytes=1024,
            storage_path=f"test/{suffix}.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        document = DealDocumentRow(
            id=f"document-{suffix}",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=vault_file.id,
            document_kind=document_kind,
            linked_by_user_id="test-user-123",
        )
        session.add_all([property_row, deal, vault_file, document])
        await session.commit()
    return deal.id, document.id


async def _create_and_activate_mapping(test_client, payload: dict) -> dict:
    created = await test_client.post(
        "/v1/document-mappings",
        headers=auth_headers(),
        json={"workspace_id": "test-ws-001", **payload},
    )
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "draft"
    activated = await test_client.post(
        f"/v1/document-mappings/{created.json()['mapping_id']}/activate",
        headers=auth_headers(),
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "active"
    return activated.json()


@pytest.mark.asyncio
async def test_mapping_versions_require_activation_and_retire_prior_version(
    test_client,
) -> None:
    payload = {
        "workspace_id": "test-ws-001",
        "name": "Firm rent ledger",
        "document_kind": "rent_roll",
        "table_name": "rent_roll",
        "match_headers": ["Space", "Occupier", "Monthly Amount"],
        "field_mapping": {
            "Space": "suite",
            "Occupier": "tenant_name",
            "Monthly Amount": "base_rent_monthly",
        },
    }
    first = await test_client.post(
        "/v1/document-mappings", headers=auth_headers(), json=payload,
    )
    assert first.status_code == 201, first.text
    first_id = first.json()["mapping_id"]
    await test_client.post(
        f"/v1/document-mappings/{first_id}/activate", headers=auth_headers(),
    )

    second = await test_client.post(
        "/v1/document-mappings",
        headers=auth_headers(),
        json={
            **payload,
            "field_mapping": {
                **payload["field_mapping"],
                "Annual Amount": "base_rent_annual",
            },
        },
    )
    assert second.status_code == 201, second.text
    assert second.json()["version"] == 2
    active = await test_client.get(
        "/v1/document-mappings",
        headers=auth_headers(),
        params={"workspace_id": "test-ws-001", "status": "active"},
    )
    assert [row["mapping_id"] for row in active.json()] == [first_id]

    second_id = second.json()["mapping_id"]
    await test_client.post(
        f"/v1/document-mappings/{second_id}/activate", headers=auth_headers(),
    )
    all_versions = await test_client.get(
        "/v1/document-mappings",
        headers=auth_headers(),
        params={"workspace_id": "test-ws-001"},
    )
    statuses = {row["mapping_id"]: row["status"] for row in all_versions.json()}
    assert statuses == {first_id: "retired", second_id: "active"}


@pytest.mark.asyncio
async def test_document_can_be_explicitly_reextracted_after_mapping_activation(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import DealDocumentRow

    deal_id, document_id = await _seed_document(
        test_client,
        suffix="reextract-rent",
        deal_type="acquisition",
        document_kind="rent_roll",
    )
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        document = await session.get(DealDocumentRow, document_id)
        document.extraction_status = "needs_mapping"
        document.metadata_ = {"cre_extraction_error": "Unknown headers"}
        await session.commit()

    scheduled = []
    monkeypatch.setattr(
        "cyrenza.routers.cre_tables.schedule_deal_document_ingestion",
        lambda document, vault_file, **_kwargs: scheduled.append(
            (document.id, vault_file.id)
        ),
    )
    response = await test_client.post(
        f"/v1/deals/{deal_id}/documents/{document_id}/reextract",
        headers=auth_headers(),
    )
    assert response.status_code == 202, response.text
    assert response.json()["extraction_status"] == "pending"
    assert scheduled == [(document_id, "file-reextract-rent")]
    async with factory() as session:
        document = await session.get(DealDocumentRow, document_id)
        assert document.extraction_status == "pending"
        assert "cre_extraction_error" not in document.metadata_


@pytest.mark.asyncio
async def test_governed_mapping_resolves_system_exception_and_routes_row_review(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
    from cyrenza.models import (
        DealDocumentExtractionRunRow,
        DealDocumentRow,
        DealProductionExceptionRow,
        RentRollEntryRow,
    )

    deal_id, document_id = await _seed_document(
        test_client,
        suffix="governed-rent",
        deal_type="acquisition",
        document_kind="rent_roll",
    )
    candidate = {
        "headers": [
            "Premises Ref", "Occupier Legal Name", "Lettable Measure",
            "Contracted Monthly Consideration", "Contracted Annual Consideration",
            "Lease End", "Space State",
        ],
        "rows": [[
            "A-100", "Anchor Tenant", "1200", "100000", "1000000",
            "2030-06-30", "Occupied",
        ]],
        "sheet": "Occupancy Ledger",
    }
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value=candidate),
    )
    factory = test_client._transport.app.state.session_factory_test

    first = await ingest_rent_roll_document(document_id, session_factory=factory)
    assert first.status == "needs_mapping"
    open_exceptions = await test_client.get(
        f"/v1/deals/{deal_id}/production-exceptions",
        headers=auth_headers(),
    )
    assert open_exceptions.status_code == 200, open_exceptions.text
    assert [(row["category"], row["route"]) for row in open_exceptions.json()] == [
        ("mapping_required", "system_production"),
    ]
    system_exception_id = open_exceptions.json()[0]["production_exception_id"]
    manual_override = await test_client.patch(
        f"/v1/deals/{deal_id}/production-exceptions/{system_exception_id}/resolve",
        headers=auth_headers(),
        json={"resolution": "Manually treat the unsupported mapping as resolved."},
    )
    assert manual_override.status_code == 409, manual_override.text
    from cyrenza.cre.context import build_deal_context

    async with factory() as session:
        context_text = await build_deal_context(
            session,
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_id,
            user_id="test-user-123",
            tenant_role="admin",
        )
        context = json.loads(context_text.splitlines()[-1])
        assert context["material_attention"]["system_exceptions"][0]["route"] == "system_production"

    mapping = await _create_and_activate_mapping(test_client, {
        "name": "Occupancy ledger v1",
        "document_kind": "rent_roll",
        "table_name": "rent_roll",
        "match_headers": [
            "Premises Ref", "Occupier Legal Name",
            "Contracted Monthly Consideration",
        ],
        "field_mapping": {
            "Premises Ref": "suite",
            "Occupier Legal Name": "tenant_name",
            "Lettable Measure": "rentable_area",
            "Contracted Monthly Consideration": "base_rent_monthly",
            "Contracted Annual Consideration": "base_rent_annual",
            "Lease End": "lease_expiration_date",
            "Space State": "occupancy_status",
        },
        "deal_type": "acquisition",
        "asset_class": "office",
    })

    second = await ingest_rent_roll_document(document_id, session_factory=factory)
    assert second.status == "extracted"
    async with factory() as session:
        row = await session.scalar(select(RentRollEntryRow).where(
            RentRollEntryRow.deal_document_id == document_id,
        ))
        assert row.validation_status == "requires_review"
        document = await session.get(DealDocumentRow, document_id)
        assert document.metadata_["cre_header_mapping_id"] == mapping["mapping_id"]
        coverage = document.metadata_["cre_extraction_coverage"]["rent_roll"]["rent_roll"]
        assert coverage["mapping_source"] == "firm"
        assert coverage["required_target_field_coverage"] == 1.0
        assert coverage["customer_resolution_row_count"] == 1

    open_exceptions = await test_client.get(
        f"/v1/deals/{deal_id}/production-exceptions",
        headers=auth_headers(),
    )
    assert [(row["category"], row["route"]) for row in open_exceptions.json()] == [
        ("row_validation", "client_evidence"),
    ]
    resolved = await test_client.get(
        f"/v1/deals/{deal_id}/production-exceptions?status=resolved",
        headers=auth_headers(),
    )
    assert {row["category"] for row in resolved.json()} == {"mapping_required"}

    candidate["rows"][0][4] = "1200000"
    third = await ingest_rent_roll_document(document_id, session_factory=factory)
    assert third.status == "extracted"
    assert (await test_client.get(
        f"/v1/deals/{deal_id}/production-exceptions",
        headers=auth_headers(),
    )).json() == []

    async with factory() as session:
        runs = list((await session.scalars(
            select(DealDocumentExtractionRunRow).where(
                DealDocumentExtractionRunRow.deal_document_id == document_id,
            )
        )).all())
        assert [run.status for run in runs].count("needs_mapping") == 1
        assert [run.status for run in runs].count("extracted") == 2
        exceptions = list((await session.scalars(
            select(DealProductionExceptionRow).where(
                DealProductionExceptionRow.deal_document_id == document_id,
            )
        )).all())
        assert {row.category for row in exceptions} == {
            "mapping_required", "row_validation",
        }
        assert all(row.status == "resolved" for row in exceptions)


@pytest.mark.asyncio
async def test_active_mapping_drives_native_development_extraction(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.native_table_ingestion import ingest_native_review_document
    from cyrenza.models import DealDocumentRow, DealReviewTableRow

    deal_id, document_id = await _seed_document(
        test_client,
        suffix="governed-development",
        deal_type="development",
        document_kind="construction_budget",
    )
    mapping = await _create_and_activate_mapping(test_client, {
        "name": "Development cost ledger",
        "document_kind": "construction_budget",
        "table_name": "development-budget",
        "match_headers": ["Ledger Group", "Cost Narrative", "Control Amount"],
        "field_mapping": {
            "Ledger Group": "category",
            "Cost Narrative": "line_item",
            "Control Amount": "revised_budget",
        },
        "deal_type": "development",
    })
    candidate = {
        "headers": ["Ledger Group", "Cost Narrative", "Control Amount"],
        "rows": [["Hard costs", "Main works", "260000000"]],
        "sheet": "Cost Control",
    }
    monkeypatch.setattr(
        "cyrenza.cre.native_table_ingestion.read_cre_table_candidates",
        AsyncMock(return_value=[candidate]),
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_native_review_document(
        document_id, session_factory=factory,
    )
    assert result.status == "extracted"
    assert result.tables == {"development-budget": 1}

    async with factory() as session:
        row = await session.scalar(select(DealReviewTableRow).where(
            DealReviewTableRow.deal_id == deal_id,
            DealReviewTableRow.table_name == "development-budget",
        ))
        assert row.values == {
            "category": "Hard costs",
            "line_item": "Main works",
            "revised_budget": 260000000.0,
        }
        assert row.validation_status == "passed"
        document = await session.get(DealDocumentRow, document_id)
        assert document.metadata_["cre_native_table_mapping_ids"] == {
            "development-budget": mapping["mapping_id"],
        }
        coverage = document.metadata_["cre_extraction_coverage"]["native"]
        assert coverage["development-budget"]["mapping_source"] == "firm"

    listed = await test_client.get(
        f"/v1/deals/{deal_id}/documents/{document_id}/extraction-runs",
        headers=auth_headers(),
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["mapping_ids"] == [mapping["mapping_id"]]
    assert listed.json()[0]["coverage"]["development-budget"][
        "system_validation_rate"
    ] == 1.0


@pytest.mark.asyncio
async def test_governed_mapping_supports_repeating_statement_period_columns(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.operating_statement_ingestion import (
        ingest_operating_statement_document,
    )
    from cyrenza.models import DealDocumentRow, OperatingStatementLineRow

    _deal_id, document_id = await _seed_document(
        test_client,
        suffix="governed-statement",
        deal_type="asset_review",
        document_kind="operating_statement",
    )
    mapping = await _create_and_activate_mapping(test_client, {
        "name": "Firm management accounts",
        "document_kind": "operating_statement",
        "table_name": "operating_statement",
        "match_headers": ["Ledger Narrative", "P01", "Control Sum"],
        "field_mapping": {
            "Ledger Narrative": "line_item",
            "P01": "month",
            "P02": "month",
            "Control Sum": "total",
        },
        "deal_type": "asset_review",
    })
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value={
            "headers": ["Ledger Narrative", "P01", "P02", "Control Sum"],
            "rows": [["Base Rental Income", "500000", "500000", "1000000"]],
            "sheet": "Management Accounts",
        }),
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_operating_statement_document(
        document_id, session_factory=factory,
    )
    assert result.status == "extracted"
    assert result.row_count == 1
    async with factory() as session:
        line = await session.scalar(select(OperatingStatementLineRow).where(
            OperatingStatementLineRow.deal_document_id == document_id,
        ))
        assert float(line.amount) == 1_000_000
        assert line.validation_status == "passed"
        document = await session.get(DealDocumentRow, document_id)
        assert document.metadata_["cre_header_mapping_id"] == mapping["mapping_id"]
        coverage = document.metadata_["cre_extraction_coverage"][
            "operating_statement"
        ]["operating_statement"]
        assert coverage["mapped_source_column_count"] == 4
        assert coverage["required_target_field_coverage"] == 1.0
