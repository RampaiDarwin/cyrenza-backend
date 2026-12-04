"""Assistant production enters the durable professional acceptance spine."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from cyrenza.cre.work_authority import create_work
from cyrenza.models import (
    ArtifactRow,
    DealProductionDeliverableRow,
    DealRow,
    DeliverableEvaluationRow,
    ProductionDeliverableVersionRow,
    ProfessionalWorkComponentRow,
    TabularCellRow,
    TabularColumnRow,
    TabularSubjectRow,
    TabularTableRow,
)
from cyrenza.tools.base import ToolContext, ToolResult
from cyrenza.tools.professional_production import (
    ProfessionalProductionOperations,
    _tabular_artifact_request,
)


@pytest.fixture(autouse=True)
async def active_production_actor(db_session, seed_storage_identity):
    await seed_storage_identity(db_session, tenant_id="assistant-production-tenant",
                                user_id="assistant-production-user", workspace_id="assistant-production-workspace")


def test_accepted_tabular_context_builds_a_source_bearing_workbook_request() -> None:
    deliverable = DealProductionDeliverableRow(
        id="deliverable",
        tenant_id="tenant",
        workspace_id="workspace",
        deal_id="deal",
        deliverable_type="lender_comparison",
        title="Lender comparison",
        created_by_user_id="user",
    )
    request = _tabular_artifact_request(
        deliverable=deliverable,
        contexts=[
            {
                "title": "Lender terms",
                "row_subject_type": "lender",
                "columns": [{"key": "rate", "label": "Rate"}],
                "rows": [
                    {
                        "label": "Bank A",
                        "values": {"rate": 0.0625},
                        "sources": {
                            "rate": [
                                {
                                    "filename": "Bank A term sheet.pdf",
                                    "page_number": 2,
                                    "quoted_text": "Interest rate: 6.25%",
                                    "source_locator": {"evidence_support_status": "deterministic"},
                                    "source_hash": "a" * 64,
                                }
                            ]
                        },
                    }
                ],
            }
        ],
    )
    assert request["format"] == "xlsx"
    assert request["table_data"]["sheets"][0]["rows"] == [["Bank A", 0.0625]]
    assert request["table_data"]["sheets"][1]["sheet_name"] == "Evidence"
    assert request["table_data"]["sheets"][1]["rows"][0][7] == "Interest rate: 6.25%"


def test_tabular_workbook_renders_exact_values_without_synthesis_or_formula_injection() -> None:
    import io

    from openpyxl import load_workbook

    from cyrenza.tools._artifact_helpers import _create_xlsx, _should_run_synthesis

    context = {
        "title": "[Evidence]/'",
        "row_subject_type": "lender",
        "columns": [{"key": "amount", "label": "Amount"}, {"key": "note", "label": "Note"}],
        "rows": [{
            "label": '=HYPERLINK("https://untrusted.invalid")',
            "values": {"amount": 123.45, "note": {"condition": "Review"}},
            "sources": {"amount": [{"filename": "term sheet", "page_number": 0, "quoted_text": "=1+1"}]},
        }, {"label": "001", "values": {"amount": 0, "note": "03/04/2026"}, "sources": {}}],
    }
    request = _tabular_artifact_request(
        deliverable=DealProductionDeliverableRow(deliverable_type="lender_comparison", title="Accepted terms"),
        contexts=[context, context],
    )
    assert _should_run_synthesis(request) is False
    workbook = load_workbook(io.BytesIO(_create_xlsx(request["title"], request["table_data"], "")))
    assert len(workbook.sheetnames) == 3
    assert len({name.casefold() for name in workbook.sheetnames}) == 3
    assert workbook.worksheets[0]["B2"].value == 123.45
    assert workbook.worksheets[0]["C2"].value == '{"condition": "Review"}'
    assert workbook.worksheets[0]["A3"].value == "001"
    assert workbook.worksheets[0]["C3"].value == "03/04/2026"
    assert workbook["Evidence"]["E2"].value == 0
    assert all(cell.data_type != "f" for sheet in workbook for row in sheet for cell in row)


@pytest.mark.asyncio
async def test_standalone_document_remains_conversation_working_material(
    db_session,
    mock_redis,
) -> None:
    artifact = ArtifactRow(
        id="assistant-working-material",
        tenant_id="assistant-production-tenant",
        workspace_id="assistant-production-workspace",
        conversation_id="assistant-production-conversation",
        deal_id=None,
        title="Northbank screening note",
        format="docx",
        storage_path="artifacts/northbank-screening-note.docx",
        download_url="/v1/artifacts/assistant-working-material/download",
        size_bytes=1024,
        version=1,
        is_latest=True,
    )
    db_session.add(artifact)
    await db_session.commit()
    ctx = ToolContext(
        tenant_id=artifact.tenant_id,
        workspace_id=artifact.workspace_id,
        user_id="assistant-production-user",
        conversation_id=artifact.conversation_id,
        deal_id=None,
        professional_work_id=None,
        db=db_session,
        redis=mock_redis,
        tenant_role="admin",
        enforce_authorization=True,
    )
    rendered = ToolResult.success(
        {
            "artifact_id": artifact.id,
            "title": artifact.title,
            "format": artifact.format,
            "filename": "northbank-screening-note.docx",
            "download_url": artifact.download_url,
            "size_bytes": artifact.size_bytes,
            "synthesis": {"used": True},
        }
    )
    with patch(
        "cyrenza.tools.professional_production.CreateArtifactTool.safe_execute",
        new=AsyncMock(return_value=rendered),
    ) as render:
        result = await ProfessionalProductionOperations().safe_execute(
            {
                "action": "produce_working_material",
                "artifact": {
                    "title": artifact.title,
                    "format": artifact.format,
                    "artifact_type": "cre_investment_memo",
                },
            },
            ctx,
        )

    assert result.is_error is False, result.error_message
    assert result.data["material_state"] == "conversation_working_material"
    assert result.data["deal_id"] is None
    rendered_ctx = render.await_args.args[1]
    assert rendered_ctx.deal_id is None
    assert rendered_ctx.professional_work_id is None
    await db_session.refresh(artifact)
    assert artifact.deal_id is None
    assert artifact.metadata_["authoritative_deal_work"] is False


@pytest.mark.asyncio
async def test_assistant_produces_governed_property_work_without_a_deal(
    db_session,
    mock_redis,
) -> None:
    from cyrenza.models import PropertyRow

    property_row = PropertyRow(
        id="assistant-property-output-subject",
        tenant_id="assistant-production-tenant",
        workspace_id="assistant-production-workspace",
        name="Northbank Logistics",
        asset_class="industrial",
        currency="USD",
        created_by_user_id="assistant-production-user",
    )
    db_session.add(property_row)
    await db_session.flush()
    work = await create_work(
        db_session,
        tenant_id=property_row.tenant_id,
        workspace_id=property_row.workspace_id,
        user_id="assistant-production-user",
        assignment_type="asset_strategy_review",
        title="Northbank quarterly review",
        purpose="Establish actual quarterly performance.",
        subjects=[{
            "subject_type": "property",
            "subject_id": property_row.id,
            "role": "primary",
        }],
        expected_outputs=["quarterly operating review"],
        responsibility_manifest={
            "cyrenza_produces": ["source-connected reviewable work"],
            "client_provides": ["complete evidence"],
            "client_retains": ["professional judgment and authority"],
        },
        caller_role="admin",
    )
    artifact = ArtifactRow(
        id="assistant-property-output-artifact",
        tenant_id=property_row.tenant_id,
        workspace_id=property_row.workspace_id,
        deal_id=None,
        title="Northbank Quarterly Review",
        format="pdf",
        artifact_type="asset_management_report",
        storage_path="artifacts/northbank-quarterly-review.pdf",
        size_bytes=2048,
        version=1,
        is_latest=True,
    )
    db_session.add(artifact)
    await db_session.commit()
    ctx = ToolContext(
        tenant_id=property_row.tenant_id,
        workspace_id=property_row.workspace_id,
        user_id="assistant-production-user",
        db=db_session,
        redis=mock_redis,
        deal_id=None,
        professional_work_id=work.id,
        tenant_role="admin",
        enforce_authorization=True,
    )
    rendered = ToolResult.success({
        "artifact_id": artifact.id,
        "title": artifact.title,
        "format": artifact.format,
        "review": {"status": "passed"},
    })
    with patch(
        "cyrenza.tools.professional_production.CreateArtifactTool.safe_execute",
        new=AsyncMock(return_value=rendered),
    ):
        result = await ProfessionalProductionOperations().safe_execute(
            {
                "action": "produce_work_output",
                "artifact": {
                    "title": artifact.title,
                    "format": artifact.format,
                    "artifact_type": artifact.artifact_type,
                },
            },
            ctx,
        )
    assert result.is_error is False, result.error_message
    assert result.data["deal_id"] is None
    assert result.data["output"]["status"] == "draft"


@pytest.mark.asyncio
async def test_assistant_structured_output_becomes_governed_version(
    db_session,
    mock_redis,
) -> None:
    deal = DealRow(
        id="assistant-production-deal",
        tenant_id="assistant-production-tenant",
        workspace_id="assistant-production-workspace",
        name="Atlantic Quarter Acquisition",
        deal_type="acquisition",
        stage="underwriting",
        currency="ZAR",
        created_by_user_id="assistant-production-user",
    )
    db_session.add(deal)
    await db_session.commit()

    ctx = ToolContext(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        user_id="assistant-production-user",
        db=db_session,
        redis=mock_redis,
        deal_id=deal.id,
        tenant_role="admin",
        enforce_authorization=True,
    )
    tool = ProfessionalProductionOperations()
    created = await tool.safe_execute(
        {
            "action": "create",
            "deliverable_type": "acquisition_underwriting",
            "title": "Atlantic Quarter Acquisition Underwriting",
            "scope": {
                "work": ["lease review", "NOI reconstruction", "underwriting"],
            },
            "exclusions": ["legal opinion"],
            "responsibility_boundary": {
                "cyrenza": "produce and evidence the underwriting",
                "institution": "retain investment authority",
            },
        },
        ctx,
    )
    assert created.is_error is False, created.error_message
    deliverable_id = created.data["deliverable_id"]
    created_deliverable = await db_session.get(
        DealProductionDeliverableRow,
        deliverable_id,
    )
    assert created_deliverable is not None
    professional_work_id = created_deliverable.professional_work_id

    review = TabularTableRow(
        id="assistant-production-tabular",
        professional_work_id=professional_work_id,
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        title="Acquisition economics",
        row_subject_type="custom",
        status="accepted",
        version=1,
        accepted_by_user_id=ctx.user_id,
        accepted_at=datetime.now(UTC),
        acceptance_snapshot={"tabular_version": 1},
        owner_user_id=ctx.user_id,
        created_by_user_id=ctx.user_id,
    )
    column = TabularColumnRow(
        id="assistant-production-column",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        tabular_id=review.id,
        key="going_in_cap_rate",
        label="Going-in cap rate",
        data_type="cap_rate",
        mode="deterministic_calculation",
        position=0,
        created_by_user_id=ctx.user_id,
    )
    row = TabularSubjectRow(
        id="assistant-production-row",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        tabular_id=review.id,
        record_key="acquisition",
        label="Acquisition",
        subject_type="custom",
        position=0,
        created_by_user_id=ctx.user_id,
    )
    cell = TabularCellRow(
        id="assistant-production-cell",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        tabular_id=review.id,
        row_id=row.id,
        column_id=column.id,
        value=0.082,
        display_value="8.2%",
        execution_status="completed",
        review_status="verified",
        is_locked=True,
    )
    db_session.add_all([review, column, row, cell])
    await db_session.commit()

    from cyrenza.cre.tabular import build_tabular_output_context, tabular_acceptance_basis

    inspected = await build_tabular_output_context(db_session, review)
    review.acceptance_snapshot = {
        "tabular_version": review.version,
        "basis_fingerprint": inspected["basis_fingerprint"],
        "basis": tabular_acceptance_basis(inspected),
    }
    await db_session.commit()

    produced = await tool.safe_execute(
        {
            "action": "produce",
            "deliverable_id": deliverable_id,
            "output_context": {
                "recommendation": "Proceed subject to anchor-lease resolution.",
                "underwriting_run_id": "run-atlantic-quarter",
                "material_risks": ["Anchor lease expiry in year three"],
            },
            "tabular_ids": [review.id],
            "production_metadata": {"engine": "acquisition-v1"},
        },
        ctx,
    )
    assert produced.is_error is False, produced.error_message
    assert produced.data["version"]["version"] == 1
    assert produced.data["automated_evaluation"]["status"] == "not_evaluated"

    deliverable = await db_session.get(DealProductionDeliverableRow, deliverable_id)
    version = await db_session.get(
        ProductionDeliverableVersionRow,
        produced.data["version"]["version_id"],
    )
    evaluation = await db_session.get(
        DeliverableEvaluationRow,
        produced.data["automated_evaluation"]["evaluation_id"],
    )
    assert deliverable.deal_id == deal.id
    component = await db_session.scalar(
        select(ProfessionalWorkComponentRow).where(
            ProfessionalWorkComponentRow.professional_work_id == professional_work_id,
            ProfessionalWorkComponentRow.deliverable_id == deliverable.id,
        )
    )
    assert component is not None
    assert version.deliverable_id == deliverable.id
    assert version.output_snapshot["context"]["underwriting_run_id"] == ("run-atlantic-quarter")
    assert version.output_snapshot["context"]["tabular_schedules"][0]["rows"][0]["values"]["going_in_cap_rate"] == 0.082
    assert version.production_metadata["tabular_tables"] == [
        {
            "tabular_id": review.id,
            "tabular_version": 1,
        }
    ]
    assert version.source_snapshot["deal_id"] == deal.id
    assert version.source_snapshot["snapshot_hash"]
    assert evaluation.deliverable_version_id == version.id
    assert evaluation.evaluator_type == "artifact_reviewer"
