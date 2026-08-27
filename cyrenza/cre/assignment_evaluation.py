"""Evaluate completed professional assignments, not isolated tool invocations."""

from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import select

from cyrenza.cre.professional_work import list_work_components
from cyrenza.models import (
    DealDiligenceIssueRow,
    DealDocumentInterpretationRunRow,
    DealProductionDeliverableRow,
    DealProductionExceptionRow,
    DealProfessionalWorkRow,
    DealTabularReviewRow,
    DealUnderwritingRunRow,
    DealValuationRunRow,
    DeliverableAcceptanceRow,
    DeliverableEvaluationRow,
    EvaluationFindingRow,
    HumanReviewSessionRow,
    ProductionDeliverableVersionRow,
)


async def evaluate_professional_assignment(
    session,
    *,
    work: DealProfessionalWorkRow,
) -> dict[str, Any]:
    """Evaluate whether one bounded assignment was actually completed safely."""

    components = await list_work_components(session, work=work)
    component_types = Counter(row.component_type for row in components)
    findings: list[dict[str, Any]] = []
    source_complete = True
    authority_complete = True
    quality_complete = True
    outputs: list[dict[str, Any]] = []
    accepted_deliverables = 0
    first_pass_deliverables = 0
    intervention_measurements: list[int] = []
    review_seconds = 0

    for component in components:
        if component.document_interpretation_run_id:
            run = await session.get(
                DealDocumentInterpretationRunRow,
                component.document_interpretation_run_id,
            )
            acceptable = bool(
                run
                and run.status == "completed"
                and run.outcome in {"interpreted", "interpreted_with_exceptions"}
            )
            if not acceptable:
                quality_complete = False
                findings.append({
                    "code": "document_interpretation_incomplete",
                    "component_id": component.document_interpretation_run_id,
                    "outcome": run.outcome if run else None,
                })
            open_material = []
            if run is not None:
                open_material = list((await session.scalars(
                    select(DealProductionExceptionRow).where(
                        DealProductionExceptionRow.deal_document_id
                        == run.deal_document_id,
                        DealProductionExceptionRow.status == "open",
                        DealProductionExceptionRow.severity.in_(["high", "critical"]),
                    )
                )).all())
            if open_material:
                quality_complete = False
                findings.append({
                    "code": "material_document_exceptions_open",
                    "component_id": component.document_interpretation_run_id,
                    "count": len(open_material),
                })
            source_complete = source_complete and bool(
                run and (run.metrics or {}).get("structure")
            )
            outputs.append({
                "component_type": "document_interpretation_run",
                "component_id": component.document_interpretation_run_id,
                "status": run.status if run else "missing",
                "outcome": run.outcome if run else None,
                "admitted_count": (
                    (run.metrics or {}).get("admitted_count") if run else None
                ),
            })
        elif component.analysis_run_id:
            run = await session.get(DealUnderwritingRunRow, component.analysis_run_id)
            valid = bool(
                run
                and run.status == "completed"
                and run.review_status == "approved"
            )
            if not valid:
                authority_complete = False
                findings.append({
                    "code": "analysis_not_professionally_approved",
                    "component_id": component.analysis_run_id,
                })
            if run is None or not run.source_snapshot:
                source_complete = False
            outputs.append({
                "component_type": "analysis_run",
                "component_id": component.analysis_run_id,
                "status": run.status if run else "missing",
                "review_status": run.review_status if run else None,
            })
        elif component.valuation_run_id:
            run = await session.get(DealValuationRunRow, component.valuation_run_id)
            valid = bool(
                run
                and run.status == "completed"
                and run.review_status == "approved"
            )
            if not valid:
                authority_complete = False
                findings.append({
                    "code": "valuation_not_professionally_approved",
                    "component_id": component.valuation_run_id,
                })
            if run is None or not run.source_snapshot:
                source_complete = False
            outputs.append({
                "component_type": "valuation_run",
                "component_id": component.valuation_run_id,
                "status": run.status if run else "missing",
                "review_status": run.review_status if run else None,
            })
        elif component.tabular_review_id:
            review = await session.get(
                DealTabularReviewRow, component.tabular_review_id,
            )
            if review is None:
                quality_complete = False
                findings.append({
                    "code": "tabular_review_missing",
                    "component_id": component.tabular_review_id,
                })
            outputs.append({
                "component_type": "tabular_review",
                "component_id": component.tabular_review_id,
                "status": review.status if review else "missing",
            })
        elif component.diligence_issue_id:
            issue = await session.get(
                DealDiligenceIssueRow, component.diligence_issue_id,
            )
            if (
                issue is not None
                and issue.severity in {"high", "critical"}
                and issue.status not in {"resolved", "dismissed", "accepted_risk"}
            ):
                quality_complete = False
                findings.append({
                    "code": "material_diligence_open",
                    "component_id": issue.id,
                    "severity": issue.severity,
                })
            outputs.append({
                "component_type": "diligence_issue",
                "component_id": component.diligence_issue_id,
                "status": issue.status if issue else "missing",
            })
        elif component.deliverable_id:
            result = await _evaluate_deliverable(
                session, deliverable_id=component.deliverable_id,
            )
            outputs.append(result["output"])
            findings.extend(result["findings"])
            source_complete = source_complete and result["source_complete"]
            authority_complete = authority_complete and result["authority_complete"]
            quality_complete = quality_complete and result["quality_complete"]
            accepted_deliverables += int(result["accepted"])
            first_pass_deliverables += int(result["first_pass"])
            review_seconds += int(result["review_seconds"])
            if result["manual_interventions"] is not None:
                intervention_measurements.append(int(result["manual_interventions"]))

    expected_outputs_complete, missing_expected = _expected_output_gate(
        work.expected_outputs or [], component_types, outputs,
    )
    if missing_expected:
        findings.append({
            "code": "expected_outputs_missing",
            "expected_outputs": missing_expected,
        })
    gates = {
        "work_completed": work.status == "completed",
        "has_native_components": bool(components),
        "expected_outputs_complete": expected_outputs_complete,
        "source_integrity": source_complete,
        "professional_authority": authority_complete,
        "quality": quality_complete,
    }
    successful = all(gates.values())
    return {
        "professional_work_id": work.id,
        "deal_id": work.deal_id,
        "assignment_type": work.assignment_type,
        "title": work.title,
        "status": work.status,
        "successful": successful,
        "gates": gates,
        "component_counts": dict(sorted(component_types.items())),
        "expected_outputs": work.expected_outputs or [],
        "outputs": outputs,
        "findings": findings,
        "measurements": {
            "accepted_deliverables": accepted_deliverables,
            "first_pass_accepted_deliverables": first_pass_deliverables,
            "review_minutes": round(review_seconds / 60, 2),
            "manual_intervention_measurements": intervention_measurements,
            "zero_intervention": bool(
                intervention_measurements
                and all(value == 0 for value in intervention_measurements)
            ),
        },
    }


async def assignment_completion_report(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    deal_id: str | None = None,
    assignment_type: str | None = None,
) -> dict[str, Any]:
    query = select(DealProfessionalWorkRow).where(
        DealProfessionalWorkRow.tenant_id == tenant_id,
        DealProfessionalWorkRow.workspace_id == workspace_id,
    )
    if deal_id:
        query = query.where(DealProfessionalWorkRow.deal_id == deal_id)
    if assignment_type:
        query = query.where(
            DealProfessionalWorkRow.assignment_type == assignment_type
        )
    works = list((await session.scalars(
        query.order_by(DealProfessionalWorkRow.created_at)
    )).all())
    evaluations = [
        await evaluate_professional_assignment(session, work=work)
        for work in works
    ]
    completed = [item for item in evaluations if item["gates"]["work_completed"]]
    successful = [item for item in evaluations if item["successful"]]
    measured = [
        item for item in successful
        if item["measurements"]["manual_intervention_measurements"]
    ]
    return {
        "claim_boundary": (
            "Success means the bounded assignment, its native components, "
            "evidence, quality gates and reserved professional authority all completed. "
            "A valid tool call or generated file alone does not count."
        ),
        "filters": {
            "deal_id": deal_id,
            "assignment_type": assignment_type,
        },
        "sample": {
            "assignments": len(evaluations),
            "completed_assignments": len(completed),
            "successful_assignments": len(successful),
            "measured_successful_assignments": len(measured),
        },
        "rates": {
            "successful_assignment_rate": _ratio(len(successful), len(evaluations)),
            "success_given_completed_rate": _ratio(len(successful), len(completed)),
            "zero_intervention_success_rate": _ratio(
                sum(item["measurements"]["zero_intervention"] for item in measured),
                len(measured),
            ),
        },
        "assignments": evaluations,
    }


async def _evaluate_deliverable(session, *, deliverable_id: str) -> dict[str, Any]:
    deliverable = await session.get(DealProductionDeliverableRow, deliverable_id)
    if deliverable is None:
        return {
            "output": {
                "component_type": "deliverable",
                "component_id": deliverable_id,
                "status": "missing",
            },
            "findings": [{"code": "deliverable_missing", "component_id": deliverable_id}],
            "source_complete": False,
            "authority_complete": False,
            "quality_complete": False,
            "accepted": False,
            "first_pass": False,
            "review_seconds": 0,
            "manual_interventions": None,
        }
    versions = list((await session.scalars(select(
        ProductionDeliverableVersionRow,
    ).where(
        ProductionDeliverableVersionRow.deliverable_id == deliverable.id,
    ).order_by(ProductionDeliverableVersionRow.version.desc()))).all())
    latest = versions[0] if versions else None
    if latest is None:
        return {
            "output": {
                "component_type": "deliverable",
                "component_id": deliverable.id,
                "status": deliverable.status,
            },
            "findings": [{"code": "deliverable_has_no_version", "component_id": deliverable.id}],
            "source_complete": False,
            "authority_complete": False,
            "quality_complete": False,
            "accepted": False,
            "first_pass": False,
            "review_seconds": 0,
            "manual_interventions": None,
        }
    acceptances = list((await session.scalars(select(
        DeliverableAcceptanceRow,
    ).where(
        DeliverableAcceptanceRow.deliverable_version_id.in_([row.id for row in versions]),
    ).order_by(DeliverableAcceptanceRow.decided_at))).all())
    latest_acceptance = acceptances[-1] if acceptances else None
    accepted = bool(
        latest_acceptance
        and latest_acceptance.deliverable_version_id == latest.id
        and latest_acceptance.decision in {"accepted", "accepted_with_exceptions"}
    )
    evaluations = list((await session.scalars(select(
        DeliverableEvaluationRow,
    ).where(
        DeliverableEvaluationRow.deliverable_version_id == latest.id,
    ))).all())
    latest_by_type: dict[str, DeliverableEvaluationRow] = {}
    for evaluation in sorted(evaluations, key=lambda row: row.created_at):
        latest_by_type[evaluation.evaluation_type] = evaluation
    required = set(deliverable.acceptance_requirements or [])
    missing_eval = sorted(required - set(latest_by_type))
    failed_eval = sorted(
        key for key, row in latest_by_type.items()
        if key in required and row.status != "passed"
    )
    finding_rows = list((await session.scalars(select(EvaluationFindingRow).where(
        EvaluationFindingRow.deliverable_version_id == latest.id,
    ))).all())
    escaped = [
        row for row in finding_rows
        if row.escaped_delivery and row.severity in {"t3", "t4"}
    ]
    open_material = [
        row for row in finding_rows
        if row.severity in {"t3", "t4"}
        and row.status not in {"resolved", "accepted_exception"}
    ]
    reviews = list((await session.scalars(select(HumanReviewSessionRow).where(
        HumanReviewSessionRow.deliverable_version_id == latest.id,
    ))).all())
    findings: list[dict[str, Any]] = []
    if missing_eval:
        findings.append({"code": "required_evaluations_missing", "types": missing_eval})
    if failed_eval:
        findings.append({"code": "required_evaluations_not_passed", "types": failed_eval})
    if escaped:
        findings.append({"code": "t3_t4_findings_escaped", "count": len(escaped)})
    if open_material:
        findings.append({"code": "material_findings_open", "count": len(open_material)})
    if not accepted:
        findings.append({"code": "deliverable_not_accepted", "component_id": deliverable.id})
    return {
        "output": {
            "component_type": "deliverable",
            "component_id": deliverable.id,
            "deliverable_type": deliverable.deliverable_type,
            "status": deliverable.status,
            "latest_version_id": latest.id,
            "latest_version": latest.version,
            "latest_version_status": latest.status,
            "accepted": accepted,
        },
        "findings": findings,
        "source_complete": bool(latest.source_snapshot),
        "authority_complete": accepted,
        "quality_complete": not missing_eval and not failed_eval and not escaped and not open_material,
        "accepted": accepted,
        "first_pass": bool(accepted and latest.version == 1 and len(acceptances) == 1),
        "review_seconds": sum(row.active_seconds for row in reviews),
        "manual_interventions": latest.manual_production_intervention_count,
    }


def _expected_output_gate(expected, component_types, outputs):
    missing: list[str] = []
    deliverable_types = {
        str(item.get("deliverable_type") or "")
        for item in outputs
        if item.get("component_type") == "deliverable"
    }
    for item in expected:
        key = str(item)
        lower = key.lower()
        if any(token in lower for token in ("document", "interpret", "evidence extraction")):
            present = bool(component_types["document_interpretation_run"])
        elif "tabular" in lower or "review" in lower and "analysis" not in lower:
            present = bool(component_types["tabular_review"])
        elif "valuation" in lower:
            present = bool(component_types["valuation_run"])
        elif any(token in lower for token in ("analysis", "underwriting", "model")):
            present = bool(component_types["analysis_run"] or component_types["deliverable"])
        elif any(token in lower for token in ("memo", "package", "report", "deliverable", "workbook")):
            present = bool(component_types["deliverable"])
        else:
            present = key in deliverable_types or bool(component_types["deliverable"])
        if not present:
            missing.append(key)
    return not missing, missing


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


__all__ = [
    "assignment_completion_report", "evaluate_professional_assignment",
]
