"""Shared governed Analysis execution for APIs and the Cyrenza Assistant."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from cyrenza.cre.firm_policy import evaluate_active_policies
from cyrenza.cre.production import (
    complete_underwriting_professional_judgment,
    produce_underwriting_deliverable,
)
from cyrenza.cre.professional_work import (
    attach_component,
    create_professional_work,
    resolve_deal_work_projection,
    transition_professional_work,
)
from cyrenza.cre.taxonomy import (
    DEAL_ANALYSIS_ASSIGNMENT_TYPES,
    DEAL_ANALYSIS_TITLES,
)
from cyrenza.cre.transaction_underwriting import (
    execute_transaction_underwriting,
    refresh_transaction_workbook_review,
)
from cyrenza.cre.underwriting import (
    execute_acquisition_underwriting,
    refresh_underwriting_workbook_review,
)
from cyrenza.models import (
    DealDocumentRow,
    DealPolicyEvaluationRow,
    DealRow,
    DealUnderwritingRunRow,
)


@dataclass(frozen=True)
class GovernedAnalysisResult:
    execution: Any
    policy_evaluations: list[DealPolicyEvaluationRow]
    professional_work_id: str


class AnalysisReviewError(ValueError):
    pass


class AnalysisPolicyError(AnalysisReviewError):
    def __init__(self, evaluations: list[DealPolicyEvaluationRow]):
        super().__init__("Firm Policy must pass or receive an approved exception.")
        self.evaluations = evaluations


async def run_governed_analysis(
    session,
    *,
    deal: DealRow,
    user_id: str,
    requested: dict[str, Any],
    professional_work_id: str | None = None,
) -> GovernedAnalysisResult:
    """Run the Deal-specific engine and bind its output to policy/production."""

    from cyrenza.security.deal_access import require_deal_actor
    from cyrenza.security.derived_access import require_material_access

    auth = await require_deal_actor(session=session, deal=deal, user_id=user_id)
    # The deterministic engines consume Deal evidence beneath both entry
    # points. Membership in the Deal must never grant access to a restricted
    # document that happens to be linked to it.
    source_ids = (await session.scalars(select(DealDocumentRow.vault_file_id).where(
        DealDocumentRow.tenant_id == deal.tenant_id, DealDocumentRow.deal_id == deal.id,
    ))).all()
    await require_material_access(references={("vault", identifier) for identifier in source_ids},
        auth=auth, session=session)
    if professional_work_id:
        work = await resolve_deal_work_projection(
            session,
            deal=deal,
            professional_work_id=professional_work_id,
        )
        if work is None:
            raise AnalysisReviewError("Professional work does not belong to the active Deal.")
    else:
        work = await create_professional_work(
            session,
            deal=deal,
            user_id=user_id,
            assignment_type=DEAL_ANALYSIS_ASSIGNMENT_TYPES[deal.deal_type],
            subject_type="deal",
            title=DEAL_ANALYSIS_TITLES[deal.deal_type],
            purpose=(
                f"Produce and professionally review the deterministic "
                f"{DEAL_ANALYSIS_TITLES[deal.deal_type].lower()} for this Deal."
            ),
            expected_outputs=["analysis_results", "live_xlsx_model"],
            owner_user_id=user_id,
        )
    if work.status in {"completed", "cancelled"}:
        raise AnalysisReviewError(
            "Completed or cancelled professional work cannot receive a new Analysis run.",
        )
    if work.status != "in_progress":
        await transition_professional_work(
            session,
            work=work,
            deal=deal,
            user_id=user_id,
            status="in_progress",
            change_summary="Deterministic Analysis started",
        )
    executor = execute_acquisition_underwriting if deal.deal_type == "acquisition" else execute_transaction_underwriting
    execution = await executor(
        session,
        deal=deal,
        user_id=user_id,
        requested=requested,
        professional_work_id=work.id,
    )
    await attach_component(
        session,
        work=work,
        component_type="analysis_run",
        component_id=execution.run.id,
        role="primary",
        user_id=user_id,
    )
    policy_evaluations = await evaluate_active_policies(
        session,
        deal=deal,
        user_id=user_id,
        underwriting_run=execution.run,
    )
    await produce_underwriting_deliverable(
        session,
        deal=deal,
        run=execution.run,
        artifact=execution.artifact,
        user_id=user_id,
        policy_evaluations=policy_evaluations,
        professional_work_id=work.id,
    )
    await session.commit()
    return GovernedAnalysisResult(
        execution=execution,
        policy_evaluations=policy_evaluations,
        professional_work_id=work.id,
    )


async def policy_evaluations_for_run(
    session,
    run_id: str,
) -> list[DealPolicyEvaluationRow]:
    return list(
        (
            await session.scalars(
                select(DealPolicyEvaluationRow)
                .where(DealPolicyEvaluationRow.underwriting_run_id == run_id)
                .order_by(DealPolicyEvaluationRow.evaluated_at)
            )
        ).all()
    )


async def review_governed_analysis(
    session,
    *,
    deal: DealRow,
    run: DealUnderwritingRunRow,
    user_id: str,
    review_status: str,
    note: str | None,
) -> DealUnderwritingRunRow:
    """Apply human professional judgment to one completed Analysis run."""

    from cyrenza.security.deal_access import require_deal_actor
    from cyrenza.security.derived_access import require_analysis_evidence_access

    auth = await require_deal_actor(session=session, deal=deal, user_id=user_id)
    await require_analysis_evidence_access(run=run, auth=auth, session=session)
    if run.deal_id != deal.id or run.tenant_id != deal.tenant_id:
        raise AnalysisReviewError("Analysis run does not belong to the active Deal.")
    if run.status != "completed":
        raise AnalysisReviewError("Only completed Analysis runs may be reviewed.")
    if run.review_status != "pending":
        raise AnalysisReviewError("Analysis run has already been reviewed.")
    if review_status not in {"approved", "rejected"}:
        raise AnalysisReviewError("Review status must be approved or rejected.")

    evaluations = await policy_evaluations_for_run(session, run.id)
    if review_status == "approved":
        blockers = [row for row in evaluations if row.status != "passed"]
        if blockers:
            raise AnalysisPolicyError(blockers)

    run.review_status = review_status
    run.review_note = (note or "").strip() or None
    run.reviewed_by_user_id = user_id
    run.reviewed_at = datetime.now(UTC)
    await complete_underwriting_professional_judgment(
        session,
        run=run,
        user_id=user_id,
        approved=review_status == "approved",
        note=run.review_note,
        policy_evaluations=evaluations,
    )
    if deal.deal_type == "acquisition":
        await refresh_underwriting_workbook_review(session, deal=deal, run=run)
    else:
        await refresh_transaction_workbook_review(session, deal=deal, run=run)
    # Reviewing one Analysis run does not accept the bounded body of Work.
    # The authenticated Work submission and acceptance actions remain separate.
    await session.commit()
    await session.refresh(run)
    return run


__all__ = [
    "AnalysisPolicyError",
    "AnalysisReviewError",
    "GovernedAnalysisResult",
    "policy_evaluations_for_run",
    "review_governed_analysis",
    "run_governed_analysis",
]
