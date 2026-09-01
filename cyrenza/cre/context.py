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
    DealProductionExceptionRow,
    DealPropertyLinkRow,
    DealRow,
    DealUnderwritingRunRow,
    DealVarianceRow,
    FirmIntelligenceRecordRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkRow,
    PropertyCovenantResultRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    PropertySurveillanceReviewRow,
    RentRollEntryRow,
    TabularTableRow,
    TenantRow,
    WorkspaceRow,
)


class DealContextNotFoundError(LookupError):
    pass


async def build_active_context_manifest(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    deal_id: str | None,
    user_id: str,
    professional_context=None,
) -> dict:
    """Return the small, visible context stack for one Assistant turn."""
    firm = await session.get(TenantRow, tenant_id)
    workspace = await session.get(WorkspaceRow, workspace_id)
    manifest: dict = {
        "firm": {
            "firm_id": tenant_id,
            "name": firm.name if firm is not None else None,
        },
        "workspace": {
            "workspace_id": workspace_id,
            "name": (
                workspace.name
                if workspace is not None and workspace.tenant_id == tenant_id
                else None
            ),
        },
        "deal": None,
        "professional_work": None,
        "surface": None,
        "selection": None,
    }
    if not deal_id:
        return manifest
    deal = await session.get(DealRow, deal_id)
    if (
        deal is None
        or deal.tenant_id != tenant_id
        or deal.workspace_id != workspace_id
    ):
        return manifest
    from cyrenza.security.walls import excluded_entity_ids_for_user

    excluded = await excluded_entity_ids_for_user(
        user_id=user_id,
        tenant_id=tenant_id,
        entity_type="deal",
        db=session,
    )
    if deal.id in excluded:
        return manifest
    manifest["deal"] = {
        "deal_id": deal.id,
        "name": deal.name,
        "deal_type": deal.deal_type,
    }
    if professional_context is None:
        return manifest
    context = (
        professional_context.model_dump(mode="json")
        if hasattr(professional_context, "model_dump")
        else dict(professional_context)
    )
    from cyrenza.cre.professional_work import resolve_deal_work_projection

    work = await resolve_deal_work_projection(
        session,
        deal=deal,
        professional_work_id=str(context.get("professional_work_id") or ""),
    )
    if (
        work is None
        or work.tenant_id != tenant_id
        or work.deal_context_id != deal.id
    ):
        return manifest
    manifest["professional_work"] = {
        "professional_work_id": work.id,
        "title": work.title,
        "assignment_type": work.assignment_type,
        "status": work.status,
    }
    manifest["surface"] = {
        "name": context.get("surface"),
        "component_id": context.get("component_id"),
    }
    selection = context.get("selection")
    if selection:
        manifest["selection"] = {
            "kind": selection.get("kind"),
            "count": len(selection.get("ids") or []),
        }
    return manifest


async def build_deal_context(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    deal_id: str,
    user_id: str | None = None,
    tenant_role: str = "user",
    professional_context=None,
) -> str:
    """Return a bounded, authoritative deal snapshot for the system prompt."""
    deal = await session.get(DealRow, deal_id)
    if (
        deal is None
        or deal.tenant_id != tenant_id
        or deal.workspace_id != workspace_id
    ):
        raise DealContextNotFoundError(deal_id)
    if user_id:
        from cyrenza.security.walls import excluded_entity_ids_for_user

        excluded = await excluded_entity_ids_for_user(
            user_id=user_id,
            tenant_id=tenant_id,
            entity_type="deal",
            db=session,
        )
        if deal.id in excluded:
            raise DealContextNotFoundError(deal_id)

    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal.property_id else None
    )
    property_links = list((await session.scalars(
        select(DealPropertyLinkRow)
        .where(
            DealPropertyLinkRow.tenant_id == tenant_id,
            DealPropertyLinkRow.deal_id == deal_id,
        )
        .order_by(DealPropertyLinkRow.position)
    )).all())
    linked_properties = {
        row.id: row
        for row in list((await session.scalars(
            select(PropertyRow).where(
                PropertyRow.id.in_([link.property_id for link in property_links]),
                PropertyRow.tenant_id == tenant_id,
            )
        )).all())
    } if property_links else {}
    professional_work = list((await session.scalars(
        select(ProfessionalWorkRow)
        .where(
            ProfessionalWorkRow.tenant_id == tenant_id,
            ProfessionalWorkRow.workspace_id == workspace_id,
            ProfessionalWorkRow.deal_context_id == deal_id,
            ProfessionalWorkRow.status != "cancelled",
        )
        .order_by(ProfessionalWorkRow.updated_at.desc())
        .limit(50)
    )).all())
    work_components = list((await session.scalars(
        select(ProfessionalWorkComponentRow).where(
            ProfessionalWorkComponentRow.professional_work_id.in_(
                [row.id for row in professional_work],
            )
        )
    )).all()) if professional_work else []
    components_by_work: dict[str, list[dict]] = {
        row.id: [] for row in professional_work
    }
    for component in work_components:
        component_id = (
            component.tabular_id
            or component.analysis_run_id
            or component.valuation_run_id
            or component.diligence_issue_id
            or component.deliverable_id
            or component.work_output_id
            or component.document_interpretation_run_id
            or component.work_document_interpretation_run_id
        )
        if component_id:
            components_by_work[component.professional_work_id].append({
                "component_type": component.component_type,
                "component_id": component_id,
                "role": component.role,
            })

    selected_context = None
    if professional_context is not None:
        selected_context = (
            professional_context.model_dump(mode="json")
            if hasattr(professional_context, "model_dump")
            else dict(professional_context)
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
    production_exceptions = list((await session.scalars(
        select(DealProductionExceptionRow)
        .where(
            DealProductionExceptionRow.tenant_id == tenant_id,
            DealProductionExceptionRow.deal_id == deal_id,
            DealProductionExceptionRow.status == "open",
        )
        .order_by(DealProductionExceptionRow.updated_at.desc())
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
    tabular_tables = list((await session.scalars(
        select(TabularTableRow)
        .where(
            TabularTableRow.tenant_id == tenant_id,
            TabularTableRow.deal_id == deal_id,
            TabularTableRow.status != "archived",
        )
        .order_by(TabularTableRow.updated_at.desc())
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
        "property_group": {
            "subject_scope": (
                "no_property" if not property_links and property_row is None
                else "single_property"
                if len(property_links) <= 1
                else "multi_property"
            ),
            "properties": [
                {
                    "property_id": linked_properties[link.property_id].id,
                    "name": linked_properties[link.property_id].name,
                    "asset_class": linked_properties[link.property_id].asset_class,
                    "role": link.role,
                    "is_primary": link.is_primary,
                }
                for link in property_links
                if link.property_id in linked_properties
            ] or ([{
                "property_id": property_row.id,
                "name": property_row.name,
                "asset_class": property_row.asset_class,
                "role": "primary",
                "is_primary": True,
            }] if property_row else []),
        },
        "jurisdiction": resolve_jurisdiction_pack(
            property_row.country_code if property_row else None,
        ).to_dict(),
        "documents": {
            "count": len(documents),
            "by_kind": document_counts,
            "pending_extraction": sum(
                row.extraction_status not in {
                    "completed", "complete", "extracted", "system_validated",
                }
                for row in documents
            ),
            "awaiting_review": sum(
                row.review_status == "unreviewed" for row in documents
            ),
            "items": [
                {
                    "document_id": row.id,
                    "document_kind": row.document_kind,
                    "extraction_status": row.extraction_status,
                    "review_status": row.review_status,
                    "interpretation": dict(row.metadata_ or {}).get(
                        "document_interpretation"
                    ),
                }
                for row in documents
            ],
        },
        "tables": table_counts,
        "tabular_tables": [
            {
                "tabular_id": row.id,
                "title": row.title,
                "table_kind": row.table_kind,
                "native_structure_name": row.native_structure_name,
                "status": row.status,
                "version": row.version,
            }
            for row in tabular_tables
        ],
        "professional_work": [
            {
                "professional_work_id": row.id,
                "assignment_type": row.assignment_type,
                "title": row.title,
                "purpose": row.purpose,
                "status": row.status,
                "owner_user_id": row.owner_user_id,
                "reviewer_user_id": row.reviewer_user_id,
                "attention_reason": row.attention_reason,
                "next_action": row.next_action,
                "components": components_by_work[row.id],
            }
            for row in professional_work
        ],
        "current_professional_context": selected_context,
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
        "open_production_exceptions": [
            {
                "id": row.id,
                "deal_document_id": row.deal_document_id,
                "table_name": row.table_name,
                "category": row.category,
                "route": row.route,
                "severity": row.severity,
                "title": row.title,
                "detail": row.detail,
            }
            for row in production_exceptions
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
                "surveillance_review_id": latest_surveillance.id,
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
