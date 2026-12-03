"""Investment-committee package generation and decision transitions."""

from __future__ import annotations

import io
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from cyrenza.cre.decision_authority import (
    CHECKPOINT_DECISIONS,
    DecisionAuthorityConflictError,
    resolve_decision_authority,
    validate_checkpoint_assignments,
    validate_final_authority,
)
from cyrenza.cre.precedents import create_underwriting_precedent
from cyrenza.cre.taxonomy import DEAL_ANALYSIS_TITLES, DEAL_DECISION_LABELS
from cyrenza.models import (
    ArtifactProvenanceRow,
    ArtifactRow,
    DealApprovalCheckpointRow,
    DealDecisionPackageRow,
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealInvestmentDecisionRow,
    DealProductionDeliverableRow,
    DealRow,
    DealUnderwritingRunRow,
    DealUnderwritingScenarioRow,
    DeliverableAcceptanceRow,
    ProductionDeliverableVersionRow,
    ProfessionalWorkAcceptanceRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkRevisionRow,
    ProfessionalWorkRow,
    UserRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.vault.storage import artifact_storage_receipt


class DecisionPackageConflictError(ValueError):
    pass


@dataclass(frozen=True)
class DecisionPackageResult:
    package: DealDecisionPackageRow
    checkpoints: list[DealApprovalCheckpointRow]
    artifact: ArtifactRow
    underwriting_memo_artifact: ArtifactRow | None


async def create_decision_package(
    session,
    *,
    deal: DealRow,
    underwriting_run: DealUnderwritingRunRow | None,
    user_id: str,
    payload: dict,
) -> DecisionPackageResult:
    from types import SimpleNamespace

    from cyrenza.security.deal_access import require_deal_actor
    from cyrenza.security.derived_access import require_decision_evidence_access
    auth = await require_deal_actor(session=session, deal=deal, user_id=user_id)
    await require_decision_evidence_access(package=SimpleNamespace(
        tenant_id=deal.tenant_id, workspace_id=deal.workspace_id, deal_id=deal.id,
        underwriting_run_id=underwriting_run.id if underwriting_run else None,
        supporting_deal_document_ids=payload.get("supporting_deal_document_ids") or [],
        supporting_deliverable_ids=payload.get("supporting_deliverable_ids") or [],
    ), auth=auth, session=session)
    if underwriting_run is not None:
        if underwriting_run.deal_id != deal.id or underwriting_run.status != "completed":
            raise DecisionPackageConflictError(
                "The selected analysis run must be completed for this Deal",
            )
        if underwriting_run.review_status != "approved":
            raise DecisionPackageConflictError(
                "The selected analysis run must be approved before it supports a Decision gate",
            )
    decision_gate_type = str(payload.get("decision_gate_type") or "final").strip()
    if not decision_gate_type:
        raise DecisionPackageConflictError("A Decision gate type is required")
    if underwriting_run is not None:
        existing_package = await session.scalar(
            select(DealDecisionPackageRow.id).where(
                DealDecisionPackageRow.tenant_id == deal.tenant_id,
                DealDecisionPackageRow.deal_id == deal.id,
                DealDecisionPackageRow.underwriting_run_id == underwriting_run.id,
                DealDecisionPackageRow.decision_gate_type == decision_gate_type,
            )
        )
        if existing_package is not None:
            raise DecisionPackageConflictError(
                "This approved analysis already supports this Decision gate",
            )
    try:
        authority = await resolve_decision_authority(
            session,
            deal=deal,
            decision_gate_type=decision_gate_type,
        )
        if not authority.configured:
            raise DecisionAuthorityConflictError(authority.reason)
        checkpoints_payload = validate_checkpoint_assignments(
            resolution=authority,
            checkpoints=list(payload.get("checkpoints") or []),
            preparer_user_id=user_id,
        )
    except (ValueError, DecisionAuthorityConflictError) as exc:
        raise DecisionPackageConflictError(str(exc)) from exc
    workspace = await session.get(WorkspaceRow, deal.workspace_id)
    for checkpoint in checkpoints_payload:
        if not isinstance(checkpoint, dict):
            raise DecisionPackageConflictError(
                "Every approval checkpoint must be a structured assignment",
            )
        assigned_user_id = str(checkpoint.get("assigned_user_id") or "")
        user = await session.get(UserRow, assigned_user_id) if assigned_user_id else None
        membership = (
            await session.scalar(
                select(WorkspaceMemberRow.id).where(
                    WorkspaceMemberRow.tenant_id == deal.tenant_id,
                    WorkspaceMemberRow.workspace_id == deal.workspace_id,
                    WorkspaceMemberRow.user_id == assigned_user_id,
                )
            )
            if assigned_user_id
            else None
        )
        if (
            user is None
            or user.tenant_id != deal.tenant_id
            or user.status != "active"
            or workspace is None
            or (workspace.is_personal and workspace.owner_id != assigned_user_id)
            or (workspace.owner_id != assigned_user_id and membership is None)
        ):
            raise DecisionPackageConflictError(
                "Every checkpoint assignee must be active in the Deal workspace",
            )
    supporting_document_ids = list(
        dict.fromkeys(str(value) for value in payload.get("supporting_deal_document_ids") or [])
    )
    supporting_documents = (
        list(
            (
                await session.scalars(
                    select(DealDocumentRow).where(
                        DealDocumentRow.tenant_id == deal.tenant_id,
                        DealDocumentRow.deal_id == deal.id,
                        DealDocumentRow.id.in_(supporting_document_ids),
                    )
                )
            ).all()
        )
        if supporting_document_ids
        else []
    )
    if len(supporting_documents) != len(supporting_document_ids):
        raise DecisionPackageConflictError(
            "Every supporting document must belong to this Deal",
        )
    supporting_deliverable_ids = list(
        dict.fromkeys(str(value) for value in payload.get("supporting_deliverable_ids") or [])
    )
    supporting_deliverables = (
        list(
            (
                await session.scalars(
                    select(DealProductionDeliverableRow).where(
                        DealProductionDeliverableRow.tenant_id == deal.tenant_id,
                        DealProductionDeliverableRow.deal_id == deal.id,
                        DealProductionDeliverableRow.id.in_(supporting_deliverable_ids),
                    )
                )
            ).all()
        )
        if supporting_deliverable_ids
        else []
    )
    if len(supporting_deliverables) != len(supporting_deliverable_ids):
        raise DecisionPackageConflictError(
            "Every supporting work product must belong to this Deal",
        )
    if underwriting_run is None and not supporting_documents and not supporting_deliverables:
        raise DecisionPackageConflictError(
            "A Decision gate requires selected Deal evidence, professional work, or approved Analysis",
        )
    scenarios = []
    if underwriting_run is not None:
        scenarios = list(
            (
                await session.scalars(
                    select(DealUnderwritingScenarioRow)
                    .where(DealUnderwritingScenarioRow.underwriting_run_id == underwriting_run.id)
                    .order_by(DealUnderwritingScenarioRow.scenario_name)
                )
            ).all()
        )
        if not scenarios:
            raise DecisionPackageConflictError(
                "The selected analysis run must contain at least one persisted scenario",
            )
    diligence_issues = list(
        (
            await session.scalars(
                select(DealDiligenceIssueRow)
                .where(
                    DealDiligenceIssueRow.tenant_id == deal.tenant_id,
                    DealDiligenceIssueRow.deal_id == deal.id,
                )
                .order_by(
                    DealDiligenceIssueRow.severity.desc(),
                    DealDiligenceIssueRow.created_at,
                )
            )
        ).all()
    )
    payload = _complete_decision_payload(
        deal=deal,
        payload=payload,
        scenarios=scenarios,
        diligence_issues=diligence_issues,
    )
    payload["checkpoints"] = checkpoints_payload
    package = DealDecisionPackageRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        underwriting_run_id=underwriting_run.id if underwriting_run else None,
        decision_gate_type=decision_gate_type,
        authority_policy_version_id=authority.policy_version_id,
        authority_rule_id=authority.policy_rule_id,
        authority_snapshot=authority.snapshot(),
        supporting_deal_document_ids=supporting_document_ids,
        supporting_deliverable_ids=supporting_deliverable_ids,
        status="draft",
        recommendation=payload["recommendation"],
        executive_summary=payload["executive_summary"],
        investment_thesis=payload["investment_thesis"],
        key_risks=payload["key_risks"],
        conditions=payload.get("conditions") or [],
        submitted_by_user_id=user_id,
    )
    session.add(package)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise DecisionPackageConflictError(
            "This approved analysis already has a decision package",
        ) from exc
    checkpoints = [
        DealApprovalCheckpointRow(
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            decision_package_id=package.id,
            sequence=index,
            authority_checkpoint_code=item.get("authority_checkpoint_code"),
            name=item["name"],
            required_role=item.get("required_role"),
            assigned_user_id=item.get("assigned_user_id"),
        )
        for index, item in enumerate(payload["checkpoints"], start=1)
    ]
    session.add_all(checkpoints)
    await session.flush()
    try:
        underwriting_memo = (
            await _persist_underwriting_memo(
                session,
                deal=deal,
                package=package,
                underwriting_run=underwriting_run,
                scenarios=scenarios,
                diligence_issues=diligence_issues,
            )
            if underwriting_run is not None
            else None
        )
        source_snapshot = _merge_source_snapshots(
            underwriting_run.source_snapshot if underwriting_run else {},
            _source_snapshot_from_documents(supporting_documents),
        )
        artifact = await _persist_ic_memo(
            session,
            deal=deal,
            package=package,
            underwriting_run=underwriting_run,
            scenarios=scenarios,
            checkpoints=checkpoints,
            diligence_issues=diligence_issues,
            source_snapshot=source_snapshot,
            supporting_deliverables=supporting_deliverables,
        )
    # rationale: package generation failures must persist on the durable package audit row
    except Exception as exc:
        package.status = "generation_failed"
        package.error = str(exc)[:1000]
        await session.commit()
        raise
    package.memo_artifact_id = artifact.id
    package.underwriting_memo_artifact_id = underwriting_memo.id if underwriting_memo is not None else None
    package.status = "pending_approval" if checkpoints else "ready_for_decision"
    package.submitted_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(package)
    return DecisionPackageResult(
        package=package,
        checkpoints=checkpoints,
        artifact=artifact,
        underwriting_memo_artifact=underwriting_memo,
    )


def record_checkpoint_decision(
    *,
    package: DealDecisionPackageRow,
    checkpoint: DealApprovalCheckpointRow,
    user_id: str,
    decision: str,
    note: str,
    conditions: list[str],
) -> None:
    if package.status not in {"pending_approval", "ready_for_decision"}:
        raise DecisionPackageConflictError("This package is not accepting approvals")
    if checkpoint.assigned_user_id and checkpoint.assigned_user_id != user_id:
        raise PermissionError("This checkpoint is assigned to another user")
    if checkpoint.status != "pending":
        raise DecisionPackageConflictError(
            "This authority checkpoint has already been decided",
        )
    if decision not in CHECKPOINT_DECISIONS - {"pending"}:
        raise DecisionPackageConflictError("Unsupported authority checkpoint decision")
    checkpoint.status = decision
    checkpoint.decision_note = note
    checkpoint.conditions = conditions
    checkpoint.decided_by_user_id = user_id
    checkpoint.decided_at = datetime.now(UTC)


def update_package_approval_status(
    package: DealDecisionPackageRow,
    checkpoints: list[DealApprovalCheckpointRow],
) -> None:
    package.status = "ready_for_decision" if all(row.status != "pending" for row in checkpoints) else "pending_approval"


async def finalize_investment_decision(
    session,
    *,
    deal: DealRow,
    package: DealDecisionPackageRow,
    user_id: str,
    recorder_workspace_role: str,
    decision: str,
    rationale: str,
    conditions: list[str],
) -> DealInvestmentDecisionRow:
    existing = await session.scalar(
        select(DealInvestmentDecisionRow).where(
            DealInvestmentDecisionRow.decision_package_id == package.id,
        )
    )
    if existing is not None:
        raise DecisionPackageConflictError("This package already has a final decision")
    await require_accepted_decision_materials(session, package=package)
    checkpoints = list(
        (
            await session.scalars(
                select(DealApprovalCheckpointRow)
                .where(DealApprovalCheckpointRow.decision_package_id == package.id)
                .order_by(DealApprovalCheckpointRow.sequence)
            )
        ).all()
    )
    try:
        authority_participants = validate_final_authority(
            package=package,
            checkpoints=checkpoints,
            recorder_user_id=user_id,
            recorder_workspace_role=recorder_workspace_role,
            final_decision=decision,
            final_conditions=conditions,
        )
    except (ValueError, DecisionAuthorityConflictError) as exc:
        raise DecisionPackageConflictError(str(exc)) from exc
    now = datetime.now(UTC)
    row = DealInvestmentDecisionRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        decision_package_id=package.id,
        underwriting_run_id=package.underwriting_run_id,
        decision_gate_type=package.decision_gate_type,
        authority_policy_version_id=package.authority_policy_version_id,
        authority_rule_id=package.authority_rule_id,
        authority_mode=(package.authority_snapshot or {}).get("mode"),
        authority_snapshot=package.authority_snapshot or {},
        authority_participant_user_ids=authority_participants,
        recorded_by_user_id=user_id,
        decision=decision,
        rationale=rationale,
        conditions=conditions,
        decided_by_user_id=user_id,
        decided_at=now,
    )
    session.add(row)
    await session.flush()
    if package.decision_gate_type == "final" and package.underwriting_run_id:
        await create_underwriting_precedent(
            session,
            deal=deal,
            package=package,
            decision=row,
        )
    package.status = decision
    package.finalized_at = now
    if package.decision_gate_type == "final":
        if decision in {"approved", "declined"}:
            deal.stage = decision
    if package.memo_artifact_id:
        artifact = await session.get(ArtifactRow, package.memo_artifact_id)
        if artifact is not None:
            metadata = dict(artifact.metadata_ or {})
            metadata["final_decision"] = {
                "decision_id": row.id,
                "decision": decision,
                "conditions": conditions,
                "decided_by_user_id": user_id,
                "decided_at": now.isoformat(),
            }
            artifact.metadata_ = metadata
    await session.commit()
    await session.refresh(row)
    return row


async def require_accepted_decision_materials(session, *, package) -> None:
    position = await decision_materials_position(session, package=package)
    if not position["ready_for_authority"]:
        raise DecisionPackageConflictError(position["blocking_reasons"][0])


async def decision_materials_position(
    session,
    *,
    package: DealDecisionPackageRow,
) -> dict[str, Any]:
    """Prove that an accepted Work revision contains this exact accepted package."""
    position: dict[str, Any] = {
        "ready_for_authority": False,
        "professional_work_id": None,
        "professional_work_status": None,
        "work_acceptance_id": None,
        "work_revision_id": None,
        "production_deliverable_id": package.production_deliverable_id,
        "production_version_id": package.production_version_id,
        "exact_output_accepted": False,
        "blocking_reasons": [],
    }
    blockers = position["blocking_reasons"]
    if not package.production_deliverable_id or not package.production_version_id:
        blockers.append("Decision materials have not been produced")
        return position
    component = await session.scalar(
        select(ProfessionalWorkComponentRow)
        .where(
            ProfessionalWorkComponentRow.tenant_id == package.tenant_id,
            ProfessionalWorkComponentRow.workspace_id == package.workspace_id,
            ProfessionalWorkComponentRow.deliverable_id == package.production_deliverable_id,
            ProfessionalWorkComponentRow.role == "output",
        )
        .order_by(ProfessionalWorkComponentRow.created_at)
        .limit(1),
    )
    work = (
        await session.get(
            ProfessionalWorkRow,
            component.professional_work_id,
        )
        if component is not None
        else None
    )
    if work is None or work.status != "accepted":
        blockers.append("Decision-materials Professional Work must be accepted before Deal authority acts")
    if work is not None:
        position["professional_work_id"] = work.id
        position["professional_work_status"] = work.status
        acceptance = await session.scalar(
            select(ProfessionalWorkAcceptanceRow).where(
                ProfessionalWorkAcceptanceRow.professional_work_id == work.id,
                ProfessionalWorkAcceptanceRow.work_version == work.version,
                ProfessionalWorkAcceptanceRow.decision == "accepted",
            )
        )
        revision = (
            await session.get(
                ProfessionalWorkRevisionRow,
                acceptance.work_revision_id,
            )
            if acceptance is not None
            else None
        )
        versions = (
            ((revision.snapshot or {}).get("production_basis") or {}).get(
                "deliverable_versions",
                [],
            )
            if revision is not None
            else []
        )
        if acceptance is None or revision is None:
            blockers.append("The exact Work version has not been immutably accepted")
        elif not any(
            item.get("deliverable_id") == package.production_deliverable_id
            and item.get("version_id") == package.production_version_id
            and item.get("artifact_id") == package.memo_artifact_id
            for item in versions
        ):
            blockers.append("An immutable Work acceptance must cover the exact decision-package version")
        else:
            position["work_acceptance_id"] = acceptance.id
            position["work_revision_id"] = revision.id
            from cyrenza.cre.work_authority import capture_work_production_basis

            if revision.snapshot["production_basis"] != await capture_work_production_basis(session, work=work):
                blockers.append(
                    "Decision-materials production changed after Work acceptance; correction and renewed review are required"
                )
    deliverable = await session.get(DealProductionDeliverableRow, package.production_deliverable_id)
    version = await session.get(ProductionDeliverableVersionRow, package.production_version_id)
    output_acceptance = await session.scalar(
        select(DeliverableAcceptanceRow)
        .where(
            DeliverableAcceptanceRow.deliverable_version_id == package.production_version_id,
            DeliverableAcceptanceRow.decision.in_({"accepted", "accepted_with_exceptions"}),
        )
        .order_by(DeliverableAcceptanceRow.decided_at.desc())
        .limit(1),
    )
    position["exact_output_accepted"] = bool(
        deliverable is not None
        and deliverable.tenant_id == package.tenant_id
        and deliverable.workspace_id == package.workspace_id
        and deliverable.deal_id == package.deal_id
        and deliverable.status == "accepted"
        and version is not None
        and version.deliverable_id == deliverable.id
        and version.artifact_id == package.memo_artifact_id
        and version.status in {"accepted", "accepted_with_exceptions"}
        and output_acceptance is not None
    )
    if not position["exact_output_accepted"]:
        blockers.append("The exact decision-package output must be accepted before Deal authority acts")
    position["ready_for_authority"] = not blockers
    return position


def _complete_decision_payload(*, deal, payload, scenarios, diligence_issues):
    completed = dict(payload)
    if not scenarios:
        summary = str(completed.get("executive_summary") or "").strip()
        thesis = [str(value).strip() for value in completed.get("investment_thesis") or [] if str(value).strip()]
        if len(summary) < 50:
            raise DecisionPackageConflictError(
                "A Decision gate without Analysis requires an explicit executive summary",
            )
        if not thesis:
            raise DecisionPackageConflictError(
                "A Decision gate without Analysis requires an explicit professional case",
            )
        completed["executive_summary"] = summary
        completed["investment_thesis"] = thesis
        if not completed.get("key_risks"):
            completed["key_risks"] = [
                {
                    "risk": issue.title,
                    "severity": issue.severity
                    if issue.severity
                    in {
                        "low",
                        "moderate",
                        "high",
                        "critical",
                    }
                    else "moderate",
                    "mitigant": (
                        issue.recommendation
                        or issue.resolution
                        or "Resolve or expressly accept the diligence issue before commitment."
                    ),
                }
                for issue in diligence_issues
                if issue.status in {"open", "in_review"}
            ][:20]
        if not completed.get("conditions"):
            completed["conditions"] = [
                issue.recommendation or f"Resolve diligence issue: {issue.title}."
                for issue in diligence_issues
                if issue.status in {"open", "in_review"} and issue.severity in {"high", "critical"}
            ][:20]
        return completed
    scenario_by_name = {row.scenario_name: row for row in scenarios}
    primary_name = "base" if "base" in scenario_by_name else _scenario_names(scenario_by_name)[0]
    primary = scenario_by_name[primary_name].metrics
    downside_row = scenario_by_name.get("downside")
    downside = downside_row.metrics if downside_row else None
    analysis_title = DEAL_ANALYSIS_TITLES.get(deal.deal_type, "Deal analysis")
    if not completed.get("executive_summary"):
        completed["executive_summary"] = _default_executive_summary(
            deal=deal,
            recommendation=completed["recommendation"],
            analysis_title=analysis_title,
            primary_name=primary_name,
            primary=primary,
            downside=downside,
        )
    if not completed.get("investment_thesis"):
        completed["investment_thesis"] = _default_decision_case(
            deal=deal,
            primary_name=primary_name,
            primary=primary,
            downside=downside,
        )
    if not completed.get("key_risks"):
        issue_risks = [
            {
                "risk": issue.title,
                "severity": issue.severity
                if issue.severity
                in {
                    "low",
                    "moderate",
                    "high",
                    "critical",
                }
                else "moderate",
                "mitigant": (
                    issue.recommendation
                    or issue.resolution
                    or "Resolve or expressly accept the diligence issue before commitment."
                ),
            }
            for issue in diligence_issues
            if issue.status in {"open", "in_review"}
        ]
        completed["key_risks"] = issue_risks[:20] or [
            {
                "risk": (
                    f"The {analysis_title.lower()} remains sensitive to the approved "
                    "downside assumptions and execution conditions."
                ),
                "severity": "moderate",
                "mitigant": ("Retain the approved downside case as the minimum decision stress case."),
            }
        ]
    if not completed.get("conditions"):
        completed["conditions"] = [
            issue.recommendation or f"Resolve diligence issue: {issue.title}."
            for issue in diligence_issues
            if issue.status in {"open", "in_review"} and issue.severity in {"high", "critical"}
        ][:20]
    return completed


def _decision_artifact_types(deal_type: str) -> tuple[str, str]:
    return {
        "acquisition": ("cre_investment_memo", "underwriting_memo"),
        "refinance": ("cre_refinance_memo", "refinance_analysis_memo"),
        "debt_placement": ("cre_credit_memo", "debt_sizing_memo"),
        "development": ("cre_development_memo", "development_feasibility_memo"),
        "lease_transaction": ("cre_lease_approval_memo", "lease_economics_memo"),
        "disposition": ("cre_disposition_memo", "disposition_analysis_memo"),
        "workout": ("cre_workout_memo", "workout_recovery_memo"),
        "asset_review": ("cre_asset_strategy_memo", "asset_review_memo"),
    }.get(deal_type, ("cre_decision_memo", "cre_analysis_memo"))


def _percent(value):
    return "N/A" if value is None else f"{float(value):.2%}"


def _multiple(value):
    return "N/A" if value is None else f"{float(value):.2f}x"


def _default_executive_summary(
    *,
    deal,
    recommendation,
    analysis_title,
    primary_name,
    primary,
    downside,
) -> str:
    metrics = _decision_metrics(deal.deal_type, primary)
    summary = (
        f"The approved {analysis_title.lower()} for {deal.name} supports a "
        f"{recommendation} recommendation. The {primary_name.replace('_', ' ')} "
        f"case indicates {'; '.join(metrics)}."
    )
    if downside is not None and primary_name != "downside":
        summary += f" The downside case indicates {'; '.join(_decision_metrics(deal.deal_type, downside))}."
    return summary


def _default_decision_case(
    *,
    deal,
    primary_name,
    primary,
    downside,
) -> list[str]:
    statements = [
        f"{primary_name.replace('_', ' ').title()} case: {item}." for item in _decision_metrics(deal.deal_type, primary)
    ][:2]
    if downside is not None and primary_name != "downside":
        statements += [f"Downside case: {item}." for item in _decision_metrics(deal.deal_type, downside)[:1]]
    return statements


def _decision_metrics(deal_type: str, metrics: dict) -> list[str]:
    definitions = {
        "acquisition": (
            ("levered_irr", "levered IRR", "percent"),
            ("equity_multiple", "equity multiple", "ratio"),
            ("net_operating_income", "year-one NOI", "number"),
        ),
        "refinance": (
            ("recommended_loan", "recommended loan", "number"),
            ("dscr", "DSCR", "ratio"),
            ("net_proceeds", "net proceeds", "number"),
        ),
        "debt_placement": (
            ("recommended_loan", "recommended loan", "number"),
            ("dscr", "DSCR", "ratio"),
            ("debt_yield", "debt yield", "percent"),
        ),
        "development": (
            ("total_development_cost", "total development cost", "number"),
            ("yield_on_cost", "yield on cost", "percent"),
            ("development_spread", "development spread", "percent"),
        ),
        "lease_transaction": (
            ("net_effective_rent_per_area_monthly", "net effective rent per area per month", "number"),
            ("total_landlord_investment", "landlord investment", "number"),
            ("net_present_value", "lease NPV", "number"),
        ),
        "disposition": (
            ("gross_sale_price", "gross sale price", "number"),
            ("net_sale_proceeds", "net sale proceeds", "number"),
            ("exit_cap_rate", "exit cap rate", "percent"),
        ),
        "workout": (
            ("preferred_strategy", "preferred strategy", "text"),
            ("recovery_rate", "recovery rate", "percent"),
            ("loss_severity", "loss severity", "percent"),
        ),
        "asset_review": (
            ("implied_value", "implied value", "number"),
            ("net_equity_value", "net equity value", "number"),
            ("refinance_capacity", "refinance capacity", "number"),
        ),
    }.get(deal_type, ())
    formatted = []
    for key, label, kind in definitions:
        value = metrics.get(key)
        if value is None:
            continue
        if kind == "percent":
            display = _percent(value)
        elif kind == "ratio":
            display = _multiple(value)
        elif kind == "number":
            display = f"{float(value):,.0f}"
        else:
            display = str(value).replace("_", " ")
        formatted.append(f"{label} of {display}")
    return formatted or ["the recorded approved-scenario metrics"]


async def _persist_ic_memo(
    session,
    *,
    deal,
    package,
    underwriting_run,
    scenarios,
    checkpoints,
    diligence_issues,
    source_snapshot,
    supporting_deliverables,
):
    from cyrenza.vault.storage import store_artifact

    decision_label = DEAL_DECISION_LABELS.get(deal.deal_type, "Deal decision")
    title = f"{deal.name} - {decision_label} Package"
    artifact_id = str(uuid.uuid4())
    file_bytes = _build_ic_memo(
        title=title,
        deal=deal,
        package=package,
        underwriting_run=underwriting_run,
        scenarios=scenarios,
        checkpoints=checkpoints,
        diligence_issues=diligence_issues,
        source_snapshot=source_snapshot,
        supporting_deliverables=supporting_deliverables,
    )
    storage_path, download_url = await store_artifact(
        artifact_id=artifact_id,
        filename=f"{_slugify(title)}.docx",
        content=file_bytes,
        tenant_id=deal.tenant_id,
    )
    artifact = ArtifactRow(
        id=artifact_id,
        tenant_id=deal.tenant_id,
        conversation_id=None,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        title=title,
        format="docx",
        storage_path=storage_path,
        size_bytes=len(file_bytes),
        download_url=download_url,
        artifact_type=_decision_artifact_types(deal.deal_type)[0],
        audience="board",
        review_status="not_reviewed",
        metadata_={
            "decision_package_id": package.id,
            "storage_receipt": artifact_storage_receipt(),
            "underwriting_run_id": underwriting_run.id if underwriting_run else None,
            "underwriting_model_artifact_id": (underwriting_run.model_artifact_id if underwriting_run else None),
            "source_snapshot": source_snapshot,
            "supporting_deal_document_ids": package.supporting_deal_document_ids,
            "supporting_deliverable_ids": package.supporting_deliverable_ids,
            "recommendation": package.recommendation,
            "diligence_issue_count": len(diligence_issues),
        },
    )
    session.add(artifact)
    await session.flush()
    claims = _decision_claims(package, scenarios, diligence_issues)
    _persist_claim_provenance(
        session,
        artifact=artifact,
        tenant_id=deal.tenant_id,
        source_snapshot=source_snapshot,
        underwriting_run_id=underwriting_run.id if underwriting_run else None,
        decision_package_id=package.id,
        claims=claims,
    )
    await session.flush()
    return artifact


async def _persist_underwriting_memo(
    session,
    *,
    deal,
    package,
    underwriting_run,
    scenarios,
    diligence_issues,
):
    from cyrenza.vault.storage import store_artifact

    title = f"{deal.name} - {DEAL_ANALYSIS_TITLES.get(deal.deal_type, 'Deal Analysis')} Memo"
    artifact_id = str(uuid.uuid4())
    file_bytes = _build_underwriting_memo(
        title=title,
        deal=deal,
        underwriting_run=underwriting_run,
        scenarios=scenarios,
        diligence_issues=diligence_issues,
    )
    storage_path, download_url = await store_artifact(
        artifact_id=artifact_id,
        filename=f"{_slugify(title)}.docx",
        content=file_bytes,
        tenant_id=deal.tenant_id,
    )
    artifact = ArtifactRow(
        id=artifact_id,
        tenant_id=deal.tenant_id,
        conversation_id=None,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        title=title,
        format="docx",
        storage_path=storage_path,
        size_bytes=len(file_bytes),
        download_url=download_url,
        artifact_type=_decision_artifact_types(deal.deal_type)[1],
        audience="internal",
        review_status="not_reviewed",
        metadata_={
            "decision_package_id": package.id,
            "storage_receipt": artifact_storage_receipt(),
            "underwriting_run_id": underwriting_run.id,
            "underwriting_model_artifact_id": underwriting_run.model_artifact_id,
            "source_snapshot": underwriting_run.source_snapshot,
            "underwriting_review_status": underwriting_run.review_status,
            "diligence_issue_count": len(diligence_issues),
        },
    )
    session.add(artifact)
    await session.flush()
    _persist_claim_provenance(
        session,
        artifact=artifact,
        tenant_id=deal.tenant_id,
        source_snapshot=underwriting_run.source_snapshot,
        underwriting_run_id=underwriting_run.id,
        decision_package_id=package.id,
        claims=_underwriting_claims(scenarios, diligence_issues),
    )
    await session.flush()
    return artifact


def _build_ic_memo(
    *,
    title,
    deal,
    package,
    underwriting_run,
    scenarios,
    checkpoints,
    diligence_issues,
    source_snapshot,
    supporting_deliverables,
) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor

    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.65)
    styles = document.styles
    styles["Normal"].font.name = "Aptos"
    styles["Normal"].font.size = Pt(10)
    for heading in ("Title", "Heading 1", "Heading 2"):
        styles[heading].font.name = "Aptos Display"
        styles[heading].font.color.rgb = RGBColor(31, 55, 78)

    heading = document.add_heading(title, 0)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_parts = [
        DEAL_DECISION_LABELS.get(deal.deal_type, "Deal Decision"),
        package.decision_gate_type.replace("_", " ").title(),
        deal.currency,
    ]
    if underwriting_run is not None:
        subtitle_parts.append(f"Analysis {underwriting_run.id}")
    subtitle = document.add_paragraph(" | ".join(subtitle_parts))
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    document.add_heading("Recommendation", level=1)
    paragraph = document.add_paragraph()
    run = paragraph.add_run(package.recommendation.replace("_", " ").upper())
    run.bold = True
    document.add_paragraph(package.executive_summary)

    if scenarios:
        scenario_by_name = {row.scenario_name: row for row in scenarios}
        document.add_heading("Analysis Summary", level=1)
        _add_scenario_table(document, scenario_by_name, deal.currency)
        document.add_paragraph(
            "The live analysis model is a separate linked XLSX artifact. "
            "This package presents the persisted outputs from the same run assumptions.",
        )

    document.add_heading("Decision Case", level=1)
    _add_bullets(document, package.investment_thesis)
    document.add_heading("Key Risks And Mitigants", level=1)
    risk_table = document.add_table(rows=1, cols=3)
    risk_table.style = "Table Grid"
    for cell, text in zip(
        risk_table.rows[0].cells,
        ("Risk", "Severity", "Mitigant"),
        strict=True,
    ):
        cell.text = text
    for risk in package.key_risks:
        cells = risk_table.add_row().cells
        cells[0].text = risk["risk"]
        cells[1].text = risk["severity"].title()
        cells[2].text = risk["mitigant"]

    document.add_heading("Conditions Precedent", level=1)
    _add_bullets(document, package.conditions or ["None proposed by the deal team."])
    document.add_heading("Diligence Issue Summary", level=1)
    _add_diligence_table(document, diligence_issues)
    if underwriting_run is not None:
        document.add_heading("Open Review Items", level=1)
        _add_bullets(
            document,
            underwriting_run.warnings or ["No run-level warnings were recorded."],
        )

    if supporting_deliverables:
        document.add_heading("Supporting Professional Work", level=1)
        _add_bullets(
            document,
            [f"{row.title} — {row.status.replace('_', ' ')}" for row in supporting_deliverables],
        )

    document.add_heading("Approval Checkpoints", level=1)
    approval_table = document.add_table(rows=1, cols=4)
    approval_table.style = "Table Grid"
    for cell, text in zip(
        approval_table.rows[0].cells,
        ("Sequence", "Checkpoint", "Required Role", "Status"),
        strict=True,
    ):
        cell.text = text
    for checkpoint in checkpoints:
        cells = approval_table.add_row().cells
        cells[0].text = str(checkpoint.sequence)
        cells[1].text = checkpoint.name
        cells[2].text = checkpoint.required_role or "Any authorized approver"
        cells[3].text = checkpoint.status.title()

    document.add_heading("Sources And Audit Trail", level=1)
    source_table = document.add_table(rows=1, cols=3)
    source_table.style = "Table Grid"
    for cell, text in zip(
        source_table.rows[0].cells,
        ("Document Kind", "Deal Document ID", "Vault File ID"),
        strict=True,
    ):
        cell.text = text
    for kind, source in _snapshot_sources(source_snapshot):
        cells = source_table.add_row().cells
        cells[0].text = kind.replace("_", " ").title()
        cells[1].text = source["deal_document_id"]
        cells[2].text = source["vault_file_id"]
    document.add_paragraph(
        "This package is decision support. It does not execute or authorize a "
        "transaction or asset decision. Final authority is recorded separately "
        "through the approval workflow.",
    )
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def _build_underwriting_memo(
    *,
    title,
    deal,
    underwriting_run,
    scenarios,
    diligence_issues,
) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt

    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.65)
    document.styles["Normal"].font.name = "Aptos"
    document.styles["Normal"].font.size = Pt(10)
    heading = document.add_heading(title, 0)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    document.add_paragraph(
        f"{deal.currency} | Approved run {underwriting_run.id}",
    ).alignment = WD_ALIGN_PARAGRAPH.CENTER

    scenario_by_name = {row.scenario_name: row for row in scenarios}
    document.add_heading("Analysis Summary", level=1)
    _add_scenario_table(document, scenario_by_name, deal.currency)
    primary_scenario = scenario_by_name["base" if "base" in scenario_by_name else _scenario_names(scenario_by_name)[0]]
    cash_flow = primary_scenario.metrics.get("cash_flow") or []
    if cash_flow:
        document.add_heading("Base Case Annual Cash Flow", level=1)
        _add_cash_flow_table(document, cash_flow, deal.currency)
    debt_schedule = primary_scenario.metrics.get("debt_schedule") or []
    if debt_schedule:
        document.add_heading("Debt Schedule", level=1)
        _add_debt_table(document, debt_schedule, deal.currency)
    lease_rollover = primary_scenario.metrics.get("lease_rollover") or []
    if lease_rollover:
        document.add_heading("Lease Rollover", level=1)
        _add_rollover_table(document, lease_rollover, deal.currency)
    document.add_heading("Diligence Issue Summary", level=1)
    _add_diligence_table(document, diligence_issues)
    document.add_heading("Review Controls", level=1)
    _add_bullets(
        document,
        [
            f"Analysis review: {underwriting_run.review_status}.",
            f"Reviewed by: {underwriting_run.reviewed_by_user_id or 'Not recorded'}.",
            f"Review note: {underwriting_run.review_note or 'None'}.",
            *(underwriting_run.warnings or []),
        ],
    )
    document.add_heading("Sources And Audit Trail", level=1)
    _add_source_table(document, underwriting_run.source_snapshot)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def _add_scenario_table(document, scenarios, currency):
    names = _scenario_names(scenarios)
    table = document.add_table(rows=1, cols=len(names) + 1)
    table.style = "Table Grid"
    for cell, text in zip(
        table.rows[0].cells,
        ("Metric", *(name.replace("_", " ").title() for name in names)),
        strict=True,
    ):
        cell.text = text
    metric_labels = (
        ("net_operating_income", "Net Operating Income", "money"),
        ("going_in_cap_rate", "Going-In Cap Rate", "percent"),
        ("implied_value", "Implied Value", "money"),
        ("max_loan", "Maximum Loan", "money"),
        ("binding_constraint", "Binding Constraint", "text"),
        ("dscr", "DSCR", "ratio"),
        ("debt_yield", "Debt Yield", "percent"),
        ("equity_required", "Equity Required", "money"),
        ("cash_on_cash", "Year 1 Cash-on-Cash", "percent"),
        ("levered_irr", "Levered IRR", "percent"),
        ("unlevered_irr", "Unlevered IRR", "percent"),
        ("equity_multiple", "Equity Multiple", "ratio"),
        ("gross_sale_price", "Gross Sale Price", "money"),
        ("recommended_loan", "Recommended Loan", "money"),
        ("net_proceeds", "Net Proceeds", "money"),
        ("total_development_cost", "Total Development Cost", "money"),
        ("yield_on_cost", "Yield On Cost", "percent"),
        ("development_spread", "Development Spread", "percent"),
        ("net_effective_rent_per_area_monthly", "Net Effective Rent / Area / Month", "money"),
        ("total_landlord_investment", "Landlord Investment", "money"),
        ("net_present_value", "Net Present Value", "money"),
        ("net_sale_proceeds", "Net Sale Proceeds", "money"),
        ("preferred_strategy", "Preferred Strategy", "text"),
        ("recovery_rate", "Recovery Rate", "percent"),
        ("loss_severity", "Loss Severity", "percent"),
        ("net_equity_value", "Net Equity Value", "money"),
        ("refinance_capacity", "Refinance Capacity", "money"),
    )
    for key, label, kind in metric_labels:
        if not any(scenarios[name].metrics.get(key) is not None for name in names):
            continue
        cells = table.add_row().cells
        cells[0].text = label
        for index, name in enumerate(names, start=1):
            value = scenarios[name].metrics.get(key)
            cells[index].text = _format_metric(value, kind, currency)


def _scenario_names(scenarios) -> list[str]:
    preferred = [name for name in ("base", "downside", "upside") if name in scenarios]
    return preferred + sorted(name for name in scenarios if name not in preferred)


def _add_cash_flow_table(document, rows, currency):
    table = document.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    for cell, text in zip(
        table.rows[0].cells,
        ("Year", "NOI", "TI / LC / CapEx", "Debt Service", "Unlevered", "Levered"),
        strict=True,
    ):
        cell.text = text
    for row in rows:
        cells = table.add_row().cells
        costs = sum(
            float(row.get(key) or 0)
            for key in (
                "tenant_improvements",
                "leasing_commissions",
                "recurring_capex",
            )
        )
        values = (
            row.get("year"),
            _format_metric(row.get("net_operating_income"), "money", currency),
            _format_metric(costs, "money", currency),
            _format_metric(row.get("debt_service"), "money", currency),
            _format_metric(row.get("unlevered_cash_flow"), "money", currency),
            _format_metric(row.get("levered_cash_flow"), "money", currency),
        )
        for cell, value in zip(cells, values, strict=True):
            cell.text = str(value)


def _add_debt_table(document, rows, currency):
    table = document.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    for cell, text in zip(
        table.rows[0].cells,
        ("Year", "Facility", "Opening", "Interest", "Principal", "Ending"),
        strict=True,
    ):
        cell.text = text
    for row in rows:
        cells = table.add_row().cells
        values = (
            row.get("year"),
            row.get("facility"),
            _format_metric(row.get("opening_balance"), "money", currency),
            _format_metric(row.get("interest"), "money", currency),
            _format_metric(row.get("principal"), "money", currency),
            _format_metric(row.get("ending_balance"), "money", currency),
        )
        for cell, value in zip(cells, values, strict=True):
            cell.text = str(value)


def _add_rollover_table(document, rows, currency):
    table = document.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    for cell, text in zip(
        table.rows[0].cells,
        ("Year", "Expiries", "Expiring Rent", "Downtime Loss", "TI", "LC"),
        strict=True,
    ):
        cell.text = text
    for row in rows:
        cells = table.add_row().cells
        values = (
            row.get("year"),
            row.get("expiring_lease_count"),
            _format_metric(row.get("expiring_rent"), "money", currency),
            _format_metric(row.get("downtime_loss"), "money", currency),
            _format_metric(row.get("tenant_improvements"), "money", currency),
            _format_metric(row.get("leasing_commissions"), "money", currency),
        )
        for cell, value in zip(cells, values, strict=True):
            cell.text = str(value)


def _add_diligence_table(document, issues):
    table = document.add_table(rows=1, cols=5)
    table.style = "Table Grid"
    for cell, text in zip(
        table.rows[0].cells,
        ("Issue", "Severity", "Status", "Impact", "Recommendation"),
        strict=True,
    ):
        cell.text = text
    if not issues:
        cells = table.add_row().cells
        cells[0].text = "No diligence issues recorded."
        return
    for issue in issues:
        cells = table.add_row().cells
        values = (
            issue.title,
            issue.severity.title(),
            issue.status.replace("_", " ").title(),
            issue.impact or issue.description,
            issue.recommendation or issue.resolution or "No action recorded.",
        )
        for cell, value in zip(cells, values, strict=True):
            cell.text = str(value)


def _add_source_table(document, snapshot):
    table = document.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    for cell, text in zip(
        table.rows[0].cells,
        ("Document Kind", "Deal Document ID", "Vault File ID"),
        strict=True,
    ):
        cell.text = text
    for kind, source in _snapshot_sources(snapshot):
        cells = table.add_row().cells
        cells[0].text = kind.replace("_", " ").title()
        cells[1].text = source["deal_document_id"]
        cells[2].text = source["vault_file_id"]


def _underwriting_claims(scenarios, diligence_issues):
    claims = []
    keys = (
        "net_operating_income",
        "max_loan",
        "levered_irr",
        "unlevered_irr",
        "equity_multiple",
        "gross_sale_price",
        "ending_debt_balance",
    )
    for scenario in scenarios:
        for key in keys:
            claims.append(
                {
                    "claim_key": f"{scenario.scenario_name}.{key}",
                    "claim_type": "calculation",
                    "value": scenario.metrics.get(key),
                }
            )
    for issue in diligence_issues:
        claims.append(
            {
                "claim_key": f"diligence.{issue.id}",
                "claim_type": "diligence_issue",
                "text": issue.title,
                "value": issue.impact,
                "sources": [
                    item for item in (issue.evidence or []) if isinstance(item, dict) and item.get("vault_file_id")
                ],
            }
        )
    return claims


def _decision_claims(package, scenarios, diligence_issues):
    claims = _underwriting_claims(scenarios, diligence_issues)
    claims.append(
        {
            "claim_key": "decision.executive_summary",
            "claim_type": "analyst_claim",
            "text": package.executive_summary,
        }
    )
    for index, text in enumerate(package.investment_thesis, start=1):
        claims.append(
            {
                "claim_key": f"decision.thesis.{index}",
                "claim_type": "analyst_claim",
                "text": text,
            }
        )
    for index, risk in enumerate(package.key_risks, start=1):
        claims.append(
            {
                "claim_key": f"decision.risk.{index}",
                "claim_type": "risk",
                "text": risk["risk"],
                "value": risk.get("mitigant"),
            }
        )
    for index, text in enumerate(package.conditions, start=1):
        claims.append(
            {
                "claim_key": f"decision.condition.{index}",
                "claim_type": "approval_condition",
                "text": text,
            }
        )
    return claims


def _persist_claim_provenance(
    session,
    *,
    artifact,
    tenant_id,
    source_snapshot,
    underwriting_run_id,
    decision_package_id,
    claims,
):
    snapshot_sources = [
        {
            "document_kind": kind,
            "deal_document_id": source["deal_document_id"],
            "vault_file_id": source["vault_file_id"],
        }
        for kind, source in _snapshot_sources(source_snapshot)
    ]
    ordinal = 0
    for claim_index, claim in enumerate(claims, start=1):
        sources = claim.get("sources") or snapshot_sources
        for source_index, source in enumerate(sources, start=1):
            file_id = source.get("vault_file_id")
            if not file_id:
                continue
            session.add(
                ArtifactProvenanceRow(
                    artifact_id=artifact.id,
                    tenant_id=tenant_id,
                    marker_id=f"claim:{claim_index}:{source_index}",
                    source_file_id=file_id,
                    source_type="vault",
                    ordinal=ordinal,
                    resolution_status="resolved",
                    provenance_detail={
                        "claim_key": claim["claim_key"],
                        "claim_type": claim["claim_type"],
                        "claim_text": claim.get("text"),
                        "claim_value": claim.get("value"),
                        "document_kind": source.get("document_kind"),
                        "deal_document_id": source.get("deal_document_id"),
                        "underwriting_run_id": underwriting_run_id,
                        "decision_package_id": decision_package_id,
                    },
                )
            )
            ordinal += 1


def _format_metric(value, kind, currency):
    if value is None:
        return "N/A"
    if kind == "money":
        return f"{currency} {float(value):,.0f}"
    if kind == "percent":
        return f"{float(value):.2%}"
    if kind == "ratio":
        return f"{float(value):.2f}x"
    return str(value)


def _add_bullets(document, values):
    for value in values:
        document.add_paragraph(str(value), style="List Bullet")


def _snapshot_sources(snapshot):
    for kind, source in (snapshot or {}).items():
        if isinstance(source, list):
            for item in source:
                if isinstance(item, dict) and item.get("vault_file_id"):
                    yield kind, item
            continue
        if not isinstance(source, dict):
            continue
        nested = source.get("sources") or []
        if nested:
            for item in nested:
                if isinstance(item, dict) and item.get("vault_file_id"):
                    yield item.get("document_kind") or kind, item
        elif source.get("vault_file_id"):
            yield source.get("document_kind") or kind, source


def _source_snapshot_from_documents(documents) -> dict:
    grouped: dict[str, list[dict]] = {}
    for document in documents:
        grouped.setdefault(document.document_kind, []).append(
            {
                "deal_document_id": document.id,
                "vault_file_id": document.vault_file_id,
                "as_of_date": (document.as_of_date.isoformat() if document.as_of_date else None),
                "effective_date": (document.effective_date.isoformat() if document.effective_date else None),
            }
        )
    return {kind: values[0] if len(values) == 1 else values for kind, values in grouped.items()}


def _merge_source_snapshots(*snapshots) -> dict:
    merged: dict[str, list[dict]] = {}
    seen: set[tuple[str, str, str]] = set()
    for snapshot in snapshots:
        for kind, source in _snapshot_sources(snapshot):
            key = (
                str(kind),
                str(source.get("deal_document_id") or ""),
                str(source.get("vault_file_id") or ""),
            )
            if key in seen:
                continue
            seen.add(key)
            merged.setdefault(str(kind), []).append(dict(source))
    return {kind: values[0] if len(values) == 1 else values for kind, values in merged.items()}


def _slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:100]
