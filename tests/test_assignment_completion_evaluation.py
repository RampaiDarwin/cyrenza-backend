"""Capability quality is measured at bounded-assignment completion."""

from datetime import UTC, date, datetime

import pytest

from cyrenza.cre.assignment_evaluation import (
    assignment_completion_report,
    evaluate_professional_assignment,
)
from cyrenza.cre.work_authority import (
    validate_responsibility_manifest,
    work_submission_readiness,
)
from cyrenza.models import (
    DealRow,
    DealUnderwritingRunRow,
    DealValuationRunRow,
    ProfessionalWorkAcceptanceRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkRevisionRow,
    ProfessionalWorkRow,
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
    work = ProfessionalWorkRow(
        id=f"evaluation-work-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_context_id=deal.id,
        assignment_type="valuation_analysis",
        title="Complete valuation assignment",
        purpose="Deliver an evidence-governed valuation.",
        status="accepted",
        scope={},
        exclusions=[],
        expected_outputs=["valuation analysis"],
        responsibility_manifest={
            "cyrenza_produces": ["source-connected valuation analysis"],
            "client_provides": ["evidence and approved assumptions"],
            "client_retains": ["professional judgment and final authority"],
        },
        owner_user_id=deal.created_by_user_id,
        created_by_user_id=deal.created_by_user_id,
        started_at=datetime.now(UTC),
        submitted_at=datetime.now(UTC),
        accepted_at=datetime.now(UTC),
    )
    revision = ProfessionalWorkRevisionRow(
        id=f"evaluation-revision-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        professional_work_id=work.id,
        version=1,
        snapshot={"status": "in_review", "expected_outputs": ["valuation analysis"]},
        change_type="submitted",
        change_summary="Submitted completed valuation work.",
        changed_by_user_id=deal.created_by_user_id,
    )
    acceptance = ProfessionalWorkAcceptanceRow(
        id=f"evaluation-acceptance-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        professional_work_id=work.id,
        work_revision_id=revision.id,
        work_version=1,
        decision="accepted",
        note="Accepted the bounded valuation work.",
        unresolved_material_matters=[],
        responsibility_manifest=work.responsibility_manifest,
        reviewed_by_user_id=deal.created_by_user_id,
        reviewer_role="Valuation reviewer",
        authority_source="Authenticated workspace review",
        decided_at=datetime.now(UTC),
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
    component = ProfessionalWorkComponentRow(
        id=f"evaluation-component-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        professional_work_id=work.id,
        component_type="valuation_run",
        valuation_run_id=run.id,
        role="primary",
        created_by_user_id=deal.created_by_user_id,
    )
    db_session.add_all([deal, work, revision, acceptance, run, component])
    await db_session.commit()
    return work


async def _seed_analysis_assignment(
    db_session,
    *,
    completion_standard: str,
    depth_ready: bool,
):
    suffix = f"{completion_standard}-{depth_ready}".replace("_", "-")
    now = datetime.now(UTC)
    deal = DealRow(
        id=f"depth-deal-{suffix}",
        tenant_id=f"depth-tenant-{suffix}",
        workspace_id=f"depth-workspace-{suffix}",
        name="Professional Depth Deal",
        deal_type="refinance",
        stage="underwriting",
        currency="USD",
        created_by_user_id=f"depth-user-{suffix}",
    )
    manifest = {
        "completion_standard": completion_standard,
        "cyrenza_produces": ["source-connected refinance analysis"],
        "client_provides": ["complete evidence and approved assumptions"],
        "client_retains": ["professional judgment and final authority"],
    }
    work = ProfessionalWorkRow(
        id=f"depth-work-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_context_id=deal.id,
        assignment_type="refinance_underwriting",
        title="Complete refinance underwriting",
        purpose="Produce the declared standard of refinance underwriting.",
        status="accepted",
        scope={},
        exclusions=[],
        expected_outputs=["underwriting analysis"],
        responsibility_manifest=manifest,
        owner_user_id=deal.created_by_user_id,
        created_by_user_id=deal.created_by_user_id,
        started_at=now,
        submitted_at=now,
        accepted_at=now,
    )
    revision = ProfessionalWorkRevisionRow(
        id=f"depth-revision-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        professional_work_id=work.id,
        version=1,
        snapshot={"status": "in_review", "expected_outputs": ["underwriting analysis"]},
        change_type="submitted",
        change_summary="Submitted refinance underwriting.",
        changed_by_user_id=deal.created_by_user_id,
    )
    acceptance = ProfessionalWorkAcceptanceRow(
        id=f"depth-acceptance-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        professional_work_id=work.id,
        work_revision_id=revision.id,
        work_version=1,
        decision="accepted",
        note="Accepted the bounded refinance work.",
        unresolved_material_matters=[],
        responsibility_manifest=manifest,
        reviewed_by_user_id=deal.created_by_user_id,
        reviewer_role="Refinance reviewer",
        authority_source="Authenticated workspace review",
        decided_at=now,
    )
    run = DealUnderwritingRunRow(
        id=f"depth-run-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        professional_work_id=work.id,
        deal_id=deal.id,
        status="completed",
        review_status="approved",
        review_note="Reviewed",
        reviewed_by_user_id=deal.created_by_user_id,
        reviewed_at=now,
        source_snapshot={"documents": ["operating-statement"]},
        assumptions={},
        readiness={
            "ready": True,
            "professional_depth": {
                "status": "complete_evidence" if depth_ready else "limited_evidence",
                "ready": depth_ready,
                "checks": [],
            },
        },
        metrics={},
        warnings=[],
        created_by_user_id=deal.created_by_user_id,
        completed_at=now,
    )
    component = ProfessionalWorkComponentRow(
        id=f"depth-component-{suffix}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        professional_work_id=work.id,
        component_type="analysis_run",
        analysis_run_id=run.id,
        role="primary",
        created_by_user_id=deal.created_by_user_id,
    )
    db_session.add_all([deal, work, revision, acceptance, run, component])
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


def test_responsibility_manifest_declares_an_immutable_completion_standard() -> None:
    legacy = validate_responsibility_manifest({
        "cyrenza_produces": ["reviewable work"],
        "client_provides": ["evidence"],
        "client_retains": ["judgment"],
    })
    assert legacy["completion_standard"] == "reviewable_work"

    with pytest.raises(ValueError, match="completion_standard"):
        validate_responsibility_manifest({
            **legacy,
            "completion_standard": "guaranteed_correct",
        })


@pytest.mark.asyncio
async def test_limited_depth_cannot_be_submitted_or_counted_as_professionally_complete(
    db_session,
) -> None:
    work = await _seed_analysis_assignment(
        db_session,
        completion_standard="professionally_complete",
        depth_ready=False,
    )
    readiness = await work_submission_readiness(db_session, work=work)
    assert readiness["ready"] is False
    assert readiness["completion_standard"] == "professionally_complete"
    assert any("limited or unproven professional depth" in reason for reason in readiness["blocking_reasons"])

    result = await evaluate_professional_assignment(db_session, work=work)
    assert result["successful"] is False
    assert result["completion_standard"] == "professionally_complete"
    assert result["gates"]["quality"] is False
    assert any(
        finding["code"] == "analysis_professional_depth_incomplete"
        for finding in result["findings"]
    )


@pytest.mark.asyncio
async def test_limited_depth_remains_explicitly_reviewable_without_a_completion_claim(
    db_session,
) -> None:
    work = await _seed_analysis_assignment(
        db_session,
        completion_standard="reviewable_work",
        depth_ready=False,
    )
    readiness = await work_submission_readiness(db_session, work=work)
    assert readiness["ready"] is True
    assert readiness["completion_standard"] == "reviewable_work"

    result = await evaluate_professional_assignment(db_session, work=work)
    assert result["successful"] is True
    assert result["completion_standard"] == "reviewable_work"
