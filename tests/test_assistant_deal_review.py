"""The Assistant's Deal Room tool exposes one governed CRE review boundary."""
from __future__ import annotations

import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.models import (
    DealDocumentRow,
    DealVarianceRow,
    FirmIntelligenceRecordRow,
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
                confidence=0.99,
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

        tabular = await tool.safe_execute({
            "action": "create",
            "title": "Lease evidence review",
            "row_subject_type": "document",
            "purpose": "Establish controlling terms from Deal evidence.",
            "source_strategy": "selected",
        }, ctx)
        assert not tabular.is_error
        review_id = tabular.data["review_id"]
        column = await tool.safe_execute({
            "action": "add_column",
            "review_id": review_id,
            "column": {
                "key": "controlling_term",
                "label": "Controlling term",
                "mode": "extraction",
                "data_type": "text",
                "instruction": "Establish the controlling term from the source.",
            },
        }, ctx)
        assert not column.is_error
        added_row = await tool.safe_execute({
            "action": "add_row",
            "review_id": review_id,
            "row": {
                "label": "Rent roll",
                "record_key": "rent-roll",
                "source_document_ids": [document.id],
            },
        }, ctx)
        assert not added_row.is_error
        assert added_row.data["source_count"] == 1
        grid = await tool.safe_execute({
            "action": "get_grid",
            "review_id": review_id,
        }, ctx)
        assert not grid.is_error
        assert grid.data["rows"][0]["label"] == "Rent roll"
        assert grid.data["cells"][0]["column_id"] == column.data["column_id"]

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


@pytest.mark.asyncio
async def test_tabular_context_is_server_verified_and_column_scoped(test_client) -> None:
    created = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Firm context review",
            "deal_type": "acquisition",
            "property": {"name": "Context Property", "asset_class": "industrial"},
        },
    )
    assert created.status_code == 201, created.text
    deal_id = created.json()["deal"]["deal_id"]
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        record = FirmIntelligenceRecordRow(
            id="firm-context-record",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            record_type="criteria",
            title="Industrial acquisition criteria",
            summary="Minimum going-in debt yield is 8.5%.",
            content={"metric": "debt_yield", "minimum": 0.085},
            created_by_user_id="test-user-123",
        )
        session.add(record)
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
        review = await tool.safe_execute({
            "action": "create",
            "title": "Criteria comparison",
            "row_subject_type": "firm_intelligence",
            "source_strategy": "row_grouped",
        }, ctx)
        review_id = review.data["review_id"]
        column = await tool.safe_execute({
            "action": "add_column",
            "review_id": review_id,
            "column": {
                "key": "criteria_position",
                "label": "Criteria position",
                "mode": "analysis",
                "data_type": "text",
                "instruction": "Compare the subject with the Firm criteria.",
                "format_config": {"context_source_types": ["firm_intelligence"]},
            },
        }, ctx)
        attached = await tool.safe_execute({
            "action": "attach_context",
            "review_id": review_id,
            "context_source_type": "firm_intelligence",
            "context_source_id": record.id,
        }, ctx)
        assert not attached.is_error, attached.error_message
        source = attached.data["attached_sources"][0]
        assert source["source_id"] == record.id
        assert "8.5%" in source["excerpt"]
        assert "excerpt" not in {
            "context_source_type": "firm_intelligence",
            "context_source_id": record.id,
        }
        grid = await tool.safe_execute({
            "action": "get_grid", "review_id": review_id,
        }, ctx)
        assert grid.data["rows"][0]["subject_id"] == record.id
        cell = next(
            item for item in grid.data["cells"]
            if item["column_id"] == column.data["column_id"]
        )
        assert cell["execution_status"] == "empty"


@pytest.mark.asyncio
async def test_assistant_tabular_run_forwards_durable_progress_to_home(test_client) -> None:
    created = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Streaming Deal",
            "deal_type": "acquisition",
            "property": {"name": "Streaming Property", "asset_class": "office"},
        },
    )
    deal_id = created.json()["deal"]["deal_id"]
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        queue: asyncio.Queue = asyncio.Queue(maxsize=32)
        ctx = ToolContext(
            tenant_id="test-tenant-456",
            user_id="test-user-123",
            workspace_id="test-ws-001",
            db=session,
            redis=AsyncMock(),
            tenant_role="admin",
            enforce_authorization=True,
            deal_id=deal_id,
            progress_queue=queue,
        )
        tool = DealReviewTool()
        review = await tool.safe_execute({
            "action": "create", "title": "Streaming review",
            "row_subject_type": "custom", "source_strategy": "selected",
        }, ctx)
        review_id = review.data["review_id"]
        column = await tool.safe_execute({
            "action": "add_column", "review_id": review_id,
            "column": {
                "key": "answer", "label": "Answer", "mode": "extraction",
                "data_type": "text", "instruction": "Establish the answer.",
            },
        }, ctx)
        row = await tool.safe_execute({
            "action": "add_row", "review_id": review_id,
            "row": {"record_key": "subject", "label": "Subject"},
        }, ctx)

        async def fake_run(db, run_id, *, event_callback=None, **kwargs):
            from cyrenza.models import DealTabularRunRow

            run = await db.get(DealTabularRunRow, run_id)
            await event_callback("run_started", {"total_cells": 1})
            run.status = "completed"
            run.completed_cells = 1
            await event_callback("cell_completed", {
                "total_cells": 1, "completed_cells": 1, "failed_cells": 0,
            })
            await event_callback("run_completed", {
                "total_cells": 1, "completed_cells": 1, "failed_cells": 0,
            })
            return run

        with patch("cyrenza.tools.tabular_review.execute_run", fake_run):
            result = await tool.safe_execute({
                "action": "run", "review_id": review_id,
                "column_ids": [column.data["column_id"]],
                "row_ids": [row.data["row_id"]],
                "idempotency_key": "assistant-streaming-run",
            }, ctx)
        assert not result.is_error
        phases = []
        while not queue.empty():
            phases.append((await queue.get())["phase"])
        assert phases == [
            "tabular_execution",
            "tabular_run_started",
            "tabular_cell_completed",
            "tabular_run_completed",
            "tabular_execution",
        ]
