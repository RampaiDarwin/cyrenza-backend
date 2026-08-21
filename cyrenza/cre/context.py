"""Compact deal context for Cyrenza conversations."""
from __future__ import annotations

import json

from sqlalchemy import func, select

from cyrenza.cre.jurisdictions import resolve_jurisdiction_pack
from cyrenza.models import (
    DealDecisionPackageRow,
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealInvestmentDecisionRow,
    DealPolicyEvaluationRow,
    DealProductionDeliverableRow,
    DealRow,
    DealTabularReviewRow,
    DealUnderwritingRunRow,
    DealVarianceRow,
    FirmIntelligenceRecordRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    PropertyCovenantResultRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    PropertySurveillanceReviewRow,
    RentRollEntryRow,
)


class DealContextNotFoundError(LookupError):
    pass


async def build_deal_context(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    deal_id: str,
    user_id: str | None = None,
    tenant_role: str = "user",
) -> str:
    """Return a bounded, authoritative deal snapshot for the system prompt."""
    deal = await session.get(DealRow, deal_id)
    if (
        deal is None
        or deal.tenant_id != tenant_id
        or deal.workspace_id != workspace_id
    ):
        raise DealContextNotFoundError(deal_id)

    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal.property_id else None
    )
    documents = list((await session.scalars(
        select(DealDocumentRow)
        .where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id == deal_id,
        )
        .order_by(DealDocumentRow.updated_at.desc())
        .limit(100)
    )).all())
    open_variances = list((await session.scalars(
        select(DealVarianceRow)
        .where(
            DealVarianceRow.tenant_id == tenant_id,
            DealVarianceRow.deal_id == deal_id,
            DealVarianceRow.status == "open",
        )
        .order_by(DealVarianceRow.materiality, DealVarianceRow.updated_at.desc())
        .limit(30)
    )).all())
    diligence_issues = list((await session.scalars(
        select(DealDiligenceIssueRow)
        .where(
            DealDiligenceIssueRow.tenant_id == tenant_id,
            DealDiligenceIssueRow.deal_id == deal_id,
            DealDiligenceIssueRow.status.in_({"open", "in_review"}),
        )
        .order_by(DealDiligenceIssueRow.updated_at.desc())
        .limit(30)
    )).all())
    latest_underwriting = await session.scalar(
        select(DealUnderwritingRunRow)
        .where(
            DealUnderwritingRunRow.tenant_id == tenant_id,
            DealUnderwritingRunRow.deal_id == deal_id,
        )
        .order_by(DealUnderwritingRunRow.created_at.desc())
        .limit(1)
    )
    latest_package = await session.scalar(
        select(DealDecisionPackageRow)
        .where(
            DealDecisionPackageRow.tenant_id == tenant_id,
            DealDecisionPackageRow.deal_id == deal_id,
        )
        .order_by(DealDecisionPackageRow.created_at.desc())
        .limit(1)
    )
    latest_decision = await session.scalar(
        select(DealInvestmentDecisionRow)
        .where(
            DealInvestmentDecisionRow.tenant_id == tenant_id,
            DealInvestmentDecisionRow.deal_id == deal_id,
        )
        .order_by(DealInvestmentDecisionRow.decided_at.desc())
        .limit(1)
    )
    tabular_reviews = list((await session.scalars(
        select(DealTabularReviewRow)
        .where(
            DealTabularReviewRow.tenant_id == tenant_id,
            DealTabularReviewRow.deal_id == deal_id,
            DealTabularReviewRow.status != "archived",
        )
        .order_by(DealTabularReviewRow.updated_at.desc())
        .limit(20)
    )).all())
    policy_evaluations = list((await session.scalars(
        select(DealPolicyEvaluationRow)
        .where(
            DealPolicyEvaluationRow.tenant_id == tenant_id,
            DealPolicyEvaluationRow.deal_id == deal_id,
        )
        .order_by(DealPolicyEvaluationRow.evaluated_at.desc())
        .limit(20)
    )).all())
    production_deliverables = list((await session.scalars(
        select(DealProductionDeliverableRow)
        .where(
            DealProductionDeliverableRow.tenant_id == tenant_id,
            DealProductionDeliverableRow.deal_id == deal_id,
        )
        .order_by(DealProductionDeliverableRow.updated_at.desc())
        .limit(20)
    )).all())
    firm_records = list((await session.scalars(
        select(FirmIntelligenceRecordRow)
        .where(
            FirmIntelligenceRecordRow.tenant_id == tenant_id,
            FirmIntelligenceRecordRow.deal_id == deal_id,
        )
        .order_by(FirmIntelligenceRecordRow.effective_at.desc().nullslast())
        .limit(10)
    )).all())

    latest_performance = None
    latest_surveillance = None
    covenant_results: list[PropertyCovenantResultRow] = []
    if property_row is not None:
        latest_performance = await session.scalar(
            select(PropertyPerformancePeriodRow)
            .where(
                PropertyPerformancePeriodRow.tenant_id == tenant_id,
                PropertyPerformancePeriodRow.property_id == property_row.id,
            )
            .order_by(PropertyPerformancePeriodRow.period_end.desc())
            .limit(1)
        )
        latest_surveillance = await session.scalar(
            select(PropertySurveillanceReviewRow)
            .where(
                PropertySurveillanceReviewRow.tenant_id == tenant_id,
                PropertySurveillanceReviewRow.property_id == property_row.id,
            )
            .order_by(PropertySurveillanceReviewRow.created_at.desc())
            .limit(1)
        )
        covenant_results = list((await session.scalars(
            select(PropertyCovenantResultRow)
            .where(
                PropertyCovenantResultRow.tenant_id == tenant_id,
                PropertyCovenantResultRow.property_id == property_row.id,
            )
            .order_by(PropertyCovenantResultRow.tested_at.desc())
            .limit(10)
        )).all())

    authority = None
    if user_id:
        try:
            from cyrenza.tools.authorization import (
                ROLE_CAPABILITIES,
                resolve_actor_workspace_role,
            )

            workspace_role = await resolve_actor_workspace_role(
                session,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                user_id=user_id,
                tenant_role=tenant_role,
            )
            authority = {
                "workspace_role": workspace_role,
                "capabilities": sorted(ROLE_CAPABILITIES[workspace_role]),
            }
        except PermissionError:
            authority = {"workspace_role": "none", "capabilities": []}

    table_counts = {}
    for name, model in (
        ("rent_roll", RentRollEntryRow),
        ("operating_statement", OperatingStatementLineRow),
        ("leases", LeaseRecordRow),
    ):
        table_counts[name] = int(await session.scalar(
            select(func.count(model.id)).where(
                model.tenant_id == tenant_id,
                model.deal_id == deal_id,
            )
        ) or 0)

    document_counts: dict[str, int] = {}
    for document in documents:
        document_counts[document.document_kind] = (
            document_counts.get(document.document_kind, 0) + 1
        )

    payload = {
        "deal": {
            "id": deal.id,
            "name": deal.name,
            "code": deal.deal_code,
            "type": deal.deal_type,
            "stage": deal.stage,
            "status": deal.status,
            "currency": deal.currency,
            "target_price": _json_value(deal.target_price),
            "as_of_date": _json_value(deal.as_of_date),
            "target_close_date": _json_value(deal.target_close_date),
        },
        "property": (
            {
                "id": property_row.id,
                "name": property_row.name,
                "asset_class": property_row.asset_class,
                "city": property_row.city,
                "region": property_row.region,
                "country_code": property_row.country_code,
                "gross_leasable_area": _json_value(
                    property_row.gross_leasable_area,
                ),
                "area_unit": property_row.area_unit,
            }
            if property_row else None
        ),
        "jurisdiction": resolve_jurisdiction_pack(
            property_row.country_code if property_row else None,
        ).to_dict(),
        "documents": {
            "count": len(documents),
            "by_kind": document_counts,
            "pending_extraction": sum(
                row.extraction_status not in {"completed", "complete"}
                for row in documents
            ),
            "awaiting_review": sum(
                row.review_status == "unreviewed" for row in documents
            ),
        },
        "tables": table_counts,
        "tabular_reviews": [
            {
                "review_id": row.id,
                "title": row.title,
                "review_type": row.review_type,
                "native_table_name": row.native_table_name,
                "status": row.status,
                "version": row.version,
            }
            for row in tabular_reviews
        ],
        "open_reconciliation_variances": [
            {
                "id": row.id,
                "category": row.category,
                "key": row.canonical_key,
                "materiality": row.materiality,
                "left": row.left_value,
                "right": row.right_value,
                "financial_impact": _json_value(row.financial_impact),
            }
            for row in open_variances
        ],
        "open_diligence_issues": [
            {
                "id": row.id,
                "title": row.title,
                "category": row.category,
                "severity": row.severity,
                "status": row.status,
                "impact": row.impact,
                "recommendation": row.recommendation,
                "owner_user_id": row.owner_user_id,
                "due_date": _json_value(row.due_date),
            }
            for row in diligence_issues
        ],
        "underwriting": (
            {
                "run_id": latest_underwriting.id,
                "status": latest_underwriting.status,
                "readiness": latest_underwriting.readiness,
                "metrics": latest_underwriting.metrics,
                "warnings": latest_underwriting.warnings,
            }
            if latest_underwriting else None
        ),
        "decision_package": (
            {
                "package_id": latest_package.id,
                "status": latest_package.status,
                "recommendation": latest_package.recommendation,
                "conditions": latest_package.conditions,
            }
            if latest_package else None
        ),
        "final_decision": (
            {
                "decision_id": latest_decision.id,
                "decision": latest_decision.decision,
                "rationale": latest_decision.rationale,
                "conditions": latest_decision.conditions,
                "decided_at": _json_value(latest_decision.decided_at),
            }
            if latest_decision else None
        ),
        "firm_policy": {
            "latest_evaluations": [
                {
                    "evaluation_id": row.id,
                    "policy_version_id": row.policy_version_id,
                    "status": row.status,
                    "underwriting_run_id": row.underwriting_run_id,
                    "decision_package_id": row.decision_package_id,
                }
                for row in policy_evaluations
            ],
            "blocking_count": sum(
                row.status != "passed" for row in policy_evaluations
            ),
        },
        "professional_production": [
            {
                "deliverable_id": row.id,
                "type": row.deliverable_type,
                "title": row.title,
                "status": row.status,
                "responsible_user_id": row.responsible_user_id,
            }
            for row in production_deliverables
        ],
        "property_performance": (
            {
                "performance_period_id": latest_performance.id,
                "period_start": _json_value(latest_performance.period_start),
                "period_end": _json_value(latest_performance.period_end),
                "status": latest_performance.status,
                "actual_metrics": latest_performance.actual_metrics,
                "budget_metrics": latest_performance.budget_metrics,
            }
            if latest_performance else None
        ),
        "covenants": [
            {
                "result_id": row.id,
                "status": row.status,
                "actual_value": _json_value(row.actual_value),
                "threshold": _json_value(row.threshold),
                "operator": row.operator,
                "headroom": _json_value(row.headroom),
            }
            for row in covenant_results
        ],
        "surveillance": (
            {
                "review_id": latest_surveillance.id,
                "status": latest_surveillance.status,
                "requires_reunderwriting": latest_surveillance.requires_reunderwriting,
                "recommended_deal_type": latest_surveillance.recommended_deal_type,
                "triggered_deal_id": latest_surveillance.triggered_deal_id,
            }
            if latest_surveillance else None
        ),
        "firm_intelligence": [
            {
                "record_id": row.id,
                "record_type": row.record_type,
                "title": row.title,
                "summary": row.summary,
                "effective_at": _json_value(row.effective_at),
            }
            for row in firm_records
        ],
        "current_user_authority": authority,
    }
    return (
        "## ACTIVE DEAL\n"
        "This is authoritative application state. Use it for this turn, "
        "and use CRE tools before claiming any value not shown here.\n"
        f"{json.dumps(payload, default=str, separators=(',', ':'))}"
    )


def _json_value(value):
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)
