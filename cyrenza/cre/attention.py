"""Canonical customer-facing attention contract for professional CRE work.

The production engines keep their own domain states.  This module composes
only the material conditions a professional must understand or act on, so the
frontend never has to infer responsibility from raw statuses.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select

from cyrenza.models import (
    DealApprovalCheckpointRow,
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealProductionExceptionRow,
    DealProfessionalWorkRow,
    DealVarianceRow,
)


async def deal_attention_items(
    session: Any,
    *,
    tenant_id: str,
    deal_id: str,
    current_user_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return stable, typed attention items ordered by professional urgency."""

    items: list[dict[str, Any]] = []

    documents = list((await session.scalars(select(DealDocumentRow).where(
        DealDocumentRow.tenant_id == tenant_id,
        DealDocumentRow.deal_id == deal_id,
        DealDocumentRow.relevance_status != "irrelevant",
    ))).all())
    for row in documents:
        if row.extraction_status in {"failed", "error"}:
            items.append(_item(
                object_type="document",
                object_id=row.id,
                deal_id=deal_id,
                reason_code="document_processing_failed",
                message=f"{row.document_kind.replace('_', ' ').title()} could not be processed.",
                expected_actor_type="system",
                blocking=True,
                action_code="inspect_document_failure",
                action_target=f"/deals/{deal_id}/deal-room?document={row.id}",
                source={"deal_document_id": row.id},
                updated_at=row.updated_at,
            ))
        elif row.review_status not in {"approved", "corrected", "system_validated"} and (
            row.extraction_status in {"extracted", "completed"}
        ):
            items.append(_item(
                object_type="document",
                object_id=row.id,
                deal_id=deal_id,
                reason_code="document_requires_review",
                message=f"Review the interpreted {row.document_kind.replace('_', ' ')} evidence.",
                expected_actor_type="role",
                expected_actor_role="professional",
                blocking=False,
                action_code="review_document",
                action_target=f"/deals/{deal_id}/deal-room?document={row.id}",
                source={"deal_document_id": row.id},
                updated_at=row.updated_at,
            ))

    variances = list((await session.scalars(select(DealVarianceRow).where(
        DealVarianceRow.tenant_id == tenant_id,
        DealVarianceRow.deal_id == deal_id,
        DealVarianceRow.status == "open",
        DealVarianceRow.materiality == "material",
    ))).all())
    for row in variances:
        items.append(_item(
            object_type="variance",
            object_id=row.id,
            deal_id=deal_id,
            reason_code="material_variance",
            message=f"Resolve the material {row.category.replace('_', ' ')} variance.",
            expected_actor_type="role",
            expected_actor_role="professional",
            blocking=True,
            action_code="resolve_variance",
            action_target=f"/deals/{deal_id}/work?variance={row.id}",
            source={"deal_document_id": row.source_document_id} if row.source_document_id else None,
            updated_at=row.updated_at,
        ))

    issues = list((await session.scalars(select(DealDiligenceIssueRow).where(
        DealDiligenceIssueRow.tenant_id == tenant_id,
        DealDiligenceIssueRow.deal_id == deal_id,
        DealDiligenceIssueRow.status.in_({"open", "in_review"}),
    ))).all())
    for row in issues:
        items.append(_item(
            object_type="diligence_issue",
            object_id=row.id,
            deal_id=deal_id,
            reason_code="diligence_issue",
            message=row.title,
            expected_actor_type="user" if row.owner_user_id else "role",
            expected_actor_user_id=row.owner_user_id,
            expected_actor_role=None if row.owner_user_id else "professional",
            blocking=row.severity in {"critical", "high"},
            action_code="resolve_diligence_issue",
            action_target=f"/deals/{deal_id}/work?issue={row.id}",
            source={"variance_id": row.source_variance_id} if row.source_variance_id else None,
            updated_at=row.updated_at,
        ))

    exceptions = list((await session.scalars(select(DealProductionExceptionRow).where(
        DealProductionExceptionRow.tenant_id == tenant_id,
        DealProductionExceptionRow.deal_id == deal_id,
        DealProductionExceptionRow.status == "open",
    ))).all())
    for row in exceptions:
        customer_action = row.route in {"client_evidence", "professional_judgment"}
        items.append(_item(
            object_type="production_exception",
            object_id=row.id,
            deal_id=deal_id,
            reason_code=row.category,
            message=row.title,
            expected_actor_type=("user" if row.assigned_user_id else "role") if customer_action else "system",
            expected_actor_user_id=row.assigned_user_id if customer_action else None,
            expected_actor_role=(
                "professional" if customer_action and not row.assigned_user_id else None
            ),
            blocking=row.severity in {"critical", "high"} or row.route == "system_production",
            action_code="resolve_production_exception" if customer_action else "inspect_failure",
            action_target=f"/deals/{deal_id}/deal-room?exception={row.id}",
            source={"deal_document_id": row.deal_document_id},
            updated_at=row.updated_at,
        ))

    work_rows = list((await session.scalars(select(DealProfessionalWorkRow).where(
        DealProfessionalWorkRow.tenant_id == tenant_id,
        DealProfessionalWorkRow.deal_id == deal_id,
        DealProfessionalWorkRow.status.notin_({"completed", "accepted", "cancelled"}),
        DealProfessionalWorkRow.attention_reason.is_not(None),
    ))).all())
    for row in work_rows:
        expected_user_id = row.reviewer_user_id if row.status in {"ready_for_review", "in_review"} else row.owner_user_id
        items.append(_item(
            object_type="professional_work",
            object_id=row.id,
            deal_id=deal_id,
            reason_code="professional_work_attention",
            message=row.attention_reason or row.next_action or f"{row.title} requires attention.",
            expected_actor_type="user" if expected_user_id else "role",
            expected_actor_user_id=expected_user_id,
            expected_actor_role=None if expected_user_id else "professional",
            blocking=row.status == "blocked",
            action_code="open_professional_work",
            action_target=f"/deals/{deal_id}/work/{row.id}",
            updated_at=row.updated_at,
        ))

    checkpoints = list((await session.scalars(select(DealApprovalCheckpointRow).where(
        DealApprovalCheckpointRow.tenant_id == tenant_id,
        DealApprovalCheckpointRow.deal_id == deal_id,
        DealApprovalCheckpointRow.status == "pending",
    ))).all())
    for row in checkpoints:
        items.append(_item(
            object_type="approval_checkpoint",
            object_id=row.id,
            deal_id=deal_id,
            reason_code="decision_approval_required",
            message=f"{row.name} approval is required.",
            expected_actor_type="user" if row.assigned_user_id else "role",
            expected_actor_user_id=row.assigned_user_id,
            expected_actor_role=None if row.assigned_user_id else row.required_role,
            blocking=True,
            action_code="complete_approval_checkpoint",
            action_target=f"/deals/{deal_id}/decisions/{row.decision_package_id}",
            updated_at=row.updated_at,
        ))

    for item in items:
        item["is_mine"] = bool(
            current_user_id
            and item["expected_actor"]["user_id"] == current_user_id
        )
    priority = {True: 0, False: 1}
    items.sort(key=lambda value: (
        priority[value["blocking"]],
        0 if value["is_mine"] else 1,
        -value["updated_at"].timestamp(),
        value["attention_id"],
    ))
    return items


def _item(
    *,
    object_type: str,
    object_id: str,
    deal_id: str,
    reason_code: str,
    message: str,
    expected_actor_type: str,
    blocking: bool,
    action_code: str,
    action_target: str,
    updated_at: Any,
    expected_actor_user_id: str | None = None,
    expected_actor_role: str | None = None,
    source: dict[str, Any] | None = None,
    current_user_id: str | None = None,
) -> dict[str, Any]:
    return {
        "attention_id": f"{object_type}:{object_id}",
        "object_type": object_type,
        "object_id": object_id,
        "deal_id": deal_id,
        "reason_code": reason_code,
        "professional_message": message,
        "expected_actor": {
            "type": expected_actor_type,
            "user_id": expected_actor_user_id,
            "role": expected_actor_role,
        },
        "is_mine": bool(
            current_user_id and expected_actor_user_id == current_user_id
        ),
        "blocking": blocking,
        "action": {"code": action_code, "target": action_target},
        "supporting_source": source,
        "updated_at": updated_at,
    }


__all__ = ["deal_attention_items"]
