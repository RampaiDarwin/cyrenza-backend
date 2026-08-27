"""Typed HTTP contract for first-class CRE Tabular Reviews."""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import SSEResponse, require_workspace_member
from cyrenza.cre.professional_work import (
    ProfessionalWorkConflictError,
    ProfessionalWorkNotFoundError,
    attach_component,
    create_professional_work,
    transition_professional_work,
)
from cyrenza.cre.review_schemas import review_schema
from cyrenza.cre.tabular import (
    TABULAR_RUN_TERMINAL,
    TabularDomainError,
    append_run_event,
    build_tabular_output_context,
    compose_review_rows,
    evaluate_tabular_standards,
    execute_run,
    export_review_xlsx,
    fail_run,
    load_cell_evidence_rows,
    load_row_source_rows,
    mark_dependents_stale,
    order_columns_by_dependencies,
    promote_cell,
    record_activity,
    referenced_columns,
    utcnow,
    validate_column_definition,
)
from cyrenza.models import (
    DealDocumentRow,
    DealProfessionalWorkComponentRow,
    DealProfessionalWorkRow,
    DealRow,
    DealTabularActivityRow,
    DealTabularCellRevisionRow,
    DealTabularCellRow,
    DealTabularCellSourceRow,
    DealTabularColumnRow,
    DealTabularCommentRow,
    DealTabularReviewRow,
    DealTabularRowSourceRow,
    DealTabularRunEventRow,
    DealTabularRunRow,
    DealTabularSubjectRow,
    FirmTabularTemplateRow,
    PropertyRow,
    VaultFileRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)

router = APIRouter(tags=["cre-tabular"])

ColumnMode = Literal[
    "extraction", "analysis", "classification", "manual",
    "deterministic_calculation", "conditional", "native",
]
RowSubjectType = Literal[
    "document", "document_group", "lease", "tenant", "unit",
    "financial_line", "period", "lender", "bid", "draw", "report", "custom",
    "deal", "property", "firm_intelligence", "precedent", "performance_period",
    "research_result", "market_record",
]
CellReviewStatus = Literal["unreviewed", "reviewed", "verified", "rejected"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TabularCapabilities(_StrictModel):
    can_edit: bool
    can_run: bool
    can_review: bool
    can_lock: bool
    can_promote: bool
    can_export: bool
    can_manage_templates: bool


class TabularReviewCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    title: str = Field(..., min_length=1, max_length=255)
    purpose: str | None = Field(None, max_length=4000)
    row_subject_type: RowSubjectType
    instructions: str | None = Field(None, max_length=12000)
    source_strategy: Literal["selected", "all_deal_documents", "row_grouped"] = "selected"
    template_id: str | None = Field(None, max_length=36)
    owner_user_id: str | None = Field(None, max_length=36)
    professional_work_id: str | None = Field(None, max_length=36)


class TabularReviewPatch(_StrictModel):
    title: str | None = Field(None, min_length=1, max_length=255)
    purpose: str | None = Field(None, max_length=4000)
    instructions: str | None = Field(None, max_length=12000)
    source_strategy: Literal["selected", "all_deal_documents", "row_grouped"] | None = None
    status: Literal["draft", "configured", "ready", "archived"] | None = None
    owner_user_id: str | None = Field(None, max_length=36)
    expected_version: int = Field(..., ge=1)


class TabularComposeRequest(_StrictModel):
    source_document_ids: list[str] = Field(default_factory=list, max_length=500)


class TabularComposeResponse(_StrictModel):
    review_id: str
    created_rows: int
    linked_sources: int
    created_cells: int
    unresolved_documents: int


class TabularReviewSummary(_StrictModel):
    id: str
    deal_id: str
    workspace_id: str
    title: str
    purpose: str | None
    review_type: str
    row_subject_type: str
    native_table_name: str | None
    instructions: str | None
    source_strategy: str
    status: str
    version: int
    template_id: str | None
    owner_user_id: str
    accepted_by_user_id: str | None = None
    accepted_at: datetime | None = None
    acceptance_note: str | None = None
    acceptance_snapshot: dict[str, Any] = Field(default_factory=dict)
    professional_work_id: str | None = None
    row_count: int
    column_count: int
    completed_cell_count: int
    attention_cell_count: int
    open_comment_count: int
    context_source_count: int
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime
    capabilities: TabularCapabilities


class NativeTabularDefinition(_StrictModel):
    table_name: str
    title: str
    row_subject_type: str
    columns: list[dict[str, Any]]
    authoritative_for_analysis: bool = True


class TabularReviewListResponse(_StrictModel):
    items: list[TabularReviewSummary]
    available_native_reviews: list[NativeTabularDefinition]


class TabularColumnCreate(_StrictModel):
    key: str = Field(..., min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(..., min_length=1, max_length=160)
    instruction: str | None = Field(None, max_length=12000)
    data_type: str = Field("text", min_length=1, max_length=32)
    mode: ColumnMode
    position: int | None = Field(None, ge=0, le=500)
    is_required: bool = False
    format_config: dict[str, Any] = Field(default_factory=dict)
    dependency_column_ids: list[str] = Field(default_factory=list, max_length=32)
    calculation: dict[str, Any] = Field(default_factory=dict)
    conditions: list[dict[str, Any]] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def validate_definition(self):
        validate_column_definition(
            mode=self.mode, data_type=self.data_type,
            instruction=self.instruction, dependencies=self.dependency_column_ids,
            calculation=self.calculation, conditions=self.conditions,
        )
        return self


class TabularColumnResponse(TabularColumnCreate):
    id: str
    review_id: str
    position: int
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime


class TabularColumnPatch(_StrictModel):
    label: str | None = Field(None, min_length=1, max_length=160)
    instruction: str | None = Field(None, max_length=12000)
    data_type: str | None = Field(None, min_length=1, max_length=32)
    mode: ColumnMode | None = None
    position: int | None = Field(None, ge=0, le=500)
    is_required: bool | None = None
    format_config: dict[str, Any] | None = None
    dependency_column_ids: list[str] | None = Field(None, max_length=32)
    calculation: dict[str, Any] | None = None
    conditions: list[dict[str, Any]] | None = Field(None, max_length=32)
    expected_review_version: int = Field(..., ge=1)


class TabularRowCreate(_StrictModel):
    record_key: str = Field(..., min_length=1, max_length=160)
    label: str = Field(..., min_length=1, max_length=255)
    subject_type: RowSubjectType
    subject_id: str | None = Field(None, max_length=160)
    position: int | None = Field(None, ge=0, le=100000)
    assigned_user_id: str | None = Field(None, max_length=36)
    source_document_ids: list[str] = Field(default_factory=list, max_length=200)


class TabularRowResponse(_StrictModel):
    id: str
    review_id: str
    record_key: str
    label: str
    subject_type: str
    subject_id: str | None
    position: int
    review_status: str
    assigned_user_id: str | None
    flag: str | None
    is_locked: bool
    source_count: int
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime


class TabularRowPatch(_StrictModel):
    label: str | None = Field(None, min_length=1, max_length=255)
    subject_id: str | None = Field(None, max_length=160)
    position: int | None = Field(None, ge=0, le=100000)
    assigned_user_id: str | None = Field(None, max_length=36)
    flag: str | None = Field(None, max_length=32)
    is_locked: bool | None = None
    review_status: Literal["unreviewed", "reviewed", "verified", "rejected"] | None = None
    expected_review_version: int = Field(..., ge=1)


class TabularRowSourceCreate(_StrictModel):
    deal_document_id: str = Field(..., min_length=1, max_length=36)
    source_role: Literal["primary", "amendment", "linking", "reference"] = "primary"
    source_locator: dict[str, Any] = Field(default_factory=dict)
    source_hash: str | None = Field(None, max_length=64)
    position: int | None = Field(None, ge=0, le=1000)


class TabularSourceResponse(_StrictModel):
    id: str
    row_id: str
    deal_document_id: str
    filename: str
    document_kind: str
    source_role: str
    source_locator: dict[str, Any]
    source_hash: str | None
    position: int


class TabularCellSourceResponse(_StrictModel):
    id: str
    deal_document_id: str
    filename: str
    page_number: int | None
    sheet_name: str | None
    table_name: str | None
    row_label: str | None
    column_label: str | None
    cell_range: str | None
    bounding_box: dict[str, Any] | None
    source_locator: dict[str, Any] = Field(default_factory=dict)
    quoted_text: str | None
    source_hash: str | None


class TabularCellResponse(_StrictModel):
    id: str
    row_id: str
    column_id: str
    value: Any | None
    display_value: str | None
    execution_status: str
    review_status: str
    confidence: float | None
    basis: str | None
    error: str | None
    is_stale: bool
    is_locked: bool
    flag: str | None
    assigned_user_id: str | None
    reviewed_by_user_id: str | None
    reviewed_at: datetime | None
    verified_by_user_id: str | None
    verified_at: datetime | None
    revision_number: int
    promoted_field_id: str | None
    sources: list[TabularCellSourceResponse]
    provenance_sources: list[dict[str, Any]] = Field(default_factory=list)


class TabularGridResponse(_StrictModel):
    review: TabularReviewSummary
    columns: list[TabularColumnResponse]
    rows: list[TabularRowResponse]
    cells: list[TabularCellResponse]
    row_sources: list[TabularSourceResponse]
    total_rows: int
    offset: int
    limit: int


class TabularCellPatch(_StrictModel):
    value: Any | None = None
    display_value: str | None = Field(None, max_length=12000)
    review_status: CellReviewStatus | None = None
    is_locked: bool | None = None
    flag: str | None = Field(None, max_length=32)
    assigned_user_id: str | None = Field(None, max_length=36)
    reason: str = Field(..., min_length=1, max_length=2000)
    expected_revision: int = Field(..., ge=0)


class TabularCellRevisionResponse(_StrictModel):
    id: str
    cell_id: str
    revision_number: int
    previous_value: Any | None
    value: Any | None
    reason: str
    changed_by_user_id: str | None
    created_at: datetime


class TabularRunCreate(_StrictModel):
    idempotency_key: str = Field(..., min_length=8, max_length=120)
    column_ids: list[str] = Field(default_factory=list, max_length=200)
    row_ids: list[str] = Field(default_factory=list, max_length=5000)


class TabularRunResponse(_StrictModel):
    id: str
    review_id: str
    idempotency_key: str
    status: str
    target_column_ids: list[str]
    target_row_ids: list[str]
    total_cells: int
    completed_cells: int
    failed_cells: int
    skipped_cells: int
    error: str | None
    created_by_user_id: str
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TabularReviewAction(_StrictModel):
    action: Literal["review", "verify", "reject", "lock", "unlock", "assign", "flag", "clear_flag"]
    cell_ids: list[str] = Field(..., min_length=1, max_length=5000)
    assigned_user_id: str | None = Field(None, max_length=36)
    flag: str | None = Field(None, max_length=32)
    note: str | None = Field(None, max_length=2000)


class TabularBulkActionResponse(_StrictModel):
    updated: int
    action: str
    review_status: str


class TabularScheduleAcceptance(_StrictModel):
    decision: Literal["accepted", "returned"]
    note: str = Field(..., min_length=3, max_length=4000)


class TabularSchedulePosition(_StrictModel):
    review_id: str
    status: str
    row_count: int
    cell_count: int
    completed_cell_count: int
    blocking_exception_count: int
    exception_cell_ids: list[str]
    exception_row_ids: list[str]
    firm_standard_evaluations: list[dict[str, Any]] = Field(default_factory=list)
    blocking_standard_evaluation_count: int = 0
    can_accept: bool
    accepted_by_user_id: str | None = None
    accepted_at: datetime | None = None
    acceptance_note: str | None = None


class TabularCommentCreate(_StrictModel):
    body: str = Field(..., min_length=1, max_length=12000)
    row_id: str | None = Field(None, max_length=36)
    column_id: str | None = Field(None, max_length=36)
    cell_id: str | None = Field(None, max_length=36)


class TabularCommentResponse(_StrictModel):
    id: str
    review_id: str
    row_id: str | None
    column_id: str | None
    cell_id: str | None
    body: str
    status: str
    created_by_user_id: str
    resolved_by_user_id: str | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TabularTemplateCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    name: str = Field(..., min_length=1, max_length=255)
    purpose: str | None = Field(None, max_length=4000)
    row_subject_type: RowSubjectType
    instructions: str | None = Field(None, max_length=12000)
    source_strategy: Literal["selected", "all_deal_documents", "row_grouped"] = "selected"
    columns: list[TabularTemplateColumnCreate] = Field(..., min_length=1, max_length=100)


class TabularTemplateColumnCreate(_StrictModel):
    key: str = Field(..., min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(..., min_length=1, max_length=160)
    instruction: str | None = Field(None, max_length=12000)
    data_type: str = Field("text", min_length=1, max_length=32)
    mode: ColumnMode
    is_required: bool = False
    format_config: dict[str, Any] = Field(default_factory=dict)
    dependency_column_keys: list[str] = Field(default_factory=list, max_length=32)
    calculation: dict[str, Any] = Field(default_factory=dict)
    conditions: list[dict[str, Any]] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def validate_definition(self):
        validate_column_definition(
            mode=self.mode, data_type=self.data_type, instruction=self.instruction,
            dependencies=self.dependency_column_keys, calculation=self.calculation,
            conditions=self.conditions,
        )
        return self


class TabularTemplateResponse(_StrictModel):
    id: str
    workspace_id: str
    name: str
    purpose: str | None
    row_subject_type: str
    instructions: str | None
    source_strategy: str
    columns: list[dict[str, Any]]
    version: int
    is_active: bool
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime


class TabularPromoteRequest(_StrictModel):
    cell_id: str = Field(..., min_length=1, max_length=36)
    canonical_key: str = Field(..., min_length=1, max_length=160, pattern=r"^[a-z][a-z0-9_.]*$")
    scope_type: Literal["deal", "property", "lease", "tenant", "unit"] = "deal"
    scope_id: str | None = Field(None, max_length=120)
    data_type: str = Field(..., min_length=1, max_length=24)
    unit: str | None = Field(None, max_length=24)
    currency: str | None = Field(None, min_length=3, max_length=3)


class TabularPromoteResponse(_StrictModel):
    cell_id: str
    extracted_field_id: str
    canonical_key: str
    promoted: bool = True


class TabularActivityItem(_StrictModel):
    id: str
    activity_type: str
    actor_user_id: str | None
    target_id: str | None
    summary: str
    metadata: dict[str, Any]
    created_at: datetime


class TabularActivityResponse(_StrictModel):
    items: list[TabularActivityItem]
    total: int
    offset: int
    limit: int


def _capabilities(can_edit: bool, is_admin: bool) -> dict[str, bool]:
    return {
        "can_edit": can_edit, "can_run": can_edit, "can_review": can_edit,
        "can_lock": can_edit, "can_promote": can_edit,
        "can_export": True, "can_manage_templates": is_admin,
    }


async def _load_deal(deal_id: str, auth: AuthContext, session, *, edit: bool = False) -> DealRow:
    deal = await session.scalar(select(DealRow).where(
        DealRow.id == deal_id, DealRow.tenant_id == auth.tenant_id,
    ))
    if deal is None:
        raise HTTPException(404, "Deal not found")
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="editor" if edit else "viewer",
    )
    return deal


async def _load_review(
    deal_id: str, review_id: str, auth: AuthContext, session, *, edit: bool = False,
) -> tuple[DealRow, DealTabularReviewRow]:
    deal = await _load_deal(deal_id, auth, session, edit=edit)
    review = await session.scalar(select(DealTabularReviewRow).where(
        DealTabularReviewRow.id == review_id,
        DealTabularReviewRow.deal_id == deal.id,
        DealTabularReviewRow.tenant_id == auth.tenant_id,
    ))
    if review is None:
        raise HTTPException(404, "Tabular Review not found")
    return deal, review


async def _require_workspace_assignee(
    session, *, tenant_id: str, workspace_id: str, user_id: str | None,
) -> None:
    if user_id is None:
        return
    member = await session.scalar(select(WorkspaceMemberRow.id).where(
        WorkspaceMemberRow.tenant_id == tenant_id,
        WorkspaceMemberRow.workspace_id == workspace_id,
        WorkspaceMemberRow.user_id == user_id,
    ))
    workspace_owner = None
    if member is None:
        workspace_owner = await session.scalar(select(WorkspaceRow.owner_id).where(
            WorkspaceRow.id == workspace_id,
            WorkspaceRow.tenant_id == tenant_id,
        ))
    if member is None and workspace_owner != user_id:
        raise HTTPException(422, "Assigned owner or reviewer must belong to this workspace")


def _serialize_column(row: DealTabularColumnRow) -> dict[str, Any]:
    return {
        "id": row.id, "review_id": row.review_id, "key": row.key,
        "label": row.label, "instruction": row.instruction,
        "data_type": row.data_type, "mode": row.mode, "position": row.position,
        "is_required": row.is_required, "format_config": row.format_config or {},
        "dependency_column_ids": row.dependency_column_ids or [],
        "calculation": row.calculation or {}, "conditions": row.conditions or [],
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at, "updated_at": row.updated_at,
    }


async def _serialize_review(
    session, review: DealTabularReviewRow, *, can_edit: bool, is_admin: bool,
) -> dict[str, Any]:
    row_count = int((await session.scalar(select(func.count()).select_from(
        DealTabularSubjectRow).where(DealTabularSubjectRow.review_id == review.id)
    )) or 0)
    column_count = int((await session.scalar(select(func.count()).select_from(
        DealTabularColumnRow).where(DealTabularColumnRow.review_id == review.id)
    )) or 0)
    completed = int((await session.scalar(select(func.count()).select_from(
        DealTabularCellRow).where(
            DealTabularCellRow.review_id == review.id,
            DealTabularCellRow.execution_status.in_(["completed", "not_applicable"]),
        )
    )) or 0)
    position = await _schedule_position(session, review)
    attention = position["blocking_exception_count"]
    comments = int((await session.scalar(select(func.count()).select_from(
        DealTabularCommentRow).where(
            DealTabularCommentRow.review_id == review.id,
            DealTabularCommentRow.status == "open",
        )
    )) or 0)
    professional_work_id = await session.scalar(select(
        DealProfessionalWorkComponentRow.professional_work_id,
    ).where(
        DealProfessionalWorkComponentRow.tabular_review_id == review.id,
    ).limit(1))
    return {
        "id": review.id, "deal_id": review.deal_id,
        "workspace_id": review.workspace_id, "title": review.title,
        "purpose": review.purpose, "review_type": review.review_type,
        "row_subject_type": review.row_subject_type,
        "native_table_name": review.native_table_name,
        "instructions": review.instructions, "source_strategy": review.source_strategy,
        "status": review.status, "version": review.version,
        "template_id": review.template_id, "row_count": row_count,
        "owner_user_id": review.owner_user_id,
        "accepted_by_user_id": review.accepted_by_user_id,
        "accepted_at": review.accepted_at,
        "acceptance_note": review.acceptance_note,
        "acceptance_snapshot": review.acceptance_snapshot or {},
        "professional_work_id": professional_work_id,
        "column_count": column_count, "completed_cell_count": completed,
        "attention_cell_count": attention, "open_comment_count": comments,
        "context_source_count": len(review.context_sources or []),
        "created_by_user_id": review.created_by_user_id,
        "created_at": review.created_at, "updated_at": review.updated_at,
        "capabilities": _capabilities(can_edit, is_admin),
    }


async def _schedule_position(
    session, review: DealTabularReviewRow,
) -> dict[str, Any]:
    rows = list((await session.scalars(select(DealTabularSubjectRow).where(
        DealTabularSubjectRow.review_id == review.id,
    ))).all())
    columns = list((await session.scalars(select(DealTabularColumnRow).where(
        DealTabularColumnRow.review_id == review.id,
    ))).all())
    cells = list((await session.scalars(select(DealTabularCellRow).where(
        DealTabularCellRow.review_id == review.id,
    ))).all())
    source_cell_ids = set((await session.scalars(select(
        DealTabularCellSourceRow.cell_id,
    ).where(
        DealTabularCellSourceRow.review_id == review.id,
    ))).all())
    required_column_ids = {row.id for row in columns if row.is_required}
    source_required_column_ids = {
        row.id for row in columns
        if row.mode in {"extraction", "classification", "native"}
    }
    exception_cell_ids = []
    for cell in cells:
        failed = (
            cell.execution_status in {"failed", "stale", "empty"}
            and cell.column_id in required_column_ids
        ) or cell.is_stale or bool(cell.error) or bool(cell.flag) or cell.review_status == "rejected"
        missing_source = (
            cell.execution_status == "completed"
            and cell.column_id in source_required_column_ids
            and cell.id not in source_cell_ids
        )
        if failed or missing_source:
            exception_cell_ids.append(cell.id)
    exception_row_ids = [
        row.id for row in rows
        if row.flag or row.review_status == "rejected"
    ]
    completed = sum(
        1 for cell in cells
        if cell.execution_status in {"completed", "not_applicable"}
    )
    standard_evaluations = await evaluate_tabular_standards(
        session,
        review=review,
        rows=rows,
        columns=columns,
        cells=cells,
    )
    blocking_standard_evaluations = [
        evaluation for evaluation in standard_evaluations
        if evaluation["severity"] == "blocking"
        and evaluation["status"] in {
            "failed", "requires_exception_approval", "not_evaluated",
        }
    ]
    blocking_count = (
        len(exception_cell_ids)
        + len(exception_row_ids)
        + len(blocking_standard_evaluations)
    )
    return {
        "review_id": review.id,
        "status": review.status,
        "row_count": len(rows),
        "cell_count": len(cells),
        "completed_cell_count": completed,
        "blocking_exception_count": blocking_count,
        "exception_cell_ids": sorted(set(exception_cell_ids)),
        "exception_row_ids": sorted(set(exception_row_ids)),
        "firm_standard_evaluations": standard_evaluations,
        "blocking_standard_evaluation_count": len(blocking_standard_evaluations),
        "can_accept": bool(rows and cells and completed and blocking_count == 0),
        "accepted_by_user_id": review.accepted_by_user_id,
        "accepted_at": review.accepted_at,
        "acceptance_note": review.acceptance_note,
    }


def _native_definitions(deal: DealRow, asset_class: str | None) -> list[dict[str, Any]]:
    schema = review_schema(asset_class, deal.deal_type)
    tables = schema.get("views", []) if isinstance(schema, dict) else []
    definitions = []
    for table in tables:
        if not isinstance(table, dict):
            continue
        if table.get("kind") != "table":
            continue
        name = str(table.get("id") or "")
        if not name:
            continue
        definitions.append({
            "table_name": name,
            "title": str(table.get("label") or name.replace("-", " ").title()),
            "row_subject_type": str(table.get("row_subject_type") or "custom"),
            "columns": list(table.get("columns") or []),
            "authoritative_for_analysis": True,
        })
    return definitions


@router.get("/deals/{deal_id}/tabular-reviews", response_model=TabularReviewListResponse)
async def list_tabular_reviews(
    deal_id: str,
    include_archived: bool = False,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    statement = select(DealTabularReviewRow).where(
        DealTabularReviewRow.deal_id == deal.id,
        DealTabularReviewRow.tenant_id == auth.tenant_id,
    )
    if not include_archived:
        statement = statement.where(DealTabularReviewRow.status != "archived")
    reviews = list((await session.scalars(statement.order_by(
        DealTabularReviewRow.updated_at.desc(),
    ))).all())
    can_edit = True
    try:
        await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    except HTTPException:
        can_edit = False
    is_admin = auth.role in {"owner", "admin", "super_admin"}
    property_row = await session.get(PropertyRow, deal.property_id) if deal.property_id else None
    return {
        "items": [
            await _serialize_review(session, row, can_edit=can_edit, is_admin=is_admin)
            for row in reviews
        ],
        "available_native_reviews": _native_definitions(
            deal, property_row.asset_class if property_row else None,
        ),
    }


@router.post(
    "/deals/{deal_id}/tabular-reviews", response_model=TabularReviewSummary,
    status_code=201,
)
async def create_tabular_review(
    deal_id: str,
    body: TabularReviewCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    if body.workspace_id != deal.workspace_id:
        raise HTTPException(409, "workspace_id does not match the Deal")
    owner_user_id = body.owner_user_id or auth.user_id
    await _require_workspace_assignee(
        session, tenant_id=auth.tenant_id,
        workspace_id=deal.workspace_id, user_id=owner_user_id,
    )
    template = None
    if body.template_id:
        template = await session.scalar(select(FirmTabularTemplateRow).where(
            FirmTabularTemplateRow.id == body.template_id,
            FirmTabularTemplateRow.tenant_id == auth.tenant_id,
            FirmTabularTemplateRow.workspace_id == deal.workspace_id,
            FirmTabularTemplateRow.is_active.is_(True),
        ))
        if template is None:
            raise HTTPException(404, "Tabular template not found")
    review = DealTabularReviewRow(
        tenant_id=auth.tenant_id, workspace_id=deal.workspace_id, deal_id=deal.id,
        title=body.title, purpose=body.purpose or (template.purpose if template else None),
        review_type="flexible",
        row_subject_type=body.row_subject_type,
        instructions=body.instructions or (template.instructions if template else None),
        source_strategy=body.source_strategy,
        status="draft", version=1, template_id=template.id if template else None,
        owner_user_id=owner_user_id,
        created_by_user_id=auth.user_id,
    )
    session.add(review)
    await session.flush()
    work = None
    if body.professional_work_id:
        work = await session.get(DealProfessionalWorkRow, body.professional_work_id)
        if work is None or work.tenant_id != auth.tenant_id or work.deal_id != deal.id:
            raise HTTPException(404, "Professional work not found")
    else:
        assignment_type = {
            "lease": "lease_review",
            "tenant": "lease_review",
            "financial_line": "operating_statement_review",
            "period": "operating_statement_review",
            "lender": "lender_comparison",
            "bid": "bid_comparison",
            "draw": "draw_review",
        }.get(body.row_subject_type, "structured_evidence_review")
        work = await create_professional_work(
            session,
            deal=deal,
            user_id=auth.user_id,
            assignment_type=assignment_type,
            subject_type="deal",
            title=body.title,
            purpose=(
                body.purpose
                or (template.purpose if template else None)
                or f"Review {body.title} against the governed Deal evidence."
            ),
            instructions=body.instructions or (template.instructions if template else None),
            expected_outputs=["saved_tabular_review"],
            owner_user_id=owner_user_id,
        )
    try:
        await attach_component(
            session,
            work=work,
            component_type="tabular_review",
            component_id=review.id,
            role="primary",
            user_id=auth.user_id,
        )
    except ProfessionalWorkNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ProfessionalWorkConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    if work.status == "scoped":
        await transition_professional_work(
            session,
            work=work,
            deal=deal,
            user_id=auth.user_id,
            status="in_progress",
            change_summary="Tabular Review opened",
        )
    if template:
        definitions = list(template.column_definitions or [])
        definition_keys = {str(item.get("key") or "") for item in definitions}
        if not all(definition_keys) or len(definition_keys) != len(definitions):
            raise HTTPException(409, "Tabular template has duplicate or missing column keys")
        created_columns: dict[str, DealTabularColumnRow] = {}
        for position, definition in enumerate(definitions):
            dependency_keys = list(definition.get("dependency_column_keys") or [])
            if not set(dependency_keys).issubset(definition_keys):
                raise HTTPException(409, "Tabular template has an invalid column dependency")
            references = referenced_columns(
                dict(definition.get("calculation") or {}),
                list(definition.get("conditions") or []), key_name="column_key",
            )
            if not references.issubset(set(dependency_keys)):
                raise HTTPException(409, "Tabular template references an undeclared dependency")
            validate_column_definition(
                mode=str(definition.get("mode") or "extraction"),
                data_type=str(definition.get("data_type") or "text"),
                instruction=definition.get("instruction"),
                dependencies=dependency_keys,
                calculation=dict(definition.get("calculation") or {}),
                conditions=list(definition.get("conditions") or []),
            )
            column = DealTabularColumnRow(
                tenant_id=auth.tenant_id, workspace_id=deal.workspace_id,
                deal_id=deal.id, review_id=review.id,
                key=str(definition["key"]), label=str(definition["label"]),
                instruction=definition.get("instruction"),
                data_type=str(definition.get("data_type") or "text"),
                mode=str(definition.get("mode") or "extraction"),
                position=position, is_required=bool(definition.get("is_required")),
                format_config=dict(definition.get("format_config") or {}),
                dependency_column_ids=[], calculation={}, conditions=[],
                created_by_user_id=auth.user_id,
            )
            session.add(column)
            created_columns[str(definition["key"])] = column
        await session.flush()
        for definition in definitions:
            column = created_columns[str(definition["key"])]
            column.dependency_column_ids = [
                created_columns[key].id
                for key in definition.get("dependency_column_keys") or []
            ]
            calculation = dict(definition.get("calculation") or {})
            calculation["operands"] = [
                ({"column_id": created_columns[str(operand["column_key"])].id}
                 if "column_key" in operand else dict(operand))
                for operand in calculation.get("operands") or []
            ]
            column.calculation = calculation
            column.conditions = [
                {
                    **condition,
                    "column_id": created_columns[str(condition["column_key"])].id,
                }
                if "column_key" in condition else dict(condition)
                for condition in definition.get("conditions") or []
            ]
        review.status = "configured"
    if body.source_strategy != "selected":
        await compose_review_rows(
            session,
            review,
            user_id=auth.user_id,
        )
    record_activity(
        session, review, activity_type="review_created",
        actor_user_id=auth.user_id, target_type="review", target_id=review.id,
        summary=f"Created Tabular Review: {review.title}",
        metadata={"owner_user_id": review.owner_user_id},
    )
    await session.commit()
    await session.refresh(review)
    return await _serialize_review(
        session, review, can_edit=True,
        is_admin=auth.role in {"owner", "admin", "super_admin"},
    )


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/compose",
    response_model=TabularComposeResponse,
)
async def compose_tabular_review(
    deal_id: str,
    review_id: str,
    body: TabularComposeRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    try:
        result = await compose_review_rows(
            session,
            review,
            user_id=auth.user_id,
            source_document_ids=body.source_document_ids or None,
        )
    except TabularDomainError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    return {"review_id": review.id, **result.__dict__}


@router.get(
    "/deals/{deal_id}/tabular-reviews/{review_id}/output-context",
    response_model=dict[str, Any],
)
async def get_tabular_output_context(
    deal_id: str,
    review_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    _, review = await _load_review(deal_id, review_id, auth, session)
    return await build_tabular_output_context(session, review)


@router.get(
    "/deals/{deal_id}/tabular-reviews/{review_id}",
    response_model=TabularReviewSummary,
)
async def get_tabular_review(
    deal_id: str, review_id: str,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session)
    can_edit = True
    try:
        await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    except HTTPException:
        can_edit = False
    return await _serialize_review(
        session, review, can_edit=can_edit,
        is_admin=auth.role in {"owner", "admin", "super_admin"},
    )


@router.patch(
    "/deals/{deal_id}/tabular-reviews/{review_id}",
    response_model=TabularReviewSummary,
)
async def update_tabular_review(
    deal_id: str, review_id: str, body: TabularReviewPatch,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    if review.version != body.expected_version:
        raise HTTPException(409, "Tabular Review changed; reload before saving")
    for field in ("title", "purpose", "instructions", "source_strategy", "status"):
        value = getattr(body, field)
        if value is not None:
            setattr(review, field, value)
    if body.owner_user_id is not None:
        await _require_workspace_assignee(
            session, tenant_id=review.tenant_id,
            workspace_id=review.workspace_id, user_id=body.owner_user_id,
        )
        review.owner_user_id = body.owner_user_id
    review.version += 1
    record_activity(
        session, review, activity_type="review_updated",
        actor_user_id=auth.user_id, target_type="review", target_id=review.id,
        summary="Updated Tabular Review settings",
        metadata={"version": review.version, "owner_user_id": review.owner_user_id},
    )
    await session.commit()
    await session.refresh(review)
    return await _serialize_review(
        session, review, can_edit=True,
        is_admin=auth.role in {"owner", "admin", "super_admin"},
    )


@router.delete("/deals/{deal_id}/tabular-reviews/{review_id}", status_code=204)
async def archive_tabular_review(
    deal_id: str, review_id: str,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> Response:
    _, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    if review.status == "running":
        raise HTTPException(409, "Cancel the active run before archiving this Review")
    review.status = "archived"
    review.version += 1
    record_activity(
        session, review, activity_type="review_archived",
        actor_user_id=auth.user_id, target_type="review", target_id=review.id,
        summary="Archived Tabular Review",
    )
    await session.commit()
    return Response(status_code=204)


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/columns",
    response_model=TabularColumnResponse, status_code=201,
)
async def add_tabular_column(
    deal_id: str, review_id: str, body: TabularColumnCreate,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    if review.status in {"running", "archived"}:
        raise HTTPException(409, "Columns cannot be changed in the current Review state")
    existing_columns = list((await session.scalars(select(DealTabularColumnRow).where(
        DealTabularColumnRow.review_id == review.id,
    ))).all())
    existing_ids = {item.id for item in existing_columns}
    if not set(body.dependency_column_ids).issubset(existing_ids):
        raise HTTPException(422, "Every dependency_column_id must belong to this Review")
    references = referenced_columns(body.calculation, body.conditions, key_name="column_id")
    if not references.issubset(set(body.dependency_column_ids)):
        raise HTTPException(422, "Every referenced column must be a declared dependency")
    if referenced_columns(body.calculation, body.conditions, key_name="column_key"):
        raise HTTPException(422, "Saved Review columns must reference dependency_column_ids")
    position = body.position
    if position is None:
        position = int(await session.scalar(select(func.coalesce(
            func.max(DealTabularColumnRow.position), -1,
        )).where(DealTabularColumnRow.review_id == review.id))) + 1
    column = DealTabularColumnRow(
        tenant_id=review.tenant_id, workspace_id=review.workspace_id,
        deal_id=review.deal_id, review_id=review.id,
        key=body.key, label=body.label, instruction=body.instruction,
        data_type=body.data_type, mode=body.mode, position=position,
        is_required=body.is_required, format_config=body.format_config,
        dependency_column_ids=body.dependency_column_ids,
        calculation=body.calculation, conditions=body.conditions,
        created_by_user_id=auth.user_id,
    )
    session.add(column)
    await session.flush()
    subject_rows = list((await session.scalars(select(DealTabularSubjectRow).where(
        DealTabularSubjectRow.review_id == review.id,
    ))).all())
    for subject_row in subject_rows:
        session.add(DealTabularCellRow(
            tenant_id=review.tenant_id, workspace_id=review.workspace_id,
            deal_id=review.deal_id, review_id=review.id,
            row_id=subject_row.id, column_id=column.id,
        ))
    review.status = "configured"
    review.version += 1
    record_activity(
        session, review, activity_type="column_added",
        actor_user_id=auth.user_id, target_type="column", target_id=column.id,
        summary=f"Added Tabular column: {column.label}",
        metadata={"mode": column.mode, "data_type": column.data_type},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "Column key or position already exists") from exc
    await session.refresh(column)
    return _serialize_column(column)


@router.delete(
    "/deals/{deal_id}/tabular-reviews/{review_id}/columns/{column_id}",
    status_code=204,
)
async def delete_tabular_column(
    deal_id: str, review_id: str, column_id: str,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> Response:
    _, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    column = await session.scalar(select(DealTabularColumnRow).where(
        DealTabularColumnRow.id == column_id, DealTabularColumnRow.review_id == review.id,
    ))
    if column is None:
        raise HTTPException(404, "Tabular column not found")
    dependents = list((await session.scalars(select(DealTabularColumnRow).where(
        DealTabularColumnRow.review_id == review.id,
    ))).all())
    if any(column.id in (item.dependency_column_ids or []) for item in dependents):
        raise HTTPException(409, "Remove dependent columns before deleting this column")
    record_activity(
        session, review, activity_type="column_deleted",
        actor_user_id=auth.user_id, target_type="column", target_id=column.id,
        summary=f"Deleted Tabular column: {column.label}",
    )
    await session.delete(column)
    review.version += 1
    await session.commit()
    return Response(status_code=204)


@router.patch(
    "/deals/{deal_id}/tabular-reviews/{review_id}/columns/{column_id}",
    response_model=TabularColumnResponse,
)
async def update_tabular_column(
    deal_id: str, review_id: str, column_id: str, body: TabularColumnPatch,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    if review.version != body.expected_review_version:
        raise HTTPException(409, "Tabular Review changed; reload before saving")
    column = await session.scalar(select(DealTabularColumnRow).where(
        DealTabularColumnRow.id == column_id,
        DealTabularColumnRow.review_id == review.id,
    ))
    if column is None:
        raise HTTPException(404, "Tabular column not found")
    mode = body.mode or column.mode
    data_type = body.data_type or column.data_type
    instruction = body.instruction if body.instruction is not None else column.instruction
    dependencies = (
        body.dependency_column_ids
        if body.dependency_column_ids is not None else list(column.dependency_column_ids or [])
    )
    calculation = body.calculation if body.calculation is not None else dict(column.calculation or {})
    conditions = body.conditions if body.conditions is not None else list(column.conditions or [])
    existing_columns = list((await session.scalars(select(DealTabularColumnRow).where(
        DealTabularColumnRow.review_id == review.id,
    ))).all())
    existing_ids = {item.id for item in existing_columns}
    if column.id in dependencies or not set(dependencies).issubset(existing_ids):
        raise HTTPException(422, "Column dependencies must be other columns in this Review")
    references = referenced_columns(calculation, conditions, key_name="column_id")
    if not references.issubset(set(dependencies)):
        raise HTTPException(422, "Every referenced column must be a declared dependency")
    if referenced_columns(calculation, conditions, key_name="column_key"):
        raise HTTPException(422, "Saved Review columns must reference dependency_column_ids")
    try:
        order_columns_by_dependencies(
            existing_columns,
            dependency_overrides={column.id: dependencies},
        )
    except TabularDomainError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        validate_column_definition(
            mode=mode, data_type=data_type, instruction=instruction,
            dependencies=dependencies, calculation=calculation, conditions=conditions,
        )
    except TabularDomainError as exc:
        raise HTTPException(422, str(exc)) from exc
    if body.position is not None and body.position != column.position:
        ordered = list((await session.scalars(select(DealTabularColumnRow).where(
            DealTabularColumnRow.review_id == review.id,
        ).order_by(DealTabularColumnRow.position))).all())
        ordered.remove(column)
        ordered.insert(min(body.position, len(ordered)), column)
        for index, item in enumerate(ordered):
            item.position = -(index + 1)
        await session.flush()
        for index, item in enumerate(ordered):
            item.position = index
    for field in ("label", "instruction", "data_type", "mode", "is_required", "format_config"):
        value = getattr(body, field)
        if value is not None:
            setattr(column, field, value)
    column.dependency_column_ids = dependencies
    column.calculation = calculation
    column.conditions = conditions
    review.version += 1
    cells = list((await session.scalars(select(DealTabularCellRow).where(
        DealTabularCellRow.column_id == column.id,
        DealTabularCellRow.is_locked.is_(False),
    ))).all())
    for cell in cells:
        cell.is_stale = True
        cell.execution_status = "stale"
    record_activity(
        session, review, activity_type="column_updated",
        actor_user_id=auth.user_id, target_type="column", target_id=column.id,
        summary=f"Updated Tabular column: {column.label}",
        metadata={"version": review.version},
    )
    await session.commit()
    await session.refresh(column)
    return _serialize_column(column)


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/rows",
    response_model=TabularRowResponse, status_code=201,
)
async def add_tabular_row(
    deal_id: str, review_id: str, body: TabularRowCreate,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    if body.subject_type != review.row_subject_type:
        raise HTTPException(422, "subject_type must match the Review row_subject_type")
    await _require_workspace_assignee(
        session, tenant_id=review.tenant_id,
        workspace_id=review.workspace_id, user_id=body.assigned_user_id,
    )
    documents = []
    if body.source_document_ids:
        documents = list((await session.scalars(select(DealDocumentRow).where(
            DealDocumentRow.id.in_(body.source_document_ids),
            DealDocumentRow.deal_id == review.deal_id,
            DealDocumentRow.tenant_id == auth.tenant_id,
        ))).all())
        if len(documents) != len(set(body.source_document_ids)):
            raise HTTPException(422, "Every source document must belong to this Deal")
    position = body.position
    if position is None:
        position = int(await session.scalar(select(func.coalesce(
            func.max(DealTabularSubjectRow.position), -1,
        )).where(DealTabularSubjectRow.review_id == review.id))) + 1
    row = DealTabularSubjectRow(
        tenant_id=review.tenant_id, workspace_id=review.workspace_id,
        deal_id=review.deal_id, review_id=review.id,
        record_key=body.record_key, label=body.label,
        subject_type=body.subject_type, subject_id=body.subject_id,
        position=position, assigned_user_id=body.assigned_user_id,
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    await session.flush()
    columns = list((await session.scalars(select(DealTabularColumnRow).where(
        DealTabularColumnRow.review_id == review.id,
    ))).all())
    for column in columns:
        session.add(DealTabularCellRow(
            tenant_id=review.tenant_id, workspace_id=review.workspace_id,
            deal_id=review.deal_id, review_id=review.id,
            row_id=row.id, column_id=column.id,
        ))
    for source_position, document in enumerate(documents):
        vault_file = await session.get(VaultFileRow, document.vault_file_id)
        session.add(DealTabularRowSourceRow(
            tenant_id=review.tenant_id, workspace_id=review.workspace_id,
            deal_id=review.deal_id, review_id=review.id, row_id=row.id,
            deal_document_id=document.id, source_role=(
                "primary" if source_position == 0 else "amendment"
            ), source_hash=vault_file.content_hash if vault_file else None,
            position=source_position,
        ))
    review.version += 1
    record_activity(
        session, review, activity_type="row_added",
        actor_user_id=auth.user_id, target_type="row", target_id=row.id,
        summary=f"Added Tabular row: {row.label}",
        metadata={"source_count": len(documents)},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "Row record_key already exists") from exc
    await session.refresh(row)
    return {
        "id": row.id, "review_id": row.review_id, "record_key": row.record_key,
        "label": row.label, "subject_type": row.subject_type,
        "subject_id": row.subject_id, "position": row.position,
        "review_status": row.review_status,
        "assigned_user_id": row.assigned_user_id, "flag": row.flag,
        "is_locked": row.is_locked, "source_count": len(documents),
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at, "updated_at": row.updated_at,
    }


@router.patch(
    "/deals/{deal_id}/tabular-reviews/{review_id}/rows/{row_id}",
    response_model=TabularRowResponse,
)
async def update_tabular_row(
    deal_id: str, review_id: str, row_id: str, body: TabularRowPatch,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    if review.version != body.expected_review_version:
        raise HTTPException(409, "Tabular Review changed; reload before saving")
    row = await session.scalar(select(DealTabularSubjectRow).where(
        DealTabularSubjectRow.id == row_id,
        DealTabularSubjectRow.review_id == review.id,
    ))
    if row is None:
        raise HTTPException(404, "Tabular row not found")
    if body.assigned_user_id is not None:
        await _require_workspace_assignee(
            session, tenant_id=review.tenant_id,
            workspace_id=review.workspace_id, user_id=body.assigned_user_id,
        )
    if body.position is not None and body.position != row.position:
        ordered = list((await session.scalars(select(DealTabularSubjectRow).where(
            DealTabularSubjectRow.review_id == review.id,
        ).order_by(DealTabularSubjectRow.position))).all())
        ordered.remove(row)
        ordered.insert(min(body.position, len(ordered)), row)
        for index, item in enumerate(ordered):
            item.position = -(index + 1)
        await session.flush()
        for index, item in enumerate(ordered):
            item.position = index
    for field in (
        "label", "subject_id", "assigned_user_id", "flag", "is_locked", "review_status",
    ):
        value = getattr(body, field)
        if value is not None:
            setattr(row, field, value)
    if body.is_locked is True and (body.review_status or row.review_status) != "verified":
        raise HTTPException(422, "Only verified rows can be locked")
    review.version += 1
    record_activity(
        session, review, activity_type="row_updated",
        actor_user_id=auth.user_id, target_type="row", target_id=row.id,
        summary=f"Updated Tabular row: {row.label}",
        metadata={"version": review.version},
    )
    await session.commit()
    await session.refresh(row)
    source_count = int((await session.scalar(select(func.count()).select_from(
        DealTabularRowSourceRow).where(DealTabularRowSourceRow.row_id == row.id)
    )) or 0)
    return {
        "id": row.id, "review_id": row.review_id, "record_key": row.record_key,
        "label": row.label, "subject_type": row.subject_type,
        "subject_id": row.subject_id, "position": row.position,
        "review_status": row.review_status,
        "assigned_user_id": row.assigned_user_id, "flag": row.flag,
        "is_locked": row.is_locked, "source_count": source_count,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at, "updated_at": row.updated_at,
    }


@router.delete(
    "/deals/{deal_id}/tabular-reviews/{review_id}/rows/{row_id}", status_code=204,
)
async def delete_tabular_row(
    deal_id: str, review_id: str, row_id: str,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> Response:
    _, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    row = await session.scalar(select(DealTabularSubjectRow).where(
        DealTabularSubjectRow.id == row_id,
        DealTabularSubjectRow.review_id == review.id,
    ))
    if row is None:
        raise HTTPException(404, "Tabular row not found")
    if row.is_locked:
        raise HTTPException(409, "Unlock this professionally verified row before deleting it")
    record_activity(
        session, review, activity_type="row_deleted",
        actor_user_id=auth.user_id, target_type="row", target_id=row.id,
        summary=f"Deleted Tabular row: {row.label}",
    )
    await session.delete(row)
    review.version += 1
    await session.commit()
    return Response(status_code=204)


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/rows/{row_id}/sources",
    response_model=TabularSourceResponse, status_code=201,
)
async def add_tabular_row_source(
    deal_id: str, review_id: str, row_id: str, body: TabularRowSourceCreate,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    row = await session.scalar(select(DealTabularSubjectRow).where(
        DealTabularSubjectRow.id == row_id, DealTabularSubjectRow.review_id == review.id,
    ))
    if row is None:
        raise HTTPException(404, "Tabular row not found")
    document = await session.scalar(select(DealDocumentRow).where(
        DealDocumentRow.id == body.deal_document_id,
        DealDocumentRow.deal_id == review.deal_id,
        DealDocumentRow.tenant_id == auth.tenant_id,
    ))
    if document is None:
        raise HTTPException(404, "Deal document not found")
    vault_file = await session.get(VaultFileRow, document.vault_file_id)
    position = body.position
    if position is None:
        position = int(await session.scalar(select(func.coalesce(
            func.max(DealTabularRowSourceRow.position), -1,
        )).where(DealTabularRowSourceRow.row_id == row.id))) + 1
    source = DealTabularRowSourceRow(
        id=str(uuid.uuid4()),
        tenant_id=review.tenant_id, workspace_id=review.workspace_id,
        deal_id=review.deal_id, review_id=review.id, row_id=row.id,
        deal_document_id=document.id, source_role=body.source_role,
        source_locator=body.source_locator,
        source_hash=body.source_hash or (vault_file.content_hash if vault_file else None),
        position=position,
    )
    session.add(source)
    cells = list((await session.scalars(select(DealTabularCellRow).where(
        DealTabularCellRow.row_id == row.id, DealTabularCellRow.is_locked.is_(False),
    ))).all())
    for cell in cells:
        cell.is_stale = True
        cell.execution_status = "stale"
    review.version += 1
    record_activity(
        session, review, activity_type="source_added",
        actor_user_id=auth.user_id, target_type="row_source", target_id=source.id,
        summary=f"Linked Deal evidence to {row.label}",
        metadata={"deal_document_id": document.id},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "This document is already linked to the row") from exc
    return {
        "id": source.id, "row_id": row.id, "deal_document_id": document.id,
        "filename": vault_file.filename if vault_file else "Unknown file",
        "document_kind": document.document_kind, "source_role": source.source_role,
        "source_locator": source.source_locator or {}, "source_hash": source.source_hash,
        "position": source.position,
    }


@router.delete(
    "/deals/{deal_id}/tabular-reviews/{review_id}/rows/{row_id}/sources/{source_id}",
    status_code=204,
)
async def remove_tabular_row_source(
    deal_id: str, review_id: str, row_id: str, source_id: str,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> Response:
    _, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    source = await session.scalar(select(DealTabularRowSourceRow).where(
        DealTabularRowSourceRow.id == source_id,
        DealTabularRowSourceRow.row_id == row_id,
        DealTabularRowSourceRow.review_id == review.id,
    ))
    if source is None:
        raise HTTPException(404, "Tabular row source not found")
    record_activity(
        session, review, activity_type="source_removed",
        actor_user_id=auth.user_id, target_type="row_source", target_id=source.id,
        summary="Unlinked Deal evidence from Tabular row",
        metadata={"deal_document_id": source.deal_document_id, "row_id": row_id},
    )
    await session.delete(source)
    cells = list((await session.scalars(select(DealTabularCellRow).where(
        DealTabularCellRow.row_id == row_id,
        DealTabularCellRow.is_locked.is_(False),
    ))).all())
    for cell in cells:
        cell.is_stale = True
        cell.execution_status = "stale"
    review.version += 1
    await session.commit()
    return Response(status_code=204)


@router.get(
    "/deals/{deal_id}/tabular-reviews/{review_id}/grid",
    response_model=TabularGridResponse,
)
async def get_tabular_grid(
    deal_id: str, review_id: str,
    offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
    search: str | None = Query(None, max_length=200),
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session)
    can_edit = True
    try:
        await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    except HTTPException:
        can_edit = False
    row_statement = select(DealTabularSubjectRow).where(
        DealTabularSubjectRow.review_id == review.id,
    )
    if search:
        term = f"%{search}%"
        row_statement = row_statement.where(or_(
            DealTabularSubjectRow.label.ilike(term),
            DealTabularSubjectRow.record_key.ilike(term),
        ))
    total = int((await session.scalar(select(func.count()).select_from(
        row_statement.subquery()
    ))) or 0)
    rows = list((await session.scalars(
        row_statement.order_by(DealTabularSubjectRow.position).offset(offset).limit(limit)
    )).all())
    row_ids = [row.id for row in rows]
    columns = list((await session.scalars(select(DealTabularColumnRow).where(
        DealTabularColumnRow.review_id == review.id,
    ).order_by(DealTabularColumnRow.position))).all())
    cells = list((await session.scalars(select(DealTabularCellRow).where(
        DealTabularCellRow.row_id.in_(row_ids or ["-"]),
    ))).all())
    cell_ids = [cell.id for cell in cells]
    evidence_rows = await load_cell_evidence_rows(session, cell_ids)
    evidence_by_cell: dict[str, list[dict[str, Any]]] = {}
    for source, _, file in evidence_rows:
        evidence_by_cell.setdefault(source.cell_id, []).append({
            "id": source.id, "deal_document_id": source.deal_document_id,
            "filename": file.filename, "page_number": source.page_number,
            "sheet_name": source.sheet_name, "table_name": source.table_name,
            "row_label": source.row_label, "column_label": source.column_label,
            "cell_range": source.cell_range, "bounding_box": source.bounding_box,
            "source_locator": dict(source.source_locator or {}),
            "quoted_text": source.quoted_text, "source_hash": source.source_hash,
        })
    source_rows = await load_row_source_rows(session, row_ids)
    source_count: dict[str, int] = {}
    serialized_sources = []
    for row_source, document, file in source_rows:
        source_count[row_source.row_id] = source_count.get(row_source.row_id, 0) + 1
        serialized_sources.append({
            "id": row_source.id, "row_id": row_source.row_id,
            "deal_document_id": document.id, "filename": file.filename,
            "document_kind": document.document_kind,
            "source_role": row_source.source_role,
            "source_locator": row_source.source_locator or {},
            "source_hash": row_source.source_hash, "position": row_source.position,
        })
    return {
        "review": await _serialize_review(
            session, review, can_edit=can_edit,
            is_admin=auth.role in {"owner", "admin", "super_admin"},
        ),
        "columns": [_serialize_column(column) for column in columns],
        "rows": [{
            "id": row.id, "review_id": row.review_id,
            "record_key": row.record_key, "label": row.label,
            "subject_type": row.subject_type, "subject_id": row.subject_id,
            "position": row.position, "review_status": row.review_status,
            "assigned_user_id": row.assigned_user_id, "flag": row.flag,
            "is_locked": row.is_locked, "source_count": source_count.get(row.id, 0),
            "created_by_user_id": row.created_by_user_id,
            "created_at": row.created_at, "updated_at": row.updated_at,
        } for row in rows],
        "cells": [{
            "id": cell.id, "row_id": cell.row_id, "column_id": cell.column_id,
            "value": cell.value, "display_value": cell.display_value,
            "execution_status": cell.execution_status,
            "review_status": cell.review_status, "confidence": cell.confidence,
            "basis": cell.basis, "error": cell.error, "is_stale": cell.is_stale,
            "is_locked": cell.is_locked, "flag": cell.flag,
            "assigned_user_id": cell.assigned_user_id,
            "reviewed_by_user_id": cell.reviewed_by_user_id,
            "reviewed_at": cell.reviewed_at,
            "verified_by_user_id": cell.verified_by_user_id,
            "verified_at": cell.verified_at,
            "revision_number": cell.revision_number,
            "promoted_field_id": cell.promoted_field_id,
            "sources": evidence_by_cell.get(cell.id, []),
            "provenance_sources": list(cell.provenance_sources or []),
        } for cell in cells],
        "row_sources": serialized_sources,
        "total_rows": total, "offset": offset, "limit": limit,
    }


@router.patch(
    "/deals/{deal_id}/tabular-reviews/{review_id}/cells/{cell_id}",
    response_model=TabularCellResponse,
)
async def update_tabular_cell(
    deal_id: str, review_id: str, cell_id: str, body: TabularCellPatch,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    cell = await session.scalar(
        select(DealTabularCellRow).where(
            DealTabularCellRow.id == cell_id,
            DealTabularCellRow.review_id == review.id,
        ).with_for_update()
    )
    if cell is None:
        raise HTTPException(404, "Tabular cell not found")
    if cell.revision_number != body.expected_revision:
        raise HTTPException(409, "Cell changed; reload before saving")
    next_value = body.value if "value" in body.model_fields_set else cell.value
    next_display_value = (
        body.display_value
        if "display_value" in body.model_fields_set else cell.display_value
    )
    value_changed = next_value != cell.value or next_display_value != cell.display_value
    if cell.is_locked and (value_changed or body.is_locked is not False):
        raise HTTPException(409, "Unlock this verified cell before changing it")
    if body.review_status == "verified" and value_changed:
        raise HTTPException(422, "Save a correction before independently verifying it")
    if body.is_locked is True and (body.review_status or cell.review_status) != "verified":
        raise HTTPException(422, "Only verified cells can be locked")
    if "assigned_user_id" in body.model_fields_set:
        await _require_workspace_assignee(
            session, tenant_id=review.tenant_id,
            workspace_id=review.workspace_id, user_id=body.assigned_user_id,
        )
    if value_changed:
        session.add(DealTabularCellRevisionRow(
            tenant_id=cell.tenant_id, workspace_id=cell.workspace_id,
            deal_id=cell.deal_id, review_id=cell.review_id, cell_id=cell.id,
            revision_number=cell.revision_number + 1,
            previous_value=cell.value, value=next_value,
            reason=body.reason, changed_by_user_id=auth.user_id,
        ))
        cell.value = next_value
        cell.display_value = next_display_value
        cell.revision_number += 1
        cell.execution_status = "completed"
        cell.error = None
        cell.is_stale = False
        cell.promoted_field_id = None
        cell.basis = f"Professional correction: {body.reason}"
        cell.provenance_sources = [
            *[
                source for source in list(cell.provenance_sources or [])
                if source.get("source_type") != "professional_correction"
            ],
            {
                "source_type": "professional_correction",
                "source_id": f"{cell.id}:{cell.revision_number}",
                "label": "Professional correction",
                "quoted_text": body.reason,
                "corrected_by_user_id": auth.user_id,
                "corrected_at": utcnow().isoformat(),
            },
        ]
        cell.review_status = "reviewed"
        cell.reviewed_by_user_id = auth.user_id
        cell.reviewed_at = utcnow()
        await mark_dependents_stale(
            session, review_id=review.id,
            source_column_id=cell.column_id, row_id=cell.row_id,
        )
    if body.review_status:
        cell.review_status = body.review_status
        if body.review_status in {"reviewed", "rejected"}:
            cell.reviewed_by_user_id = auth.user_id
            cell.reviewed_at = utcnow()
        if body.review_status == "verified":
            if cell.reviewed_by_user_id == auth.user_id:
                raise HTTPException(409, "Verification must be performed by a different reviewer")
            cell.verified_by_user_id = auth.user_id
            cell.verified_at = utcnow()
    if body.is_locked is not None:
        cell.is_locked = body.is_locked
    if "flag" in body.model_fields_set:
        cell.flag = body.flag
    if "assigned_user_id" in body.model_fields_set:
        cell.assigned_user_id = body.assigned_user_id
    record_activity(
        session, review, activity_type="cell_updated",
        actor_user_id=auth.user_id, target_type="cell", target_id=cell.id,
        summary=body.reason,
        metadata={
            "value_changed": value_changed,
            "review_status": cell.review_status,
            "is_locked": cell.is_locked,
            "revision_number": cell.revision_number,
        },
    )
    await session.commit()
    await session.refresh(cell)
    sources = list((await session.scalars(select(DealTabularCellSourceRow).where(
        DealTabularCellSourceRow.cell_id == cell.id,
    ))).all())
    filenames = {}
    for source in sources:
        document = await session.get(DealDocumentRow, source.deal_document_id)
        file = await session.get(VaultFileRow, document.vault_file_id) if document else None
        filenames[source.id] = file.filename if file else "Unknown file"
    return {
        "id": cell.id, "row_id": cell.row_id, "column_id": cell.column_id,
        "value": cell.value, "display_value": cell.display_value,
        "execution_status": cell.execution_status, "review_status": cell.review_status,
        "confidence": cell.confidence, "basis": cell.basis, "error": cell.error,
        "is_stale": cell.is_stale, "is_locked": cell.is_locked, "flag": cell.flag,
        "assigned_user_id": cell.assigned_user_id,
        "reviewed_by_user_id": cell.reviewed_by_user_id,
        "reviewed_at": cell.reviewed_at,
        "verified_by_user_id": cell.verified_by_user_id,
        "verified_at": cell.verified_at,
        "revision_number": cell.revision_number,
        "promoted_field_id": cell.promoted_field_id,
        "provenance_sources": list(cell.provenance_sources or []),
        "sources": [{
            "id": source.id, "deal_document_id": source.deal_document_id,
            "filename": filenames[source.id], "page_number": source.page_number,
            "sheet_name": source.sheet_name, "table_name": source.table_name,
            "row_label": source.row_label, "column_label": source.column_label,
            "cell_range": source.cell_range, "bounding_box": source.bounding_box,
            "source_locator": dict(source.source_locator or {}),
            "quoted_text": source.quoted_text, "source_hash": source.source_hash,
        } for source in sources],
    }


@router.get(
    "/deals/{deal_id}/tabular-reviews/{review_id}/cells/{cell_id}/revisions",
    response_model=list[TabularCellRevisionResponse],
)
async def list_tabular_cell_revisions(
    deal_id: str, review_id: str, cell_id: str,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> list[dict[str, Any]]:
    _, review = await _load_review(deal_id, review_id, auth, session)
    cell = await session.scalar(select(DealTabularCellRow).where(
        DealTabularCellRow.id == cell_id, DealTabularCellRow.review_id == review.id,
    ))
    if cell is None:
        raise HTTPException(404, "Tabular cell not found")
    rows = list((await session.scalars(select(DealTabularCellRevisionRow).where(
        DealTabularCellRevisionRow.cell_id == cell.id,
    ).order_by(DealTabularCellRevisionRow.revision_number))).all())
    return [{
        "id": row.id, "cell_id": row.cell_id, "revision_number": row.revision_number,
        "previous_value": row.previous_value, "value": row.value,
        "reason": row.reason, "changed_by_user_id": row.changed_by_user_id,
        "created_at": row.created_at,
    } for row in rows]


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/review",
    response_model=TabularBulkActionResponse,
)
async def review_tabular_cells(
    deal_id: str, review_id: str, body: TabularReviewAction,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    cells = list((await session.scalars(select(DealTabularCellRow).where(
        DealTabularCellRow.review_id == review.id,
        DealTabularCellRow.id.in_(body.cell_ids),
    ))).all())
    if len(cells) != len(set(body.cell_ids)):
        raise HTTPException(422, "Every cell_id must belong to this Review")
    if body.action == "assign":
        await _require_workspace_assignee(
            session, tenant_id=review.tenant_id,
            workspace_id=review.workspace_id, user_id=body.assigned_user_id,
        )
    for cell in cells:
        if body.action == "review":
            cell.review_status = "reviewed"
            cell.reviewed_by_user_id = auth.user_id
            cell.reviewed_at = utcnow()
        elif body.action == "verify":
            if cell.review_status != "reviewed":
                raise HTTPException(409, "A cell must be reviewed before verification")
            if cell.reviewed_by_user_id == auth.user_id:
                raise HTTPException(409, "Verification requires a different reviewer")
            cell.review_status = "verified"
            cell.verified_by_user_id = auth.user_id
            cell.verified_at = utcnow()
        elif body.action == "reject":
            cell.review_status = "rejected"
            cell.reviewed_by_user_id = auth.user_id
            cell.reviewed_at = utcnow()
        elif body.action == "lock":
            if cell.review_status != "verified":
                raise HTTPException(409, "Only verified cells can be locked")
            cell.is_locked = True
        elif body.action == "unlock":
            cell.is_locked = False
        elif body.action == "assign":
            cell.assigned_user_id = body.assigned_user_id
        elif body.action == "flag":
            cell.flag = body.flag or "attention"
        elif body.action == "clear_flag":
            cell.flag = None
    review.accepted_by_user_id = None
    review.accepted_at = None
    review.acceptance_note = None
    review.acceptance_snapshot = {}
    position = await _schedule_position(session, review)
    if position["can_accept"]:
        review.status = "ready"
    elif cells:
        review.status = "needs_review"
    record_activity(
        session, review, activity_type=f"cells_{body.action}",
        actor_user_id=auth.user_id, target_type="review", target_id=review.id,
        summary=f"Applied {body.action} to {len(cells)} Tabular cells",
        metadata={"cell_ids": body.cell_ids, "note": body.note},
    )
    await session.commit()
    return {"updated": len(cells), "action": body.action, "review_status": review.status}


@router.get(
    "/deals/{deal_id}/tabular-reviews/{review_id}/position",
    response_model=TabularSchedulePosition,
)
async def get_tabular_schedule_position(
    deal_id: str,
    review_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    _, review = await _load_review(deal_id, review_id, auth, session)
    return await _schedule_position(session, review)


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/acceptance",
    response_model=TabularSchedulePosition,
)
async def decide_tabular_schedule_acceptance(
    deal_id: str,
    review_id: str,
    body: TabularScheduleAcceptance,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(
        deal_id, review_id, auth, session, edit=True,
    )
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="editor",
    )
    position = await _schedule_position(session, review)
    if body.decision == "accepted":
        if not position["can_accept"]:
            raise HTTPException(
                409,
                "Resolve the schedule's blocking exceptions before professional acceptance",
            )
        review.status = "accepted"
        review.accepted_by_user_id = auth.user_id
        review.accepted_at = utcnow()
        review.acceptance_note = body.note
        review.acceptance_snapshot = {
            "review_version": review.version,
            "row_count": position["row_count"],
            "cell_count": position["cell_count"],
            "completed_cell_count": position["completed_cell_count"],
            "blocking_exception_count": 0,
            "firm_standard_evaluations": position["firm_standard_evaluations"],
            "firm_policy_version_ids": list(dict.fromkeys(
                evaluation["policy_version_id"]
                for evaluation in position["firm_standard_evaluations"]
            )),
        }
        summary = "Accepted the reviewed professional schedule"
    else:
        review.status = "needs_review"
        review.accepted_by_user_id = None
        review.accepted_at = None
        review.acceptance_note = body.note
        review.acceptance_snapshot = {
            "review_version": review.version,
            "returned": True,
            "blocking_exception_count": position["blocking_exception_count"],
        }
        summary = "Returned the professional schedule for correction"
    record_activity(
        session,
        review,
        activity_type=f"schedule_{body.decision}",
        actor_user_id=auth.user_id,
        target_type="review",
        target_id=review.id,
        summary=summary,
        metadata={"note": body.note, **review.acceptance_snapshot},
    )
    await session.commit()
    await session.refresh(review)
    return await _schedule_position(session, review)


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/comments",
    response_model=TabularCommentResponse, status_code=201,
)
async def create_tabular_comment(
    deal_id: str, review_id: str, body: TabularCommentCreate,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    for model, identifier in (
        (DealTabularSubjectRow, body.row_id),
        (DealTabularColumnRow, body.column_id),
        (DealTabularCellRow, body.cell_id),
    ):
        if identifier and await session.scalar(select(model.id).where(
            model.id == identifier, model.review_id == review.id,
        )) is None:
            raise HTTPException(422, "Comment target does not belong to this Review")
    comment = DealTabularCommentRow(
        tenant_id=review.tenant_id, workspace_id=review.workspace_id,
        deal_id=review.deal_id, review_id=review.id,
        row_id=body.row_id, column_id=body.column_id, cell_id=body.cell_id,
        body=body.body, created_by_user_id=auth.user_id,
    )
    session.add(comment)
    await session.commit()
    await session.refresh(comment)
    return _serialize_comment(comment)


def _serialize_comment(comment: DealTabularCommentRow) -> dict[str, Any]:
    return {
        "id": comment.id, "review_id": comment.review_id,
        "row_id": comment.row_id, "column_id": comment.column_id,
        "cell_id": comment.cell_id, "body": comment.body,
        "status": comment.status, "created_by_user_id": comment.created_by_user_id,
        "resolved_by_user_id": comment.resolved_by_user_id,
        "resolved_at": comment.resolved_at, "created_at": comment.created_at,
        "updated_at": comment.updated_at,
    }


@router.get(
    "/deals/{deal_id}/tabular-reviews/{review_id}/comments",
    response_model=list[TabularCommentResponse],
)
async def list_tabular_comments(
    deal_id: str, review_id: str, status: Literal["open", "resolved", "all"] = "all",
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> list[dict[str, Any]]:
    _, review = await _load_review(deal_id, review_id, auth, session)
    statement = select(DealTabularCommentRow).where(
        DealTabularCommentRow.review_id == review.id,
    )
    if status != "all":
        statement = statement.where(DealTabularCommentRow.status == status)
    rows = list((await session.scalars(statement.order_by(
        DealTabularCommentRow.created_at,
    ))).all())
    return [_serialize_comment(row) for row in rows]


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/comments/{comment_id}/resolve",
    response_model=TabularCommentResponse,
)
async def resolve_tabular_comment(
    deal_id: str, review_id: str, comment_id: str,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    _, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    comment = await session.scalar(select(DealTabularCommentRow).where(
        DealTabularCommentRow.id == comment_id,
        DealTabularCommentRow.review_id == review.id,
    ))
    if comment is None:
        raise HTTPException(404, "Tabular comment not found")
    comment.status = "resolved"
    comment.resolved_by_user_id = auth.user_id
    comment.resolved_at = utcnow()
    await session.commit()
    await session.refresh(comment)
    return _serialize_comment(comment)


def _serialize_run(run: DealTabularRunRow) -> dict[str, Any]:
    return {
        "id": run.id, "review_id": run.review_id,
        "idempotency_key": run.idempotency_key, "status": run.status,
        "target_column_ids": run.target_column_ids or [],
        "target_row_ids": run.target_row_ids or [],
        "total_cells": run.total_cells, "completed_cells": run.completed_cells,
        "failed_cells": run.failed_cells, "skipped_cells": run.skipped_cells,
        "error": run.error, "created_by_user_id": run.created_by_user_id,
        "started_at": run.started_at, "completed_at": run.completed_at,
        "created_at": run.created_at, "updated_at": run.updated_at,
    }


async def _execute_run_background(
    run_id: str, tenant_id: str, session_factory=None,
) -> None:
    from cyrenza.db import get_worker_session_factory, set_current_tenant

    set_current_tenant(tenant_id)
    factory = session_factory or get_worker_session_factory()
    async with factory() as worker_session:
        try:
            await execute_run(worker_session, run_id)
        # rationale: this is the background-task failure boundary; every unexpected
        # adapter/provider exception must terminalize the durable run before surfacing.
        except Exception as exc:
            await worker_session.rollback()
            await fail_run(worker_session, run_id, exc)
            raise


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/runs",
    response_model=TabularRunResponse, status_code=202,
)
async def start_tabular_run(
    deal_id: str, review_id: str, body: TabularRunCreate, request: Request,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    if review.status == "archived":
        raise HTTPException(409, "An archived Review cannot run")
    existing = await session.scalar(select(DealTabularRunRow).where(
        DealTabularRunRow.review_id == review.id,
        DealTabularRunRow.idempotency_key == body.idempotency_key,
    ))
    if existing:
        return _serialize_run(existing)
    columns = list((await session.scalars(select(DealTabularColumnRow).where(
        DealTabularColumnRow.review_id == review.id,
    ))).all())
    rows = list((await session.scalars(select(DealTabularSubjectRow).where(
        DealTabularSubjectRow.review_id == review.id,
    ))).all())
    column_ids = set(body.column_ids or [column.id for column in columns])
    row_ids = set(body.row_ids or [row.id for row in rows])
    if not column_ids or not row_ids:
        raise HTTPException(409, "A run requires at least one row and one column")
    if not column_ids.issubset({column.id for column in columns}):
        raise HTTPException(422, "Every column_id must belong to this Review")
    if not row_ids.issubset({row.id for row in rows}):
        raise HTTPException(422, "Every row_id must belong to this Review")
    executable_columns = [
        column for column in columns if column.id in column_ids and column.mode != "manual"
    ]
    run = DealTabularRunRow(
        tenant_id=review.tenant_id, workspace_id=review.workspace_id,
        deal_id=review.deal_id, review_id=review.id,
        idempotency_key=body.idempotency_key,
        target_column_ids=[column.id for column in executable_columns],
        target_row_ids=list(row_ids),
        total_cells=len(executable_columns) * len(row_ids),
        created_by_user_id=auth.user_id,
    )
    session.add(run)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(select(DealTabularRunRow).where(
            DealTabularRunRow.review_id == review.id,
            DealTabularRunRow.idempotency_key == body.idempotency_key,
        ))
        if existing:
            return _serialize_run(existing)
        raise
    await session.refresh(run)
    from cyrenza.observability.task_manager import spawn
    spawn(
        f"tabular_run:{run.id}",
        _execute_run_background(
            run.id, run.tenant_id,
            getattr(request.app.state, "session_factory_test", None),
        ),
    )
    return _serialize_run(run)


@router.get(
    "/deals/{deal_id}/tabular-reviews/{review_id}/runs/{run_id}",
    response_model=TabularRunResponse,
)
async def get_tabular_run(
    deal_id: str, review_id: str, run_id: str,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="viewer")
    run = await session.scalar(select(DealTabularRunRow).where(
        DealTabularRunRow.id == run_id, DealTabularRunRow.review_id == review.id,
    ))
    if run is None:
        raise HTTPException(404, "Tabular run not found")
    return _serialize_run(run)


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/runs/{run_id}/cancel",
    response_model=TabularRunResponse,
)
async def cancel_tabular_run(
    deal_id: str, review_id: str, run_id: str,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    deal, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    run = await session.scalar(select(DealTabularRunRow).where(
        DealTabularRunRow.id == run_id, DealTabularRunRow.review_id == review.id,
    ))
    if run is None:
        raise HTTPException(404, "Tabular run not found")
    if run.status not in TABULAR_RUN_TERMINAL:
        run.status = "cancelled"
        run.completed_at = utcnow()
        review.status = "cancelled"
        await append_run_event(session, run, "run_cancelled", {})
        await session.commit()
        await session.refresh(run)
    return _serialize_run(run)


@router.get("/deals/{deal_id}/tabular-reviews/{review_id}/runs/{run_id}/events")
async def stream_tabular_run_events(
    deal_id: str, review_id: str, run_id: str, request: Request,
    after: int = Query(0, ge=0),
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    deal, review = await _load_review(deal_id, review_id, auth, session)
    await require_workspace_member(deal.workspace_id, auth, session, min_role="viewer")
    run = await session.scalar(select(DealTabularRunRow).where(
        DealTabularRunRow.id == run_id, DealTabularRunRow.review_id == review.id,
    ))
    if run is None:
        raise HTTPException(404, "Tabular run not found")
    header_sequence = request.headers.get("last-event-id")
    if header_sequence and header_sequence.isdigit():
        after = max(after, int(header_sequence))

    async def events():
        sequence = after
        ticks = 0
        while True:
            rows = list((await session.scalars(select(DealTabularRunEventRow).where(
                DealTabularRunEventRow.run_id == run.id,
                DealTabularRunEventRow.sequence > sequence,
            ).order_by(DealTabularRunEventRow.sequence))).all())
            for event in rows:
                sequence = event.sequence
                data = json.dumps({
                    "run_id": run.id, "review_id": review.id,
                    "sequence": event.sequence, **dict(event.payload or {}),
                }, default=str)
                yield f"event: {event.event_type}\nid: {event.sequence}\ndata: {data}\n\n"
            await session.refresh(run)
            if run.status in TABULAR_RUN_TERMINAL and not rows:
                break
            if await request.is_disconnected():
                break
            ticks += 1
            if ticks % 30 == 0:
                yield ": keepalive\n\n"
            await asyncio.sleep(0.5)

    return SSEResponse(events())


@router.post(
    "/deals/{deal_id}/tabular-reviews/{review_id}/promote",
    response_model=TabularPromoteResponse,
)
async def promote_tabular_value(
    deal_id: str, review_id: str, body: TabularPromoteRequest,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    _, review = await _load_review(deal_id, review_id, auth, session, edit=True)
    cell = await session.scalar(select(DealTabularCellRow).where(
        DealTabularCellRow.id == body.cell_id,
        DealTabularCellRow.review_id == review.id,
    ))
    if cell is None:
        raise HTTPException(404, "Tabular cell not found")
    try:
        field = await promote_cell(
            session, cell, canonical_key=body.canonical_key,
            scope_type=body.scope_type, scope_id=body.scope_id,
            data_type=body.data_type, unit=body.unit, currency=body.currency,
            user_id=auth.user_id,
        )
    except TabularDomainError as exc:
        raise HTTPException(409, str(exc)) from exc
    record_activity(
        session, review, activity_type="cell_promoted",
        actor_user_id=auth.user_id, target_type="cell", target_id=cell.id,
        summary=f"Promoted verified Tabular value to {field.canonical_key}",
        metadata={"extracted_field_id": field.id, "canonical_key": field.canonical_key},
    )
    await session.commit()
    return {
        "cell_id": cell.id, "extracted_field_id": field.id,
        "canonical_key": field.canonical_key, "promoted": True,
    }


@router.get("/deals/{deal_id}/tabular-reviews/{review_id}/export")
async def export_tabular_review(
    deal_id: str, review_id: str,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> Response:
    _, review = await _load_review(deal_id, review_id, auth, session)
    content = await export_review_xlsx(session, review)
    filename = re.sub(r"[^A-Za-z0-9._-]+", "-", review.title).strip("-") or "tabular-review"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}.xlsx"'},
    )


@router.get(
    "/deals/{deal_id}/tabular-reviews/{review_id}/activity",
    response_model=TabularActivityResponse,
)
async def list_tabular_activity(
    deal_id: str, review_id: str,
    offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    _, review = await _load_review(deal_id, review_id, auth, session)
    revisions = list((await session.scalars(select(DealTabularCellRevisionRow).where(
        DealTabularCellRevisionRow.review_id == review.id,
    ))).all())
    comments = list((await session.scalars(select(DealTabularCommentRow).where(
        DealTabularCommentRow.review_id == review.id,
    ))).all())
    events = list((await session.scalars(select(DealTabularRunEventRow).where(
        DealTabularRunEventRow.review_id == review.id,
    ))).all())
    activities = list((await session.scalars(select(DealTabularActivityRow).where(
        DealTabularActivityRow.review_id == review.id,
    ))).all())
    items = [{
        "id": row.id, "activity_type": "cell_revision",
        "actor_user_id": row.changed_by_user_id, "target_id": row.cell_id,
        "summary": row.reason,
        "metadata": {"revision_number": row.revision_number},
        "created_at": row.created_at,
    } for row in revisions]
    items.extend({
        "id": row.id, "activity_type": "comment",
        "actor_user_id": row.created_by_user_id,
        "target_id": row.cell_id or row.row_id or row.column_id,
        "summary": row.body,
        "metadata": {"status": row.status}, "created_at": row.created_at,
    } for row in comments)
    items.extend({
        "id": row.id, "activity_type": "run_event",
        "actor_user_id": None, "target_id": row.run_id,
        "summary": row.event_type, "metadata": row.payload or {},
        "created_at": row.created_at,
    } for row in events)
    items.extend({
        "id": row.id, "activity_type": row.activity_type,
        "actor_user_id": row.actor_user_id, "target_id": row.target_id,
        "summary": row.summary, "metadata": row.metadata_ or {},
        "created_at": row.created_at,
    } for row in activities)
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return {
        "items": items[offset:offset + limit], "total": len(items),
        "offset": offset, "limit": limit,
    }


def _serialize_template(row: FirmTabularTemplateRow) -> dict[str, Any]:
    return {
        "id": row.id, "workspace_id": row.workspace_id, "name": row.name,
        "purpose": row.purpose, "row_subject_type": row.row_subject_type,
        "instructions": row.instructions, "source_strategy": row.source_strategy,
        "columns": row.column_definitions or [], "version": row.version,
        "is_active": row.is_active, "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at, "updated_at": row.updated_at,
    }


@router.get("/tabular-templates", response_model=list[TabularTemplateResponse])
async def list_tabular_templates(
    workspace_id: str = Query(..., min_length=1, max_length=36),
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> list[dict[str, Any]]:
    await require_workspace_member(workspace_id, auth, session)
    rows = list((await session.scalars(select(FirmTabularTemplateRow).where(
        FirmTabularTemplateRow.tenant_id == auth.tenant_id,
        FirmTabularTemplateRow.workspace_id == workspace_id,
        FirmTabularTemplateRow.is_active.is_(True),
    ).order_by(FirmTabularTemplateRow.name))).all())
    return [_serialize_template(row) for row in rows]


@router.post("/tabular-templates", response_model=TabularTemplateResponse, status_code=201)
async def create_tabular_template(
    body: TabularTemplateCreate,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
) -> dict[str, Any]:
    if auth.role not in {"owner", "admin", "super_admin"}:
        raise HTTPException(403, "Firm administrators manage Tabular templates")
    await require_workspace_member(body.workspace_id, auth, session, min_role="admin")
    template_keys = [column.key for column in body.columns]
    if len(template_keys) != len(set(template_keys)):
        raise HTTPException(422, "Template column keys must be unique")
    available_keys = set(template_keys)
    dependency_graph: dict[str, set[str]] = {}
    for column in body.columns:
        dependencies = set(column.dependency_column_keys)
        dependency_graph[column.key] = dependencies
        if column.key in dependencies or not dependencies.issubset(available_keys):
            raise HTTPException(422, "Template dependencies must reference other template columns")
        references = referenced_columns(
            column.calculation, column.conditions, key_name="column_key",
        )
        if not references.issubset(dependencies):
            raise HTTPException(422, "Every template column reference must be a declared dependency")
        if referenced_columns(column.calculation, column.conditions, key_name="column_id"):
            raise HTTPException(422, "Templates must use stable column_key references")
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit_template_column(column_key: str) -> None:
        if column_key in visited:
            return
        if column_key in visiting:
            raise HTTPException(422, "Template column dependencies contain a cycle")
        visiting.add(column_key)
        for dependency_key in dependency_graph[column_key]:
            visit_template_column(dependency_key)
        visiting.remove(column_key)
        visited.add(column_key)

    for template_key in template_keys:
        visit_template_column(template_key)
    prior_version = int((await session.scalar(select(func.coalesce(
        func.max(FirmTabularTemplateRow.version), 0,
    )).where(
        FirmTabularTemplateRow.workspace_id == body.workspace_id,
        FirmTabularTemplateRow.name == body.name,
    ))) or 0)
    row = FirmTabularTemplateRow(
        tenant_id=auth.tenant_id, workspace_id=body.workspace_id,
        name=body.name, purpose=body.purpose,
        row_subject_type=body.row_subject_type,
        instructions=body.instructions, source_strategy=body.source_strategy,
        column_definitions=[column.model_dump() for column in body.columns],
        version=prior_version + 1, created_by_user_id=auth.user_id,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _serialize_template(row)
