"""Assistant production enters the durable professional acceptance spine."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from cyrenza.models import (
    ArtifactRow,
    DealProductionDeliverableRow,
    DealProfessionalWorkComponentRow,
    DealProfessionalWorkRow,
    DealRow,
    DealTabularCellRow,
    DealTabularColumnRow,
    DealTabularReviewRow,
    DealTabularSubjectRow,
    DeliverableEvaluationRow,
    ProductionDeliverableVersionRow,
)
from cyrenza.tools.base import ToolContext, ToolResult
from cyrenza.tools.professional_production import ProfessionalProductionTool
from cyrenza.tools.professional_work import ProfessionalWorkTool


@pytest.mark.asyncio
async def test_repeated_professional_work_create_in_one_turn_is_idempotent(
    db_session, mock_redis,
) -> None:
    deal = DealRow(
        id="assistant-idempotent-work-deal",
        tenant_id="assistant-production-tenant",
        workspace_id="assistant-production-workspace",
        name="Northbank Logistics Centre Acquisition",
        deal_type="acquisition",
        stage="screening",
        currency="USD",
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
    request = {
        "action": "create",
        "assignment_type": "deal_screening",
        "subject_type": "deal",
        "title": "Initial Acquisition Screening — Northbank Logistics Centre",
        "purpose": "Establish whether the acquisition should advance.",
        "expected_outputs": ["screening recommendation"],
        # The Assistant may redundantly supply the Deal's primary Property.
        # Deal-scoped work must normalize that harmlessly instead of exposing
        # a failed tool round to the professional.
        "subjects": [{
            "subject_type": "property",
            "subject_id": "redundant-primary-property",
            "role": "primary",
        }],
    }

    first = await ProfessionalWorkTool().safe_execute(request, ctx)
    assert first.is_error is False, first.error_message
    ctx.tool_results_this_turn["professional_work"] = [{
        "professional_work_id": first.data["professional_work_id"],
        "deal_id": first.data["deal_id"],
        "assignment_type": first.data["assignment_type"],
        "subject_type": first.data["subject_type"],
        "title": first.data["title"],
        "status": first.data["status"],
    }]

    repeated = await ProfessionalWorkTool().safe_execute(request, ctx)
    assert repeated.is_error is False, repeated.error_message
    assert repeated.data["professional_work_id"] == first.data["professional_work_id"]
    rows = list((await db_session.scalars(select(DealProfessionalWorkRow).where(
        DealProfessionalWorkRow.deal_id == deal.id,
    ))).all())
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_standalone_document_remains_conversation_working_material(
    db_session, mock_redis,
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
        deal_id="context-only-deal",
        professional_work_id="context-only-work",
        db=db_session,
        redis=mock_redis,
        tenant_role="admin",
        enforce_authorization=True,
    )
    rendered = ToolResult.success({
        "artifact_id": artifact.id,
        "title": artifact.title,
        "format": artifact.format,
        "filename": "northbank-screening-note.docx",
        "download_url": artifact.download_url,
        "size_bytes": artifact.size_bytes,
        "synthesis": {"used": True},
    })
    with patch(
        "cyrenza.tools.professional_production.CreateArtifactTool.safe_execute",
        new=AsyncMock(return_value=rendered),
    ) as render:
        result = await ProfessionalProductionTool().safe_execute({
            "action": "produce_working_material",
            "artifact": {
                "title": artifact.title,
                "format": artifact.format,
                "artifact_type": "cre_investment_memo",
            },
        }, ctx)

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
async def test_assistant_structured_output_becomes_governed_version(
    db_session, mock_redis,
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
    scoped = await ProfessionalWorkTool().safe_execute({
        "action": "create",
        "assignment_type": "acquisition_analysis",
        "subject_type": "deal",
        "title": "Atlantic Quarter acquisition analysis",
        "purpose": "Produce the evidence-backed acquisition underwriting.",
        "scope": {
            "work": ["lease review", "NOI reconstruction", "underwriting"],
        },
        "exclusions": ["legal opinion"],
        "expected_outputs": ["acquisition underwriting"],
    }, ctx)
    assert scoped.is_error is False, scoped.error_message
    professional_work_id = scoped.data["professional_work_id"]

    tool = ProfessionalProductionTool()
    created = await tool.safe_execute({
        "action": "create",
        "professional_work_id": professional_work_id,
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
    }, ctx)
    assert created.is_error is False, created.error_message
    deliverable_id = created.data["deliverable_id"]

    review = DealTabularReviewRow(
        id="assistant-production-tabular",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        title="Acquisition economics",
        row_subject_type="custom",
        status="accepted",
        version=1,
        accepted_by_user_id=ctx.user_id,
        accepted_at=datetime.now(UTC),
        acceptance_snapshot={"review_version": 1},
        owner_user_id=ctx.user_id,
        created_by_user_id=ctx.user_id,
    )
    column = DealTabularColumnRow(
        id="assistant-production-column",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        review_id=review.id,
        key="going_in_cap_rate",
        label="Going-in cap rate",
        data_type="cap_rate",
        mode="deterministic_calculation",
        position=0,
        created_by_user_id=ctx.user_id,
    )
    row = DealTabularSubjectRow(
        id="assistant-production-row",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        review_id=review.id,
        record_key="acquisition",
        label="Acquisition",
        subject_type="custom",
        position=0,
        created_by_user_id=ctx.user_id,
    )
    cell = DealTabularCellRow(
        id="assistant-production-cell",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        review_id=review.id,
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

    produced = await tool.safe_execute({
        "action": "produce",
        "deliverable_id": deliverable_id,
        "output_context": {
            "recommendation": "Proceed subject to anchor-lease resolution.",
            "underwriting_run_id": "run-atlantic-quarter",
            "material_risks": ["Anchor lease expiry in year three"],
        },
        "tabular_review_ids": [review.id],
        "production_metadata": {"engine": "acquisition-v1"},
    }, ctx)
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
        select(DealProfessionalWorkComponentRow).where(
            DealProfessionalWorkComponentRow.professional_work_id == professional_work_id,
            DealProfessionalWorkComponentRow.deliverable_id == deliverable.id,
        )
    )
    assert component is not None
    assert version.deliverable_id == deliverable.id
    assert version.output_snapshot["context"]["underwriting_run_id"] == (
        "run-atlantic-quarter"
    )
    assert version.output_snapshot["context"]["tabular_schedules"][0][
        "rows"
    ][0]["values"]["going_in_cap_rate"] == 0.082
    assert version.production_metadata["tabular_reviews"] == [{
        "review_id": review.id,
        "review_version": 1,
    }]
    assert version.source_snapshot["deal_id"] == deal.id
    assert version.source_snapshot["snapshot_hash"]
    assert evaluation.deliverable_version_id == version.id
    assert evaluation.evaluator_type == "artifact_reviewer"
