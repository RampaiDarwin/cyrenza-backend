"""Capability quality is measured at bounded-assignment completion."""

from datetime import UTC, date, datetime

import pytest

from cyrenza.cre.assignment_evaluation import (
    assignment_completion_report,
    evaluate_professional_assignment,
)
from cyrenza.models import (
    DealProfessionalWorkComponentRow,
    DealProfessionalWorkRow,
    DealRow,
    DealValuationRunRow,
)


async def _seed_assignment(db_session, *, approved: bool):
    suffix = "approved" if approved else "pending"
    deal = DealRow(
        id=f"evaluation-deal-{suffix}",
        tenant_id=f"evaluation-tenant-{suffix}",
        workspace_id=f"evaluation-workspace-{suffix}",
        name="Assignment Evaluation Deal",
        deal_type="acquisition",
        stage="underwriting",
        currency="USD",
        created_by_user_id=f"evaluation-user-{suffix}",
    )
    work = DealProfessionalWorkRow(
        id=f"evaluation-work-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        assignment_type="valuation_analysis",
        subject_type="deal",
        title="Complete valuation assignment",
        purpose="Deliver an evidence-governed valuation.",
        status="completed",
        scope={}, exclusions=[], expected_outputs=["valuation analysis"],
        owner_user_id=deal.created_by_user_id,
        created_by_user_id=deal.created_by_user_id,
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )
    run = DealValuationRunRow(
        id=f"evaluation-valuation-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        professional_work_id=work.id,
        status="completed",
        review_status="approved" if approved else "pending",
        valuation_date=date(2026, 8, 24),
        currency="USD",
        methods=["direct_capitalization"],
        source_snapshot={"field_ids": ["noi-field"], "fields": [{"sources": [{}]}]},
        assumptions={"cap_rate": "0.075"},
        market_evidence=[],
        method_results=[{"indicated_value": "100000000.00"}],
        conclusion={"reconciled_value": "100000000.00"},
        warnings=[],
        input_hash="c" * 64,
        review_note="Approved by valuation reviewer" if approved else None,
        reviewed_by_user_id=deal.created_by_user_id if approved else None,
        reviewed_at=datetime.now(UTC) if approved else None,
        created_by_user_id=deal.created_by_user_id,
        completed_at=datetime.now(UTC),
    )
    component = DealProfessionalWorkComponentRow(
        id=f"evaluation-component-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        professional_work_id=work.id,
        component_type="valuation_run",
        valuation_run_id=run.id,
        role="primary",
        created_by_user_id=deal.created_by_user_id,
    )
    db_session.add_all([deal, work, run, component])
    await db_session.commit()
    return work


@pytest.mark.asyncio
async def test_completed_approved_assignment_counts_as_success(db_session) -> None:
    work = await _seed_assignment(db_session, approved=True)
    result = await evaluate_professional_assignment(db_session, work=work)
    assert result["successful"] is True
    assert all(result["gates"].values())
    assert result["component_counts"] == {"valuation_run": 1}

    report = await assignment_completion_report(
        db_session,
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
    )
    assert report["sample"]["successful_assignments"] == 1
    assert report["rates"]["successful_assignment_rate"] == 1.0
    assert "valid tool call" in report["claim_boundary"]


@pytest.mark.asyncio
async def test_completed_output_without_professional_authority_is_not_success(
    db_session,
) -> None:
    work = await _seed_assignment(db_session, approved=False)
    result = await evaluate_professional_assignment(db_session, work=work)
    assert result["successful"] is False
    assert result["gates"]["professional_authority"] is False
    assert any(
        finding["code"] == "valuation_not_professionally_approved"
        for finding in result["findings"]
    )
