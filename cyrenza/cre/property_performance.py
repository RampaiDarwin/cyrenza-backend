"""Persistent Property performance, covenant, and surveillance services."""

from __future__ import annotations

from datetime import UTC, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.cre.production import create_deliverable, create_deliverable_version
from cyrenza.cre.professional_work import link_property_to_deal
from cyrenza.cre.taxonomy import initial_deal_stage
from cyrenza.models import (
    DealRow,
    DealUnderwritingRunRow,
    ProfessionalWorkRow,
    ProfessionalWorkSubjectRow,
    PropertyCovenantDefinitionRow,
    PropertyCovenantResultRow,
    PropertyLifecycleDealLinkRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    PropertySurveillanceReviewRow,
)

OPERATORS = {"gt", "gte", "lt", "lte", "eq"}
SUPPORTED_TRIGGER_DEAL_TYPES = {"asset_review", "refinance", "workout"}
INCREASE_IS_ADVERSE = {
    "vacancy_rate",
    "operating_expenses",
    "opex",
    "capex",
    "debt_balance",
    "arrears",
    "delinquency",
}


class PropertyPerformanceConflictError(ValueError):
    pass


def utcnow() -> datetime:
    return datetime.now(UTC)


async def approve_performance_period(
    session: AsyncSession,
    *,
    period: PropertyPerformancePeriodRow,
    user_id: str,
) -> PropertyPerformancePeriodRow:
    if period.status != "draft":
        raise PropertyPerformanceConflictError("Only draft periods can be approved")
    if not period.actual_metrics:
        raise PropertyPerformanceConflictError("Actual Property metrics are required")
    if not period.source_links:
        raise PropertyPerformanceConflictError("Performance evidence links are required")
    period.status = "approved"
    period.approved_by_user_id = user_id
    period.approved_at = utcnow()
    await session.flush()
    return period


async def evaluate_property_covenants(
    session: AsyncSession,
    *,
    prop: PropertyRow,
    period: PropertyPerformancePeriodRow,
    user_id: str,
) -> list[PropertyCovenantResultRow]:
    definitions = list(
        (
            await session.scalars(
                select(PropertyCovenantDefinitionRow).where(
                    PropertyCovenantDefinitionRow.tenant_id == prop.tenant_id,
                    PropertyCovenantDefinitionRow.property_id == prop.id,
                    PropertyCovenantDefinitionRow.status == "active",
                    PropertyCovenantDefinitionRow.effective_from <= period.period_end,
                    or_(
                        PropertyCovenantDefinitionRow.effective_to.is_(None),
                        PropertyCovenantDefinitionRow.effective_to >= period.period_end,
                    ),
                )
            )
        ).all()
    )
    context = _performance_context(period)
    results = []
    for definition in definitions:
        existing = await session.scalar(
            select(PropertyCovenantResultRow).where(
                PropertyCovenantResultRow.performance_period_id == period.id,
                PropertyCovenantResultRow.covenant_definition_id == definition.id,
            )
        )
        actual = _decimal(_read_path(context, definition.metric_path))
        if actual is None:
            status = "requires_evidence"
            headroom = None
        else:
            passed = _compare(actual, definition.operator, definition.threshold)
            status = "passed" if passed else "breached"
            headroom = _headroom(actual, definition.operator, definition.threshold)
        details = {
            "metric_path": definition.metric_path,
            "covenant_name": definition.name,
            "covenant_type": definition.covenant_type,
            "unit": definition.unit,
            "cure_terms": definition.cure_terms,
            "source_links": definition.source_links,
        }
        if existing is None:
            existing = PropertyCovenantResultRow(
                tenant_id=prop.tenant_id,
                workspace_id=prop.workspace_id,
                property_id=prop.id,
                performance_period_id=period.id,
                covenant_definition_id=definition.id,
                created_by_user_id=user_id,
            )
            session.add(existing)
        existing.status = status
        existing.actual_value = actual
        existing.threshold = definition.threshold
        existing.operator = definition.operator
        existing.headroom = headroom
        existing.details = details
        existing.tested_at = utcnow()
        results.append(existing)
    await session.flush()
    return results


async def create_surveillance_review(
    session: AsyncSession,
    *,
    prop: PropertyRow,
    period: PropertyPerformancePeriodRow,
    baseline_deal: DealRow,
    baseline_run: DealUnderwritingRunRow,
    user_id: str,
    materiality_thresholds: dict[str, float],
) -> PropertySurveillanceReviewRow:
    if period.status != "approved":
        raise PropertyPerformanceConflictError("Approve the performance period first")
    if baseline_deal.property_id != prop.id or baseline_run.deal_id != baseline_deal.id:
        raise ValueError("Baseline Deal and analysis must belong to this Property")
    work = await session.get(ProfessionalWorkRow, period.professional_work_id)
    if (
        work is None
        or work.tenant_id != prop.tenant_id
        or work.workspace_id != prop.workspace_id
        or work.deal_context_id != baseline_deal.id
    ):
        raise PropertyPerformanceConflictError(
            "The performance period is not bound to professional work for the baseline Deal"
        )
    property_subject = await session.scalar(select(ProfessionalWorkSubjectRow.id).where(
        ProfessionalWorkSubjectRow.professional_work_id == work.id,
        ProfessionalWorkSubjectRow.subject_type == "property",
        ProfessionalWorkSubjectRow.property_id == prop.id,
    ))
    if property_subject is None:
        raise PropertyPerformanceConflictError(
            "The performance period Work does not concern this Property"
        )
    if baseline_run.status != "completed" or baseline_run.review_status != "approved":
        raise PropertyPerformanceConflictError("Surveillance requires an approved completed baseline analysis")
    existing = await session.scalar(
        select(PropertySurveillanceReviewRow).where(
            PropertySurveillanceReviewRow.performance_period_id == period.id,
            PropertySurveillanceReviewRow.baseline_underwriting_run_id == baseline_run.id,
        )
    )
    if existing is not None:
        raise PropertyPerformanceConflictError("This period has already been reviewed against the selected baseline")
    covenant_results = await evaluate_property_covenants(session, prop=prop, period=period, user_id=user_id)
    comparison, exceptions = compare_property_performance(
        actual=period.actual_metrics,
        underwriting=baseline_run.metrics or {},
        budget=period.budget_metrics,
        business_plan=period.business_plan_metrics,
        materiality_thresholds=materiality_thresholds,
    )
    breaches = [row for row in covenant_results if row.status == "breached"]
    missing_covenant_evidence = [row for row in covenant_results if row.status == "requires_evidence"]
    for row in breaches:
        exceptions.append(
            {
                "type": "covenant_breach",
                "severity": "critical",
                "covenant_result_id": row.id,
                "message": f"{row.details.get('covenant_name')} is breached.",
                "actual": _number(row.actual_value),
                "threshold": _number(row.threshold),
            }
        )
    for row in missing_covenant_evidence:
        exceptions.append(
            {
                "type": "missing_covenant_evidence",
                "severity": "high",
                "covenant_result_id": row.id,
                "message": f"{row.details.get('covenant_name')} could not be tested.",
            }
        )
    requires_reunderwriting = bool(
        breaches or missing_covenant_evidence or any(item["severity"] in {"high", "critical"} for item in exceptions)
    )
    recommended = "workout" if breaches else "asset_review" if requires_reunderwriting else None
    source_cutoff = datetime.combine(period.period_end, time.max, tzinfo=UTC)
    deliverable = await create_deliverable(
        session,
        deal=baseline_deal,
        user_id=user_id,
        deliverable_type="property_surveillance_review",
        title=f"{prop.name} — {period.period_end.isoformat()} Surveillance",
        scope={
            "property_id": prop.id,
            "performance_period_id": period.id,
            "baseline_deal_id": baseline_deal.id,
            "baseline_underwriting_run_id": baseline_run.id,
        },
        exclusions=[],
        responsibility_boundary={
            "cyrenza": "reconcile supplied Property performance against the approved baseline",
            "institution": "retain asset-management, credit, and capital authority",
        },
        acceptance_requirements=[
            "source_integrity",
            "calculation_integrity",
            "professional_judgment",
        ],
        source_cutoff_at=source_cutoff,
        due_at=None,
        responsible_user_id=user_id,
        professional_work_id=work.id,
    )
    version = await create_deliverable_version(
        session,
        deliverable=deliverable,
        user_id=user_id,
        artifact=None,
        output_context={
            "performance_period_id": period.id,
            "comparison": comparison,
            "exceptions": exceptions,
            "covenant_result_ids": [row.id for row in covenant_results],
        },
        policy_version_ids=[],
        production_metadata={
            "source_links": period.source_links,
            "materiality_thresholds": materiality_thresholds,
        },
        change_summary="Initial surveillance production",
        produced_by="cyrenza",
    )
    review = PropertySurveillanceReviewRow(
        tenant_id=prop.tenant_id,
        workspace_id=prop.workspace_id,
        property_id=prop.id,
        professional_work_id=period.professional_work_id,
        performance_period_id=period.id,
        baseline_deal_id=baseline_deal.id,
        baseline_underwriting_run_id=baseline_run.id,
        status="requires_attention" if requires_reunderwriting else "ready_for_review",
        comparison=comparison,
        exceptions=exceptions,
        covenant_result_ids=[row.id for row in covenant_results],
        requires_reunderwriting=requires_reunderwriting,
        recommended_deal_type=recommended,
        production_deliverable_id=deliverable.id,
        production_version_id=version.id,
        created_by_user_id=user_id,
    )
    session.add(review)
    await session.flush()
    return review


async def create_lifecycle_deal(
    session: AsyncSession,
    *,
    review: PropertySurveillanceReviewRow,
    prop: PropertyRow,
    baseline_deal: DealRow,
    user_id: str,
    deal_type: str,
    reason: str,
) -> DealRow:
    if deal_type not in SUPPORTED_TRIGGER_DEAL_TYPES:
        raise ValueError("Surveillance may open only asset_review, refinance, or workout Deals")
    if review.triggered_deal_id:
        existing = await session.get(DealRow, review.triggered_deal_id)
        if existing is not None:
            return existing
    if not review.requires_reunderwriting:
        raise PropertyPerformanceConflictError("This surveillance review does not require a lifecycle Deal")
    performance_period = await session.get(PropertyPerformancePeriodRow, review.performance_period_id)
    if performance_period is None:
        raise PropertyPerformanceConflictError("The surveillance performance period no longer exists")
    label = deal_type.replace("_", " ").title()
    deal = DealRow(
        tenant_id=prop.tenant_id,
        workspace_id=prop.workspace_id,
        property_id=prop.id,
        name=f"{prop.name} — {label}",
        deal_type=deal_type,
        stage=initial_deal_stage(deal_type),
        status="active",
        currency=prop.currency,
        as_of_date=performance_period.period_end,
        metadata_={
            "lifecycle_origin": {
                "baseline_deal_id": baseline_deal.id,
                "surveillance_review_id": review.id,
                "reason": reason,
            }
        },
        assigned_user_id=user_id,
        created_by_user_id=user_id,
    )
    session.add(deal)
    await session.flush()
    await link_property_to_deal(
        session,
        deal=deal,
        property_row=prop,
        user_id=user_id,
        role="primary",
        is_primary=True,
    )
    session.add(
        PropertyLifecycleDealLinkRow(
            tenant_id=prop.tenant_id,
            workspace_id=prop.workspace_id,
            property_id=prop.id,
            from_deal_id=baseline_deal.id,
            to_deal_id=deal.id,
            surveillance_review_id=review.id,
            link_type=f"surveillance_to_{deal_type}",
            reason=reason,
            created_by_user_id=user_id,
        )
    )
    review.triggered_deal_id = deal.id
    review.recommended_deal_type = deal_type
    await session.flush()
    return deal


def compare_property_performance(
    *,
    actual: dict[str, Any],
    underwriting: dict[str, Any],
    budget: dict[str, Any],
    business_plan: dict[str, Any],
    materiality_thresholds: dict[str, float],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    comparisons: dict[str, Any] = {}
    exceptions: list[dict[str, Any]] = []
    for metric, actual_raw in actual.items():
        actual_value = _decimal(actual_raw)
        if actual_value is None:
            continue
        baselines = {
            "underwriting": _decimal(underwriting.get(metric)),
            "budget": _decimal(budget.get(metric)),
            "business_plan": _decimal(business_plan.get(metric)),
        }
        metric_comparison: dict[str, Any] = {"actual": _number(actual_value)}
        threshold = Decimal(str(materiality_thresholds.get(metric, 0.10)))
        for baseline_name, baseline_value in baselines.items():
            if baseline_value is None:
                continue
            variance = actual_value - baseline_value
            variance_pct = variance / abs(baseline_value) if baseline_value != 0 else None
            adverse = variance > 0 if metric in INCREASE_IS_ADVERSE else variance < 0
            material_magnitude = bool(
                variance_pct is not None and abs(variance_pct) >= threshold
            )
            material = bool(adverse and material_magnitude)
            metric_comparison[baseline_name] = {
                "value": _number(baseline_value),
                "variance": _number(variance),
                "variance_pct": _number(variance_pct),
                "adverse": adverse,
                "direction": (
                    "neutral"
                    if variance == 0
                    else "adverse" if adverse else "favorable"
                ),
                "threshold": _number(threshold),
                "material_magnitude": material_magnitude,
                "material": material,
            }
            if material and variance_pct is not None:
                severity = "critical" if abs(variance_pct) >= threshold * 2 else "high"
                exceptions.append(
                    {
                        "type": "material_performance_variance",
                        "severity": severity,
                        "metric": metric,
                        "baseline": baseline_name,
                        "actual": _number(actual_value),
                        "expected": _number(baseline_value),
                        "variance": _number(variance),
                        "variance_pct": _number(variance_pct),
                        "threshold": _number(threshold),
                    }
                )
        comparisons[metric] = metric_comparison
    return {
        "metrics": comparisons,
        "material_exception_count": len(exceptions),
    }, exceptions


def _performance_context(period: PropertyPerformancePeriodRow) -> dict[str, Any]:
    return {
        "actual_metrics": period.actual_metrics,
        "budget_metrics": period.budget_metrics,
        "business_plan_metrics": period.business_plan_metrics,
        "operating_statement": period.operating_statement,
        "rent_roll_summary": period.rent_roll_summary,
        "debt_snapshot": period.debt_snapshot,
        "valuation_snapshot": period.valuation_snapshot,
        "capex_snapshot": period.capex_snapshot,
    }


def _read_path(value: dict[str, Any], path: str) -> Any:
    current: Any = value
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def _compare(actual: Decimal, operator: str, threshold: Decimal) -> bool:
    if operator not in OPERATORS:
        raise ValueError("Unsupported covenant operator")
    return {
        "gt": actual > threshold,
        "gte": actual >= threshold,
        "lt": actual < threshold,
        "lte": actual <= threshold,
        "eq": actual == threshold,
    }[operator]


def _headroom(actual: Decimal, operator: str, threshold: Decimal) -> Decimal:
    return actual - threshold if operator in {"gt", "gte", "eq"} else threshold - actual


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _number(value: Any) -> float | None:
    decimal = _decimal(value)
    return float(decimal) if decimal is not None else None
