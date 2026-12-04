"""Governed promotion of observed firm experience into draft Firm Standards."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.cre.firm_policy import validate_rule_definition
from cyrenza.models import (
    DealDecisionPackageRow,
    DealInvestmentDecisionRow,
    DealRow,
    DealUnderwritingPrecedentRow,
    FirmIntelligenceRecordRow,
    FirmPolicyRuleRow,
    FirmPolicySetRow,
    FirmPolicyVersionRow,
    FirmStandardCandidateRow,
    ProductionLearningEventRow,
    ProfessionalWorkRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    PropertySurveillanceReviewRow,
)

CANDIDATE_SOURCE_TYPES = {
    "deal_precedent",
    "underwriting_precedent",
    "outcome",
    "production_learning",
}
CANDIDATE_STATUSES = {
    "proposed",
    "approved",
    "rejected",
    "promoted",
    "withdrawn",
}
PROMOTABLE_RULE_TYPES = {
    "required_evidence",
    "threshold",
    "required_scenario",
    "prohibited_condition",
    "escalation_trigger",
    "required_approval",
}


class StandardCandidateConflictError(ValueError):
    """A candidate cannot make the requested governed transition."""


async def create_standard_candidate(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    source_type: str,
    source_object_id: str,
    title: str,
    rationale: str,
    proposed_scope: dict[str, Any],
    proposed_rule: dict[str, Any],
) -> FirmStandardCandidateRow:
    if source_type not in CANDIDATE_SOURCE_TYPES:
        raise ValueError(f"Unsupported Standard candidate source: {source_type}")
    _validate_proposed_rule(proposed_rule)
    source_snapshot, deal_id = await _capture_source_snapshot(
        session,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        source_type=source_type,
        source_object_id=source_object_id,
    )
    row = FirmStandardCandidateRow(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        deal_id=deal_id,
        source_type=source_type,
        source_object_id=source_object_id,
        source_snapshot=source_snapshot,
        title=title,
        rationale=rationale,
        proposed_scope=proposed_scope,
        proposed_rule=proposed_rule,
        status="proposed",
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def decide_standard_candidate(
    session: AsyncSession,
    *,
    candidate: FirmStandardCandidateRow,
    user_id: str,
    decision: str,
    note: str,
) -> FirmStandardCandidateRow:
    if candidate.status != "proposed":
        raise StandardCandidateConflictError(
            "Only a proposed Standard candidate can be reviewed",
        )
    if decision not in {"approved", "rejected"}:
        raise ValueError("Candidate decision must be approved or rejected")
    candidate.status = decision
    candidate.reviewed_by_user_id = user_id
    candidate.review_note = note
    candidate.reviewed_at = datetime.now(UTC)
    await session.flush()
    return candidate


async def promote_standard_candidate(
    session: AsyncSession,
    *,
    candidate: FirmStandardCandidateRow,
    policy_set: FirmPolicySetRow,
    user_id: str,
    change_summary: str,
) -> tuple[FirmPolicyVersionRow, FirmPolicyRuleRow]:
    if candidate.status != "approved":
        raise StandardCandidateConflictError(
            "Only an approved candidate can become a draft Firm Standard version",
        )
    if (
        policy_set.tenant_id != candidate.tenant_id
        or policy_set.status != "active"
    ):
        raise StandardCandidateConflictError(
            "The target Firm Standard must be active in the candidate's firm",
        )
    latest_active = await session.scalar(
        select(FirmPolicyVersionRow)
        .where(
            FirmPolicyVersionRow.policy_set_id == policy_set.id,
            FirmPolicyVersionRow.status == "active",
        )
        .order_by(FirmPolicyVersionRow.version.desc())
        .limit(1)
    )
    proposed_scope = _normalized_scope(candidate.proposed_scope or {})
    if latest_active:
        active_scope = _normalized_scope(latest_active.scope or {})
        if proposed_scope and proposed_scope != active_scope:
            raise StandardCandidateConflictError(
                "Candidate scope must match the target Standard; use a separate Standard for a different scope",
            )
        version_scope = dict(latest_active.scope or {})
        source_rules = list((await session.scalars(
            select(FirmPolicyRuleRow)
            .where(FirmPolicyRuleRow.policy_version_id == latest_active.id)
            .order_by(FirmPolicyRuleRow.position, FirmPolicyRuleRow.rule_code)
        )).all())
    else:
        if not proposed_scope:
            raise StandardCandidateConflictError(
                "A candidate for a new Standard requires an explicit scope",
            )
        version_scope = dict(candidate.proposed_scope or {})
        source_rules = []
    proposed_code = str(candidate.proposed_rule["rule_code"])
    if any(rule.rule_code == proposed_code for rule in source_rules):
        raise StandardCandidateConflictError(
            "The target Standard already contains this rule code",
        )
    next_version = int(await session.scalar(select(
        func.max(FirmPolicyVersionRow.version),
    ).where(FirmPolicyVersionRow.policy_set_id == policy_set.id)) or 0) + 1
    version = FirmPolicyVersionRow(
        tenant_id=candidate.tenant_id,
        workspace_id=policy_set.workspace_id,
        policy_set_id=policy_set.id,
        version=next_version,
        status="draft",
        scope=version_scope,
        change_summary=change_summary,
        created_by_user_id=user_id,
    )
    session.add(version)
    await session.flush()
    for source_rule in source_rules:
        session.add(FirmPolicyRuleRow(
            tenant_id=candidate.tenant_id,
            workspace_id=policy_set.workspace_id,
            policy_version_id=version.id,
            rule_code=source_rule.rule_code,
            category=source_rule.category,
            rule_type=source_rule.rule_type,
            severity=source_rule.severity,
            title=source_rule.title,
            description=source_rule.description,
            definition=dict(source_rule.definition or {}),
            failure_message=source_rule.failure_message,
            exception_permitted=source_rule.exception_permitted,
            required_approval_role=source_rule.required_approval_role,
            position=source_rule.position,
        ))
    rule_payload = dict(candidate.proposed_rule or {})
    rule = FirmPolicyRuleRow(
        tenant_id=candidate.tenant_id,
        workspace_id=policy_set.workspace_id,
        policy_version_id=version.id,
        rule_code=str(rule_payload["rule_code"]),
        category=str(rule_payload["category"]),
        rule_type=str(rule_payload["rule_type"]),
        severity=str(rule_payload["severity"]),
        title=str(rule_payload["title"]),
        description=str(rule_payload["description"]),
        definition=dict(rule_payload["definition"]),
        failure_message=str(rule_payload["failure_message"]),
        exception_permitted=bool(rule_payload.get("exception_permitted")),
        required_approval_role=rule_payload.get("required_approval_role"),
        position=int(rule_payload.get("position") or len(source_rules)),
    )
    session.add(rule)
    await session.flush()
    candidate.status = "promoted"
    candidate.promoted_policy_set_id = policy_set.id
    candidate.promoted_policy_version_id = version.id
    candidate.promoted_policy_rule_id = rule.id
    candidate.promoted_by_user_id = user_id
    candidate.promoted_at = datetime.now(UTC)
    await session.flush()
    return version, rule


async def _capture_source_snapshot(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    source_type: str,
    source_object_id: str,
) -> tuple[dict[str, Any], str | None]:
    if source_type == "underwriting_precedent":
        row = await session.get(DealUnderwritingPrecedentRow, source_object_id)
        if row is None or row.tenant_id != tenant_id or row.workspace_id != workspace_id:
            raise LookupError("Underwriting precedent not found")
        return {
            "precedent_id": row.id,
            "deal_id": row.deal_id,
            "deal_name": row.deal_name,
            "deal_type": row.deal_type,
            "asset_class": row.asset_class,
            "location": {
                "city": row.city,
                "region": row.region,
                "country_code": row.country_code,
            },
            "decision": row.decision,
            "recommendation": row.recommendation,
            "assumptions": row.assumptions or {},
            "base_metrics": row.base_metrics or {},
            "conditions": row.conditions or [],
            "decided_at": row.decided_at.isoformat(),
        }, row.deal_id
    if source_type == "deal_precedent":
        decision = await session.get(DealInvestmentDecisionRow, source_object_id)
        if (
            decision is not None
            and decision.tenant_id == tenant_id
            and decision.workspace_id == workspace_id
        ):
            deal = await session.get(DealRow, decision.deal_id)
            package = await session.get(
                DealDecisionPackageRow, decision.decision_package_id,
            )
            if deal is None or package is None:
                raise LookupError("Deal precedent source state is incomplete")
            property_row = (
                await session.get(PropertyRow, deal.property_id)
                if deal.property_id else None
            )
            return {
                "precedent_id": decision.id,
                "deal_id": deal.id,
                "deal_name": deal.name,
                "deal_type": deal.deal_type,
                "property_id": property_row.id if property_row else None,
                "property_name": property_row.name if property_row else None,
                "asset_class": property_row.asset_class if property_row else None,
                "decision": decision.decision,
                "decision_gate_type": decision.decision_gate_type,
                "rationale": decision.rationale,
                "conditions": decision.conditions or [],
                "decision_package_id": package.id,
                "recommendation": package.recommendation,
                "supporting_deal_document_ids": (
                    package.supporting_deal_document_ids or []
                ),
                "supporting_deliverable_ids": (
                    package.supporting_deliverable_ids or []
                ),
                "decided_at": decision.decided_at.isoformat(),
            }, deal.id
        precedent_row = await session.get(FirmIntelligenceRecordRow, source_object_id)
        if (
            precedent_row is None
            or precedent_row.tenant_id != tenant_id
            or precedent_row.workspace_id != workspace_id
            or precedent_row.record_type not in {"decision", "risk", "relationship"}
        ):
            raise LookupError("Deal precedent record not found")
        return {
            "record_id": precedent_row.id,
            "deal_id": precedent_row.deal_id,
            "record_type": precedent_row.record_type,
            "title": precedent_row.title,
            "summary": precedent_row.summary,
            "content": precedent_row.content or {},
            "source_links": precedent_row.source_links or {},
            "effective_at": (
                precedent_row.effective_at.isoformat()
                if precedent_row.effective_at else None
            ),
        }, precedent_row.deal_id
    if source_type == "outcome":
        period = await session.get(PropertyPerformancePeriodRow, source_object_id)
        if (
            period is not None
            and period.tenant_id == tenant_id
            and period.workspace_id == workspace_id
            and period.status == "approved"
        ):
            work = await session.get(ProfessionalWorkRow, period.professional_work_id)
            deal = (
                await session.get(DealRow, work.deal_context_id)
                if work and work.deal_context_id else None
            )
            property_row = await session.get(PropertyRow, period.property_id)
            if work is None or deal is None or property_row is None:
                raise LookupError("Performance Learning source state is incomplete")
            review = await session.scalar(
                select(PropertySurveillanceReviewRow).where(
                    PropertySurveillanceReviewRow.performance_period_id
                    == period.id,
                ).order_by(PropertySurveillanceReviewRow.created_at.desc()).limit(1),
            )
            return {
                "performance_id": period.id,
                "deal_id": deal.id,
                "deal_name": deal.name,
                "deal_type": deal.deal_type,
                "property_id": property_row.id,
                "property_name": property_row.name,
                "asset_class": property_row.asset_class,
                "professional_work_id": work.id,
                "measurement_period": {
                    "start": period.period_start.isoformat(),
                    "end": period.period_end.isoformat(),
                    "type": period.period_type,
                },
                "actual_metrics": period.actual_metrics or {},
                "source_links": period.source_links or {},
                "surveillance_review_id": review.id if review else None,
                "comparison": review.comparison or {} if review else {},
                "exceptions": review.exceptions or [] if review else [],
            }, deal.id
        outcome_row = await session.get(FirmIntelligenceRecordRow, source_object_id)
        if (
            outcome_row is None
            or outcome_row.tenant_id != tenant_id
            or outcome_row.workspace_id != workspace_id
            or outcome_row.record_type != "outcome"
        ):
            raise LookupError("Outcome record not found")
        return {
            "record_id": outcome_row.id,
            "deal_id": outcome_row.deal_id,
            "title": outcome_row.title,
            "summary": outcome_row.summary,
            "content": outcome_row.content or {},
            "source_links": outcome_row.source_links or {},
            "effective_at": (
                outcome_row.effective_at.isoformat() if outcome_row.effective_at else None
            ),
        }, outcome_row.deal_id
    learning_row = await session.get(ProductionLearningEventRow, source_object_id)
    if (
        learning_row is None
        or learning_row.tenant_id != tenant_id
        or learning_row.workspace_id != workspace_id
    ):
        raise LookupError("Production learning event not found")
    return {
        "learning_event_id": learning_row.id,
        "deal_id": learning_row.deal_id,
        "property_id": learning_row.property_id,
        "event_type": learning_row.event_type,
        "source_object_type": learning_row.source_object_type,
        "source_object_id": learning_row.source_object_id,
        "payload": learning_row.payload or {},
        "source_links": learning_row.source_links or {},
        "created_at": learning_row.created_at.isoformat(),
    }, learning_row.deal_id


def _validate_proposed_rule(rule: dict[str, Any]) -> None:
    required = {
        "rule_code",
        "category",
        "rule_type",
        "severity",
        "title",
        "description",
        "definition",
        "failure_message",
    }
    missing = required - set(rule)
    if missing:
        raise ValueError(f"Proposed rule is missing: {', '.join(sorted(missing))}")
    rule_type = str(rule["rule_type"])
    if rule_type not in PROMOTABLE_RULE_TYPES:
        raise ValueError(
            "Decision-authority rules must be authored directly; they cannot be promoted from observed Deal experience",
        )
    if str(rule["severity"]) not in {"information", "warning", "blocking"}:
        raise ValueError("Unsupported proposed rule severity")
    validate_rule_definition(rule_type, dict(rule["definition"]))
    if rule.get("exception_permitted") and not rule.get("required_approval_role"):
        raise ValueError("Exception-permitted rules require an approval role")


def _normalized_scope(scope: dict[str, Any]) -> tuple[tuple[str, Any], ...]:
    normalized: list[tuple[str, Any]] = []
    for key, value in sorted(scope.items()):
        if isinstance(value, list):
            normalized.append((key, tuple(sorted(str(item) for item in value))))
        else:
            normalized.append((key, value))
    return tuple(normalized)


__all__ = [
    "CANDIDATE_SOURCE_TYPES",
    "CANDIDATE_STATUSES",
    "PROMOTABLE_RULE_TYPES",
    "StandardCandidateConflictError",
    "create_standard_candidate",
    "decide_standard_candidate",
    "promote_standard_candidate",
]
