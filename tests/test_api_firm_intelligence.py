"""Firm Intelligence record API tests."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_firm_intelligence_accepts_relationship_and_outcome_records(
    test_client,
) -> None:
    for record_type, title in (
        ("relationship", "Seller relationship: Meridian Properties"),
        ("outcome", "Lund Pointe year-one operating result"),
    ):
        response = await test_client.post(
            "/v1/firm-intelligence/records",
            headers=auth_headers(),
            json={
                "workspace_id": "test-ws-001",
                "record_type": record_type,
                "title": title,
                "summary": "Verified CRE firm knowledge.",
                "content": {"status": "verified"},
                "source_links": {"artifact_id": f"{record_type}-artifact"},
                "tags": ["south_africa", "retail"],
                "asset_class": "retail",
                "country_code": "za",
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["record"]["location"]["country_code"] == "ZA"

    listed = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
        params={"record_type": "outcome", "q": "year-one"},
    )
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["records"][0]["record_type"] == "outcome"


@pytest.mark.asyncio
async def test_firm_intelligence_supports_product_families_and_multiple_types(
    test_client,
) -> None:
    expected_by_family = {
        "firm_playbook": {"assumption", "benchmark", "criteria"},
        "precedents": {"decision", "risk", "relationship"},
        "outcomes": {"outcome"},
    }
    for record_type in {
        record_type
        for family_types in expected_by_family.values()
        for record_type in family_types
    }:
        created = await test_client.post(
            "/v1/firm-intelligence/records",
            headers=auth_headers(),
            json={
                "workspace_id": "test-ws-001",
                "record_type": record_type,
                "title": f"Firm Intelligence {record_type}",
                "summary": f"Verified {record_type} record.",
                "content": {"decision": "approved"},
            },
        )
        assert created.status_code == 201, created.text

    for family, expected_types in expected_by_family.items():
        listed = await test_client.get(
            "/v1/firm-intelligence/records",
            headers=auth_headers(),
            params={"family": family, "limit": 20},
        )
        assert listed.status_code == 200, listed.text
        assert {
            record["record_type"] for record in listed.json()["records"]
        } == expected_types

    selected = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
        params=[
            ("record_types", "decision"),
            ("record_types", "outcome"),
        ],
    )
    assert selected.status_code == 200, selected.text
    assert {
        record["record_type"] for record in selected.json()["records"]
    } == {"decision", "outcome"}

    narrowed = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
        params=[
            ("family", "precedents"),
            ("record_types", "risk"),
            ("record_types", "relationship"),
        ],
    )
    assert narrowed.status_code == 200, narrowed.text
    assert {
        record["record_type"] for record in narrowed.json()["records"]
    } == {"risk", "relationship"}

    no_overlap = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
        params={"family": "firm_playbook", "record_type": "outcome"},
    )
    assert no_overlap.status_code == 200, no_overlap.text
    assert no_overlap.json()["records"] == []
    assert no_overlap.json()["total"] == 0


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

    listed = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
        params={
            "record_type": "decision",
            "decision": "approved",
            "asset_class": "logistics",
            "deal_type": "acquisition",
            "country_code": "za",
            "effective_from": "2026-01-01T00:00:00Z",
            "limit": 1,
        },
    )
    assert listed.status_code == 200, listed.text
    payload = listed.json()
    assert payload["total"] == 1
    assert payload["has_more"] is False
    record = payload["records"][0]
    assert record["references"]["workspace"] == {
        "workspace_id": "firm-intelligence-secondary",
        "name": "Cape Town Acquisitions",
    }
    assert record["references"]["deal"]["name"] == (
        "Harbour Logistics Acquisition"
    )
    assert record["references"]["property"]["name"] == (
        "Harbour Logistics Park"
    )
    assert record["references"]["artifacts"][0]["title"] == (
        "Approved Investment Committee Memo"
    )
    assert record["references"]["vault_files"][0]["filename"] == (
        "Final Rent Roll.xlsx"
    )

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
