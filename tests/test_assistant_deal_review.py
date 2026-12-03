"""The Assistant's Deal Room tool exposes one governed CRE review boundary."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from cyrenza.models import (
    DealDocumentRow,
    DealVarianceRow,
    FirmIntelligenceRecordRow,
    RentRollEntryRow,
    TabularTableRow,
    VaultFileRow,
    WorkspaceRow,
)
from cyrenza.pipeline.presentation import normalize_assistant_presentation
from cyrenza.tools.base import ErrorCode, ToolContext
from cyrenza.tools.tabular import TabularTool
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
            security_status="clean",
            content_hash="assistant-review-rent-file-v1",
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
        tool = TabularTool()

        plan = await tool.safe_execute(
            {
                "action": "plan",
                "purpose": "Establish acquisition economics from Deal evidence.",
            },
            ctx,
        )
        assert not plan.is_error
        assert plan.data["deal_type"] == "acquisition"
        assert plan.data["asset_class"] == "office"
        assert plan.data["row_subject_type"] == "property"
        assert any(
            column["mode"] == "deterministic_calculation"
            for column in plan.data["columns"]
        )
        planned_table = await tool.safe_execute(
            {
                "action": "create",
                "title": plan.data["title"],
                "purpose": plan.data["objective"],
                "row_subject_type": plan.data["row_subject_type"],
                "source_strategy": "selected",
                "columns": plan.data["columns"],
            },
            ctx,
        )
        assert not planned_table.is_error, planned_table.error_message
        assert normalize_assistant_presentation(planned_table.presentation)["kind"] == "schedule"
        planned_grid = await tool.safe_execute(
            {"action": "get_grid", "tabular_id": planned_table.data["tabular_id"]},
            ctx,
        )
        assert not planned_grid.is_error
        assert normalize_assistant_presentation(planned_grid.presentation)["kind"] == "schedule"
        assert len(planned_grid.data["columns"]) == len(plan.data["columns"])
        assert {
            column["key"] for column in planned_grid.data["columns"]
            if column["mode"] == "deterministic_calculation"
        } >= {"going_in_cap_rate", "debt_yield"}

        schema = await tool.safe_execute({"action": "review_schema"}, ctx)
        assert not schema.is_error
        assert schema.data["asset_class"] == "office"
        assert {view["id"] for view in schema.data["views"]}.issuperset(
            {
                "rent-roll",
                "operating-statement",
                "leases",
                "reconciliation",
                "diligence",
            }
        )

        table = await tool.safe_execute(
            {
                "action": "get_table",
                "table_name": "rent-roll",
            },
            ctx,
        )
        assert not table.is_error
        assert table.data["rows"][0]["values"]["tenant_name"] == "Anchor Tenant"
        assert table.data["rows"][0]["source_locator"]["normalized_row"] == 4

        tabular = await tool.safe_execute(
            {
                "action": "create",
                "title": "Lease evidence review",
                "row_subject_type": "document",
                "purpose": "Establish controlling terms from Deal evidence.",
                "source_strategy": "selected",
            },
            ctx,
        )
        assert not tabular.is_error
        tabular_id = tabular.data["tabular_id"]
        column = await tool.safe_execute(
            {
                "action": "add_column",
                "tabular_id": tabular_id,
                "column": {
                    "key": "controlling_term",
                    "label": "Controlling term",
                    "mode": "extraction",
                    "data_type": "text",
                    "instruction": "Establish the controlling term from the source.",
                },
            },
            ctx,
        )
        assert not column.is_error
        added_row = await tool.safe_execute(
            {
                "action": "add_row",
                "tabular_id": tabular_id,
                "row": {
                    "label": "Rent roll",
                    "record_key": "rent-roll",
                    "source_document_ids": [document.id],
                },
            },
            ctx,
        )
        assert not added_row.is_error
        assert added_row.data["source_count"] == 1
        grid = await tool.safe_execute(
            {
                "action": "get_grid",
                "tabular_id": tabular_id,
            },
            ctx,
        )
        assert not grid.is_error
        assert grid.data["rows"][0]["label"] == "Rent roll"
        assert grid.data["cells"][0]["column_id"] == column.data["column_id"]
        tabular_version = await session.scalar(
            select(TabularTableRow.version).where(TabularTableRow.id == tabular_id)
        )
        renamed_column = await tool.safe_execute(
            {
                "action": "update_column",
                "tabular_id": tabular_id,
                "column_id": column.data["column_id"],
                "expected_version": tabular_version,
                "column": {"label": "Controlling lease term"},
            },
            ctx,
        )
        assert not renamed_column.is_error
        tabular_version = await session.scalar(
            select(TabularTableRow.version).where(TabularTableRow.id == tabular_id)
        )
        renamed_row = await tool.safe_execute(
            {
                "action": "update_row",
                "tabular_id": tabular_id,
                "row_id": added_row.data["row_id"],
                "expected_version": tabular_version,
                "row": {"label": "Current rent roll"},
            },
            ctx,
        )
        assert not renamed_row.is_error

        reviewed = await tool.safe_execute(
            {
                "action": "review_rows",
                "table_name": "rent-roll",
                "row_ids": [rent_row.id],
                "review_status": "approved",
            },
            ctx,
        )
        assert not reviewed.is_error
        await session.refresh(document)
        assert document.review_status == "approved"

        variances = await tool.safe_execute(
            {
                "action": "list_variances",
                "status": "open",
            },
            ctx,
        )
        assert variances.data["variances"][0]["variance_id"] == variance.id
        resolved = await tool.safe_execute(
            {
                "action": "resolve_variance",
                "variance_id": variance.id,
                "status": "resolved",
                "resolution": "Lease reviewed; corrected schedule accepted.",
            },
            ctx,
        )
        assert not resolved.is_error

        issue = await tool.safe_execute(
            {
                "action": "create_diligence",
                "title": "Anchor recovery cap",
                "category": "lease",
                "severity": "high",
                "description": "The executed lease caps operating-cost recoveries.",
                "impact": "Potential recurring NOI shortfall.",
                "owner_user_id": "test-user-123",
            },
            ctx,
        )
        assert not issue.is_error
        issue_id = issue.data["issue"]["issue_id"]
        listed = await tool.safe_execute({"action": "list_diligence"}, ctx)
        assert any(item["issue_id"] == issue_id for item in listed.data["issues"])

        ctx.tenant_role = "user"
        ctx.workspace_role = "editor"
        from cyrenza.models import UserRow, WorkspaceMemberRow

        # Resolve the actual stored role; changing the context's cached hint
        # is not a real loss of the principal owner's authority.
        session.add(UserRow(id="risk-review-owner", tenant_id=ctx.tenant_id,
            email="risk-owner@example.test", status="active"))
        await session.flush()
        workspace = await session.get(WorkspaceRow, ctx.workspace_id)
        workspace.owner_id = "risk-review-owner"
        workspace.is_personal = False
        membership = await session.scalar(select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.workspace_id == ctx.workspace_id,
            WorkspaceMemberRow.user_id == ctx.user_id))
        membership.role = "editor"
        await session.commit()
        forbidden = await tool.safe_execute(
            {
                "action": "update_diligence",
                "issue_id": issue_id,
                "status": "accepted_risk",
                "resolution": "Accept the quantified exposure.",
            },
            ctx,
        )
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
        other_workspace = WorkspaceRow(
            id="firm-context-other-workspace",
            tenant_id="test-tenant-456",
            name="Investment committee",
            slug="investment-committee-context",
            owner_id="test-user-123",
        )
        record = FirmIntelligenceRecordRow(
            id="firm-context-record",
            tenant_id="test-tenant-456",
            workspace_id=other_workspace.id,
            record_type="criteria",
            title="Industrial acquisition criteria",
            summary="Minimum going-in debt yield is 8.5%.",
            content={"metric": "debt_yield", "minimum": 0.085},
            created_by_user_id="test-user-123",
        )
        session.add_all([other_workspace, record])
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
        tool = TabularTool()
        review = await tool.safe_execute(
            {
                "action": "create",
                "title": "Criteria comparison",
                "row_subject_type": "firm_intelligence",
                "source_strategy": "row_grouped",
            },
            ctx,
        )
        tabular_id = review.data["tabular_id"]
        column = await tool.safe_execute(
            {
                "action": "add_column",
                "tabular_id": tabular_id,
                "column": {
                    "key": "criteria_position",
                    "label": "Criteria position",
                    "mode": "analysis",
                    "data_type": "text",
                    "instruction": "Compare the subject with the Firm criteria.",
                    "format_config": {"context_source_types": ["firm_intelligence"]},
                },
            },
            ctx,
        )
        attached = await tool.safe_execute(
            {
                "action": "attach_context",
                "tabular_id": tabular_id,
                "context_source_type": "firm_intelligence",
                "context_source_id": record.id,
            },
            ctx,
        )
        assert not attached.is_error, attached.error_message
        source = attached.data["attached_sources"][0]
        assert source["source_id"] == record.id
        assert "8.5%" in source["excerpt"]
        assert source["citation_marker"] is None  # FI record IDs are not artifact IDs.
        assert "excerpt" not in {
            "context_source_type": "firm_intelligence",
            "context_source_id": record.id,
        }
        grid = await tool.safe_execute(
            {
                "action": "get_grid",
                "tabular_id": tabular_id,
            },
            ctx,
        )
        assert grid.data["rows"][0]["subject_id"] == record.id
        cell = next(item for item in grid.data["cells"] if item["column_id"] == column.data["column_id"])
        assert cell["execution_status"] == "empty"

        from cyrenza.cre.tabular import _source_payloads
        from cyrenza.models import TabularCellRow, TabularColumnRow, TabularTableRow

        stored_cell = await session.get(TabularCellRow, cell["cell_id"])
        stored_cell.value = "8.5%"
        stored_cell.execution_status = "completed"
        stored_cell.is_locked = True
        record.summary = "The minimum yield is now 9.0%."
        await session.commit()
        refreshed = await tool.safe_execute({
            "action": "attach_context", "tabular_id": tabular_id,
            "context_source_type": "firm_intelligence", "context_source_id": record.id,
        }, ctx)
        assert not refreshed.is_error, refreshed.error_message
        assert refreshed.data["attached_sources"][0]["context_id"] == source["context_id"]
        assert "9.0%" in refreshed.data["attached_sources"][0]["excerpt"]
        stored_review = await session.get(TabularTableRow, tabular_id)
        assert len(stored_review.context_sources) == 1
        await session.refresh(stored_cell)
        assert stored_cell.is_locked and stored_cell.is_stale
        assert stored_cell.value == "8.5%"  # Lock preserves the value, not its freshness.
        stored_column = await session.get(TabularColumnRow, column.data["column_id"])
        payloads = await _source_payloads(session, stored_cell.row_id, stored_column)
        assert any("9.0%" in item["content"] for item in payloads)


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
        tool = TabularTool()
        review = await tool.safe_execute(
            {
                "action": "create",
                "title": "Streaming review",
                "row_subject_type": "custom",
                "source_strategy": "selected",
            },
            ctx,
        )
        tabular_id = review.data["tabular_id"]
        column = await tool.safe_execute(
            {
                "action": "add_column",
                "tabular_id": tabular_id,
                "column": {
                    "key": "answer",
                    "label": "Answer",
                    "mode": "extraction",
                    "data_type": "text",
                    "instruction": "Establish the answer.",
                },
            },
            ctx,
        )
        row = await tool.safe_execute(
            {
                "action": "add_row",
                "tabular_id": tabular_id,
                "row": {"record_key": "subject", "label": "Subject"},
            },
            ctx,
        )

        scheduled: list[tuple[str, str]] = []
        with patch(
            "cyrenza.tools.tabular.schedule_tabular_run",
            lambda run_id, tenant_id: scheduled.append((run_id, tenant_id)),
        ):
            result = await tool.safe_execute(
                {
                    "action": "run",
                    "tabular_id": tabular_id,
                    "column_ids": [column.data["column_id"]],
                    "row_ids": [row.data["row_id"]],
                    "idempotency_key": "assistant-streaming-run",
                },
                ctx,
            )
        assert not result.is_error
        assert scheduled == [(result.data["run_id"], "test-tenant-456")]
        phases = []
        while not queue.empty():
            phases.append((await queue.get())["phase"])
        assert phases == ["tabular_queued"]
