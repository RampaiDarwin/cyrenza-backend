"""Typed query helpers for CRE property, deal and evidence records."""
from __future__ import annotations

from sqlalchemy import and_, case, func, or_, select, update

from cyrenza.cre.professional_work import natural_surface
from cyrenza.cre.review_schemas import review_schema
from cyrenza.cre.review_validation import (
    HUMAN_ACCEPTED_REVIEW_STATUSES,
    SYSTEM_VALIDATION_PASSED,
)
from cyrenza.models import (
    DealApprovalCheckpointRow,
    DealCriticalDateRow,
    DealDecisionPackageRow,
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealInvestmentDecisionRow,
    DealOriginRow,
    DealParticipantRow,
    DealProductionExceptionRow,
    DealReviewTableRow,
    DealRow,
    DealUnderwritingRunRow,
    DealVarianceRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkRow,
    ProfessionalWorkSubjectRow,
    PropertyRow,
    RentRollEntryRow,
    VaultFileRow,
)


async def fetch_deliverable_work_ids(session, deliverable_ids: list[str]) -> dict[str, str]:
    """Resolve deliverables to their one internal authority identity."""
    if not deliverable_ids:
        return {}
    rows = (await session.execute(
        select(
            ProfessionalWorkComponentRow.deliverable_id,
            ProfessionalWorkComponentRow.professional_work_id,
        )
        .where(
            ProfessionalWorkComponentRow.deliverable_id.in_(deliverable_ids),
            ProfessionalWorkComponentRow.role == "output",
        )
    )).all()
    return {
        str(deliverable_id): str(work_id)
        for deliverable_id, work_id in rows if deliverable_id and work_id
    }


async def fetch_analysis_work_ids(session, run_ids: list[str]) -> dict[str, str]:
    """Resolve analysis runs to their one internal authority identity."""
    if not run_ids:
        return {}
    rows = (await session.execute(
        select(
            ProfessionalWorkComponentRow.analysis_run_id,
            ProfessionalWorkComponentRow.professional_work_id,
        )
        .where(ProfessionalWorkComponentRow.analysis_run_id.in_(run_ids))
    )).all()
    return {
        str(run_id): str(work_id)
        for run_id, work_id in rows if run_id and work_id
    }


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
    owner_unassigned: bool,
    q: str | None,
    attention_only: bool,
    attention_user_id: str | None,
    location: str | None,
    country_code: str | None,
    region: str | None,
    city: str | None,
    currency: str | None,
    critical_date_type: str | None,
    origin_channel: str | None,
    counterparty: str | None,
    headline_amount_min,
    headline_amount_max,
    created_from,
    created_to,
    critical_from,
    critical_to,
    sort: str,
    order: str,
    offset: int,
    limit: int,
    excluded_deal_ids: frozenset[str] = frozenset(),
) -> tuple[int, list[tuple[DealRow, PropertyRow | None]]]:
    """Return a paginated, server-filtered Deal index foundation."""
    stmt = select(DealRow, PropertyRow).outerjoin(
        PropertyRow,
        PropertyRow.id == DealRow.property_id,
    ).where(
        DealRow.tenant_id == tenant_id,
        DealRow.workspace_id == workspace_id,
    )
    if excluded_deal_ids:
        stmt = stmt.where(DealRow.id.not_in(excluded_deal_ids))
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
    if owner_unassigned:
        stmt = stmt.where(DealRow.assigned_user_id.is_(None))
    if location:
        location_search = f"%{location.strip()}%"
        stmt = stmt.where(or_(
            PropertyRow.name.ilike(location_search),
            PropertyRow.address_line_1.ilike(location_search),
            PropertyRow.city.ilike(location_search),
            PropertyRow.region.ilike(location_search),
            PropertyRow.country_code.ilike(location_search),
        ))
    if country_code:
        stmt = stmt.where(PropertyRow.country_code == country_code.upper())
    if region:
        stmt = stmt.where(PropertyRow.region.ilike(region))
    if city:
        stmt = stmt.where(PropertyRow.city.ilike(city))
    if currency:
        stmt = stmt.where(DealRow.currency == currency.upper())
    if headline_amount_min is not None:
        stmt = stmt.where(DealRow.headline_amount >= headline_amount_min)
    if headline_amount_max is not None:
        stmt = stmt.where(DealRow.headline_amount <= headline_amount_max)
    if created_from:
        stmt = stmt.where(func.date(DealRow.created_at) >= created_from)
    if created_to:
        stmt = stmt.where(func.date(DealRow.created_at) <= created_to)
    if origin_channel:
        stmt = stmt.where(select(DealOriginRow.id).where(
            DealOriginRow.tenant_id == tenant_id,
            DealOriginRow.deal_id == DealRow.id,
            DealOriginRow.channel == origin_channel,
        ).correlate(DealRow).exists())
    if counterparty:
        stmt = stmt.where(select(DealParticipantRow.id).where(
            DealParticipantRow.tenant_id == tenant_id,
            DealParticipantRow.deal_id == DealRow.id,
            DealParticipantRow.name.ilike(f"%{counterparty}%"),
        ).correlate(DealRow).exists())
    critical_date_query = select(DealCriticalDateRow.id).where(
        DealCriticalDateRow.tenant_id == tenant_id,
        DealCriticalDateRow.deal_id == DealRow.id,
    )
    if critical_date_type:
        critical_date_query = critical_date_query.where(
            DealCriticalDateRow.date_type == critical_date_type,
        )
    if critical_from:
        critical_date_query = critical_date_query.where(
            DealCriticalDateRow.date_value >= critical_from,
        )
    if critical_to:
        critical_date_query = critical_date_query.where(
            DealCriticalDateRow.date_value <= critical_to,
        )
    if critical_date_type:
        stmt = stmt.where(critical_date_query.correlate(DealRow).exists())
    elif critical_from or critical_to:
        legacy_critical_conditions = [DealRow.target_close_date.is_not(None)]
        if critical_from:
            legacy_critical_conditions.append(DealRow.target_close_date >= critical_from)
        if critical_to:
            legacy_critical_conditions.append(DealRow.target_close_date <= critical_to)
        stmt = stmt.where(or_(
            critical_date_query.correlate(DealRow).exists(),
            and_(*legacy_critical_conditions),
        ))
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(
            DealRow.name.ilike(search),
            DealRow.deal_code.ilike(search),
            PropertyRow.name.ilike(search),
            PropertyRow.city.ilike(search),
            PropertyRow.region.ilike(search),
            select(DealParticipantRow.id).where(
                DealParticipantRow.tenant_id == tenant_id,
                DealParticipantRow.deal_id == DealRow.id,
                DealParticipantRow.name.ilike(search),
            ).correlate(DealRow).exists(),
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
                        "approved", "corrected", "system_validated",
                    }),
                ),
            )
            .correlate(DealRow)
            .scalar_subquery()
        )
        active_work_attention = (
            select(func.count(ProfessionalWorkRow.id))
            .where(
                ProfessionalWorkRow.tenant_id == tenant_id,
                ProfessionalWorkRow.deal_context_id == DealRow.id,
                ProfessionalWorkRow.status.notin_({"accepted", "cancelled"}),
                ProfessionalWorkRow.attention_reason.is_not(None),
            )
            .correlate(DealRow)
            .scalar_subquery()
        )
        pending_authority = (
            select(func.count(DealApprovalCheckpointRow.id))
            .where(
                DealApprovalCheckpointRow.tenant_id == tenant_id,
                DealApprovalCheckpointRow.deal_id == DealRow.id,
                DealApprovalCheckpointRow.status == "pending",
            )
            .correlate(DealRow)
            .scalar_subquery()
        )
        material_production_exceptions = (
            select(func.count(DealProductionExceptionRow.id))
            .where(
                DealProductionExceptionRow.tenant_id == tenant_id,
                DealProductionExceptionRow.deal_id == DealRow.id,
                DealProductionExceptionRow.status == "open",
                or_(
                    DealProductionExceptionRow.severity.in_({"critical", "high"}),
                    DealProductionExceptionRow.route == "system_production",
                ),
            )
            .correlate(DealRow)
            .scalar_subquery()
        )
        stmt = stmt.where(
            material_variances
            + blocking_issues
            + pending_documents
            + active_work_attention
            + pending_authority
            + material_production_exceptions
            > 0,
        )
    if attention_user_id:
        my_issue = select(DealDiligenceIssueRow.id).where(
            DealDiligenceIssueRow.tenant_id == tenant_id,
            DealDiligenceIssueRow.deal_id == DealRow.id,
            DealDiligenceIssueRow.owner_user_id == attention_user_id,
            DealDiligenceIssueRow.status.in_({"open", "in_review"}),
        ).correlate(DealRow).exists()
        my_work = select(ProfessionalWorkRow.id).where(
            ProfessionalWorkRow.tenant_id == tenant_id,
            ProfessionalWorkRow.deal_context_id == DealRow.id,
            ProfessionalWorkRow.status.notin_({"accepted", "cancelled"}),
            or_(
                ProfessionalWorkRow.owner_user_id == attention_user_id,
                ProfessionalWorkRow.reviewer_user_id == attention_user_id,
            ),
            ProfessionalWorkRow.attention_reason.is_not(None),
        ).correlate(DealRow).exists()
        my_checkpoint = select(DealApprovalCheckpointRow.id).where(
            DealApprovalCheckpointRow.tenant_id == tenant_id,
            DealApprovalCheckpointRow.deal_id == DealRow.id,
            DealApprovalCheckpointRow.assigned_user_id == attention_user_id,
            DealApprovalCheckpointRow.status == "pending",
        ).correlate(DealRow).exists()
        stmt = stmt.where(or_(my_issue, my_work, my_checkpoint))

    total = int(await session.scalar(
        select(func.count()).select_from(stmt.order_by(None).subquery()),
    ) or 0)
    next_typed_critical_date = select(func.min(DealCriticalDateRow.date_value)).where(
        DealCriticalDateRow.tenant_id == tenant_id,
        DealCriticalDateRow.deal_id == DealRow.id,
    ).correlate(DealRow).scalar_subquery()
    sort_column = {
        "name": DealRow.name,
        "critical_date": next_typed_critical_date,
        "headline_amount": DealRow.headline_amount,
        "target_price": DealRow.target_price,
        "latest_activity": DealRow.updated_at,
        "created_at": DealRow.created_at,
    }[sort]
    direction = sort_column.asc() if order == "asc" else sort_column.desc()
    if sort in {"critical_date", "headline_amount", "target_price"}:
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
            "next_critical_date": None,
            "next_critical_date_type": None,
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
                        "approved", "corrected", "system_validated",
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
    critical_rows = (await session.execute(
        select(
            DealCriticalDateRow.deal_id,
            DealCriticalDateRow.date_value,
            DealCriticalDateRow.date_type,
            DealCriticalDateRow.updated_at,
        ).where(
            DealCriticalDateRow.tenant_id == tenant_id,
            DealCriticalDateRow.deal_id.in_(deal_ids),
        ).order_by(
            DealCriticalDateRow.deal_id,
            DealCriticalDateRow.date_value,
            DealCriticalDateRow.position,
        ),
    )).all()
    for deal_id, date_value, date_type, latest_at in critical_rows:
        signal = signals[deal_id]
        if signal["next_critical_date"] is None:
            signal["next_critical_date"] = date_value
            signal["next_critical_date_type"] = date_type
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


def _table_review_position(
    rows: list[tuple[str, str, int]],
) -> dict[str, int]:
    """Separate automated admissibility from explicit professional review."""
    total = sum(int(count or 0) for _review, _validation, count in rows)
    human_reviewed = sum(
        int(count or 0) for review, validation, count in rows
        if review in HUMAN_ACCEPTED_REVIEW_STATUSES
        and validation == SYSTEM_VALIDATION_PASSED
    )
    system_validated = sum(
        int(count or 0) for review, validation, count in rows
        if review not in HUMAN_ACCEPTED_REVIEW_STATUSES
        and review != "rejected"
        and validation == SYSTEM_VALIDATION_PASSED
    )
    rejected = sum(
        int(count or 0) for review, _validation, count in rows
        if review == "rejected"
    )
    reviewed = human_reviewed + system_validated
    return {
        "total": total,
        "reviewed": reviewed,
        "human_reviewed": human_reviewed,
        "system_validated": system_validated,
        "pending": total - reviewed,
        "rejected": rejected,
    }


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
        status_rows = (await session.execute(
            select(
                model.review_status,
                model.validation_status,
                func.count(model.id),
            )
            .where(model.tenant_id == tenant_id, model.deal_id == deal_id)
            .group_by(model.review_status, model.validation_status)
        )).all()
        table_review[name] = _table_review_position(status_rows)
    native_status_rows = (await session.execute(
        select(
            DealReviewTableRow.table_name,
            DealReviewTableRow.review_status,
            DealReviewTableRow.validation_status,
            func.count(DealReviewTableRow.id),
        )
        .where(
            DealReviewTableRow.tenant_id == tenant_id,
            DealReviewTableRow.deal_id == deal_id,
        )
        .group_by(
            DealReviewTableRow.table_name,
            DealReviewTableRow.review_status,
            DealReviewTableRow.validation_status,
        )
    )).all()
    native_positions: dict[str, list[tuple[str, str, int]]] = {}
    for table_name, review_status, validation_status, count in native_status_rows:
        native_positions.setdefault(table_name, []).append(
            (review_status, validation_status, count),
        )
    for table_name, positions in native_positions.items():
        table_review[table_name] = _table_review_position(positions)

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
    open_production_exception_count = int(await session.scalar(
        select(func.count()).select_from(DealProductionExceptionRow).where(
            DealProductionExceptionRow.tenant_id == tenant_id,
            DealProductionExceptionRow.deal_id == deal_id,
            DealProductionExceptionRow.status == "open",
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
            row.review_status not in {"approved", "corrected", "system_validated"}
            for row in document_rows
        ),
        "table_review": table_review,
        "open_variance_count": open_variance_count,
        "open_material_variance_count": open_material_variance_count,
        "open_diligence_issue_count": open_diligence_issue_count,
        "open_production_exception_count": open_production_exception_count,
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
    decision_packages = list((await session.scalars(
        select(DealDecisionPackageRow).where(
            DealDecisionPackageRow.tenant_id == tenant_id,
            DealDecisionPackageRow.deal_id == deal.id,
        ).order_by(DealDecisionPackageRow.created_at)
    )).all())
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
        "decision_gates": [
            {
                "decision_package_id": package.id,
                "decision_gate_type": package.decision_gate_type,
                "status": package.status,
                "recommendation": package.recommendation,
                "authority_policy_version_id": package.authority_policy_version_id,
                "submitted_at": package.submitted_at,
                "finalized_at": package.finalized_at,
                "updated_at": package.updated_at,
            }
            for package in decision_packages
        ],
        "next_actions": next_actions,
    }


async def deal_professional_work_read_model(
    session,
    *,
    tenant_id: str,
    deal: DealRow,
) -> list[dict]:
    """Return first-class assignments; native components never impersonate work."""
    rows = list((await session.scalars(
        select(ProfessionalWorkRow).where(
            ProfessionalWorkRow.tenant_id == tenant_id,
            ProfessionalWorkRow.workspace_id == deal.workspace_id,
            ProfessionalWorkRow.deal_context_id == deal.id,
        ).order_by(ProfessionalWorkRow.updated_at.desc())
    )).all())
    if not rows:
        return []
    components = list((await session.scalars(
        select(ProfessionalWorkComponentRow).where(
            ProfessionalWorkComponentRow.professional_work_id.in_(
                [row.id for row in rows],
            )
        )
    )).all())
    subjects = list((await session.scalars(
        select(ProfessionalWorkSubjectRow).where(
            ProfessionalWorkSubjectRow.professional_work_id.in_(
                [row.id for row in rows],
            )
        )
    )).all())
    subjects_by_work: dict[str, list[ProfessionalWorkSubjectRow]] = {
        row.id: [] for row in rows
    }
    for subject in subjects:
        subjects_by_work[subject.professional_work_id].append(subject)
    links: dict[str, dict[str, list[str]]] = {row.id: {} for row in rows}
    for component in components:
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
        if not component_id:
            continue
        links[component.professional_work_id].setdefault(
            component.component_type, [],
        ).append(component_id)
    return [
        {
            "professional_work_id": row.id,
            "assignment_type": row.assignment_type,
            "subject_type": _work_subject_type(subjects_by_work[row.id]),
            "title": row.title,
            "purpose": row.purpose,
            "natural_surface": natural_surface(row.assignment_type),
            "status": row.status,
            "owner_user_id": row.owner_user_id,
            "reviewer_user_id": row.reviewer_user_id,
            "action_required_by_user_id": (
                (row.reviewer_user_id or row.owner_user_id)
                if row.status == "in_review"
                else row.owner_user_id
                if row.status in {"scoped", "in_progress", "returned"}
                else None
            ),
            "needs_attention": bool(row.attention_reason),
            "attention_reason": row.attention_reason,
            "next_action": row.next_action,
            "due_at": row.due_at,
            "version": row.version,
            "component_links": links[row.id],
            "updated_at": row.updated_at,
        }
        for row in rows
    ]


def _work_subject_type(subjects: list[ProfessionalWorkSubjectRow]) -> str:
    kinds = {row.subject_type for row in subjects}
    if kinds == {"property"}:
        return "property" if len(subjects) == 1 else "property_group"
    if kinds == {"document"}:
        return "document_set"
    if len(kinds) == 1:
        return next(iter(kinds))
    return "multi_subject"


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
        if work["status"] == "scoped":
            actions.append({
                "code": "start_professional_work",
                "label": f"Start {work['title']}",
                "surface": "work",
                "target_id": work["professional_work_id"],
                "blocking": False,
            })
        elif work["status"] == "in_progress":
            actions.append({
                "code": "continue_professional_work",
                "label": f"Continue {work['title']}",
                "surface": "work",
                "target_id": work["professional_work_id"],
                "blocking": False,
            })
        elif work["status"] == "in_review":
            actions.append({
                "code": "review_professional_work",
                "label": f"Review {work['title']}",
                "surface": "work",
                "target_id": work["professional_work_id"],
                "blocking": True,
            })
    latest_package = summary.get("latest_decision_package")
    if latest_package and latest_package["status"] == "pending_approval":
        actions.append({
            "code": "complete_authority",
            "label": "Complete the current Decision gate",
            "surface": "decision",
            "target_id": latest_package["package_id"],
            "blocking": True,
        })
    elif latest_package and latest_package["status"] == "ready_for_decision":
        actions.append({
            "code": "record_gate_decision",
            "label": "Record the current Decision",
            "surface": "decision",
            "target_id": latest_package["package_id"],
            "blocking": True,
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


async def fetch_deal_room_document_rows(session, statement):
    """Execute the typed Deal-document/Vault-file composition query."""
    return list((await session.execute(statement)).all())


async def fetch_grouped_candidate_fact_counts(session, statement):
    """Return candidate-fact counts grouped by document and admission state."""
    return list((await session.execute(statement)).all())
