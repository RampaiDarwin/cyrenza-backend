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
    VaultFileRow,
)

_AUTO_DEMOTED = "Linked variance is no longer material after reconciliation."
_AUTO_REMOVED = "Source discrepancy no longer exists after reconciliation."


async def sync_material_variance_issues(
    session,
    *,
    deal: DealRow,
    created_by_user_id: str | None = None,
    professional_work_id: str | None = None,
) -> int:
    """Create, refresh, or close diligence issues linked to variances."""
    variances = list(
        (
            await session.scalars(
                select(DealVarianceRow).where(
                    DealVarianceRow.tenant_id == deal.tenant_id,
                    DealVarianceRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    existing_rows = list(
        (
            await session.scalars(
                select(DealDiligenceIssueRow).where(
                    DealDiligenceIssueRow.tenant_id == deal.tenant_id,
                    DealDiligenceIssueRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    existing = {row.source_variance_id: row for row in existing_rows if row.source_variance_id is not None}
    production_work = None
    changed = 0
    for variance in variances:
        issue = existing.get(variance.id)
        evidence = await _variance_evidence(session, variance)
        fields = _issue_fields(deal, variance, evidence)
        if variance.status == "open" and variance.materiality == "material" and issue is None:
            from cyrenza.cre.professional_work import attach_component, ensure_deal_production_work

            actor_user_id = created_by_user_id or deal.created_by_user_id
            if not actor_user_id:
                raise ValueError("Material diligence production requires an attributable user")
            if production_work is None:
                production_work = await ensure_deal_production_work(
                    session,
                    deal=deal,
                    user_id=actor_user_id,
                    professional_work_id=professional_work_id,
                    assignment_type="diligence_review",
                    title="Material evidence reconciliation",
                    purpose="Resolve material discrepancies established by document reconciliation.",
                    expected_outputs=["material diligence findings"],
                )
            issue = DealDiligenceIssueRow(
                tenant_id=deal.tenant_id,
                workspace_id=deal.workspace_id,
                professional_work_id=production_work.id,
                deal_id=deal.id,
                source_variance_id=variance.id,
                status="open",
                **fields,
                created_by_user_id=created_by_user_id,
            )
            session.add(issue)
            await session.flush()
            await attach_component(
                session,
                work=production_work,
                component_type="diligence_issue",
                component_id=issue.id,
                role="finding",
                user_id=actor_user_id,
            )
            changed += 1
        elif variance.status == "open" and variance.materiality == "material" and issue is not None:
            if _update_generated_issue(issue, fields):
                changed += 1
        elif (
            variance.status == "open"
            and variance.materiality != "material"
            and issue is not None
            and issue.status not in {"resolved", "dismissed", "accepted_risk"}
        ):
            issue.status = "dismissed"
            issue.resolution = _AUTO_DEMOTED
            issue.resolved_at = datetime.now(UTC)
            changed += 1
        elif (
            variance.status in {"resolved", "dismissed"}
            and issue is not None
            and issue.status not in {"resolved", "dismissed", "accepted_risk"}
        ):
            issue.status = variance.status
            issue.resolution = variance.resolution or (f"Linked variance was {variance.status}.")
            issue.resolved_by_user_id = variance.resolved_by_user_id
            issue.resolved_at = variance.resolved_at or datetime.now(UTC)
            changed += 1

    live_variance_ids = {variance.id for variance in variances}
    for issue in existing_rows:
        if (
            issue.source_variance_id is None
            and _is_generated_issue(issue)
            and issue.status not in {"resolved", "dismissed", "accepted_risk"}
        ):
            issue.status = "dismissed"
            issue.resolution = _AUTO_REMOVED
            issue.resolved_at = datetime.now(UTC)
            changed += 1
        elif (
            issue.source_variance_id is not None
            and issue.source_variance_id not in live_variance_ids
            and _is_generated_issue(issue)
            and issue.status not in {"resolved", "dismissed", "accepted_risk"}
        ):
            issue.status = "dismissed"
            issue.resolution = _AUTO_REMOVED
            issue.resolved_at = datetime.now(UTC)
            changed += 1
    if changed:
        await session.flush()
    return changed


def _variance_title(variance: DealVarianceRow) -> str:
    subject, _, field = (variance.canonical_key or "").partition(":")
    label = (field or variance.category).replace("_", " ")
    return f"Reconcile {label}: {subject or 'source records'}"[:255]


def _issue_fields(deal: DealRow, variance: DealVarianceRow, evidence: list[dict]) -> dict:
    return {
        "title": _variance_title(variance),
        "category": _issue_category(variance),
        "severity": _issue_severity(deal, variance),
        "description": (
            f"{variance.left_label} reports {_display_value(variance.left_value)}; "
            f"{variance.right_label} reports {_display_value(variance.right_value)}."
        ),
        "impact": _issue_impact(deal, variance),
        "recommendation": _issue_recommendation(variance),
        "evidence": evidence,
    }


def _update_generated_issue(issue, fields: dict) -> bool:
    changed = False
    if issue.status == "dismissed" and issue.resolution in {
        _AUTO_DEMOTED,
        _AUTO_REMOVED,
    }:
        issue.status = "open"
        issue.resolution = None
        issue.resolved_by_user_id = None
        issue.resolved_at = None
        changed = True
    for field, value in fields.items():
        if getattr(issue, field) != value:
            setattr(issue, field, value)
            changed = True
    return changed


def _issue_category(variance: DealVarianceRow) -> str:
    key = variance.canonical_key or ""
    if "total_mismatch" in variance.category:
        return "source_integrity"
    if any(
        token in key
        for token in (
            "missing_lease",
            "missing_rent_roll",
            "expiration_date",
            "recovery_structure",
            "tenant_name",
        )
    ):
        return "lease_diligence"
    return "financial_reconciliation"


def _issue_severity(deal: DealRow, variance: DealVarianceRow) -> str:
    impact = variance.financial_impact
    target_price = deal.target_price
    if impact is not None and target_price:
        ratio = abs(impact) / abs(target_price)
        if ratio >= 0.02:
            return "critical"
    return "high"


def _issue_impact(deal: DealRow, variance: DealVarianceRow) -> str:
    if variance.financial_impact is not None:
        currency = variance.currency or deal.currency
        return f"Estimated financial impact: {currency} {variance.financial_impact}"
    if variance.difference_percent is not None:
        return (
            f"Source values differ by {variance.difference_percent}%. "
            "The affected underwriting input cannot be relied on until resolved."
        )
    return "The discrepancy can affect underwriting inputs and must be resolved."


def _issue_recommendation(variance: DealVarianceRow) -> str:
    key = variance.canonical_key or ""
    if "missing_lease" in key:
        return (
            "Obtain and abstract the executed lease or record why the rent-roll tenancy "
            "has no controlling lease before underwriting approval."
        )
    if "missing_rent_roll" in key:
        return (
            "Confirm whether the executed lease should be represented in the current rent "
            "roll, then correct the rent roll or document the exclusion."
        )
    if "expiration_date" in key:
        return (
            "Verify the controlling expiry date against the executed lease and amendments, "
            "then correct the normalized lease or rent-roll record."
        )
    if "base_rent" in key or variance.category == "rent_roll_vs_operating_statement":
        return (
            "Confirm the controlling rent amount, effective period, and collection basis; "
            "correct the structured source and rerun underwriting."
        )
    return (
        "Confirm the controlling source, correct the structured data, and record the "
        "conclusion before relying on the affected metric."
    )


def _is_generated_issue(issue: DealDiligenceIssueRow) -> bool:
    return any(isinstance(item, dict) and item.get("type") == "variance" for item in (issue.evidence or []))


async def _variance_evidence(session, variance: DealVarianceRow) -> list[dict]:
    evidence = [
        {
            "type": "variance",
            "variance_id": variance.id,
            "source_document_id": variance.source_document_id,
            "canonical_key": variance.canonical_key,
            "left_field_id": variance.left_field_id,
            "right_field_id": variance.right_field_id,
            "category": variance.category,
            "materiality": variance.materiality,
            "status": variance.status,
            "left_label": variance.left_label,
            "left_value": variance.left_value,
            "right_label": variance.right_label,
            "right_value": variance.right_value,
            "difference_amount": _string_value(variance.difference_amount),
            "difference_percent": _string_value(variance.difference_percent),
            "financial_impact": _string_value(variance.financial_impact),
            "currency": variance.currency,
        }
    ]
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
        if record is None or record.tenant_id != variance.tenant_id or record.deal_id != variance.deal_id:
            continue
        document = await session.get(DealDocumentRow, record.deal_document_id)
        file_row = await session.get(VaultFileRow, document.vault_file_id) if document is not None else None
        evidence.append(
            {
                "type": "source_record",
                "side": side,
                "record_type": record_type,
                "record_id": record.id,
                "deal_document_id": record.deal_document_id,
                "vault_file_id": document.vault_file_id if document else None,
                "filename": file_row.filename if file_row else None,
                "document_kind": document.document_kind if document else None,
                "as_of_date": str(document.as_of_date) if document and document.as_of_date else None,
                "effective_date": (str(document.effective_date) if document and document.effective_date else None),
                "source_locator": record.source_locator or {},
            }
        )
    if variance.source_document_id and len(evidence) == 1:
        document = await session.get(DealDocumentRow, variance.source_document_id)
        if document is not None:
            evidence.append(
                {
                    "type": "source_document",
                    "deal_document_id": document.id,
                    "vault_file_id": document.vault_file_id,
                    "document_kind": document.document_kind,
                }
            )
    return evidence


def _string_value(value) -> str | None:
    return str(value) if value is not None else None


def _display_value(value) -> str:
    if not isinstance(value, dict):
        return str(value)
    for key in ("value", "amount", "tenant_name", "suite"):
        if value.get(key) is not None:
            return str(value[key])
    if value.get("missing"):
        return "no matching record"
    return "a conflicting source value"
