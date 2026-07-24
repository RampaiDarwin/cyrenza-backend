"""CRE diligence issue register services."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select

from cyrenza.models import (
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealRow,
    DealVarianceRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    RentRollEntryRow,
)


async def sync_material_variance_issues(
    session,
    *,
    deal: DealRow,
    created_by_user_id: str | None = None,
) -> int:
    """Create or close diligence issues linked to material variances."""
    variances = list((await session.scalars(
        select(DealVarianceRow).where(
            DealVarianceRow.tenant_id == deal.tenant_id,
            DealVarianceRow.deal_id == deal.id,
            DealVarianceRow.materiality == "material",
        )
    )).all())
    existing = {
        row.source_variance_id: row
        for row in (await session.scalars(
            select(DealDiligenceIssueRow).where(
                DealDiligenceIssueRow.tenant_id == deal.tenant_id,
                DealDiligenceIssueRow.deal_id == deal.id,
                DealDiligenceIssueRow.source_variance_id.is_not(None),
            )
        )).all()
    }
    changed = 0
    for variance in variances:
        issue = existing.get(variance.id)
        evidence = await _variance_evidence(session, variance)
        if variance.status == "open" and issue is None:
            session.add(DealDiligenceIssueRow(
                tenant_id=deal.tenant_id,
                workspace_id=deal.workspace_id,
                deal_id=deal.id,
                source_variance_id=variance.id,
                title=_variance_title(variance),
                category="data_reconciliation",
                severity="high",
                status="open",
                description=(
                    f"{variance.left_label} reports {_display_value(variance.left_value)}; "
                    f"{variance.right_label} reports {_display_value(variance.right_value)}."
                ),
                impact=(
                    f"Estimated financial impact: {variance.currency or deal.currency} "
                    f"{variance.financial_impact}"
                    if variance.financial_impact is not None else
                    "The discrepancy can affect underwriting inputs and must be resolved."
                ),
                recommendation=(
                    "Confirm the controlling source, correct the structured data, "
                    "and record the conclusion before relying on the affected metric."
                ),
                evidence=evidence,
                created_by_user_id=created_by_user_id,
            ))
            changed += 1
        elif variance.status == "open" and issue is not None and issue.evidence != evidence:
            issue.evidence = evidence
            changed += 1
        elif (
            variance.status in {"resolved", "dismissed"}
            and issue is not None
            and issue.status not in {"resolved", "dismissed"}
        ):
            issue.status = variance.status
            issue.resolution = variance.resolution or (
                f"Linked variance was {variance.status}."
            )
            issue.resolved_by_user_id = variance.resolved_by_user_id
            issue.resolved_at = variance.resolved_at or datetime.now(UTC)
            changed += 1
    if changed:
        await session.flush()
    return changed


def _variance_title(variance: DealVarianceRow) -> str:
    subject = variance.canonical_key or variance.category.replace("_", " ")
    return f"Resolve material discrepancy: {subject}"[:255]


async def _variance_evidence(session, variance: DealVarianceRow) -> list[dict]:
    evidence = [{
        "type": "variance",
        "variance_id": variance.id,
        "source_document_id": variance.source_document_id,
        "canonical_key": variance.canonical_key,
        "left_field_id": variance.left_field_id,
        "right_field_id": variance.right_field_id,
    }]
    record_specs = (
        ("left", variance.left_value, "lease_record_id", "lease", LeaseRecordRow),
        (
            "left",
            variance.left_value,
            "rent_roll_entry_id",
            "rent_roll",
            RentRollEntryRow,
        ),
        (
            "left",
            variance.left_value,
            "operating_statement_line_id",
            "operating_statement",
            OperatingStatementLineRow,
        ),
        ("right", variance.right_value, "lease_record_id", "lease", LeaseRecordRow),
        (
            "right",
            variance.right_value,
            "rent_roll_entry_id",
            "rent_roll",
            RentRollEntryRow,
        ),
        (
            "right",
            variance.right_value,
            "operating_statement_line_id",
            "operating_statement",
            OperatingStatementLineRow,
        ),
    )
    for side, value, key, record_type, model in record_specs:
        record_id = value.get(key) if isinstance(value, dict) else None
        if not record_id:
            continue
        record = await session.get(model, record_id)
        if (
            record is None
            or record.tenant_id != variance.tenant_id
            or record.deal_id != variance.deal_id
        ):
            continue
        document = await session.get(DealDocumentRow, record.deal_document_id)
        evidence.append({
            "type": "source_record",
            "side": side,
            "record_type": record_type,
            "record_id": record.id,
            "deal_document_id": record.deal_document_id,
            "vault_file_id": document.vault_file_id if document else None,
            "document_kind": document.document_kind if document else None,
            "source_locator": record.source_locator or {},
        })
    if variance.source_document_id and len(evidence) == 1:
        document = await session.get(DealDocumentRow, variance.source_document_id)
        if document is not None:
            evidence.append({
                "type": "source_document",
                "deal_document_id": document.id,
                "vault_file_id": document.vault_file_id,
                "document_kind": document.document_kind,
            })
    return evidence


def _display_value(value) -> str:
    if not isinstance(value, dict):
        return str(value)
    for key in ("value", "amount", "tenant_name", "suite"):
        if value.get(key) is not None:
            return str(value[key])
    if value.get("missing"):
        return "no matching record"
    return "a conflicting source value"
