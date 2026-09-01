"""Firm Intelligence record API tests."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_ungoverned_generic_firm_intelligence_surface_is_retired(
    test_client,
) -> None:
    payload = {
        "workspace_id": "test-ws-001",
        "record_type": "criteria",
        "title": "Ungoverned criteria",
        "summary": "Must not become firm knowledge.",
    }
    created = await test_client.post(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
        json=payload,
    )
    listed = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
    )
    detail = await test_client.get(
        "/v1/firm-intelligence/records/arbitrary-record",
        headers=auth_headers(),
    )
    assert created.status_code == 404
    assert listed.status_code == 404
    assert detail.status_code == 404


@pytest.mark.asyncio
async def test_firm_intelligence_is_cross_workspace_filterable_and_resolves_links(
    test_client,
) -> None:
    from cyrenza.models import (
        ArtifactRow,
        DealRow,
        FirmIntelligenceRecordRow,
        PropertyRow,
        VaultFileRow,
        WorkspaceRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        workspace = WorkspaceRow(
            id="firm-intelligence-secondary",
            tenant_id="test-tenant-456",
            name="Cape Town Acquisitions",
            slug="cape-town-acquisitions",
            owner_id="test-user-123",
        )
        property_row = PropertyRow(
            id="firm-intelligence-property",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            name="Harbour Logistics Park",
            asset_class="logistics",
            city="Cape Town",
            region="Western Cape",
            country_code="ZA",
            currency="ZAR",
        )
        deal = DealRow(
            id="firm-intelligence-deal",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            property_id=property_row.id,
            name="Harbour Logistics Acquisition",
            deal_type="acquisition",
            stage="closed",
            status="completed",
            currency="ZAR",
        )
        artifact = ArtifactRow(
            id="firm-intelligence-memo",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            deal_id=deal.id,
            title="Approved Investment Committee Memo",
            format="docx",
            storage_path="artifacts/firm-intelligence-memo.docx",
        )
        vault_file = VaultFileRow(
            id="firm-intelligence-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            filename="Final Rent Roll.xlsx",
            document_type="spreadsheet",
            size_bytes=1024,
            storage_path="vault/final-rent-roll.xlsx",
            status="ready",
            security_status="ready",
            owner_id="test-user-123",
            version=2,
        )
        source_links = {
            "memo_artifact_id": artifact.id,
            "rent_roll_vault_file_id": vault_file.id,
        }
        decision = FirmIntelligenceRecordRow(
            id="firm-intelligence-decision",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            deal_id=deal.id,
            record_type="decision",
            title="Harbour Logistics Acquisition: approved",
            summary="Approved against the verified base underwriting.",
            content={"decision": "approved"},
            source_links=source_links,
            tags=["investment_committee"],
            asset_class="logistics",
            deal_type="acquisition",
            city="Cape Town",
            region="Western Cape",
            country_code="ZA",
            effective_at=datetime(2026, 1, 15, tzinfo=UTC),
        )
        outcome = FirmIntelligenceRecordRow(
            id="firm-intelligence-outcome",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            deal_id=deal.id,
            record_type="outcome",
            title="Harbour Logistics year-one outcome",
            summary="Year-one NOI exceeded the approved underwriting.",
            content={
                "status": "outperforming",
                "approved_metrics": {"net_operating_income": 10_000_000},
                "actual_metrics": {"net_operating_income": 11_000_000},
                "variances": {"net_operating_income": 1_000_000},
            },
            source_links=source_links,
            tags=["outcome", "year_one"],
            asset_class="logistics",
            deal_type="acquisition",
            city="Cape Town",
            region="Western Cape",
            country_code="ZA",
            effective_at=datetime(2027, 1, 15, tzinfo=UTC),
        )
        session.add_all([
            workspace, property_row, deal, artifact, vault_file,
            decision, outcome,
        ])
        await session.commit()

    comparisons = await test_client.get(
        "/v1/firm-intelligence/outcome-comparisons",
        headers=auth_headers(),
        params={
            "status": "outperforming",
            "deal_type": "acquisition",
            "city": "Cape Town",
        },
    )
    assert comparisons.status_code == 200, comparisons.text
    comparison_payload = comparisons.json()
    assert comparison_payload["total"] == 1
    comparison = comparison_payload["comparisons"][0]
    assert comparison["approved_metrics"]["net_operating_income"] == 10_000_000
    assert comparison["actual_metrics"]["net_operating_income"] == 11_000_000
    assert comparison["variance_percentages"]["net_operating_income"] == 0.1
    assert comparison["references"]["deal"]["deal_id"] == deal.id

    comparison_detail = await test_client.get(
        f"/v1/firm-intelligence/outcome-comparisons/{outcome.id}",
        headers=auth_headers(),
    )
    assert comparison_detail.status_code == 200, comparison_detail.text
    assert comparison_detail.json() == comparison

    non_outcome_detail = await test_client.get(
        f"/v1/firm-intelligence/outcome-comparisons/{decision.id}",
        headers=auth_headers(),
    )
    assert non_outcome_detail.status_code == 404
