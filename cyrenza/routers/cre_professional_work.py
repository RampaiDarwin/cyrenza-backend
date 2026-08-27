"""Typed Deal subjects and bounded professional-work APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, or_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.professional_work import (
    ProfessionalWorkConflictError,
    ProfessionalWorkNotFoundError,
    attach_component,
    create_professional_work,
    link_property_to_deal,
    list_deal_property_links,
    list_work_components,
    list_work_subjects,
    natural_surface,
    serialize_component,
    serialize_subject,
    unlink_property_from_deal,
    update_professional_work,
)
from cyrenza.cre.taxonomy import (
    PROFESSIONAL_ASSIGNMENT_SURFACES,
    PROFESSIONAL_WORK_STATUSES,
    PROFESSIONAL_WORK_SUBJECT_TYPES,
)
from cyrenza.models import (
    DealProfessionalWorkComponentRow,
    DealProfessionalWorkRevisionRow,
    DealProfessionalWorkRow,
    DealPropertyLinkRow,
    DealRow,
    PropertyRow,
    UserRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)

router = APIRouter(tags=["cre-professional-work"])

PropertyLinkRole = Literal["primary", "included_asset", "collateral", "related"]
WorkSubjectType = Literal["deal", "property", "property_group", "lease", "document_set"]
NativeSubjectType = Literal["property", "lease", "document"]
WorkStatus = Literal["scoped", "in_progress", "in_review", "completed", "cancelled"]
ComponentType = Literal["tabular_review", "analysis_run", "diligence_issue", "deliverable"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class WorkSubjectInput(_StrictModel):
    subject_type: NativeSubjectType
    subject_id: str = Field(..., min_length=1, max_length=36)
    role: Literal["primary", "supporting"] = "primary"


class ProfessionalWorkCreate(_StrictModel):
    assignment_type: str = Field(..., min_length=2, max_length=64)
    subject_type: WorkSubjectType
    subjects: list[WorkSubjectInput] = Field(default_factory=list, max_length=5000)
    title: str = Field(..., min_length=2, max_length=255)
    purpose: str = Field(..., min_length=3, max_length=10000)
    instructions: str | None = Field(None, max_length=12000)
    scope: dict[str, Any] = Field(default_factory=dict)
    exclusions: list[str] = Field(default_factory=list, max_length=100)
    expected_outputs: list[str] = Field(default_factory=list, max_length=50)
    source_cutoff_at: datetime | None = None
    due_at: datetime | None = None
    owner_user_id: str | None = Field(None, max_length=36)
    reviewer_user_id: str | None = Field(None, max_length=36)
    attention_reason: str | None = Field(None, max_length=4000)
    next_action: str | None = Field(None, max_length=2000)


class ProfessionalWorkPatch(_StrictModel):
    expected_version: int = Field(..., ge=1)
    change_summary: str = Field(..., min_length=3, max_length=4000)
    assignment_type: str | None = Field(None, min_length=2, max_length=64)
    subject_type: WorkSubjectType | None = None
    subjects: list[WorkSubjectInput] | None = Field(None, max_length=5000)
    title: str | None = Field(None, min_length=2, max_length=255)
    purpose: str | None = Field(None, min_length=3, max_length=10000)
    instructions: str | None = Field(None, max_length=12000)
    status: WorkStatus | None = None
    scope: dict[str, Any] | None = None
    exclusions: list[str] | None = Field(None, max_length=100)
    expected_outputs: list[str] | None = Field(None, max_length=50)
    source_cutoff_at: datetime | None = None
    due_at: datetime | None = None
    owner_user_id: str | None = Field(None, max_length=36)
    reviewer_user_id: str | None = Field(None, max_length=36)
    attention_reason: str | None = Field(None, max_length=4000)
    next_action: str | None = Field(None, max_length=2000)


class ProfessionalWorkComponentAttach(_StrictModel):
    component_type: ComponentType
    component_id: str = Field(..., min_length=1, max_length=36)
    role: Literal["primary", "supporting", "finding", "output"] = "primary"


class ProfessionalWorkCapabilities(BaseModel):
    can_edit: bool
    can_attach_components: bool
    can_complete: bool
    can_cancel: bool
    can_submit_for_review: bool
    can_review: bool


class ProfessionalWorkSubjectResponse(BaseModel):
    subject_id: str
    subject_type: str
    role: str
    position: int


class ProfessionalWorkComponentResponse(BaseModel):
    component_id: str
    component_type: str
    role: str
    created_at: datetime


class ProfessionalWorkSummaryResponse(BaseModel):
    professional_work_id: str
    deal_id: str
    workspace_id: str
    assignment_type: str
    subject_type: str
    title: str
    purpose: str
    natural_surface: Literal["tabular", "analysis", "diligence", "deliverable"]
    status: str
    expected_outputs: list[Any]
    owner_user_id: str | None
    reviewer_user_id: str | None
    action_required_by_user_id: str | None
    needs_attention: bool
    attention_reason: str | None
    next_action: str | None
    due_at: datetime | None
    version: int
    component_counts: dict[str, int]
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime
    capabilities: ProfessionalWorkCapabilities


class ProfessionalWorkDetailResponse(ProfessionalWorkSummaryResponse):
    instructions: str | None
    scope: dict[str, Any]
    exclusions: list[Any]
    source_cutoff_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    subjects: list[ProfessionalWorkSubjectResponse]
    components: list[ProfessionalWorkComponentResponse]


class ProfessionalWorkEnvelope(BaseModel):
    professional_work: ProfessionalWorkDetailResponse


class ProfessionalWorkListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    items: list[ProfessionalWorkSummaryResponse]


class ProfessionalWorkRevisionResponse(BaseModel):
    revision_id: str
    version: int
    snapshot: dict[str, Any]
    change_summary: str
    changed_by_user_id: str
    created_at: datetime


class ProfessionalWorkContractResponse(BaseModel):
    assignment_types: dict[str, str]
    subject_types: list[str]
    statuses: list[str]
    component_types: list[str]
    type_axes: dict[str, str]
    deal_composition: dict[str, Any]


class DealPropertyLinkCreate(_StrictModel):
    property_id: str = Field(..., min_length=1, max_length=36)
    role: PropertyLinkRole = "included_asset"
    is_primary: bool = False
    position: int | None = Field(None, ge=0, le=10000)

    @model_validator(mode="after")
    def primary_role_is_consistent(self):
        if self.role == "primary":
            self.is_primary = True
        elif self.is_primary:
            self.role = "primary"
        return self


class DealPropertyLinkPatch(_StrictModel):
    role: PropertyLinkRole | None = None
    is_primary: bool | None = None
    position: int | None = Field(None, ge=0, le=10000)

    @model_validator(mode="after")
    def primary_role_is_consistent(self):
        if self.is_primary is False:
            raise ValueError("Choose another Property as primary instead of unsetting it")
        if self.role == "primary":
            self.is_primary = True
        return self


class DealPropertyLinkResponse(BaseModel):
    link_id: str
    deal_id: str
    property_id: str
    property_name: str
    asset_class: str
    role: str
    is_primary: bool
    position: int
    created_at: datetime
    updated_at: datetime


class DealPropertyLinkEnvelope(BaseModel):
    property_link: DealPropertyLinkResponse


class DealPropertyLinkListResponse(BaseModel):
    count: int
    subject_scope: Literal["no_property", "single_property", "multi_property"]
    primary_property_id: str | None
    properties: list[DealPropertyLinkResponse]


@router.get(
    "/professional-work/contract",
    response_model=ProfessionalWorkContractResponse,
)
async def get_professional_work_contract(
    auth: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    return {
        "assignment_types": dict(PROFESSIONAL_ASSIGNMENT_SURFACES),
        "subject_types": list(PROFESSIONAL_WORK_SUBJECT_TYPES),
        "statuses": list(PROFESSIONAL_WORK_STATUSES),
        "component_types": ["tabular_review", "analysis_run", "diligence_issue", "deliverable"],
        "type_axes": {
            "deal.deal_type": "The CRE transaction or capital matter.",
            "professional_work.assignment_type": "The bounded professional instruction being performed.",
            "professional_work.subject_type": "What the instruction concerns.",
            "decision_package.decision_gate_type": "The human authority gate being decided.",
        },
        "deal_composition": {
            "landing": "deal_position_and_professional_work",
            "secondary_destinations": ["deal_room", "decisions"],
            "work_routes": {
                "tabular": "saved_tabular_review",
                "analysis": "deterministic_deal_analysis",
                "diligence": "diligence_issue_review",
                "deliverable": "professional_output_and_acceptance",
            },
            "standalone_analysis_tab": False,
            "standalone_tabular_tab": False,
        },
    }


@router.get(
    "/deals/{deal_id}/properties",
    response_model=DealPropertyLinkListResponse,
)
async def get_deal_properties(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    return await _serialize_deal_properties(session, deal=deal)


@router.post(
    "/deals/{deal_id}/properties",
    status_code=201,
    response_model=DealPropertyLinkEnvelope,
)
async def add_deal_property(
    deal_id: str,
    body: DealPropertyLinkCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    prop = await session.get(PropertyRow, body.property_id)
    if prop is None or prop.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Property not found")
    try:
        row = await link_property_to_deal(
            session,
            deal=deal,
            property_row=prop,
            user_id=auth.user_id,
            role=body.role,
            is_primary=body.is_primary,
            position=body.position,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {"property_link": _serialize_property_link(row, prop)}


@router.patch(
    "/deals/{deal_id}/properties/{property_id}",
    response_model=DealPropertyLinkEnvelope,
)
async def update_deal_property(
    deal_id: str,
    property_id: str,
    body: DealPropertyLinkPatch = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_property_link(deal, property_id, auth, session)
    prop = await session.get(PropertyRow, row.property_id)
    if body.is_primary:
        row = await link_property_to_deal(
            session,
            deal=deal,
            property_row=prop,
            user_id=auth.user_id,
            role="primary",
            is_primary=True,
            position=body.position,
        )
    else:
        if row.is_primary and body.role not in {None, "primary"}:
            raise HTTPException(409, "Choose another primary Property before changing this role")
        if body.role is not None:
            row.role = body.role
        if body.position is not None:
            row.position = body.position
    await session.commit()
    await session.refresh(row)
    return {"property_link": _serialize_property_link(row, prop)}


@router.delete(
    "/deals/{deal_id}/properties/{property_id}",
    status_code=204,
)
async def remove_deal_property(
    deal_id: str,
    property_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> Response:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_property_link(deal, property_id, auth, session)
    try:
        await unlink_property_from_deal(session, deal=deal, link=row)
    except ProfessionalWorkConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    return Response(status_code=204)


@router.post(
    "/deals/{deal_id}/professional-work",
    status_code=201,
    response_model=ProfessionalWorkEnvelope,
)
async def create_deal_professional_work(
    deal_id: str,
    body: ProfessionalWorkCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    if body.owner_user_id:
        await _require_workspace_user(body.owner_user_id, deal, auth, session)
    if body.reviewer_user_id:
        await _require_workspace_user(body.reviewer_user_id, deal, auth, session)
    try:
        row = await create_professional_work(
            session,
            deal=deal,
            user_id=auth.user_id,
            **body.model_dump(),
        )
    except ProfessionalWorkNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {"professional_work": await _serialize_work_detail(
        session, row, can_edit=True, actor_user_id=auth.user_id,
    )}


@router.get(
    "/deals/{deal_id}/professional-work",
    response_model=ProfessionalWorkListResponse,
)
async def list_deal_professional_work(
    deal_id: str,
    status: WorkStatus | None = Query(None),
    assignment_type: str | None = Query(None, max_length=64),
    surface: Literal["tabular", "analysis", "diligence", "deliverable"] | None = Query(None),
    owner_user_id: str | None = Query(None, max_length=36),
    reviewer_user_id: str | None = Query(None, max_length=36),
    needs_attention: bool = Query(False),
    needs_my_action: bool = Query(False),
    due_before: datetime | None = Query(None),
    due_after: datetime | None = Query(None),
    q: str | None = Query(None, min_length=2, max_length=160),
    sort: Literal["updated", "due", "title", "created"] = Query("updated"),
    order: Literal["asc", "desc"] = Query("desc"),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    can_edit = await _can_edit(deal, auth, session)
    query = select(DealProfessionalWorkRow).where(
        DealProfessionalWorkRow.tenant_id == auth.tenant_id,
        DealProfessionalWorkRow.deal_id == deal.id,
    )
    if status:
        query = query.where(DealProfessionalWorkRow.status == status)
    if assignment_type:
        query = query.where(DealProfessionalWorkRow.assignment_type == assignment_type)
    if surface:
        surface_types = [
            assignment for assignment, natural in PROFESSIONAL_ASSIGNMENT_SURFACES.items()
            if natural == surface
        ]
        query = query.where(DealProfessionalWorkRow.assignment_type.in_(surface_types))
    if owner_user_id:
        query = query.where(DealProfessionalWorkRow.owner_user_id == owner_user_id)
    if reviewer_user_id:
        query = query.where(DealProfessionalWorkRow.reviewer_user_id == reviewer_user_id)
    if needs_attention:
        query = query.where(DealProfessionalWorkRow.attention_reason.is_not(None))
    if needs_my_action:
        query = query.where(
            DealProfessionalWorkRow.attention_reason.is_not(None),
            or_(
                DealProfessionalWorkRow.owner_user_id == auth.user_id,
                DealProfessionalWorkRow.reviewer_user_id == auth.user_id,
            ),
        )
    if due_before:
        query = query.where(DealProfessionalWorkRow.due_at <= due_before)
    if due_after:
        query = query.where(DealProfessionalWorkRow.due_at >= due_after)
    if q:
        search = f"%{q}%"
        query = query.where(or_(
            DealProfessionalWorkRow.title.ilike(search),
            DealProfessionalWorkRow.purpose.ilike(search),
            DealProfessionalWorkRow.instructions.ilike(search),
        ))
    total = int(await session.scalar(
        select(func.count()).select_from(query.order_by(None).subquery()),
    ) or 0)
    sort_column = {
        "updated": DealProfessionalWorkRow.updated_at,
        "due": DealProfessionalWorkRow.due_at,
        "title": DealProfessionalWorkRow.title,
        "created": DealProfessionalWorkRow.created_at,
    }[sort]
    direction = sort_column.asc() if order == "asc" else sort_column.desc()
    if sort == "due":
        direction = direction.nulls_last()
    rows = list((await session.scalars(
        query.order_by(direction, DealProfessionalWorkRow.id).offset(offset).limit(limit)
    )).all())
    return {
        "count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(rows) < total,
        "items": [await _serialize_work_summary(
            session, row, can_edit=can_edit, actor_user_id=auth.user_id,
        ) for row in rows],
    }


@router.get(
    "/deals/{deal_id}/professional-work/{professional_work_id}",
    response_model=ProfessionalWorkEnvelope,
)
async def get_deal_professional_work(
    deal_id: str,
    professional_work_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    row = await _load_work(professional_work_id, deal, auth, session)
    return {
        "professional_work": await _serialize_work_detail(
            session, row, can_edit=await _can_edit(deal, auth, session),
            actor_user_id=auth.user_id,
        )
    }


@router.patch(
    "/deals/{deal_id}/professional-work/{professional_work_id}",
    response_model=ProfessionalWorkEnvelope,
)
async def patch_deal_professional_work(
    deal_id: str,
    professional_work_id: str,
    body: ProfessionalWorkPatch = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_work(professional_work_id, deal, auth, session)
    if body.owner_user_id:
        await _require_workspace_user(body.owner_user_id, deal, auth, session)
    if body.reviewer_user_id:
        await _require_workspace_user(body.reviewer_user_id, deal, auth, session)
    payload = body.model_dump(exclude_unset=True)
    expected_version = payload.pop("expected_version")
    change_summary = payload.pop("change_summary")
    if "subjects" in payload and payload["subjects"] is not None:
        payload["subjects"] = [dict(item) for item in payload["subjects"]]
    try:
        await update_professional_work(
            session,
            work=row,
            deal=deal,
            user_id=auth.user_id,
            changes=payload,
            expected_version=expected_version,
            change_summary=change_summary,
        )
    except ProfessionalWorkNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ProfessionalWorkConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {"professional_work": await _serialize_work_detail(
        session, row, can_edit=True, actor_user_id=auth.user_id,
    )}


@router.get(
    "/deals/{deal_id}/professional-work/{professional_work_id}/revisions",
    response_model=list[ProfessionalWorkRevisionResponse],
)
async def list_professional_work_revisions(
    deal_id: str,
    professional_work_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    deal = await _load_deal(deal_id, auth, session)
    row = await _load_work(professional_work_id, deal, auth, session)
    revisions = list((await session.scalars(
        select(DealProfessionalWorkRevisionRow)
        .where(DealProfessionalWorkRevisionRow.professional_work_id == row.id)
        .order_by(DealProfessionalWorkRevisionRow.version.desc())
    )).all())
    return [
        {
            "revision_id": revision.id,
            "version": revision.version,
            "snapshot": revision.snapshot or {},
            "change_summary": revision.change_summary,
            "changed_by_user_id": revision.changed_by_user_id,
            "created_at": revision.created_at,
        }
        for revision in revisions
    ]


@router.post(
    "/deals/{deal_id}/professional-work/{professional_work_id}/components",
    status_code=201,
    response_model=ProfessionalWorkEnvelope,
)
async def add_professional_work_component(
    deal_id: str,
    professional_work_id: str,
    body: ProfessionalWorkComponentAttach = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    work = await _load_work(professional_work_id, deal, auth, session)
    if work.status in {"completed", "cancelled"}:
        raise HTTPException(409, "Completed or cancelled professional work cannot change")
    try:
        await attach_component(
            session,
            work=work,
            component_type=body.component_type,
            component_id=body.component_id,
            role=body.role,
            user_id=auth.user_id,
        )
    except ProfessionalWorkNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(work)
    return {"professional_work": await _serialize_work_detail(
        session, work, can_edit=True, actor_user_id=auth.user_id,
    )}


@router.delete(
    "/deals/{deal_id}/professional-work/{professional_work_id}/components/{component_link_id}",
    status_code=204,
)
async def remove_professional_work_component(
    deal_id: str,
    professional_work_id: str,
    component_link_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> Response:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    work = await _load_work(professional_work_id, deal, auth, session)
    if work.status in {"completed", "cancelled"}:
        raise HTTPException(409, "Completed or cancelled professional work cannot change")
    row = await session.get(DealProfessionalWorkComponentRow, component_link_id)
    if row is None or row.tenant_id != auth.tenant_id or row.professional_work_id != work.id:
        raise HTTPException(404, "Professional work component not found")
    await session.delete(row)
    await session.commit()
    return Response(status_code=204)


async def _load_deal(deal_id, auth, session, *, min_role="viewer") -> DealRow:
    row = await session.get(DealRow, deal_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Deal not found")
    await require_workspace_member(row.workspace_id, auth, session, min_role=min_role)
    return row


async def _load_work(work_id, deal, auth, session) -> DealProfessionalWorkRow:
    row = await session.get(DealProfessionalWorkRow, work_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deal_id != deal.id:
        raise HTTPException(404, "Professional work not found")
    return row


async def _load_property_link(deal, property_id, auth, session) -> DealPropertyLinkRow:
    row = await session.scalar(select(DealPropertyLinkRow).where(
        DealPropertyLinkRow.tenant_id == auth.tenant_id,
        DealPropertyLinkRow.deal_id == deal.id,
        DealPropertyLinkRow.property_id == property_id,
    ))
    if row is None:
        raise HTTPException(404, "Deal Property link not found")
    return row


async def _require_workspace_user(user_id, deal, auth, session) -> None:
    user = await session.get(UserRow, user_id)
    workspace = await session.get(WorkspaceRow, deal.workspace_id)
    membership = await session.scalar(select(WorkspaceMemberRow.id).where(
        WorkspaceMemberRow.tenant_id == auth.tenant_id,
        WorkspaceMemberRow.workspace_id == deal.workspace_id,
        WorkspaceMemberRow.user_id == user_id,
    ))
    if (
        user is None
        or user.tenant_id != auth.tenant_id
        or user.status != "active"
        or workspace is None
        or (workspace.owner_id != user_id and membership is None)
    ):
        raise HTTPException(400, "User must be an active member of the Deal workspace")


async def _can_edit(deal, auth, session) -> bool:
    try:
        await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    except HTTPException:
        return False
    return True


async def _serialize_deal_properties(session, *, deal) -> dict[str, Any]:
    rows = await list_deal_property_links(session, deal=deal)
    if not rows and deal.property_id:
        prop = await session.get(PropertyRow, deal.property_id)
        if prop is not None:
            rows = [DealPropertyLinkRow(
                id=f"legacy:{deal.id}:{prop.id}",
                tenant_id=deal.tenant_id,
                workspace_id=deal.workspace_id,
                deal_id=deal.id,
                property_id=prop.id,
                role="primary",
                is_primary=True,
                position=0,
                created_by_user_id=deal.created_by_user_id or "",
                created_at=deal.created_at,
                updated_at=deal.updated_at,
            )]
    properties = {
        prop.id: prop
        for prop in list((await session.scalars(select(PropertyRow).where(
            PropertyRow.id.in_([row.property_id for row in rows])
        ))).all())
    } if rows else {}
    serialized = [
        _serialize_property_link(row, properties[row.property_id])
        for row in rows if row.property_id in properties
    ]
    count = len(serialized)
    return {
        "count": count,
        "subject_scope": "no_property" if count == 0 else "single_property" if count == 1 else "multi_property",
        "primary_property_id": deal.property_id,
        "properties": serialized,
    }


def _serialize_property_link(row, prop) -> dict[str, Any]:
    return {
        "link_id": row.id,
        "deal_id": row.deal_id,
        "property_id": row.property_id,
        "property_name": prop.name,
        "asset_class": prop.asset_class,
        "role": row.role,
        "is_primary": row.is_primary,
        "position": row.position,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def _serialize_work_summary(
    session, row, *, can_edit, actor_user_id: str,
) -> dict[str, Any]:
    components = await list_work_components(session, work=row)
    counts: dict[str, int] = {}
    for component in components:
        counts[component.component_type] = counts.get(component.component_type, 0) + 1
    mutable = can_edit and row.status not in {"completed", "cancelled"}
    action_required_by_user_id = None
    if row.status == "in_review":
        action_required_by_user_id = row.reviewer_user_id or row.owner_user_id
    elif row.status in {"scoped", "in_progress"}:
        action_required_by_user_id = row.owner_user_id
    return {
        "professional_work_id": row.id,
        "deal_id": row.deal_id,
        "workspace_id": row.workspace_id,
        "assignment_type": row.assignment_type,
        "subject_type": row.subject_type,
        "title": row.title,
        "purpose": row.purpose,
        "natural_surface": natural_surface(row.assignment_type),
        "status": row.status,
        "expected_outputs": row.expected_outputs or [],
        "owner_user_id": row.owner_user_id,
        "reviewer_user_id": row.reviewer_user_id,
        "action_required_by_user_id": action_required_by_user_id,
        "needs_attention": bool(row.attention_reason),
        "attention_reason": row.attention_reason,
        "next_action": row.next_action,
        "due_at": row.due_at,
        "version": row.version,
        "component_counts": counts,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "capabilities": {
            "can_edit": mutable,
            "can_attach_components": mutable,
            "can_complete": mutable and row.status in {"in_progress", "in_review"},
            "can_cancel": mutable,
            "can_submit_for_review": mutable and row.status in {"scoped", "in_progress"},
            "can_review": (
                mutable
                and row.status == "in_review"
                and (row.reviewer_user_id is None or row.reviewer_user_id == actor_user_id)
            ),
        },
    }


async def _serialize_work_detail(
    session, row, *, can_edit, actor_user_id: str,
) -> dict[str, Any]:
    summary = await _serialize_work_summary(
        session, row, can_edit=can_edit, actor_user_id=actor_user_id,
    )
    subjects = await list_work_subjects(session, work=row)
    components = await list_work_components(session, work=row)
    return {
        **summary,
        "instructions": row.instructions,
        "scope": row.scope or {},
        "exclusions": row.exclusions or [],
        "source_cutoff_at": row.source_cutoff_at,
        "started_at": row.started_at,
        "completed_at": row.completed_at,
        "subjects": [serialize_subject(subject) for subject in subjects],
        "components": [serialize_component(component) for component in components],
    }


__all__ = ["router"]
