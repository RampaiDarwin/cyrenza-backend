"""The Assistant's Deal Room tool exposes one governed CRE review boundary."""
from __future__ import annotations

from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from cyrenza.models import (
    DealDocumentRow,
    DealVarianceRow,
    RentRollEntryRow,
    VaultFileRow,
)
from cyrenza.tools.base import ErrorCode, ToolContext
from cyrenza.tools.tabular_review import DealReviewTool
from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_deal_review_tool_spans_cre_schedules_reconciliation_and_diligence(
    test_client,
) -> None:
    created = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Assistant Deal Room Acquisition",
            "deal_type": "acquisition",
            "property": {
                "name": "Assistant Deal Room Property",
                "asset_class": "office",
                "country_code": "ZA",
            },
        },
    )
    assert created.status_code == 201, created.text
    deal_id = created.json()["deal"]["deal_id"]

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        vault_file = VaultFileRow(
            id="assistant-review-rent-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="rent-roll.xlsx",
            storage_path="test/assistant-review-rent-roll.xlsx",
            document_type="xlsx",
            size_bytes=1024,
            status="ready",
            owner_id="test-user-123",
        )
        document = DealDocumentRow(
            id="assistant-review-rent-document",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_id,
            vault_file_id=vault_file.id,
            document_kind="rent_roll",
            extraction_status="extracted",
            review_status="unreviewed",
        )
        rent_row = RentRollEntryRow(
            id="assistant-review-rent-row",
            tenant_id="test-tenant-456",
            deal_id=deal_id,
            deal_document_id=document.id,
            record_key="suite-100",
            suite="100",
            tenant_name="Anchor Tenant",
            occupancy_status="occupied",
            rentable_area=Decimal("4500"),
            source_locator={"sheet": "Rent Roll", "normalized_row": 4},
        )
        variance = DealVarianceRow(
            id="assistant-review-variance",
            tenant_id="test-tenant-456",
            deal_id=deal_id,
            category="lease_vs_rent_roll",
            canonical_key="suite-100:rent",
            left_label="Executed lease",
            right_label="Rent roll",
            left_value={"value": "140000"},
            right_value={"value": "150000"},
            financial_impact=Decimal("120000"),
            currency="ZAR",
            materiality="review",
            status="open",
        )
        session.add_all([vault_file, document, rent_row, variance])
        await session.commit()

        ctx = ToolContext(
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            db=session,
            redis=AsyncMock(),
            tenant_role="admin",
            enforce_authorization=True,
            deal_id=deal_id,
        )
        tool = DealReviewTool()

        schema = await tool.safe_execute({"action": "review_schema"}, ctx)
        assert not schema.is_error
        assert schema.data["asset_class"] == "office"
        assert {view["id"] for view in schema.data["views"]}.issuperset({
            "rent-roll", "operating-statement", "leases",
            "reconciliation", "diligence",
        })

        table = await tool.safe_execute({
            "action": "get_table",
            "table_name": "rent-roll",
        }, ctx)
        assert not table.is_error
        assert table.data["rows"][0]["values"]["tenant_name"] == "Anchor Tenant"
        assert table.data["rows"][0]["source_locator"]["normalized_row"] == 4

        reviewed = await tool.safe_execute({
            "action": "review_rows",
            "table_name": "rent-roll",
            "row_ids": [rent_row.id],
            "review_status": "approved",
        }, ctx)
        assert not reviewed.is_error
        await session.refresh(document)
        assert document.review_status == "approved"

        variances = await tool.safe_execute({
            "action": "list_variances",
            "status": "open",
        }, ctx)
        assert variances.data["variances"][0]["variance_id"] == variance.id
        resolved = await tool.safe_execute({
            "action": "resolve_variance",
            "variance_id": variance.id,
            "status": "resolved",
            "resolution": "Lease reviewed; corrected schedule accepted.",
        }, ctx)
        assert not resolved.is_error

        issue = await tool.safe_execute({
            "action": "create_diligence",
            "title": "Anchor recovery cap",
            "category": "lease",
            "severity": "high",
            "description": "The executed lease caps operating-cost recoveries.",
            "impact": "Potential recurring NOI shortfall.",
            "owner_user_id": "test-user-123",
        }, ctx)
        assert not issue.is_error
        issue_id = issue.data["issue"]["issue_id"]
        listed = await tool.safe_execute({"action": "list_diligence"}, ctx)
        assert any(item["issue_id"] == issue_id for item in listed.data["issues"])

        ctx.tenant_role = "user"
        ctx.workspace_role = "editor"
        forbidden = await tool.safe_execute({
            "action": "update_diligence",
            "issue_id": issue_id,
            "status": "accepted_risk",
            "resolution": "Accept the quantified exposure.",
        }, ctx)
        assert forbidden.is_error
        assert forbidden.error_code == ErrorCode.PERMISSION
