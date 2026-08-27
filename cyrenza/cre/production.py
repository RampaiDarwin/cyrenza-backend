"""Governed professional-production, review, and acceptance services.

This is deliberately a narrow CRE domain service.  It does not orchestrate
workflows.  It records the exact evidence/output version that was reviewed,
the material defects found, the professional time consumed, and the human
acceptance decision.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    ArtifactRow,
    DealDecisionPackageRow,
    DealDocumentRow,
    DealProductionDeliverableRow,
    DealProfessionalWorkRow,
    DealRow,
    DealUnderwritingRunRow,
    DeliverableAcceptanceRow,
    DeliverableEvaluationRow,
    EvaluationFindingRow,
    HumanReviewSessionRow,
    ProductionCorrectionRow,
    ProductionDeliverableVersionRow,
    ProductionLearningEventRow,
    ProductionRoleCostRateRow,
    VaultFileRow,
)

DELIVERABLE_STATUSES = {
    "draft",
    "in_production",
    "in_review",
    "ready_for_acceptance",
    "accepted",
    "returned",
    "cancelled",
}
VERSION_STATUSES = {
    "draft",
    "produced",
    "in_evaluation",
    "ready_for_acceptance",
    "accepted",
    "accepted_with_exceptions",
    "returned",
    "rejected",
}
EVALUATION_TYPES = {
    "source_integrity",
    "cre_structure",
    "calculation_integrity",
    "policy_compliance",
    "professional_judgment",
    "deliverable_consistency",
}
EVALUATION_STATUSES = {
    "running",
    "passed",
    "failed",
    "requires_evidence",
    "requires_exception_approval",
    "not_evaluated",
}
FINDING_SEVERITIES = {"t0", "t1", "t2", "t3", "t4"}
FINDING_STATUSES = {"open", "in_correction", "resolved", "accepted_exception"}
REVIEW_SESSION_STATUSES = {"active", "paused", "completed", "cancelled"}
ACCEPTANCE_DECISIONS = {
    "accepted",
    "accepted_with_exceptions",
    "returned",
    "rejected",
}
DEFAULT_ACCEPTANCE_REQUIREMENTS = [
    "source_integrity",
    "cre_structure",
    "calculation_integrity",
    "professional_judgment",
]
EVIDENCE_CLASSES = {"controlled_proof", "pilot_evidence", "client_evidence"}
EVALUATION_MODES = {"controlled_fixture", "blind", "retrospective", "live"}


class ProductionConflictError(ValueError):
    """The requested transition conflicts with durable production state."""


class ProductionNotFoundError(LookupError):
    """A production object was not found inside the expected Deal boundary."""


@dataclass(frozen=True)
class AcceptanceResult:
    acceptance: DeliverableAcceptanceRow
    manifest: dict[str, Any]


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


async def create_deliverable(
    session: AsyncSession,
    *,
    deal: DealRow,
    user_id: str,
    deliverable_type: str,
    title: str,
    evidence_class: str = "controlled_proof",
    evaluation_mode: str = "controlled_fixture",
    scope: dict[str, Any],
    exclusions: list[str],
    responsibility_boundary: dict[str, Any],
    acceptance_requirements: list[str] | None,
    source_cutoff_at: datetime | None,
    due_at: datetime | None,
    responsible_user_id: str | None,
    professional_work_id: str | None = None,
) -> DealProductionDeliverableRow:
    if evidence_class not in EVIDENCE_CLASSES:
        raise ValueError(f"Unsupported evidence class: {evidence_class}")
    if evaluation_mode not in EVALUATION_MODES:
        raise ValueError(f"Unsupported evaluation mode: {evaluation_mode}")
    requirements = acceptance_requirements or list(DEFAULT_ACCEPTANCE_REQUIREMENTS)
    unknown = set(requirements) - EVALUATION_TYPES
    if unknown:
        raise ValueError(f"Unknown acceptance requirements: {', '.join(sorted(unknown))}")
    if len(set(requirements)) != len(requirements):
        raise ValueError("Acceptance requirements must be unique")
    if due_at and source_cutoff_at and due_at < source_cutoff_at:
        raise ValueError("due_at cannot precede source_cutoff_at")
    row = DealProductionDeliverableRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        property_id=deal.property_id,
        deliverable_type=deliverable_type,
        title=title,
        evidence_class=evidence_class,
        evaluation_mode=evaluation_mode,
        status="draft",
        scope=scope,
        exclusions=exclusions,
        responsibility_boundary=responsibility_boundary,
        acceptance_requirements=requirements,
        source_cutoff_at=source_cutoff_at,
        due_at=due_at,
        responsible_user_id=responsible_user_id,
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    if professional_work_id:
        from cyrenza.cre.professional_work import attach_component
        from cyrenza.models import DealProfessionalWorkRow

        work = await session.get(DealProfessionalWorkRow, professional_work_id)
        if work is None or work.tenant_id != deal.tenant_id or work.deal_id != deal.id:
            raise ProductionNotFoundError("Professional work does not belong to this Deal")
        await attach_component(
            session,
            work=work,
            component_type="deliverable",
            component_id=row.id,
            role="output",
            user_id=user_id,
        )
    return row


async def create_deliverable_version(
    session: AsyncSession,
    *,
    deliverable: DealProductionDeliverableRow,
    user_id: str,
    artifact: ArtifactRow | None,
    output_context: dict[str, Any],
    policy_version_ids: list[str],
    production_metadata: dict[str, Any],
    change_summary: str | None,
    produced_by: str,
    manual_production_intervention_count: int | None = None,
) -> ProductionDeliverableVersionRow:
    if deliverable.status in {"accepted", "cancelled"}:
        raise ProductionConflictError("Accepted or cancelled deliverables cannot receive a new version")
    versions = list(
        (
            await session.scalars(
                select(ProductionDeliverableVersionRow)
                .where(ProductionDeliverableVersionRow.deliverable_id == deliverable.id)
                .order_by(ProductionDeliverableVersionRow.version.desc())
                .limit(1)
            )
        ).all()
    )
    next_version = versions[0].version + 1 if versions else 1
    source_snapshot = await capture_deal_source_snapshot(
        session,
        deal_id=deliverable.deal_id,
        tenant_id=deliverable.tenant_id,
        source_cutoff_at=deliverable.source_cutoff_at,
    )
    artifact_snapshot: dict[str, Any] | None = None
    if artifact is not None:
        if (
            artifact.tenant_id != deliverable.tenant_id
            or artifact.workspace_id != deliverable.workspace_id
            or artifact.deal_id != deliverable.deal_id
            or artifact.deleted_at is not None
        ):
            raise ValueError("Artifact must be an active output of this Deal")
        artifact_snapshot = {
            "artifact_id": artifact.id,
            "title": artifact.title,
            "format": artifact.format,
            "artifact_type": artifact.artifact_type,
            "version": artifact.version,
            "size_bytes": artifact.size_bytes,
            "storage_path": artifact.storage_path,
            "created_at": _iso(artifact.created_at),
        }
    row = ProductionDeliverableVersionRow(
        tenant_id=deliverable.tenant_id,
        workspace_id=deliverable.workspace_id,
        deliverable_id=deliverable.id,
        version=next_version,
        status="produced",
        artifact_id=artifact.id if artifact is not None else None,
        source_snapshot=source_snapshot,
        output_snapshot={"artifact": artifact_snapshot, "context": output_context},
        policy_version_ids=policy_version_ids,
        production_metadata=production_metadata,
        change_summary=change_summary,
        produced_by=produced_by,
        manual_production_intervention_count=(
            manual_production_intervention_count
        ),
        created_by_user_id=user_id,
    )
    session.add(row)
    deliverable.status = "in_review"
    await session.flush()
    await _sync_deliverable_professional_work(
        session,
        deliverable=deliverable,
        user_id=user_id,
        status="in_review",
        change_summary=f"Deliverable version {next_version} produced for review",
    )
    return row


async def capture_deal_source_snapshot(
    session: AsyncSession,
    *,
    deal_id: str,
    tenant_id: str,
    source_cutoff_at: datetime | None,
) -> dict[str, Any]:
    query = (
        select(DealDocumentRow, VaultFileRow)
        .join(VaultFileRow, VaultFileRow.id == DealDocumentRow.vault_file_id)
        .where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id == deal_id,
            VaultFileRow.deleted_at.is_(None),
        )
        .order_by(DealDocumentRow.id)
    )
    if source_cutoff_at is not None:
        query = query.where(DealDocumentRow.created_at <= source_cutoff_at)
    records = []
    for document, vault_file in (await session.execute(query)).all():
        records.append(
            {
                "deal_document_id": document.id,
                "vault_file_id": vault_file.id,
                "filename": vault_file.filename,
                "content_hash": vault_file.content_hash,
                "file_version": vault_file.version,
                "document_kind": document.document_kind,
                "source_party": document.source_party,
                "as_of_date": _iso(document.as_of_date),
                "effective_date": _iso(document.effective_date),
                "is_primary": document.is_primary,
                "extraction_status": document.extraction_status,
                "review_status": document.review_status,
            }
        )
    snapshot = {
        "deal_id": deal_id,
        "source_cutoff_at": _iso(source_cutoff_at),
        "captured_at": _iso(_utcnow()),
        "document_count": len(records),
        "documents": records,
    }
    snapshot["snapshot_hash"] = _canonical_hash(snapshot)
    return snapshot


async def create_evaluation(
    session: AsyncSession,
    *,
    version: ProductionDeliverableVersionRow,
    evaluation_type: str,
    evaluator_type: str,
    evaluator_id: str | None,
    user_id: str | None,
) -> DeliverableEvaluationRow:
    if evaluation_type not in EVALUATION_TYPES:
        raise ValueError("Unsupported evaluation_type")
    if version.status in {"accepted", "accepted_with_exceptions", "rejected"}:
        raise ProductionConflictError("Finalized versions cannot be re-evaluated")
    row = DeliverableEvaluationRow(
        tenant_id=version.tenant_id,
        workspace_id=version.workspace_id,
        deliverable_version_id=version.id,
        evaluation_type=evaluation_type,
        evaluator_type=evaluator_type,
        evaluator_id=evaluator_id,
        status="running",
        started_at=_utcnow(),
        created_by_user_id=user_id,
    )
    session.add(row)
    version.status = "in_evaluation"
    await session.flush()
    return row


async def complete_evaluation(
    session: AsyncSession,
    *,
    evaluation: DeliverableEvaluationRow,
    status: str,
    summary: str,
    metrics: dict[str, Any],
) -> DeliverableEvaluationRow:
    if status not in EVALUATION_STATUSES - {"running"}:
        raise ValueError("Unsupported evaluation status")
    if evaluation.status != "running":
        raise ProductionConflictError("Evaluation is already complete")
    evaluation.status = status
    evaluation.summary = summary
    evaluation.metrics = metrics
    evaluation.completed_at = _utcnow()
    await session.flush()
    return evaluation


async def create_finding(
    session: AsyncSession,
    *,
    version: ProductionDeliverableVersionRow,
    evaluation: DeliverableEvaluationRow | None,
    user_id: str | None,
    payload: dict[str, Any],
) -> EvaluationFindingRow:
    severity = str(payload["severity"]).lower()
    if severity not in FINDING_SEVERITIES:
        raise ValueError("severity must be one of t0, t1, t2, t3, t4")
    if evaluation is not None and evaluation.deliverable_version_id != version.id:
        raise ValueError("Evaluation and finding must belong to the same version")
    row = EvaluationFindingRow(
        tenant_id=version.tenant_id,
        workspace_id=version.workspace_id,
        deliverable_version_id=version.id,
        evaluation_id=evaluation.id if evaluation else None,
        severity=severity,
        category=payload["category"],
        status="open",
        title=payload["title"],
        description=payload["description"],
        affected_object_type=payload.get("affected_object_type"),
        affected_object_id=payload.get("affected_object_id"),
        affected_path=payload.get("affected_path"),
        source_links=payload.get("source_links", {}),
        economic_impact=payload.get("economic_impact", {}),
        detected_by=payload["detected_by"],
        was_escalated=payload.get("was_escalated", False),
        escaped_delivery=payload.get("escaped_delivery", False),
        root_cause=payload.get("root_cause"),
        preventability=payload.get("preventability"),
        assigned_user_id=payload.get("assigned_user_id"),
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def resolve_finding(
    session: AsyncSession,
    *,
    finding: EvaluationFindingRow,
    user_id: str,
    status: str,
    resolution: str,
) -> EvaluationFindingRow:
    if status not in {"resolved", "accepted_exception"}:
        raise ValueError("A finding may only be resolved or accepted as an exception")
    if finding.status in {"resolved", "accepted_exception"}:
        raise ProductionConflictError("Finding is already closed")
    if status == "accepted_exception" and finding.severity in {"t3", "t4"}:
        raise ProductionConflictError("T3/T4 findings cannot be accepted as ordinary exceptions")
    finding.status = status
    finding.resolution = resolution
    finding.resolved_by_user_id = user_id
    finding.resolved_at = _utcnow()
    await session.flush()
    return finding


async def start_review_session(
    session: AsyncSession,
    *,
    version: ProductionDeliverableVersionRow,
    user_id: str,
    reviewer_role: str,
    review_layer: str,
) -> HumanReviewSessionRow:
    if version.status in {"accepted", "accepted_with_exceptions", "rejected"}:
        raise ProductionConflictError("Finalized versions cannot be reviewed")
    active = await session.scalar(
        select(HumanReviewSessionRow).where(
            HumanReviewSessionRow.deliverable_version_id == version.id,
            HumanReviewSessionRow.reviewer_user_id == user_id,
            HumanReviewSessionRow.status.in_(["active", "paused"]),
        )
    )
    if active is not None:
        raise ProductionConflictError("Reviewer already has an open session")
    now = _utcnow()
    rate = await _resolve_cost_rate(
        session,
        workspace_id=version.workspace_id,
        role_name=reviewer_role,
        on_date=now.date(),
    )
    row = HumanReviewSessionRow(
        tenant_id=version.tenant_id,
        workspace_id=version.workspace_id,
        deliverable_version_id=version.id,
        reviewer_user_id=user_id,
        reviewer_role=reviewer_role,
        review_layer=review_layer,
        status="active",
        started_at=now,
        active_started_at=now,
        cost_rate_per_hour=rate.hourly_cost if rate else None,
        cost_currency=rate.currency if rate else None,
    )
    session.add(row)
    await session.flush()
    return row


async def transition_review_session(
    session: AsyncSession,
    *,
    review: HumanReviewSessionRow,
    action: str,
    result: str | None = None,
    review_note: str | None = None,
    senior_escalation_required: bool = False,
) -> HumanReviewSessionRow:
    now = _utcnow()
    if action == "pause":
        if review.status != "active":
            raise ProductionConflictError("Only active reviews can be paused")
        review.active_seconds += _elapsed_seconds(review.active_started_at, now)
        review.active_started_at = None
        review.paused_at = now
        review.status = "paused"
    elif action == "resume":
        if review.status != "paused":
            raise ProductionConflictError("Only paused reviews can be resumed")
        review.active_started_at = now
        review.paused_at = None
        review.status = "active"
    elif action == "complete":
        if review.status not in {"active", "paused"}:
            raise ProductionConflictError("Only open reviews can be completed")
        if review.status == "active":
            review.active_seconds += _elapsed_seconds(review.active_started_at, now)
        review.active_started_at = None
        review.paused_at = None
        review.status = "completed"
        review.completed_at = now
        review.result = result
        review.review_note = review_note
        review.senior_escalation_required = senior_escalation_required
    elif action == "cancel":
        if review.status not in {"active", "paused"}:
            raise ProductionConflictError("Only open reviews can be cancelled")
        if review.status == "active":
            review.active_seconds += _elapsed_seconds(review.active_started_at, now)
        review.active_started_at = None
        review.paused_at = None
        review.status = "cancelled"
        review.completed_at = now
        review.review_note = review_note
    else:
        raise ValueError("Unsupported review action")
    await session.flush()
    return review


async def record_correction(
    session: AsyncSession,
    *,
    version: ProductionDeliverableVersionRow,
    deliverable: DealProductionDeliverableRow,
    finding: EvaluationFindingRow | None,
    user_id: str,
    payload: dict[str, Any],
) -> ProductionCorrectionRow:
    if finding is not None and finding.deliverable_version_id != version.id:
        raise ValueError("Finding and correction must belong to the same version")
    row = ProductionCorrectionRow(
        tenant_id=version.tenant_id,
        workspace_id=version.workspace_id,
        deliverable_version_id=version.id,
        finding_id=finding.id if finding else None,
        target_type=payload["target_type"],
        target_id=payload.get("target_id"),
        target_path=payload.get("target_path"),
        previous_value=payload["previous_value"],
        corrected_value=payload["corrected_value"],
        reason=payload["reason"],
        root_cause=payload.get("root_cause"),
        prevention_candidate=payload.get("prevention_candidate"),
        corrected_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    learning = ProductionLearningEventRow(
        tenant_id=version.tenant_id,
        workspace_id=version.workspace_id,
        deal_id=deliverable.deal_id,
        property_id=deliverable.property_id,
        deliverable_version_id=version.id,
        event_type="professional_correction",
        source_object_type="production_correction",
        source_object_id=row.id,
        client_scope="client_only",
        generalized_use_allowed=False,
        payload={
            "target_type": row.target_type,
            "target_id": row.target_id,
            "target_path": row.target_path,
            "previous_value": row.previous_value,
            "corrected_value": row.corrected_value,
            "reason": row.reason,
            "root_cause": row.root_cause,
            "prevention_candidate": row.prevention_candidate,
            "finding_id": row.finding_id,
        },
        created_by_user_id=user_id,
    )
    session.add(learning)
    if finding is not None and finding.status == "open":
        finding.status = "in_correction"
    await session.flush()
    return row


async def accept_deliverable_version(
    session: AsyncSession,
    *,
    version: ProductionDeliverableVersionRow,
    deliverable: DealProductionDeliverableRow,
    user_id: str,
    accepted_by_role: str,
    decision: str,
    note: str,
) -> AcceptanceResult:
    if decision not in ACCEPTANCE_DECISIONS:
        raise ValueError("Unsupported acceptance decision")
    if version.status in {"accepted", "accepted_with_exceptions", "rejected"}:
        raise ProductionConflictError("This version already has a final decision")
    evaluations = list(
        (
            await session.scalars(
                select(DeliverableEvaluationRow).where(
                    DeliverableEvaluationRow.deliverable_version_id == version.id,
                )
            )
        ).all()
    )
    findings = list(
        (
            await session.scalars(
                select(EvaluationFindingRow).where(
                    EvaluationFindingRow.deliverable_version_id == version.id,
                )
            )
        ).all()
    )
    open_reviews = list(
        (
            await session.scalars(
                select(HumanReviewSessionRow).where(
                    HumanReviewSessionRow.deliverable_version_id == version.id,
                    HumanReviewSessionRow.status.in_(["active", "paused"]),
                )
            )
        ).all()
    )
    if open_reviews:
        raise ProductionConflictError("Complete or cancel all open review sessions first")
    unresolved = [f for f in findings if f.status not in {"resolved", "accepted_exception"}]
    if decision in {"accepted", "accepted_with_exceptions"}:
        latest_by_type: dict[str, DeliverableEvaluationRow] = {}
        for evaluation in sorted(evaluations, key=lambda row: _timestamp(row.started_at)):
            latest_by_type[evaluation.evaluation_type] = evaluation
        missing_or_failed = [
            requirement
            for requirement in deliverable.acceptance_requirements
            if requirement not in latest_by_type or latest_by_type[requirement].status != "passed"
        ]
        if missing_or_failed:
            raise ProductionConflictError("Acceptance requirements are incomplete: " + ", ".join(missing_or_failed))
        material = [f for f in unresolved if f.severity in {"t3", "t4"}]
        if material:
            raise ProductionConflictError("Unresolved T3/T4 findings block acceptance")
        if decision == "accepted" and any(f.severity in {"t2", "t3", "t4"} for f in unresolved):
            raise ProductionConflictError("Use accepted_with_exceptions or resolve all T2+ findings")
    now = _utcnow()
    unresolved_payload = [
        {
            "finding_id": row.id,
            "severity": row.severity,
            "title": row.title,
            "status": row.status,
            "economic_impact": row.economic_impact,
        }
        for row in unresolved
    ]
    manifest = await build_responsibility_manifest(
        session,
        deliverable=deliverable,
        version=version,
        evaluations=evaluations,
        findings=findings,
        accepted_by_user_id=user_id,
        accepted_by_role=accepted_by_role,
        decision=decision,
        decided_at=now,
    )
    acceptance = DeliverableAcceptanceRow(
        tenant_id=version.tenant_id,
        workspace_id=version.workspace_id,
        deliverable_version_id=version.id,
        decision=decision,
        note=note,
        unresolved_findings=unresolved_payload,
        responsibility_manifest=manifest,
        accepted_by_user_id=user_id,
        accepted_by_role=accepted_by_role,
        decided_at=now,
    )
    session.add(acceptance)
    version.status = decision
    deliverable.status = "accepted" if decision in {"accepted", "accepted_with_exceptions"} else "returned"
    await session.flush()
    await _sync_deliverable_professional_work(
        session,
        deliverable=deliverable,
        user_id=user_id,
        status=(
            "completed"
            if decision in {"accepted", "accepted_with_exceptions"}
            else "in_progress"
        ),
        change_summary=f"Deliverable {decision.replace('_', ' ')}",
    )
    session.add(
        ProductionLearningEventRow(
            tenant_id=version.tenant_id,
            workspace_id=version.workspace_id,
            deal_id=deliverable.deal_id,
            property_id=deliverable.property_id,
            deliverable_version_id=version.id,
            event_type="deliverable_acceptance",
            source_object_type="deliverable_acceptance",
            source_object_id=acceptance.id,
            client_scope="client_only",
            generalized_use_allowed=False,
            payload={
                "decision": decision,
                "unresolved_findings": unresolved_payload,
                "manifest_hash": manifest["manifest_hash"],
            },
            created_by_user_id=user_id,
        )
    )
    await session.flush()
    return AcceptanceResult(acceptance=acceptance, manifest=manifest)


async def _sync_deliverable_professional_work(
    session: AsyncSession,
    *,
    deliverable: DealProductionDeliverableRow,
    user_id: str,
    status: str,
    change_summary: str,
) -> None:
    """Keep owning professional instructions aligned with deliverable state."""
    from cyrenza.cre.professional_work import transition_professional_work
    from cyrenza.models import (
        DealProfessionalWorkComponentRow,
        DealProfessionalWorkRow,
        DealRow,
    )

    links = list((await session.scalars(select(
        DealProfessionalWorkComponentRow,
    ).where(
        DealProfessionalWorkComponentRow.deliverable_id == deliverable.id,
        DealProfessionalWorkComponentRow.role == "output",
    ))).all())
    if not links:
        return
    deal = await session.get(DealRow, deliverable.deal_id)
    if deal is None:
        return
    for link in links:
        work = await session.get(DealProfessionalWorkRow, link.professional_work_id)
        if work is None or work.status in {"completed", "cancelled"}:
            continue
        await transition_professional_work(
            session,
            work=work,
            deal=deal,
            user_id=user_id,
            status=status,
            change_summary=change_summary,
        )


async def build_responsibility_manifest(
    session: AsyncSession,
    *,
    deliverable: DealProductionDeliverableRow,
    version: ProductionDeliverableVersionRow,
    evaluations: list[DeliverableEvaluationRow],
    findings: list[EvaluationFindingRow],
    accepted_by_user_id: str,
    accepted_by_role: str,
    decision: str,
    decided_at: datetime,
) -> dict[str, Any]:
    reviews = list(
        (
            await session.scalars(
                select(HumanReviewSessionRow).where(
                    HumanReviewSessionRow.deliverable_version_id == version.id,
                )
            )
        ).all()
    )
    manifest: dict[str, Any] = {
        "manifest_version": "1.0",
        "deliverable_id": deliverable.id,
        "deliverable_version_id": version.id,
        "version": version.version,
        "deal_id": deliverable.deal_id,
        "property_id": deliverable.property_id,
        "deliverable_type": deliverable.deliverable_type,
        "title": deliverable.title,
        "scope": deliverable.scope,
        "exclusions": deliverable.exclusions,
        "responsibility_boundary": deliverable.responsibility_boundary,
        "source_cutoff_at": _iso(deliverable.source_cutoff_at),
        "source_snapshot": version.source_snapshot,
        "output_snapshot": version.output_snapshot,
        "policy_version_ids": version.policy_version_ids,
        "evaluations": [
            {
                "evaluation_id": row.id,
                "type": row.evaluation_type,
                "evaluator_type": row.evaluator_type,
                "status": row.status,
                "summary": row.summary,
                "completed_at": _iso(row.completed_at),
            }
            for row in evaluations
        ],
        "findings": [
            {
                "finding_id": row.id,
                "severity": row.severity,
                "status": row.status,
                "title": row.title,
                "economic_impact": row.economic_impact,
                "escaped_delivery": row.escaped_delivery,
            }
            for row in findings
        ],
        "professional_reviews": [
            {
                "review_session_id": row.id,
                "reviewer_user_id": row.reviewer_user_id,
                "reviewer_role": row.reviewer_role,
                "review_layer": row.review_layer,
                "result": row.result,
                "active_seconds": row.active_seconds,
                "completed_at": _iso(row.completed_at),
            }
            for row in reviews
            if row.status == "completed"
        ],
        "acceptance": {
            "decision": decision,
            "accepted_by_user_id": accepted_by_user_id,
            "accepted_by_role": accepted_by_role,
            "decided_at": _iso(decided_at),
            "institution_retains_final_authority": True,
        },
    }
    manifest["manifest_hash"] = _canonical_hash(manifest)
    return manifest


async def production_metrics(
    session: AsyncSession,
    *,
    version: ProductionDeliverableVersionRow,
) -> dict[str, Any]:
    reviews = list(
        (
            await session.scalars(
                select(HumanReviewSessionRow).where(
                    HumanReviewSessionRow.deliverable_version_id == version.id,
                )
            )
        ).all()
    )
    findings = list(
        (
            await session.scalars(
                select(EvaluationFindingRow).where(
                    EvaluationFindingRow.deliverable_version_id == version.id,
                )
            )
        ).all()
    )
    now = _utcnow()
    total_seconds = 0
    costs: dict[str, Decimal] = {}
    completed = 0
    escalations = 0
    for review in reviews:
        seconds = review.active_seconds
        if review.status == "active":
            seconds += _elapsed_seconds(review.active_started_at, now)
        total_seconds += seconds
        if review.status == "completed":
            completed += 1
        if review.senior_escalation_required:
            escalations += 1
        if review.cost_rate_per_hour is not None and review.cost_currency:
            key = review.cost_currency
            costs[key] = costs.get(key, Decimal("0")) + (Decimal(seconds) / Decimal(3600) * review.cost_rate_per_hour)
    counts = {severity: 0 for severity in sorted(FINDING_SEVERITIES)}
    escapes = {severity: 0 for severity in sorted(FINDING_SEVERITIES)}
    for finding in findings:
        counts[finding.severity] += 1
        if finding.escaped_delivery:
            escapes[finding.severity] += 1
    return {
        "deliverable_version_id": version.id,
        "customer_review_minutes": round(total_seconds / 60, 2),
        "total_review_minutes": round(total_seconds / 60, 2),
        "costs": [
            {"currency": currency, "amount": str(amount.quantize(Decimal("0.01")))}
            for currency, amount in sorted(costs.items())
        ],
        "completed_review_sessions": completed,
        "senior_escalations": escalations,
        "finding_counts": counts,
        "escaped_finding_counts": escapes,
        "t3_t4_escape_count": sum(escapes[key] for key in ("t3", "t4")),
    }


async def _resolve_cost_rate(
    session: AsyncSession,
    *,
    workspace_id: str,
    role_name: str,
    on_date: date,
) -> ProductionRoleCostRateRow | None:
    return await session.scalar(
        select(ProductionRoleCostRateRow)
        .where(
            ProductionRoleCostRateRow.workspace_id == workspace_id,
            ProductionRoleCostRateRow.role_name == role_name,
            ProductionRoleCostRateRow.effective_from <= on_date,
            or_(
                ProductionRoleCostRateRow.effective_to.is_(None),
                ProductionRoleCostRateRow.effective_to >= on_date,
            ),
        )
        .order_by(ProductionRoleCostRateRow.effective_from.desc())
        .limit(1)
    )


def _elapsed_seconds(started_at: datetime | None, ended_at: datetime) -> int:
    if started_at is None:
        return 0
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=UTC)
    return max(0, int((ended_at - started_at).total_seconds()))


def _canonical_hash(value: dict[str, Any]) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _timestamp(value: datetime) -> float:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.timestamp()


async def produce_underwriting_deliverable(
    session: AsyncSession,
    *,
    deal: DealRow,
    run: DealUnderwritingRunRow,
    artifact: ArtifactRow,
    user_id: str,
    policy_evaluations: list[Any],
    professional_work_id: str | None = None,
) -> ProductionDeliverableVersionRow:
    """Bind a completed deterministic Analysis run to professional production."""
    if run.production_version_id:
        existing = await session.get(ProductionDeliverableVersionRow, run.production_version_id)
        if existing is not None:
            return existing
    deliverable = await create_deliverable(
        session,
        deal=deal,
        user_id=user_id,
        deliverable_type=f"{deal.deal_type}_analysis",
        title=f"{deal.name} — Analysis",
        scope={
            "underwriting_run_id": run.id,
            "deal_type": deal.deal_type,
            "work": "deterministic CRE analysis and model production",
        },
        exclusions=[],
        responsibility_boundary={
            "cyrenza": "produce, evidence, calculate, and evaluate the CRE analysis",
            "institution": "review assumptions and retain transaction authority",
        },
        acceptance_requirements=[
            "source_integrity",
            "cre_structure",
            "calculation_integrity",
            "policy_compliance",
            "professional_judgment",
        ],
        source_cutoff_at=run.completed_at,
        due_at=None,
        responsible_user_id=user_id,
        professional_work_id=professional_work_id,
    )
    policy_ids = [row.policy_version_id for row in policy_evaluations]
    version = await create_deliverable_version(
        session,
        deliverable=deliverable,
        user_id=user_id,
        artifact=artifact,
        output_context={
            "underwriting_run_id": run.id,
            "assumptions": run.assumptions,
            "metrics": run.metrics,
            "readiness": run.readiness,
        },
        policy_version_ids=policy_ids,
        production_metadata={
            "engine": deal.deal_type,
            "policy_evaluation_ids": [row.id for row in policy_evaluations],
        },
        change_summary="Initial deterministic Analysis production",
        produced_by="cyrenza",
    )
    deterministic_evaluations: list[tuple[str, str, str, dict[str, Any]]] = [
        (
            "source_integrity",
            "passed" if (run.readiness or {}).get("ready") else "requires_evidence",
            "The Analysis source snapshot and evidence-readiness checks were preserved.",
            {"source_count": len(run.source_snapshot or {})},
        ),
        (
            "cre_structure",
            "passed",
            "The Deal-specific CRE engine completed against governed Deal state.",
            {"deal_type": deal.deal_type},
        ),
        (
            "calculation_integrity",
            "passed",
            "The deterministic CRE engine completed and produced the live model.",
            {"underwriting_run_id": run.id, "model_artifact_id": artifact.id},
        ),
        (
            "policy_compliance",
            "passed" if all(row.status == "passed" for row in policy_evaluations) else "requires_exception_approval",
            (
                "All applicable Firm Policy evaluations passed."
                if all(row.status == "passed" for row in policy_evaluations)
                else "Firm Policy requires resolution or an approved exception."
            ),
            {"policy_evaluations": [{"evaluation_id": row.id, "status": row.status} for row in policy_evaluations]},
        ),
    ]
    for evaluation_type, status, summary, metrics in deterministic_evaluations:
        evaluation = await create_evaluation(
            session,
            version=version,
            evaluation_type=evaluation_type,
            evaluator_type=("policy_engine" if evaluation_type == "policy_compliance" else "deterministic"),
            evaluator_id=("firm-policy" if evaluation_type == "policy_compliance" else f"{deal.deal_type}-engine"),
            user_id=user_id,
        )
        await complete_evaluation(
            session,
            evaluation=evaluation,
            status=status,
            summary=summary,
            metrics=metrics,
        )
    run.production_deliverable_id = deliverable.id
    run.production_version_id = version.id
    run.policy_evaluation_ids = [row.id for row in policy_evaluations]
    await session.flush()
    return version


async def complete_underwriting_professional_judgment(
    session: AsyncSession,
    *,
    run: DealUnderwritingRunRow,
    user_id: str,
    approved: bool,
    note: str | None,
    policy_evaluations: list[Any],
) -> None:
    """Connect the existing Analysis review action to the production version."""
    if not run.production_version_id or not run.production_deliverable_id:
        return
    version = await session.get(ProductionDeliverableVersionRow, run.production_version_id)
    deliverable = await session.get(DealProductionDeliverableRow, run.production_deliverable_id)
    if version is None or deliverable is None:
        return
    policy_evaluation = await create_evaluation(
        session,
        version=version,
        evaluation_type="policy_compliance",
        evaluator_type="policy_engine",
        evaluator_id="firm-policy-review",
        user_id=user_id,
    )
    await complete_evaluation(
        session,
        evaluation=policy_evaluation,
        status=(
            "passed" if all(row.status == "passed" for row in policy_evaluations) else "requires_exception_approval"
        ),
        summary="Firm Policy was checked at professional Analysis review.",
        metrics={"policy_evaluations": [{"evaluation_id": row.id, "status": row.status} for row in policy_evaluations]},
    )
    evaluation = await create_evaluation(
        session,
        version=version,
        evaluation_type="professional_judgment",
        evaluator_type="human",
        evaluator_id=user_id,
        user_id=user_id,
    )
    await complete_evaluation(
        session,
        evaluation=evaluation,
        status="passed" if approved else "failed",
        summary=note
        or ("Professional Analysis review approved." if approved else "Professional Analysis review rejected."),
        metrics={"underwriting_run_id": run.id, "review_status": run.review_status},
    )
    version.status = "ready_for_acceptance" if approved else "returned"
    deliverable.status = "ready_for_acceptance" if approved else "returned"
    await session.flush()


async def produce_decision_deliverable(
    session: AsyncSession,
    *,
    deal: DealRow,
    package: DealDecisionPackageRow,
    underwriting_run: DealUnderwritingRunRow | None,
    decision_artifact: ArtifactRow,
    underwriting_memo_artifact: ArtifactRow | None,
    user_id: str,
    policy_evaluations: list[Any],
    professional_work_id: str | None = None,
) -> ProductionDeliverableVersionRow:
    """Bind a Decision package and both governed memos to production state."""
    if package.production_version_id:
        existing = await session.get(ProductionDeliverableVersionRow, package.production_version_id)
        if existing is not None:
            return existing
    if professional_work_id:
        work = await session.get(DealProfessionalWorkRow, professional_work_id)
        if work is None or work.tenant_id != deal.tenant_id or work.deal_id != deal.id:
            raise ValueError("Professional work does not belong to the active Deal")
    else:
        # Direct product API calls may open the assignment transactionally;
        # Assistant calls must provide an explicit professional_work_id.
        from cyrenza.cre.professional_work import create_professional_work

        work = await create_professional_work(
            session,
            deal=deal,
            user_id=user_id,
            assignment_type="decision_materials",
            subject_type="deal",
            title=f"{package.decision_gate_type.replace('_', ' ').title()} decision materials",
            purpose=(
                f"Prepare the governed evidence and professional outputs required for the "
                f"{package.decision_gate_type.replace('_', ' ')} Decision gate."
            ),
            expected_outputs=["decision_package", "decision_memo"],
            source_cutoff_at=package.submitted_at,
            owner_user_id=user_id,
        )
    deliverable = await create_deliverable(
        session,
        deal=deal,
        user_id=user_id,
        deliverable_type=f"{deal.deal_type}_decision_package",
        title=f"{deal.name} — Decision Package",
        scope={
            "decision_package_id": package.id,
            "underwriting_run_id": underwriting_run.id if underwriting_run else None,
            "supporting_deal_document_ids": package.supporting_deal_document_ids,
            "supporting_deliverable_ids": package.supporting_deliverable_ids,
            "recommendation": package.recommendation,
        },
        exclusions=[],
        responsibility_boundary={
            "cyrenza": "assemble the selected evidence, professional work, risks, and decision materials",
            "institution": "retain final investment, credit, and capital authority",
        },
        acceptance_requirements=[
            "source_integrity",
            "deliverable_consistency",
            "policy_compliance",
            "professional_judgment",
        ],
        source_cutoff_at=package.submitted_at,
        due_at=None,
        responsible_user_id=user_id,
        professional_work_id=work.id,
    )
    version = await create_deliverable_version(
        session,
        deliverable=deliverable,
        user_id=user_id,
        artifact=decision_artifact,
        output_context={
            "decision_package_id": package.id,
            "underwriting_run_id": underwriting_run.id if underwriting_run else None,
            "underwriting_memo_artifact_id": (
                underwriting_memo_artifact.id if underwriting_memo_artifact else None
            ),
            "recommendation": package.recommendation,
            "conditions": package.conditions,
        },
        policy_version_ids=[row.policy_version_id for row in policy_evaluations],
        production_metadata={
            "policy_evaluation_ids": [row.id for row in policy_evaluations],
            "decision_memo_artifact_id": decision_artifact.id,
            "underwriting_memo_artifact_id": (
                underwriting_memo_artifact.id if underwriting_memo_artifact else None
            ),
        },
        change_summary="Initial Decision package production",
        produced_by="cyrenza",
    )
    decision_evaluations: list[tuple[str, str, str, dict[str, Any]]] = [
        (
            "source_integrity",
            "passed",
            "The Decision package is pinned to its selected Analysis, professional work, and Deal evidence.",
            {
                "underwriting_run_id": underwriting_run.id if underwriting_run else None,
                "supporting_deal_document_ids": package.supporting_deal_document_ids,
                "supporting_deliverable_ids": package.supporting_deliverable_ids,
            },
        ),
        (
            "deliverable_consistency",
            "passed",
            (
                "The Decision memo and supporting Analysis memo were generated from the same package state."
                if underwriting_memo_artifact is not None
                else "The Decision memo was generated from the package's pinned supporting state."
            ),
            {
                "decision_memo_artifact_id": decision_artifact.id,
                "underwriting_memo_artifact_id": (
                    underwriting_memo_artifact.id if underwriting_memo_artifact else None
                ),
            },
        ),
        (
            "policy_compliance",
            "passed" if all(row.status == "passed" for row in policy_evaluations) else "requires_exception_approval",
            "Decision-phase Firm Policy was evaluated against the package.",
            {"policy_evaluations": [{"evaluation_id": row.id, "status": row.status} for row in policy_evaluations]},
        ),
    ]
    for evaluation_type, status, summary, metrics in decision_evaluations:
        evaluation = await create_evaluation(
            session,
            version=version,
            evaluation_type=evaluation_type,
            evaluator_type=("policy_engine" if evaluation_type == "policy_compliance" else "deterministic"),
            evaluator_id=("firm-policy" if evaluation_type == "policy_compliance" else "decision-package-engine"),
            user_id=user_id,
        )
        await complete_evaluation(
            session,
            evaluation=evaluation,
            status=status,
            summary=summary,
            metrics=metrics,
        )
    package.production_deliverable_id = deliverable.id
    package.production_version_id = version.id
    package.policy_evaluation_ids = [row.id for row in policy_evaluations]
    await session.flush()
    return version


async def accept_final_decision_deliverable(
    session: AsyncSession,
    *,
    package: DealDecisionPackageRow,
    user_id: str,
    role: str,
    rationale: str,
    policy_evaluations: list[Any],
) -> DeliverableAcceptanceRow | None:
    """Final institutional Decision accepts the exact produced package version."""
    if not package.production_version_id or not package.production_deliverable_id:
        return None
    version = await session.get(ProductionDeliverableVersionRow, package.production_version_id)
    deliverable = await session.get(DealProductionDeliverableRow, package.production_deliverable_id)
    if version is None or deliverable is None:
        return None
    package.policy_evaluation_ids = list(
        dict.fromkeys(
            [
                *(package.policy_evaluation_ids or []),
                *(row.id for row in policy_evaluations),
            ]
        )
    )
    policy_evaluation = await create_evaluation(
        session,
        version=version,
        evaluation_type="policy_compliance",
        evaluator_type="policy_engine",
        evaluator_id="firm-policy-final",
        user_id=user_id,
    )
    await complete_evaluation(
        session,
        evaluation=policy_evaluation,
        status=(
            "passed" if all(row.status == "passed" for row in policy_evaluations) else "requires_exception_approval"
        ),
        summary="Final Decision-phase Firm Policy evaluation completed.",
        metrics={"policy_evaluations": [{"evaluation_id": row.id, "status": row.status} for row in policy_evaluations]},
    )
    judgment = await create_evaluation(
        session,
        version=version,
        evaluation_type="professional_judgment",
        evaluator_type="human",
        evaluator_id=user_id,
        user_id=user_id,
    )
    await complete_evaluation(
        session,
        evaluation=judgment,
        status="passed",
        summary="The authorized institutional Decision was recorded.",
        metrics={"decision_package_id": package.id},
    )
    version.status = "ready_for_acceptance"
    deliverable.status = "ready_for_acceptance"
    result = await accept_deliverable_version(
        session,
        version=version,
        deliverable=deliverable,
        user_id=user_id,
        accepted_by_role=role,
        decision="accepted",
        note=rationale,
    )
    return result.acceptance
