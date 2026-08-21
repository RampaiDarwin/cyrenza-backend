"""Assistant production enters the durable professional acceptance spine."""

from __future__ import annotations

import pytest

from cyrenza.models import (
    DealProductionDeliverableRow,
    DealRow,
    DeliverableEvaluationRow,
    ProductionDeliverableVersionRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.professional_production import ProfessionalProductionTool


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
    tool = ProfessionalProductionTool()
    created = await tool.safe_execute({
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
    }, ctx)
    assert created.is_error is False, created.error_message
    deliverable_id = created.data["deliverable_id"]

    produced = await tool.safe_execute({
        "action": "produce",
        "deliverable_id": deliverable_id,
        "output_context": {
            "recommendation": "Proceed subject to anchor-lease resolution.",
            "underwriting_run_id": "run-atlantic-quarter",
            "material_risks": ["Anchor lease expiry in year three"],
        },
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
    assert version.deliverable_id == deliverable.id
    assert version.output_snapshot["context"]["underwriting_run_id"] == (
        "run-atlantic-quarter"
    )
    assert version.source_snapshot["deal_id"] == deal.id
    assert version.source_snapshot["snapshot_hash"]
    assert evaluation.deliverable_version_id == version.id
    assert evaluation.evaluator_type == "artifact_reviewer"
