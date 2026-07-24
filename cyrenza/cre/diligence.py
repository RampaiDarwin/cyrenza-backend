"""CRE diligence issue register services."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select

from cyrenza.models import DealDiligenceIssueRow, DealRow, DealVarianceRow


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
                    f"{variance.left_label} reports {variance.left_value}; "
                    f"{variance.right_label} reports {variance.right_value}."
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
                evidence=[
                    {
                        "type": "variance",
                        "variance_id": variance.id,
                        "source_document_id": variance.source_document_id,
                        "canonical_key": variance.canonical_key,
                    }
                ],
                created_by_user_id=created_by_user_id,
            ))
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
