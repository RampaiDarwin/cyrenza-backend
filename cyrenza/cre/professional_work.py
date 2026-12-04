"""Bounded CRE professional work and Deal-subject services.

This is not a workflow engine. It gives each real professional instruction one
durable identity, then links the native Tabular, Analysis, diligence and
deliverable records that fulfil that instruction.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.cre.taxonomy import (
    DEAL_PROPERTY_ROLES,
    PROFESSIONAL_ASSIGNMENT_SURFACES,
    PROFESSIONAL_WORK_SUBJECT_TYPES,
)
from cyrenza.models import (
    DealDiligenceIssueRow,
    DealDocumentInterpretationRunRow,
    DealDocumentRow,
    DealProductionDeliverableRow,
    DealPropertyLinkRow,
    DealRow,
    DealUnderwritingRunRow,
    DealValuationRunRow,
    LeaseRecordRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkRow,
    PropertyRow,
    TabularTableRow,
)

COMPONENT_TARGETS = {
    "document_interpretation_run": (
        DealDocumentInterpretationRunRow,
        "document_interpretation_run_id",
    ),
    "tabular": (TabularTableRow, "tabular_id"),
    "analysis_run": (DealUnderwritingRunRow, "analysis_run_id"),
    "valuation_run": (DealValuationRunRow, "valuation_run_id"),
    "diligence_issue": (DealDiligenceIssueRow, "diligence_issue_id"),
    "deliverable": (DealProductionDeliverableRow, "deliverable_id"),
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


async def resolve_deal_work_projection(
    session: AsyncSession,
    *,
    deal: DealRow,
    professional_work_id: str,
) -> ProfessionalWorkRow | None:
    """Resolve the one internal authority record for this Deal context."""

    if not professional_work_id:
        return None
    return await session.scalar(
        select(ProfessionalWorkRow).where(
            ProfessionalWorkRow.id == professional_work_id,
            ProfessionalWorkRow.tenant_id == deal.tenant_id,
            ProfessionalWorkRow.workspace_id == deal.workspace_id,
            ProfessionalWorkRow.deal_context_id == deal.id,
        )
    )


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


async def tabular_work_owners(session, *, review, lock: bool = False) -> list[ProfessionalWorkRow]:
    statement = select(ProfessionalWorkRow).where(
        or_(
            ProfessionalWorkRow.id == review.professional_work_id,
            ProfessionalWorkRow.id.in_(select(
                ProfessionalWorkComponentRow.professional_work_id,
            ).where(ProfessionalWorkComponentRow.tabular_id == review.id)),
        ),
        ProfessionalWorkRow.tenant_id == review.tenant_id,
        ProfessionalWorkRow.workspace_id == review.workspace_id,
    ).order_by(ProfessionalWorkRow.id).execution_options(populate_existing=True)
    if lock:
        statement = statement.with_for_update(of=ProfessionalWorkRow)
    return list((await session.scalars(statement)).unique().all())


async def require_mutable_tabular_work(session, *, review) -> None:
    owners = await tabular_work_owners(session, review=review, lock=True)
    if any(work.status in {"in_review", "accepted", "cancelled"} for work in owners):
        raise ProfessionalWorkConflictError(
            "Return or open a correction of the owning Work before changing its schedule",
        )


async def ensure_deal_production_work(
    session, *, deal: DealRow, user_id: str, professional_work_id: str | None,
    assignment_type: str, title: str, purpose: str, expected_outputs: list[str],
) -> ProfessionalWorkRow:
    """Resolve ownership before production; legacy explicit actions also create Work.

    This never creates a Deal. Callers already have an authorized transaction
    context and an explicit production instruction. Ownership is not inferred
    later from optional component links.
    """
    if professional_work_id:
        work = await resolve_deal_work_projection(
            session, deal=deal, professional_work_id=professional_work_id,
        )
        if work is None:
            raise ProfessionalWorkNotFoundError(
                "Professional work does not belong to this Deal",
            )
    else:
        work = await create_professional_work(
            session, deal=deal, user_id=user_id, assignment_type=assignment_type,
            subject_type="deal", title=title, purpose=purpose,
            expected_outputs=expected_outputs, owner_user_id=user_id,
        )
    authority = await session.scalar(select(ProfessionalWorkRow).where(
        ProfessionalWorkRow.id == work.id,
        ProfessionalWorkRow.tenant_id == deal.tenant_id,
        ProfessionalWorkRow.workspace_id == deal.workspace_id,
    ).with_for_update().execution_options(populate_existing=True))
    if authority is None or authority.status in {"in_review", "accepted", "cancelled"}:
        raise ProfessionalWorkConflictError("Submitted, accepted or cancelled Work cannot change production")
    return authority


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
    caller_role: str = "user",
) -> ProfessionalWorkRow:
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
    from cyrenza.cre.work_authority import create_work

    authority_subjects: list[dict[str, str]] = []
    authority_evidence: list[dict[str, str]] = []
    if subject_type == "deal":
        authority_subjects = [{
            "subject_type": "deal", "subject_id": deal.id, "role": "primary",
        }]
    elif subject_type in {"property", "property_group", "lease"}:
        authority_subjects = [
            {
                "subject_type": str(item["subject_type"]),
                "subject_id": str(item["subject_id"]),
                "role": str(item.get("role") or "supporting"),
            }
            for item in normalized_subjects
        ]
    else:
        for item in normalized_subjects:
            document = await session.get(DealDocumentRow, str(item["subject_id"]))
            if document is None:
                raise ProfessionalWorkNotFoundError("Document is not part of this Deal")
            authority_subjects.append({
                "subject_type": "document",
                "subject_id": document.vault_file_id,
                "role": str(item.get("role") or "supporting"),
            })
            authority_evidence.append({
                "vault_file_id": document.vault_file_id,
                "role": str(item.get("role") or "supporting"),
            })

    declared_outputs = list(expected_outputs or [])
    if not declared_outputs:
        declared_outputs = [{
            "tabular": "source-connected professional schedule",
            "assistant": "reviewable professional result",
        }[natural_surface(assignment_type)]]
    authority_work = await create_work(
        session,
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        user_id=user_id,
        assignment_type=assignment_type,
        title=title,
        purpose=purpose,
        instructions=instructions,
        subjects=authority_subjects,
        evidence=authority_evidence,
        expected_outputs=declared_outputs,
        responsibility_manifest={
            "completion_standard": "reviewable_work",
            "cyrenza_produces": ["source-connected reviewable professional work"],
            "client_provides": ["complete evidence", "approved assumptions"],
            "client_retains": ["professional judgment", "final authority"],
        },
        scope=scope,
        exclusions=exclusions,
        deal_context_id=deal.id,
        source_cutoff_at=source_cutoff_at,
        due_at=due_at,
        owner_user_id=owner_user_id,
        reviewer_user_id=reviewer_user_id,
        attention_reason=attention_reason,
        next_action=next_action,
        caller_role=caller_role,
    )
    return authority_work


async def attach_component(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    component_type: str,
    component_id: str,
    role: str,
    user_id: str,
) -> ProfessionalWorkComponentRow:
    authority_work = await session.scalar(
        select(ProfessionalWorkRow).where(
            ProfessionalWorkRow.id == work.id,
        ).with_for_update().execution_options(populate_existing=True),
    )
    if authority_work is None or authority_work.status in {
        "in_review", "accepted", "cancelled",
    }:
        raise ProfessionalWorkConflictError(
            "Submitted, accepted or cancelled Work cannot receive new components",
        )
    try:
        model, target_field = COMPONENT_TARGETS[component_type]
    except KeyError as exc:
        raise ValueError(f"Unsupported professional work component: {component_type}") from exc
    component: Any = await session.get(model, component_id)
    if (
        component is None
        or component.tenant_id != work.tenant_id
        or component.deal_id != work.deal_context_id
    ):
        raise ProfessionalWorkNotFoundError(
            f"{component_type.replace('_', ' ').title()} does not belong to this Deal",
        )
    direct_owner = getattr(component, "professional_work_id", None)
    if direct_owner is not None and direct_owner != work.id:
        raise ProfessionalWorkConflictError(
            f"{component_type.replace('_', ' ').title()} is owned by different Professional Work",
        )
    target_column = getattr(ProfessionalWorkComponentRow, target_field)
    existing = await session.scalar(select(ProfessionalWorkComponentRow).where(
        ProfessionalWorkComponentRow.professional_work_id == work.id,
        target_column == component_id,
    ))
    if existing is not None:
        return existing
    values = {
        "tenant_id": work.tenant_id,
        "workspace_id": work.workspace_id,
        "professional_work_id": work.id,
        "component_type": component_type,
        "role": role,
        "created_by_user_id": user_id,
        target_field: component_id,
    }
    row = ProfessionalWorkComponentRow(**values)
    session.add(row)
    await session.flush()
    if component_type == "document_interpretation_run":
        from cyrenza.cre.work_authority import admit_evidence

        interpretation = component
        document = await session.get(
            DealDocumentRow, interpretation.deal_document_id,
        )
        if document is not None:
            await admit_evidence(
                session,
                work=authority_work,
                user_id=user_id,
                caller_role="user",
                vault_file_id=document.vault_file_id,
                role="primary" if document.is_primary else "supporting",
                reason="Evidence admitted through document interpretation",
            )
    return row


async def transition_professional_work(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    deal: DealRow,
    user_id: str,
    status: str,
    change_summary: str,
) -> ProfessionalWorkRow:
    """Advance a native work component and its owning instruction together."""
    authority = await session.get(ProfessionalWorkRow, work.id)
    if authority is None:
        raise ProfessionalWorkConflictError(
            "The authoritative Professional Work record is unavailable",
        )
    projected_status = "completed" if authority.status == "accepted" else authority.status
    if projected_status == status:
        return work
    from cyrenza.cre.work_authority import submit_work, update_work

    if status == "in_review":
        return await submit_work(
            session,
            work=authority,
            user_id=user_id,
            expected_version=authority.version,
            note=change_summary,
        )
    return await update_work(
        session,
        work=authority,
        user_id=user_id,
        changes={"status": status},
        expected_version=authority.version,
        change_summary=change_summary,
    )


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


__all__ = [
    "ProfessionalWorkConflictError",
    "ProfessionalWorkNotFoundError",
    "attach_component",
    "create_professional_work",
    "link_property_to_deal",
    "list_deal_property_links",
    "natural_surface",
    "resolve_deal_work_projection",
    "transition_professional_work",
    "unlink_property_from_deal",
]
