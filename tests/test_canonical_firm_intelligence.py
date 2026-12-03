"""Canonical Firm Intelligence crosses workspaces only after governance."""

from __future__ import annotations

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock

import pytest

from cyrenza.cre.firm_policy import active_policy_versions_for_deal
from cyrenza.cre.property_performance import compare_property_performance
from cyrenza.models import (
    DealRow,
    FirmIntelligenceRecordRow,
    FirmPolicySetRow,
    FirmPolicyVersionRow,
    ProfessionalWorkRow,
    ProfessionalWorkSubjectRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    UserRow,
    WorkspaceRow,
)
from cyrenza.routers.cre_precedents import _largest_performance_variance
from cyrenza.tools.base import ToolContext
from cyrenza.tools.firm_intelligence import (
    FirmIntelligenceOperations,
    _largest_variance,
)
from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_published_standard_is_firm_wide_and_assistant_canonical(
    test_client,
) -> None:
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        workspace = WorkspaceRow(
            id="firm-wide-secondary",
            tenant_id="test-tenant-456",
            name="Shared Credit",
            slug="shared-credit",
            owner_id="test-user-123",
        )
        property_row = PropertyRow(
            id="firm-wide-property",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            name="Firm-wide Logistics Park",
            asset_class="industrial",
            country_code="US",
            currency="USD",
        )
        deal = DealRow(
            id="firm-wide-deal",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            property_id=property_row.id,
            name="Firm-wide Logistics Acquisition",
            deal_type="acquisition",
            stage="screening",
            status="active",
            currency="USD",
        )
        policy_set = FirmPolicySetRow(
            id="firm-wide-standard-set",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Firm Acquisition Standard",
            description="The governed acquisition standard for the firm.",
            status="active",
            created_by_user_id="test-user-123",
        )
        version = FirmPolicyVersionRow(
            id="firm-wide-standard-version",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            policy_set_id=policy_set.id,
            version=1,
            status="active",
            scope={"deal_types": ["acquisition"]},
            effective_from=datetime.now(UTC),
            activated_by_user_id="test-user-123",
            activated_at=datetime.now(UTC),
            created_by_user_id="test-user-123",
        )
        ungoverned = FirmIntelligenceRecordRow(
            id="ungoverned-generic-record",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            record_type="criteria",
            title="Unreviewed acquisition criterion",
            summary="Must not enter the canonical firm library.",
            content={},
        )
        session.add_all([
            workspace, property_row, deal, policy_set, version, ungoverned,
        ])
        await session.commit()

        applicable = await active_policy_versions_for_deal(session, deal=deal)
        assert [row.id for row in applicable] == [version.id]

        result = await FirmIntelligenceOperations().safe_execute(
            {"action": "search", "family": "standards", "limit": 10},
            ToolContext(
                tenant_id="test-tenant-456",
                workspace_id=workspace.id,
                user_id="test-user-123",
                db=session,
                redis=AsyncMock(),
                tenant_role="member",
                enforce_authorization=True,
            ),
        )
        all_result = await FirmIntelligenceOperations().safe_execute(
            {"action": "search", "limit": 10},
            ToolContext(
                tenant_id="test-tenant-456",
                workspace_id=workspace.id,
                user_id="test-user-123",
                db=session,
                redis=AsyncMock(),
                tenant_role="member",
                enforce_authorization=True,
            ),
        )

    assert result.is_error is False, result.error_message
    canonical = next(
        row for row in result.data["records"]
        if row["record_id"] == "firm-wide-standard-version"
    )
    assert canonical["record_kind"] == "standard"
    assert canonical["family"] == "standards"
    assert canonical["href"] == (
        "/firm-intelligence/standards/firm-wide-standard-version"
    )
    assert canonical["citation_marker"].startswith("[FIRM:")
    assert all_result.is_error is False, all_result.error_message
    assert "ungoverned-generic-record" not in {
        row["record_id"] for row in all_result.data["records"]
    }

    dimensions = await test_client.get(
        "/v1/firm-intelligence/dimensions",
        headers=auth_headers(),
    )
    assert dimensions.status_code == 200, dimensions.text
    assert any(
        row["property_id"] == "firm-wide-property"
        for row in dimensions.json()["properties"]
    )
    assert any(
        row["user_id"] == "test-user-123"
        for row in dimensions.json()["users"]
    )


@pytest.mark.asyncio
async def test_dimensions_do_not_disclose_another_users_personal_property(
    test_client,
) -> None:
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        other_user = UserRow(
            id="private-property-owner",
            tenant_id="test-tenant-456",
            email="private-property-owner@cyrenza.test",
            username="private-property-owner",
            role="member",
            status="active",
            email_verified=True,
        )
        private_workspace = WorkspaceRow(
            id="private-property-workspace",
            tenant_id="test-tenant-456",
            name="Private Property Workspace",
            slug="private-property-workspace",
            owner_id=other_user.id,
            is_personal=True,
        )
        private_property = PropertyRow(
            id="private-property",
            tenant_id="test-tenant-456",
            workspace_id=private_workspace.id,
            name="Private Property",
            asset_class="office",
            country_code="US",
            currency="USD",
        )
        session.add_all([other_user, private_workspace, private_property])
        await session.commit()

    response = await test_client.get(
        "/v1/firm-intelligence/dimensions",
        headers=auth_headers(),
    )

    assert response.status_code == 200, response.text
    property_ids = {
        row["property_id"] for row in response.json()["properties"]
    }
    assert private_property.id not in property_ids


@pytest.mark.asyncio
async def test_performance_learning_excludes_drafts_and_keeps_direction(
    test_client,
) -> None:
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="performance-governance-property",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Performance Governance Property",
            asset_class="office",
            country_code="GB",
            currency="GBP",
        )
        deal = DealRow(
            id="performance-governance-deal",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Performance Governance Review",
            deal_type="asset_review",
            stage="opened",
            status="active",
            currency="GBP",
        )
        work = ProfessionalWorkRow(
            id="performance-governance-work",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_context_id=deal.id,
            assignment_type="asset_strategy_review",
            title="Quarterly asset review",
            purpose="Establish actual performance against the accepted case.",
            status="in_progress",
            scope={},
            exclusions=[],
            expected_outputs=["performance review"],
            responsibility_manifest={
                "cyrenza_produces": ["performance review"],
                "client_provides": ["reporting evidence"],
                "client_retains": ["asset-management authority"],
            },
            owner_user_id="test-user-123",
            created_by_user_id="test-user-123",
        )
        subject = ProfessionalWorkSubjectRow(
            id="performance-governance-subject",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            professional_work_id=work.id,
            subject_type="property",
            property_id=property_row.id,
            role="primary",
            position=0,
            created_by_user_id="test-user-123",
        )
        draft = PropertyPerformancePeriodRow(
            id="performance-governance-draft",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            professional_work_id=work.id,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 3, 31),
            period_type="quarterly",
            status="draft",
            actual_metrics={"net_operating_income": 1_100_000},
            created_by_user_id="test-user-123",
        )
        approved = PropertyPerformancePeriodRow(
            id="performance-governance-approved",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            professional_work_id=work.id,
            period_start=date(2026, 4, 1),
            period_end=date(2026, 6, 30),
            period_type="quarterly",
            status="approved",
            actual_metrics={"net_operating_income": 1_200_000},
            approved_by_user_id="test-user-123",
            approved_at=datetime.now(UTC),
            created_by_user_id="test-user-123",
        )
        session.add_all([property_row, deal, work, subject, draft, approved])
        await session.commit()

    response = await test_client.get(
        "/v1/firm-intelligence/performance",
        headers=auth_headers(),
    )
    assert response.status_code == 200, response.text
    # Approval keeps the period authoritative in its source workspace; it is
    # not Firm Intelligence until a completed review is deliberately published.
    assert response.json()["performance"] == []
    draft_detail = await test_client.get(
        "/v1/firm-intelligence/performance/performance-governance-draft",
        headers=auth_headers(),
    )
    assert draft_detail.status_code == 404

    comparison, exceptions = compare_property_performance(
        actual={"net_operating_income": 1_200_000},
        underwriting={"net_operating_income": 1_000_000},
        budget={},
        business_plan={},
        materiality_thresholds={"net_operating_income": 0.10},
    )
    variance = comparison["metrics"]["net_operating_income"]["underwriting"]
    assert variance["direction"] == "favorable"
    assert variance["material_magnitude"] is True
    assert variance["material"] is False
    assert exceptions == []

    legacy_comparison = {
        "metrics": {
            "net_operating_income": {
                "actual": 1_200_000,
                "underwriting": {
                    "value": 1_000_000,
                    "variance": 200_000,
                    "variance_pct": 0.20,
                    "threshold": 0.10,
                    "adverse": False,
                    "material": False,
                },
            },
        },
    }
    assert _largest_performance_variance(legacy_comparison) == {
        "metric": "net_operating_income",
        "baseline": "underwriting",
        "actual": 1_200_000,
        "expected": 1_000_000,
        "variance": 200_000,
        "variance_pct": 0.20,
        "direction": "favorable",
        "threshold": 0.10,
        "material_magnitude": True,
    }
    assert _largest_variance(legacy_comparison) == {
        "metric": "net_operating_income",
        "baseline": "underwriting",
        "variance": 200_000,
        "variance_pct": 0.20,
        "direction": "favorable",
        "threshold": 0.10,
        "material_magnitude": True,
    }
