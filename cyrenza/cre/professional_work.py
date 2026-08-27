"""Bounded CRE professional work and Deal-subject services.

This is not a workflow engine. It gives each real professional instruction one
durable identity, then links the native Tabular, Analysis, diligence and
deliverable records that fulfil that instruction.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.cre.taxonomy import (
    DEAL_PROPERTY_ROLES,
    PROFESSIONAL_ASSIGNMENT_SURFACES,
    PROFESSIONAL_WORK_STATUSES,
    PROFESSIONAL_WORK_SUBJECT_TYPES,
)
from cyrenza.models import (
    DealDiligenceIssueRow,
    DealDocumentInterpretationRunRow,
    DealDocumentRow,
    DealProductionDeliverableRow,
    DealProfessionalWorkComponentRow,
    DealProfessionalWorkRevisionRow,
    DealProfessionalWorkRow,
    DealProfessionalWorkSubjectRow,
    DealPropertyLinkRow,
    DealRow,
    DealTabularReviewRow,
    DealUnderwritingRunRow,
    DealValuationRunRow,
    LeaseRecordRow,
    PropertyRow,
)

SUBJECT_TARGET_FIELDS = {
    "property": "property_id",
    "lease": "lease_record_id",
    "document": "deal_document_id",
}
COMPONENT_TARGETS = {
    "document_interpretation_run": (
        DealDocumentInterpretationRunRow,
        "document_interpretation_run_id",
    ),
    "tabular_review": (DealTabularReviewRow, "tabular_review_id"),
    "analysis_run": (DealUnderwritingRunRow, "analysis_run_id"),
    "valuation_run": (DealValuationRunRow, "valuation_run_id"),
    "diligence_issue": (DealDiligenceIssueRow, "diligence_issue_id"),
    "deliverable": (DealProductionDeliverableRow, "deliverable_id"),
}
WORK_TRANSITIONS = {
    "scoped": {"in_progress", "in_review", "cancelled"},
    "in_progress": {"in_review", "completed", "cancelled"},
    "in_review": {"in_progress", "completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


class ProfessionalWorkConflictError(ValueError):
    """The requested mutation conflicts with authoritative Deal work."""


class ProfessionalWorkNotFoundError(LookupError):
    """A referenced subject or component does not belong to the Deal."""


def natural_surface(assignment_type: str) -> str:
    try:
        return PROFESSIONAL_ASSIGNMENT_SURFACES[assignment_type]
    except KeyError as exc:
        raise ValueError(f"Unsupported professional assignment type: {assignment_type}") from exc


async def link_property_to_deal(
    session: AsyncSession,
    *,
    deal: DealRow,
    property_row: PropertyRow,
    user_id: str,
    role: str = "included_asset",
    is_primary: bool = False,
    position: int | None = None,
) -> DealPropertyLinkRow:
    if role not in DEAL_PROPERTY_ROLES:
        raise ValueError(f"Unsupported Deal Property role: {role}")
    if (
        property_row.tenant_id != deal.tenant_id
        or property_row.workspace_id != deal.workspace_id
    ):
        raise ValueError("Property and Deal must belong to the same workspace")
    existing = await session.scalar(select(DealPropertyLinkRow).where(
        DealPropertyLinkRow.deal_id == deal.id,
        DealPropertyLinkRow.property_id == property_row.id,
    ))
    current_count = len(await list_deal_property_links(session, deal=deal))
    make_primary = (
        is_primary
        or role == "primary"
        or (current_count == 0 and deal.property_id is None)
    )
    if existing is not None:
        if make_primary:
            await _set_primary_property_link(session, deal=deal, link=existing)
        elif role != "primary":
            existing.role = role
        if position is not None:
            existing.position = position
        await session.flush()
        return existing
    if position is None:
        position = current_count
    row = DealPropertyLinkRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        property_id=property_row.id,
        role=role if not make_primary else "included_asset",
        is_primary=False,
        position=position,
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    if make_primary:
        await _set_primary_property_link(session, deal=deal, link=row)
    return row


async def _set_primary_property_link(
    session: AsyncSession,
    *,
    deal: DealRow,
    link: DealPropertyLinkRow,
) -> None:
    rows = await list_deal_property_links(session, deal=deal)
    for row in rows:
        if row.id == link.id:
            continue
        if row.is_primary:
            row.is_primary = False
            if row.role == "primary":
                row.role = "included_asset"
    await session.flush()
    link.is_primary = True
    link.role = "primary"
    deal.property_id = link.property_id
    await session.flush()


async def list_deal_property_links(
    session: AsyncSession,
    *,
    deal: DealRow,
) -> list[DealPropertyLinkRow]:
    return list((await session.scalars(
        select(DealPropertyLinkRow)
        .where(
            DealPropertyLinkRow.tenant_id == deal.tenant_id,
            DealPropertyLinkRow.deal_id == deal.id,
        )
        .order_by(
            DealPropertyLinkRow.is_primary.desc(),
            DealPropertyLinkRow.position,
            DealPropertyLinkRow.created_at,
        )
    )).all())


async def unlink_property_from_deal(
    session: AsyncSession,
    *,
    deal: DealRow,
    link: DealPropertyLinkRow,
) -> None:
    rows = await list_deal_property_links(session, deal=deal)
    if link.is_primary and len(rows) > 1:
        raise ProfessionalWorkConflictError(
            "Choose another primary Property before removing this one",
        )
    await session.delete(link)
    if link.is_primary:
        deal.property_id = None
    await session.flush()


async def create_professional_work(
    session: AsyncSession,
    *,
    deal: DealRow,
    user_id: str,
    assignment_type: str,
    subject_type: str,
    title: str,
    purpose: str,
    instructions: str | None = None,
    scope: dict[str, Any] | None = None,
    exclusions: list[str] | None = None,
    expected_outputs: list[str] | None = None,
    subjects: list[dict[str, str]] | None = None,
    source_cutoff_at: datetime | None = None,
    due_at: datetime | None = None,
    owner_user_id: str | None = None,
    reviewer_user_id: str | None = None,
    attention_reason: str | None = None,
    next_action: str | None = None,
) -> DealProfessionalWorkRow:
    natural_surface(assignment_type)
    if subject_type not in PROFESSIONAL_WORK_SUBJECT_TYPES:
        raise ValueError(f"Unsupported professional work subject type: {subject_type}")
    if not title.strip() or not purpose.strip():
        raise ValueError("Professional work requires a title and end purpose")
    if due_at and source_cutoff_at and due_at < source_cutoff_at:
        raise ValueError("due_at cannot precede source_cutoff_at")
    normalized_subjects = list(subjects or [])
    await _validate_subjects(
        session, deal=deal, subject_type=subject_type, subjects=normalized_subjects,
    )
    row = DealProfessionalWorkRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        assignment_type=assignment_type,
        subject_type=subject_type,
        title=title.strip(),
        purpose=purpose.strip(),
        instructions=instructions,
        status="scoped",
        scope=dict(scope or {}),
        exclusions=list(exclusions or []),
        expected_outputs=list(expected_outputs or []),
        source_cutoff_at=source_cutoff_at,
        due_at=due_at,
        owner_user_id=owner_user_id,
        reviewer_user_id=reviewer_user_id,
        attention_reason=attention_reason,
        next_action=next_action,
        version=1,
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    await _replace_subjects(
        session, work=row, subjects=normalized_subjects, user_id=user_id,
    )
    await _record_revision(
        session,
        work=row,
        subjects=await list_work_subjects(session, work=row),
        user_id=user_id,
        change_summary="Professional work scoped",
    )
    return row


async def update_professional_work(
    session: AsyncSession,
    *,
    work: DealProfessionalWorkRow,
    deal: DealRow,
    user_id: str,
    changes: dict[str, Any],
    expected_version: int,
    change_summary: str,
) -> DealProfessionalWorkRow:
    if work.version != expected_version:
        raise ProfessionalWorkConflictError(
            f"Professional work changed from version {expected_version} to {work.version}",
        )
    if work.status in {"completed", "cancelled"}:
        raise ProfessionalWorkConflictError(
            "Completed or cancelled professional work cannot be changed",
        )
    subjects = changes.pop("subjects", None)
    next_subject_type = str(changes.get("subject_type") or work.subject_type)
    if subjects is not None:
        await _validate_subjects(
            session, deal=deal, subject_type=next_subject_type, subjects=subjects,
        )
    elif "subject_type" in changes and next_subject_type != work.subject_type:
        raise ValueError("Changing subject_type requires replacement subjects")
    next_status = changes.get("status")
    if next_status is not None:
        if next_status not in PROFESSIONAL_WORK_STATUSES:
            raise ValueError(f"Unsupported professional work status: {next_status}")
        if next_status != work.status and next_status not in WORK_TRANSITIONS[work.status]:
            raise ProfessionalWorkConflictError(
                f"Professional work cannot move from {work.status} to {next_status}",
            )
    if "assignment_type" in changes:
        natural_surface(str(changes["assignment_type"]))
    next_due_at = changes.get("due_at", work.due_at)
    next_source_cutoff_at = changes.get("source_cutoff_at", work.source_cutoff_at)
    if (
        next_due_at is not None
        and next_source_cutoff_at is not None
        and next_due_at < next_source_cutoff_at
    ):
        raise ValueError("due_at cannot precede source_cutoff_at")
    for field_name, value in changes.items():
        setattr(work, field_name, value)
    if next_status == "in_progress" and work.started_at is None:
        work.started_at = datetime.now(UTC)
    if next_status == "completed":
        work.completed_at = datetime.now(UTC)
    work.version += 1
    if subjects is not None:
        await _replace_subjects(session, work=work, subjects=subjects, user_id=user_id)
    await session.flush()
    await _record_revision(
        session,
        work=work,
        subjects=await list_work_subjects(session, work=work),
        user_id=user_id,
        change_summary=change_summary,
    )
    return work


async def list_work_subjects(
    session: AsyncSession,
    *,
    work: DealProfessionalWorkRow,
) -> list[DealProfessionalWorkSubjectRow]:
    return list((await session.scalars(
        select(DealProfessionalWorkSubjectRow)
        .where(DealProfessionalWorkSubjectRow.professional_work_id == work.id)
        .order_by(DealProfessionalWorkSubjectRow.position)
    )).all())


async def attach_component(
    session: AsyncSession,
    *,
    work: DealProfessionalWorkRow,
    component_type: str,
    component_id: str,
    role: str,
    user_id: str,
) -> DealProfessionalWorkComponentRow:
    if work.status in {"completed", "cancelled"}:
        raise ProfessionalWorkConflictError(
            "Completed or cancelled professional work cannot receive components",
        )
    try:
        model, target_field = COMPONENT_TARGETS[component_type]
    except KeyError as exc:
        raise ValueError(f"Unsupported professional work component: {component_type}") from exc
    component: Any = await session.get(model, component_id)
    if (
        component is None
        or component.tenant_id != work.tenant_id
        or component.deal_id != work.deal_id
    ):
        raise ProfessionalWorkNotFoundError(
            f"{component_type.replace('_', ' ').title()} does not belong to this Deal",
        )
    target_column = getattr(DealProfessionalWorkComponentRow, target_field)
    existing = await session.scalar(select(DealProfessionalWorkComponentRow).where(
        DealProfessionalWorkComponentRow.professional_work_id == work.id,
        target_column == component_id,
    ))
    if existing is not None:
        return existing
    values = {
        "tenant_id": work.tenant_id,
        "workspace_id": work.workspace_id,
        "deal_id": work.deal_id,
        "professional_work_id": work.id,
        "component_type": component_type,
        "role": role,
        "created_by_user_id": user_id,
        target_field: component_id,
    }
    row = DealProfessionalWorkComponentRow(**values)
    session.add(row)
    await session.flush()
    return row


async def transition_professional_work(
    session: AsyncSession,
    *,
    work: DealProfessionalWorkRow,
    deal: DealRow,
    user_id: str,
    status: str,
    change_summary: str,
) -> DealProfessionalWorkRow:
    """Advance a native work component and its owning instruction together."""
    if work.status == status:
        return work
    return await update_professional_work(
        session,
        work=work,
        deal=deal,
        user_id=user_id,
        changes={"status": status},
        expected_version=work.version,
        change_summary=change_summary,
    )


async def list_work_components(
    session: AsyncSession,
    *,
    work: DealProfessionalWorkRow,
) -> list[DealProfessionalWorkComponentRow]:
    return list((await session.scalars(
        select(DealProfessionalWorkComponentRow)
        .where(DealProfessionalWorkComponentRow.professional_work_id == work.id)
        .order_by(DealProfessionalWorkComponentRow.created_at)
    )).all())


async def _validate_subjects(
    session: AsyncSession,
    *,
    deal: DealRow,
    subject_type: str,
    subjects: list[dict[str, str]],
) -> None:
    counts = {
        "deal": (0, 0),
        "property": (1, 1),
        "property_group": (2, 500),
        "lease": (1, 5000),
        "document_set": (1, 5000),
    }
    minimum, maximum = counts[subject_type]
    if not minimum <= len(subjects) <= maximum:
        if subject_type == "deal":
            raise ValueError("Deal-subject work must not provide separate subject rows")
        raise ValueError(f"{subject_type} work requires between {minimum} and {maximum} subjects")
    expected_native = {
        "property": "property",
        "property_group": "property",
        "lease": "lease",
        "document_set": "document",
    }.get(subject_type)
    seen: set[str] = set()
    for item in subjects:
        native_type = str(item.get("subject_type") or "")
        subject_id = str(item.get("subject_id") or "")
        if native_type != expected_native or not subject_id:
            raise ValueError(f"{subject_type} work requires {expected_native} subject references")
        if subject_id in seen:
            raise ValueError("Professional work subjects must be unique")
        seen.add(subject_id)
        if native_type == "property":
            link = await session.scalar(select(DealPropertyLinkRow.id).where(
                DealPropertyLinkRow.deal_id == deal.id,
                DealPropertyLinkRow.property_id == subject_id,
            ))
            if link is None and deal.property_id != subject_id:
                raise ProfessionalWorkNotFoundError("Property is not part of this Deal")
        elif native_type == "lease":
            lease_row = await session.get(LeaseRecordRow, subject_id)
            if (
                lease_row is None
                or lease_row.tenant_id != deal.tenant_id
                or lease_row.deal_id != deal.id
            ):
                raise ProfessionalWorkNotFoundError("Lease is not part of this Deal")
        else:
            document_row = await session.get(DealDocumentRow, subject_id)
            if (
                document_row is None
                or document_row.tenant_id != deal.tenant_id
                or document_row.deal_id != deal.id
            ):
                raise ProfessionalWorkNotFoundError("Document is not part of this Deal")


async def _replace_subjects(
    session: AsyncSession,
    *,
    work: DealProfessionalWorkRow,
    subjects: list[dict[str, str]],
    user_id: str,
) -> None:
    existing = await list_work_subjects(session, work=work)
    for row in existing:
        await session.delete(row)
    for position, item in enumerate(subjects):
        native_type = str(item["subject_type"])
        target_field = SUBJECT_TARGET_FIELDS[native_type]
        values = {
            "tenant_id": work.tenant_id,
            "workspace_id": work.workspace_id,
            "deal_id": work.deal_id,
            "professional_work_id": work.id,
            "subject_type": native_type,
            "role": str(item.get("role") or ("primary" if position == 0 else "supporting")),
            "position": position,
            "created_by_user_id": user_id,
            target_field: str(item["subject_id"]),
        }
        session.add(DealProfessionalWorkSubjectRow(**values))
    await session.flush()


async def _record_revision(
    session: AsyncSession,
    *,
    work: DealProfessionalWorkRow,
    subjects: list[DealProfessionalWorkSubjectRow],
    user_id: str,
    change_summary: str,
) -> None:
    snapshot = {
        "assignment_type": work.assignment_type,
        "subject_type": work.subject_type,
        "title": work.title,
        "purpose": work.purpose,
        "instructions": work.instructions,
        "status": work.status,
        "scope": work.scope or {},
        "exclusions": work.exclusions or [],
        "expected_outputs": work.expected_outputs or [],
        "source_cutoff_at": work.source_cutoff_at.isoformat() if work.source_cutoff_at else None,
        "due_at": work.due_at.isoformat() if work.due_at else None,
        "owner_user_id": work.owner_user_id,
        "reviewer_user_id": work.reviewer_user_id,
        "attention_reason": work.attention_reason,
        "next_action": work.next_action,
        "subjects": [serialize_subject(row) for row in subjects],
    }
    session.add(DealProfessionalWorkRevisionRow(
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        deal_id=work.deal_id,
        professional_work_id=work.id,
        version=work.version,
        snapshot=snapshot,
        change_summary=change_summary,
        changed_by_user_id=user_id,
    ))
    await session.flush()


def serialize_subject(row: DealProfessionalWorkSubjectRow) -> dict[str, Any]:
    subject_id = row.property_id or row.lease_record_id or row.deal_document_id
    return {
        "subject_id": subject_id,
        "subject_type": row.subject_type,
        "role": row.role,
        "position": row.position,
    }


def serialize_component(row: DealProfessionalWorkComponentRow) -> dict[str, Any]:
    component_id = (
        row.document_interpretation_run_id
        or row.tabular_review_id
        or row.analysis_run_id
        or row.valuation_run_id
        or row.diligence_issue_id
        or row.deliverable_id
    )
    return {
        "component_id": component_id,
        "component_type": row.component_type,
        "role": row.role,
        "created_at": row.created_at,
    }


__all__ = [
    "ProfessionalWorkConflictError",
    "ProfessionalWorkNotFoundError",
    "attach_component",
    "create_professional_work",
    "link_property_to_deal",
    "list_deal_property_links",
    "list_work_components",
    "list_work_subjects",
    "natural_surface",
    "serialize_component",
    "serialize_subject",
    "transition_professional_work",
    "unlink_property_from_deal",
    "update_professional_work",
]
