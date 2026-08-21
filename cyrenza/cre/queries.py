"""Typed query helpers for CRE property, deal and evidence records."""
from __future__ import annotations

from sqlalchemy import case, func, or_, select, update

from cyrenza.cre.review_schemas import review_schema
from cyrenza.cre.taxonomy import DEAL_ANALYSIS_TITLES, DEAL_DECISION_LABELS
from cyrenza.models import (
    DealDecisionPackageRow,
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealInvestmentDecisionRow,
    DealProductionDeliverableRow,
    DealReviewTableRow,
    DealRow,
    DealTabularReviewRow,
    DealUnderwritingRunRow,
    DealVarianceRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    PropertyRow,
    RentRollEntryRow,
    VaultFileRow,
)


async def fetch_properties(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    status: str | None,
    asset_class: str | None,
    limit: int,
) -> list[PropertyRow]:
    stmt = select(PropertyRow).where(
        PropertyRow.tenant_id == tenant_id,
        PropertyRow.workspace_id == workspace_id,
    )
    if status:
        stmt = stmt.where(PropertyRow.status == status)
    if asset_class:
        stmt = stmt.where(PropertyRow.asset_class == asset_class)
    return list((await session.scalars(
        stmt.order_by(PropertyRow.updated_at.desc()).limit(limit)
    )).all())


async def fetch_deal_list(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    stage: str | None,
    status: str | None,
    property_id: str | None,
    deal_type: str | None,
    asset_class: str | None,
    owner_user_id: str | None,
    q: str | None,
    attention_only: bool,
    critical_from,
    critical_to,
    sort: str,
    order: str,
    offset: int,
    limit: int,
) -> tuple[int, list[tuple[DealRow, PropertyRow | None]]]:
    """Return a paginated, server-filtered Deal index foundation."""
    stmt = select(DealRow, PropertyRow).outerjoin(
        PropertyRow,
        PropertyRow.id == DealRow.property_id,
    ).where(
        DealRow.tenant_id == tenant_id,
        DealRow.workspace_id == workspace_id,
    )
    if stage:
        stmt = stmt.where(DealRow.stage == stage)
    if status:
        stmt = stmt.where(DealRow.status == status)
    if property_id:
        stmt = stmt.where(DealRow.property_id == property_id)
    if deal_type:
        stmt = stmt.where(DealRow.deal_type == deal_type)
    if asset_class:
        stmt = stmt.where(PropertyRow.asset_class == asset_class)
    if owner_user_id:
        stmt = stmt.where(DealRow.assigned_user_id == owner_user_id)
    if critical_from:
        stmt = stmt.where(DealRow.target_close_date >= critical_from)
    if critical_to:
        stmt = stmt.where(DealRow.target_close_date <= critical_to)
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(
            DealRow.name.ilike(search),
            DealRow.deal_code.ilike(search),
            PropertyRow.name.ilike(search),
            PropertyRow.city.ilike(search),
            PropertyRow.region.ilike(search),
        ))
    if attention_only:
        material_variances = (
            select(func.count(DealVarianceRow.id))
            .where(
                DealVarianceRow.tenant_id == tenant_id,
                DealVarianceRow.deal_id == DealRow.id,
                DealVarianceRow.status == "open",
                DealVarianceRow.materiality == "material",
            )
            .correlate(DealRow)
            .scalar_subquery()
        )
        blocking_issues = (
            select(func.count(DealDiligenceIssueRow.id))
            .where(
                DealDiligenceIssueRow.tenant_id == tenant_id,
                DealDiligenceIssueRow.deal_id == DealRow.id,
                DealDiligenceIssueRow.status.in_({"open", "in_review"}),
                DealDiligenceIssueRow.severity.in_({"critical", "high"}),
            )
            .correlate(DealRow)
            .scalar_subquery()
        )
        pending_documents = (
            select(func.count(DealDocumentRow.id))
            .where(
                DealDocumentRow.tenant_id == tenant_id,
                DealDocumentRow.deal_id == DealRow.id,
                or_(
                    DealDocumentRow.extraction_status.notin_({
                        "extracted", "not_applicable",
                    }),
                    DealDocumentRow.review_status.notin_({
                        "approved", "corrected",
                    }),
                ),
            )
            .correlate(DealRow)
            .scalar_subquery()
        )
        stmt = stmt.where(
            material_variances + blocking_issues + pending_documents > 0,
        )

    total = int(await session.scalar(
        select(func.count()).select_from(stmt.order_by(None).subquery()),
    ) or 0)
    sort_column = {
        "name": DealRow.name,
        "critical_date": DealRow.target_close_date,
        "target_price": DealRow.target_price,
        "latest_activity": DealRow.updated_at,
    }[sort]
    direction = sort_column.asc() if order == "asc" else sort_column.desc()
    if sort in {"critical_date", "target_price"}:
        direction = direction.nulls_last()
    rows = list((await session.execute(
        stmt.order_by(direction, DealRow.id).offset(offset).limit(limit),
    )).all())
    return total, rows


async def deal_list_signals(
    session,
    *,
    tenant_id: str,
    deal_ids: list[str],
) -> dict[str, dict]:
    """Batch the small set of CRE signals shown on the Deals index."""
    if not deal_ids:
        return {}
    signals = {
        deal_id: {
            "open_material_variance_count": 0,
            "open_diligence_issue_count": 0,
            "open_blocking_issue_count": 0,
            "documents_needing_attention_count": 0,
            "next_diligence_due_date": None,
            "latest_child_activity_at": None,
        }
        for deal_id in deal_ids
    }
    variance_rows = (await session.execute(
        select(
            DealVarianceRow.deal_id,
            func.sum(case((
                (
                    (DealVarianceRow.status == "open")
                    & (DealVarianceRow.materiality == "material")
                ),
                1,
            ), else_=0)),
            func.max(DealVarianceRow.updated_at),
        ).where(
            DealVarianceRow.tenant_id == tenant_id,
            DealVarianceRow.deal_id.in_(deal_ids),
        ).group_by(DealVarianceRow.deal_id),
    )).all()
    for deal_id, count, latest_at in variance_rows:
        signals[deal_id]["open_material_variance_count"] = int(count or 0)
        signals[deal_id]["latest_child_activity_at"] = latest_at

    issue_rows = (await session.execute(
        select(
            DealDiligenceIssueRow.deal_id,
            func.sum(case((
                DealDiligenceIssueRow.status.in_({"open", "in_review"}),
                1,
            ), else_=0)),
            func.sum(case(
                (
                    DealDiligenceIssueRow.status.in_({"open", "in_review"})
                    & DealDiligenceIssueRow.severity.in_({"critical", "high"}),
                    1,
                ),
                else_=0,
            )),
            func.min(case((
                DealDiligenceIssueRow.status.in_({"open", "in_review"}),
                DealDiligenceIssueRow.due_date,
            ))),
            func.max(DealDiligenceIssueRow.updated_at),
        ).where(
            DealDiligenceIssueRow.tenant_id == tenant_id,
            DealDiligenceIssueRow.deal_id.in_(deal_ids),
        ).group_by(DealDiligenceIssueRow.deal_id),
    )).all()
    for deal_id, count, blocking, due_date, latest_at in issue_rows:
        signal = signals[deal_id]
        signal["open_diligence_issue_count"] = int(count)
        signal["open_blocking_issue_count"] = int(blocking or 0)
        signal["next_diligence_due_date"] = due_date
        signal["latest_child_activity_at"] = _latest_datetime(
            signal["latest_child_activity_at"], latest_at,
        )

    document_rows = (await session.execute(
        select(
            DealDocumentRow.deal_id,
            func.sum(case((
                or_(
                    DealDocumentRow.extraction_status.notin_({
                        "extracted", "not_applicable",
                    }),
                    DealDocumentRow.review_status.notin_({
                        "approved", "corrected",
                    }),
                ),
                1,
            ), else_=0)),
            func.max(DealDocumentRow.updated_at),
        ).where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id.in_(deal_ids),
        ).group_by(DealDocumentRow.deal_id),
    )).all()
    for deal_id, count, latest_at in document_rows:
        signal = signals[deal_id]
        signal["documents_needing_attention_count"] = int(count)
        signal["latest_child_activity_at"] = _latest_datetime(
            signal["latest_child_activity_at"], latest_at,
        )
    for model, activity_column in (
        (DealUnderwritingRunRow, DealUnderwritingRunRow.created_at),
        (DealDecisionPackageRow, DealDecisionPackageRow.created_at),
        (DealInvestmentDecisionRow, DealInvestmentDecisionRow.decided_at),
    ):
        activity_rows = (await session.execute(
            select(model.deal_id, func.max(activity_column)).where(
                model.tenant_id == tenant_id,
                model.deal_id.in_(deal_ids),
            ).group_by(model.deal_id),
        )).all()
        for deal_id, latest_at in activity_rows:
            signal = signals[deal_id]
            signal["latest_child_activity_at"] = _latest_datetime(
                signal["latest_child_activity_at"], latest_at,
            )
    return signals


def _latest_datetime(left, right):
    if left is None:
        return right
    if right is None:
        return left
    return max(left, right)


async def property_code_exists(
    session, *, tenant_id: str, workspace_id: str, property_code: str,
) -> bool:
    row_id = await session.scalar(
        select(PropertyRow.id).where(
            PropertyRow.tenant_id == tenant_id,
            PropertyRow.workspace_id == workspace_id,
            PropertyRow.property_code == property_code,
        )
    )
    return row_id is not None


async def deal_code_exists(
    session, *, tenant_id: str, workspace_id: str, deal_code: str,
) -> bool:
    row_id = await session.scalar(
        select(DealRow.id).where(
            DealRow.tenant_id == tenant_id,
            DealRow.workspace_id == workspace_id,
            DealRow.deal_code == deal_code,
        )
    )
    return row_id is not None


async def deal_transaction_summary(
    session, *, tenant_id: str, deal_id: str,
) -> dict:
    """Return the authoritative review and decision position for one Deal."""
    document_rows = list((await session.scalars(
        select(DealDocumentRow).where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id == deal_id,
        )
    )).all())
    deal = await session.get(DealRow, deal_id)
    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal and deal.property_id else None
    )
    schema = review_schema(
        property_row.asset_class if property_row else None,
        deal.deal_type if deal else "acquisition",
    )
    table_review = {}
    for name, model in (
        ("rent_roll", RentRollEntryRow),
        ("operating_statement", OperatingStatementLineRow),
        ("leases", LeaseRecordRow),
    ):
        status_counts = dict((await session.execute(
            select(model.review_status, func.count(model.id))
            .where(model.tenant_id == tenant_id, model.deal_id == deal_id)
            .group_by(model.review_status)
        )).all())
        total = sum(status_counts.values())
        reviewed = (
            status_counts.get("approved", 0)
            + status_counts.get("corrected", 0)
        )
        table_review[name] = {
            "total": total,
            "reviewed": reviewed,
            "pending": total - reviewed,
            "rejected": status_counts.get("rejected", 0),
        }
    native_status_rows = (await session.execute(
        select(
            DealReviewTableRow.table_name,
            DealReviewTableRow.review_status,
            func.count(DealReviewTableRow.id),
        )
        .where(
            DealReviewTableRow.tenant_id == tenant_id,
            DealReviewTableRow.deal_id == deal_id,
        )
        .group_by(
            DealReviewTableRow.table_name,
            DealReviewTableRow.review_status,
        )
    )).all()
    native_status_counts: dict[str, dict[str, int]] = {}
    for table_name, review_status, count in native_status_rows:
        native_status_counts.setdefault(table_name, {})[review_status] = count
    for table_name, status_counts in native_status_counts.items():
        total = sum(status_counts.values())
        reviewed = (
            status_counts.get("approved", 0)
            + status_counts.get("corrected", 0)
        )
        table_review[table_name] = {
            "total": total,
            "reviewed": reviewed,
            "pending": total - reviewed,
            "rejected": status_counts.get("rejected", 0),
        }

    open_variance_count = int(await session.scalar(
        select(func.count()).select_from(DealVarianceRow).where(
            DealVarianceRow.tenant_id == tenant_id,
            DealVarianceRow.deal_id == deal_id,
            DealVarianceRow.status == "open",
        )
    ) or 0)
    open_material_variance_count = int(await session.scalar(
        select(func.count()).select_from(DealVarianceRow).where(
            DealVarianceRow.tenant_id == tenant_id,
            DealVarianceRow.deal_id == deal_id,
            DealVarianceRow.status == "open",
            DealVarianceRow.materiality == "material",
        )
    ) or 0)
    open_diligence_issue_count = int(await session.scalar(
        select(func.count()).select_from(DealDiligenceIssueRow).where(
            DealDiligenceIssueRow.tenant_id == tenant_id,
            DealDiligenceIssueRow.deal_id == deal_id,
            DealDiligenceIssueRow.status.in_({"open", "in_review"}),
        )
    ) or 0)
    open_blocking_issue_count = int(await session.scalar(
        select(func.count()).select_from(DealDiligenceIssueRow).where(
            DealDiligenceIssueRow.tenant_id == tenant_id,
            DealDiligenceIssueRow.deal_id == deal_id,
            DealDiligenceIssueRow.status.in_({"open", "in_review"}),
            DealDiligenceIssueRow.severity.in_({"critical", "high"}),
        )
    ) or 0)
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
    document_kinds = {row.document_kind for row in document_rows}
    required_documents_extracted = all(
        _evidence_requirement_satisfied(document_rows, kind)
        for kind in schema["required_evidence"]
    )
    required_table_names = [
        {
            "rent-roll": "rent_roll",
            "operating-statement": "operating_statement",
            "leases": "leases",
        }.get(view["id"], view["id"])
        for view in schema["views"]
        if view["kind"] == "table"
        and view["id"] != "leases"
        and (
            view["id"] in {
                "rent-roll" if "rent_roll" in schema["required_evidence"] else "",
                (
                    "operating-statement"
                    if "operating_statement" in schema["required_evidence"] else ""
                ),
            }
            or view.get("required_for_analysis", False)
        )
    ]
    required_tables_reviewed = all(
        table_review.get(name, {}).get("total", 0) > 0
        and table_review[name]["pending"] == 0
        for name in required_table_names
    )
    leases_in_schema = any(view["id"] == "leases" for view in schema["views"])
    leases_reviewed = not leases_in_schema or (
        "lease" not in document_kinds
        and "lease_amendment" not in document_kinds
    ) or (
        table_review["leases"]["total"] > 0
        and table_review["leases"]["pending"] == 0
    )
    return {
        "document_count": len(document_rows),
        "documents_pending_extraction": sum(
            row.extraction_status not in {"extracted", "not_applicable"}
            for row in document_rows
        ),
        "documents_pending_review": sum(
            row.review_status not in {"approved", "corrected"}
            for row in document_rows
        ),
        "table_review": table_review,
        "open_variance_count": open_variance_count,
        "open_material_variance_count": open_material_variance_count,
        "open_diligence_issue_count": open_diligence_issue_count,
        "open_blocking_issue_count": open_blocking_issue_count,
        "deal_data_ready": (
            required_documents_extracted
            and required_tables_reviewed
            and leases_reviewed
            and open_material_variance_count == 0
            and open_blocking_issue_count == 0
        ),
        "latest_underwriting": (
            {
                "run_id": latest_underwriting.id,
                "status": latest_underwriting.status,
                "model_artifact_id": latest_underwriting.model_artifact_id,
                "completed_at": latest_underwriting.completed_at,
            }
            if latest_underwriting else None
        ),
        "latest_decision_package": (
            {
                "package_id": latest_package.id,
                "status": latest_package.status,
                "recommendation": latest_package.recommendation,
                "memo_artifact_id": latest_package.memo_artifact_id,
            }
            if latest_package else None
        ),
        "final_decision": (
            {
                "decision_id": latest_decision.id,
                "decision": latest_decision.decision,
                "decided_at": latest_decision.decided_at,
            }
            if latest_decision else None
        ),
    }


async def deal_brief_read_model(
    session,
    *,
    tenant_id: str,
    deal: DealRow,
    property_row: PropertyRow | None,
    summary: dict,
) -> dict:
    """Compose the CRE decision snapshot used by the Deal Brief."""
    documents = list((await session.scalars(
        select(DealDocumentRow).where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id == deal.id,
        ),
    )).all())
    latest_underwriting = await session.scalar(
        select(DealUnderwritingRunRow).where(
            DealUnderwritingRunRow.tenant_id == tenant_id,
            DealUnderwritingRunRow.deal_id == deal.id,
        ).order_by(DealUnderwritingRunRow.created_at.desc()).limit(1),
    )
    latest_package = await session.scalar(
        select(DealDecisionPackageRow).where(
            DealDecisionPackageRow.tenant_id == tenant_id,
            DealDecisionPackageRow.deal_id == deal.id,
        ).order_by(DealDecisionPackageRow.created_at.desc()).limit(1),
    )
    latest_decision = await session.scalar(
        select(DealInvestmentDecisionRow).where(
            DealInvestmentDecisionRow.tenant_id == tenant_id,
            DealInvestmentDecisionRow.deal_id == deal.id,
        ).order_by(DealInvestmentDecisionRow.decided_at.desc()).limit(1),
    )
    open_issues = list((await session.scalars(
        select(DealDiligenceIssueRow).where(
            DealDiligenceIssueRow.tenant_id == tenant_id,
            DealDiligenceIssueRow.deal_id == deal.id,
            DealDiligenceIssueRow.status.in_({"open", "in_review"}),
        ).order_by(
            case(
                (DealDiligenceIssueRow.severity == "critical", 1),
                (DealDiligenceIssueRow.severity == "high", 2),
                (DealDiligenceIssueRow.severity == "medium", 3),
                else_=4,
            ),
            DealDiligenceIssueRow.due_date.asc().nulls_last(),
        ).limit(10),
    )).all())

    primary_statement = _primary_document(documents, "operating_statement")
    reported_noi = None
    rebuilt_noi = None
    if primary_statement:
        noi_line = await session.scalar(
            select(OperatingStatementLineRow).where(
                OperatingStatementLineRow.tenant_id == tenant_id,
                OperatingStatementLineRow.deal_id == deal.id,
                OperatingStatementLineRow.deal_document_id == primary_statement.id,
                OperatingStatementLineRow.normalized_category
                == "net_operating_income",
            ).order_by(
                OperatingStatementLineRow.period_end.desc().nulls_last(),
                OperatingStatementLineRow.created_at.desc(),
            ).limit(1),
        )
        if noi_line:
            reported_noi = noi_line.amount
            rebuilt_noi = (
                noi_line.normalized_amount
                if noi_line.normalized_amount is not None else noi_line.amount
            )

    occupancy = None
    primary_rent_roll = _primary_document(documents, "rent_roll")
    if primary_rent_roll:
        rent_rows = list((await session.scalars(
            select(RentRollEntryRow).where(
                RentRollEntryRow.tenant_id == tenant_id,
                RentRollEntryRow.deal_id == deal.id,
                RentRollEntryRow.deal_document_id == primary_rent_roll.id,
            ),
        )).all())
        total_area = sum(
            (row.rentable_area or 0 for row in rent_rows),
            start=0,
        )
        occupied_area = sum(
            (
                row.rentable_area or 0 for row in rent_rows
                if row.occupancy_status in {"occupied", "holdover"}
            ),
            start=0,
        )
        occupancy = float(occupied_area / total_area) if total_area else None

    required_kinds = _required_evidence_kinds(deal.deal_type)
    missing_evidence = [
        kind for kind in required_kinds
        if not _evidence_requirement_satisfied(documents, kind)
    ]
    metrics = dict(latest_underwriting.metrics or {}) if latest_underwriting else {}
    headline_metric_keys = {
        "acquisition": (
            "net_operating_income", "going_in_cap_rate", "levered_irr",
            "unlevered_irr", "equity_multiple", "max_loan", "actual_ltv",
            "dscr", "debt_yield", "equity_required",
        ),
        "refinance": (
            "net_operating_income", "property_value", "recommended_loan",
            "actual_ltv", "dscr", "debt_yield", "net_proceeds",
            "binding_constraint",
        ),
        "debt_placement": (
            "net_operating_income", "property_value", "recommended_loan",
            "actual_ltv", "dscr", "debt_yield", "binding_constraint",
        ),
        "development": (
            "total_development_cost", "cost_per_area", "stabilized_noi",
            "yield_on_cost", "stabilized_value", "development_spread",
            "construction_loan", "equity_required",
        ),
        "lease_transaction": (
            "rentable_area", "term_months", "net_effective_rent_monthly",
            "net_effective_rent_per_area_monthly", "total_landlord_investment",
            "net_present_value", "payback_month", "starting_rent_spread",
        ),
        "disposition": (
            "gross_sale_price", "sale_costs", "debt_repayment",
            "net_sale_proceeds", "gain_on_sale", "exit_cap_rate",
        ),
        "asset_review": (
            "net_operating_income", "implied_value", "net_equity_value",
            "going_in_cap_rate", "hold_value", "refinance_capacity",
        ),
        "workout": (
            "total_exposure", "collateral_value", "current_ltv", "current_dscr",
            "modified_dscr", "preferred_strategy", "preferred_recovery",
            "recovery_rate", "loss_severity",
        ),
    }.get(deal.deal_type, ())
    headline_metrics = {
        key: metrics.get(key) for key in headline_metric_keys
        if metrics.get(key) is not None
    }
    risks = [
        {
            "issue_id": issue.id,
            "title": issue.title,
            "category": issue.category,
            "severity": issue.severity,
            "impact": issue.impact,
            "due_date": issue.due_date,
        }
        for issue in open_issues
    ]
    if latest_package:
        risks.extend([
            risk for risk in (latest_package.key_risks or [])
            if risk not in risks
        ])
    approval_position = _approval_position(
        latest_underwriting, latest_package, latest_decision,
    )
    professional_work = await deal_professional_work_read_model(
        session,
        tenant_id=tenant_id,
        deal=deal,
    )
    next_actions = _deal_next_actions(
        deal=deal,
        summary=summary,
        missing_evidence=missing_evidence,
        professional_work=professional_work,
    )
    return {
        "headline_metrics": headline_metrics,
        "operating_snapshot": {
            "occupancy": occupancy,
            "reported_noi": reported_noi,
            "rebuilt_noi": rebuilt_noi,
            "gross_leasable_area": (
                property_row.gross_leasable_area if property_row else None
            ),
            "area_unit": property_row.area_unit if property_row else None,
        },
        "investment_case": (
            latest_package.executive_summary if latest_package else None
        ),
        "material_risks": risks,
        "evidence_readiness": {
            "ready": summary["deal_data_ready"],
            "document_count": summary["document_count"],
            "documents_pending_extraction": summary[
                "documents_pending_extraction"
            ],
            "documents_pending_review": summary["documents_pending_review"],
            "open_material_variance_count": summary[
                "open_material_variance_count"
            ],
            "open_blocking_issue_count": summary["open_blocking_issue_count"],
            "missing_evidence": missing_evidence,
        },
        "unresolved_assumptions": (
            list(latest_underwriting.warnings or [])
            if latest_underwriting else []
        ),
        "current_recommendation": (
            latest_package.recommendation if latest_package else None
        ),
        "approval_position": approval_position,
        "professional_work": professional_work,
        "next_actions": next_actions,
    }


async def deal_professional_work_read_model(
    session,
    *,
    tenant_id: str,
    deal: DealRow,
) -> list[dict]:
    """Return actual named CRE work without imposing a universal workflow."""
    tabular_reviews = list((await session.scalars(
        select(DealTabularReviewRow).where(
            DealTabularReviewRow.tenant_id == tenant_id,
            DealTabularReviewRow.deal_id == deal.id,
        )
    )).all())
    analyses = list((await session.scalars(
        select(DealUnderwritingRunRow).where(
            DealUnderwritingRunRow.tenant_id == tenant_id,
            DealUnderwritingRunRow.deal_id == deal.id,
        )
    )).all())
    decisions = list((await session.scalars(
        select(DealDecisionPackageRow).where(
            DealDecisionPackageRow.tenant_id == tenant_id,
            DealDecisionPackageRow.deal_id == deal.id,
        )
    )).all())
    deliverables = list((await session.scalars(
        select(DealProductionDeliverableRow).where(
            DealProductionDeliverableRow.tenant_id == tenant_id,
            DealProductionDeliverableRow.deal_id == deal.id,
        )
    )).all())
    embedded_deliverable_ids = {
        row.production_deliverable_id for row in analyses
        if row.production_deliverable_id
    } | {
        row.production_deliverable_id for row in decisions
        if row.production_deliverable_id
    }
    items: list[dict] = []
    for row in tabular_reviews:
        items.append({
            "work_id": row.id,
            "kind": "tabular_review",
            "work_type": row.review_type,
            "title": row.title,
            "purpose": row.purpose,
            "surface": "tabular",
            "status": row.status,
            "review_status": None,
            "owner_user_id": row.owner_user_id,
            "due_at": None,
            "links": {"tabular_review_id": row.id},
            "updated_at": row.updated_at,
        })
    analysis_title = DEAL_ANALYSIS_TITLES.get(deal.deal_type, "Deal analysis")
    for row in analyses:
        items.append({
            "work_id": row.id,
            "kind": "analysis",
            "work_type": deal.deal_type,
            "title": analysis_title,
            "purpose": None,
            "surface": "analysis",
            "status": row.status,
            "review_status": row.review_status,
            "owner_user_id": row.created_by_user_id,
            "due_at": None,
            "links": {
                "analysis_run_id": row.id,
                "deliverable_id": row.production_deliverable_id,
            },
            "updated_at": row.completed_at or row.created_at,
        })
    decision_title = DEAL_DECISION_LABELS.get(deal.deal_type, "Deal decision")
    for row in decisions:
        gate_label = row.decision_gate_type.replace("_", " ").title()
        items.append({
            "work_id": row.id,
            "kind": "decision",
            "work_type": row.decision_gate_type,
            "title": f"{gate_label} — {decision_title}",
            "purpose": None,
            "surface": "decision",
            "status": row.status,
            "review_status": None,
            "owner_user_id": row.submitted_by_user_id,
            "due_at": None,
            "links": {
                "decision_package_id": row.id,
                "analysis_run_id": row.underwriting_run_id,
                "deliverable_id": row.production_deliverable_id,
            },
            "updated_at": row.updated_at,
        })
    for row in deliverables:
        if row.id in embedded_deliverable_ids:
            continue
        items.append({
            "work_id": row.id,
            "kind": "deliverable",
            "work_type": row.deliverable_type,
            "title": row.title,
            "purpose": (row.scope or {}).get("purpose"),
            "surface": "deliverable",
            "status": row.status,
            "review_status": None,
            "owner_user_id": row.responsible_user_id,
            "due_at": row.due_at,
            "links": {"deliverable_id": row.id},
            "updated_at": row.updated_at,
        })
    items.sort(key=lambda item: item["updated_at"], reverse=True)
    return items


def _primary_document(documents, kind):
    matching = [row for row in documents if row.document_kind == kind]
    if not matching:
        return None
    return max(
        matching,
        key=lambda row: (bool(row.is_primary), row.created_at),
    )


def _required_evidence_kinds(deal_type: str) -> tuple[str, ...]:
    from cyrenza.cre.taxonomy import DEAL_REQUIRED_EVIDENCE

    return DEAL_REQUIRED_EVIDENCE.get(deal_type, ())


def _evidence_requirement_satisfied(documents, requirement: str) -> bool:
    accepted = {
        "lease_terms": {"lease_proposal", "heads_of_terms", "lease"},
    }.get(requirement, {requirement})
    return any(
        row.document_kind in accepted
        and row.extraction_status in {"extracted", "not_applicable"}
        for row in documents
    )


def _approval_position(underwriting, package, decision):
    if decision:
        return {
            "state": "final_decision",
            "decision": decision.decision,
            "decided_at": decision.decided_at,
        }
    if package:
        return {
            "state": "decision_package",
            "status": package.status,
            "recommendation": package.recommendation,
        }
    if underwriting:
        return {
            "state": "underwriting",
            "status": underwriting.status,
            "review_status": underwriting.review_status,
        }
    return {"state": "not_started"}


def _deal_next_actions(
    *, deal, summary, missing_evidence, professional_work,
):
    actions = []
    if missing_evidence:
        actions.append({
            "code": "add_missing_evidence",
            "label": "Add missing Deal evidence",
            "surface": "deal_room",
            "target_id": None,
            "blocking": True,
        })
    if summary["documents_pending_extraction"]:
        actions.append({
            "code": "wait_for_extraction",
            "label": "Complete document extraction",
            "surface": "deal_room",
            "target_id": None,
            "blocking": True,
        })
    if summary["documents_pending_review"]:
        actions.append({
            "code": "review_sources",
            "label": "Review extracted source data",
            "surface": "deal_room",
            "target_id": None,
            "blocking": True,
        })
    if summary["open_material_variance_count"]:
        actions.append({
            "code": "resolve_material_variances",
            "label": "Resolve material source variances",
            "surface": "deal_room",
            "target_id": None,
            "blocking": True,
        })
    if summary["open_blocking_issue_count"]:
        actions.append({
            "code": "resolve_blocking_diligence",
            "label": "Resolve blocking diligence issues",
            "surface": "deal_room",
            "target_id": None,
            "blocking": True,
        })
    for work in professional_work:
        if work["kind"] == "analysis" and work["review_status"] == "pending":
            actions.append({
                "code": "review_analysis",
                "label": f"Review {work['title']}",
                "surface": "analysis",
                "target_id": work["work_id"],
                "blocking": True,
            })
        elif work["kind"] == "decision" and work["status"] == "pending_approval":
            actions.append({
                "code": "complete_authority",
                "label": f"Complete {work['title']}",
                "surface": "decision",
                "target_id": work["work_id"],
                "blocking": True,
            })
        elif work["kind"] == "decision" and work["status"] == "ready_for_decision":
            actions.append({
                "code": "record_gate_decision",
                "label": f"Record {work['title']}",
                "surface": "decision",
                "target_id": work["work_id"],
                "blocking": True,
            })
        elif work["kind"] == "deliverable" and work["status"] in {
            "in_review", "ready_for_acceptance", "returned",
        }:
            actions.append({
                "code": "continue_deliverable",
                "label": f"Continue {work['title']}",
                "surface": "deliverable",
                "target_id": work["work_id"],
                "blocking": work["status"] == "returned",
            })
    if not professional_work:
        actions.append({
            "code": "start_professional_work",
            "label": "Start CRE work",
            "surface": "work",
            "target_id": None,
            "blocking": False,
        })
    return actions[:6]


async def find_deal_document(
    session, *, deal_id: str, vault_file_id: str,
) -> DealDocumentRow | None:
    return await session.scalar(
        select(DealDocumentRow).where(
            DealDocumentRow.deal_id == deal_id,
            DealDocumentRow.vault_file_id == vault_file_id,
        )
    )


async def clear_primary_document(
    session, *, tenant_id: str, deal_id: str, document_kind: str,
) -> None:
    await session.execute(
        update(DealDocumentRow)
        .where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id == deal_id,
            DealDocumentRow.document_kind == document_kind,
        )
        .values(is_primary=False)
    )


async def fetch_deal_documents(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    document_kind: str | None,
) -> list[tuple[DealDocumentRow, VaultFileRow]]:
    stmt = (
        select(DealDocumentRow, VaultFileRow)
        .join(VaultFileRow, VaultFileRow.id == DealDocumentRow.vault_file_id)
        .where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id == deal_id,
            VaultFileRow.deleted_at.is_(None),
        )
    )
    if document_kind:
        stmt = stmt.where(DealDocumentRow.document_kind == document_kind)
    rows = await session.execute(stmt.order_by(DealDocumentRow.created_at.desc()))
    return list(rows.all())
