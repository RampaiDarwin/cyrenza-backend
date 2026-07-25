"""Typed query helpers for CRE property, deal and evidence records."""
from __future__ import annotations

from sqlalchemy import func, select, update

from cyrenza.models import (
    DealDecisionPackageRow,
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealInvestmentDecisionRow,
    DealRow,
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


async def fetch_deals(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    stage: str | None,
    status: str | None,
    property_id: str | None,
    limit: int,
) -> list[DealRow]:
    stmt = select(DealRow).where(
        DealRow.tenant_id == tenant_id,
        DealRow.workspace_id == workspace_id,
    )
    if stage:
        stmt = stmt.where(DealRow.stage == stage)
    if status:
        stmt = stmt.where(DealRow.status == status)
    if property_id:
        stmt = stmt.where(DealRow.property_id == property_id)
    return list((await session.scalars(
        stmt.order_by(DealRow.updated_at.desc()).limit(limit)
    )).all())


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
        any(
            row.document_kind == kind and row.extraction_status == "extracted"
            for row in document_rows
        )
        for kind in ("rent_roll", "operating_statement")
    )
    required_tables_reviewed = all(
        table_review[name]["total"] > 0 and table_review[name]["pending"] == 0
        for name in ("rent_roll", "operating_statement")
    )
    leases_reviewed = (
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
