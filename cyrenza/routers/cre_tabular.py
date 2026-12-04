"""Typed HTTP contract for the canonical CRE Tabular engine."""

from __future__ import annotations

import uuid
from datetime import datetime
from functools import cmp_to_key
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import SSEResponse, require_workspace_member
from cyrenza.cre.professional_work import (
    tabular_work_owners,
)
from cyrenza.cre.tabular import (
    TABULAR_RUN_TERMINAL,
    TabularDomainError,
    append_run_event,
    build_tabular_output_context,
    execute_run,
    export_review_xlsx,
    fail_run,
    finalize_run_if_exhausted,
    load_cell_evidence_rows,
    load_row_source_rows,
    record_activity,
    referenced_columns,
    utcnow,
    validate_column_definition,
)
from cyrenza.models import (
    DealRow,
    FirmTabularTemplateRow,
    ProfessionalWorkEvidenceRow,
    ProfessionalWorkRow,
    TabularActivityRow,
    TabularCellRevisionRow,
    TabularCellRow,
    TabularColumnRow,
    TabularCommentRow,
    TabularRunEventRow,
    TabularRunRow,
    TabularSubjectRow,
    TabularSubjectSourceRow,
    TabularTableRow,
    VaultFileRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.security.deal_access import require_deal_access
from cyrenza.security.tabular_access import require_tabular_access

router = APIRouter(tags=["cre-tabular"])

ColumnMode = Literal[
    "extraction",
    "analysis",
    "classification",
    "manual",
    "deterministic_calculation",
    "conditional",
    "native",
]
RowSubjectType = Literal[
    "document",
    "document_group",
    "lease",
    "tenant",
    "unit",
    "financial_line",
    "period",
    "lender",
    "loan_proposal",
    "bid",
    "draw",
    "scenario",
    "comparable_transaction",
    "finding",
    "report",
    "custom",
    "deal",
    "property",
    "firm_intelligence",
    "precedent",
    "performance_period",
    "research_result",
    "market_record",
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


class TabularGridFilter(_StrictModel):
    column_id: str = Field(..., min_length=1, max_length=36)
    operator: Literal[
        "equals",
        "not_equals",
        "contains",
        "not_contains",
        "greater_than",
        "greater_than_or_equal",
        "less_than",
        "less_than_or_equal",
        "is_empty",
        "is_not_empty",
    ]
    value: str | int | float | bool | None = None

    @model_validator(mode="after")
    def value_required(self):
        if self.operator not in {"is_empty", "is_not_empty"} and self.value is None:
            raise ValueError("This filter requires a value")
        return self


class TabularGridSort(_StrictModel):
    column_id: str = Field(..., min_length=1, max_length=36)
    direction: Literal["ascending", "descending"] = "ascending"


class TabularViewConfig(_StrictModel):
    hidden_column_ids: list[str] = Field(default_factory=list, max_length=500)
    frozen_column_ids: list[str] = Field(default_factory=list, max_length=50)
    column_widths: dict[str, int] = Field(default_factory=dict)
    sorts: list[TabularGridSort] = Field(default_factory=list, max_length=10)
    filters: list[TabularGridFilter] = Field(default_factory=list, max_length=50)
    group_by_column_ids: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def valid_layout(self):
        for column_id, width in self.column_widths.items():
            if not column_id or len(column_id) > 36:
                raise ValueError("Column width keys must be column identifiers")
            if width < 72 or width > 1200:
                raise ValueError("Column widths must be between 72 and 1200 pixels")
        for values in (
            self.hidden_column_ids,
            self.frozen_column_ids,
            self.group_by_column_ids,
        ):
            if len(values) != len(set(values)):
                raise ValueError("Tabular view columns must be unique")
        if len({item.column_id for item in self.sorts}) != len(self.sorts):
            raise ValueError("A column can be sorted only once")
        return self


class TabularPatch(_StrictModel):
    title: str | None = Field(None, min_length=1, max_length=255)
    purpose: str | None = Field(None, max_length=4000)
    instructions: str | None = Field(None, max_length=12000)
    status: Literal["draft", "configured", "ready", "archived"] | None = None
    owner_user_id: str | None = Field(None, max_length=36)
    view_config: TabularViewConfig | None = None
    expected_version: int = Field(..., ge=1)


class TabularComposeRequest(_StrictModel):
    source_document_ids: list[str] = Field(default_factory=list, max_length=500)


class TabularComposeResponse(_StrictModel):
    tabular_id: str
    created_rows: int
    linked_sources: int
    created_cells: int
    unresolved_documents: int


class TabularSummary(_StrictModel):
    id: str
    deal_id: str | None
    workspace_id: str
    title: str
    purpose: str | None
    row_subject_type: str
    subject_label: str = "Subject"
    instructions: str | None
    status: str
    version: int
    owner_user_id: str
    accepted_by_user_id: str | None = None
    accepted_at: datetime | None = None
    acceptance_note: str | None = None
    view_config: TabularViewConfig = Field(default_factory=TabularViewConfig)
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


class TabularListResponse(_StrictModel):
    items: list[TabularSummary]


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
    dependency_column_keys: list[str] = Field(default_factory=list, max_length=32)
    calculation: dict[str, Any] = Field(default_factory=dict)
    conditions: list[dict[str, Any]] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def validate_definition(self):
        validate_column_definition(
            mode=self.mode,
            data_type=self.data_type,
            instruction=self.instruction,
            dependencies=[*self.dependency_column_ids, *self.dependency_column_keys],
            calculation=self.calculation,
            conditions=self.conditions,
        )
        return self


class TabularColumnResponse(TabularColumnCreate):
    id: str
    tabular_id: str
    position: int
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime


class TabularSubjectCreate(_StrictModel):
    record_key: str = Field(..., min_length=1, max_length=160)
    label: str = Field(..., min_length=1, max_length=255)
    subject_type: RowSubjectType
    subject_id: str | None = Field(None, max_length=160)
    position: int | None = Field(None, ge=0, le=100000)
    assigned_user_id: str | None = Field(None, max_length=36)
    evidence_ids: list[str] = Field(default_factory=list, max_length=200)


class TabularEvidenceLinkCreate(_StrictModel):
    evidence_id: str = Field(..., min_length=1, max_length=36)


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
    expected_version: int = Field(..., ge=1)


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
    tabular_id: str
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
    group_values: dict[str, str | int | float | bool | None] = Field(
        default_factory=dict,
    )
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
    expected_version: int = Field(..., ge=1)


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
    vault_file_id: str
    filename: str
    document_kind: str
    source_role: str
    source_locator: dict[str, Any]
    source_hash: str | None
    position: int


class TabularCellSourceResponse(_StrictModel):
    id: str | None = None
    source_type: str
    source_id: str
    label: str
    deal_document_id: str | None = None
    vault_file_id: str | None = None
    vault_file_version: int | None = None
    filename: str | None = None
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


class TabularCellResource(_StrictModel):
    kind: Literal["schedule", "table", "document", "model"]
    id: str
    title: str
    format: str | None = None
    api_path: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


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
    result_kind: Literal[
        "value",
        "calculation",
        "interpretation",
        "classification",
        "finding",
        "source_collection",
        "resource",
    ]
    resource: TabularCellResource | None = None
    sources: list[TabularCellSourceResponse]
    provenance_sources: list[dict[str, Any]] = Field(default_factory=list)


class TabularEvidenceResponse(_StrictModel):
    evidence_id: str
    row_id: str
    vault_file_id: str
    vault_file_version: int
    filename: str
    source_hash: str | None


class TabularGridResponse(_StrictModel):
    tabular: TabularSummary
    columns: list[TabularColumnResponse]
    rows: list[TabularRowResponse]
    cells: list[TabularCellResponse]
    row_sources: list[TabularSourceResponse]
    subject_evidence: list[TabularEvidenceResponse] = Field(default_factory=list)
    total_rows: int
    offset: int
    limit: int
    query: dict[str, Any] = Field(default_factory=dict)


class TabularGridQuery(_StrictModel):
    offset: int = Field(0, ge=0)
    limit: int = Field(100, ge=1, le=500)
    search: str | None = Field(None, max_length=200)
    filters: list[TabularGridFilter] = Field(default_factory=list, max_length=50)
    sorts: list[TabularGridSort] = Field(default_factory=list, max_length=10)
    group_by_column_ids: list[str] = Field(default_factory=list, max_length=10)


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
    tabular_id: str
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


class TabularChangeRequest(_StrictModel):
    """One Assistant-directed structural change and its focused execution."""

    action: Literal["add_column", "add_row", "attach_evidence", "sync_evidence"]
    column: TabularColumnCreate | None = None
    row: TabularSubjectCreate | None = None
    row_id: str | None = Field(None, max_length=36)
    evidence_id: str | None = Field(None, max_length=36)
    execute: bool = True
    idempotency_key: str | None = Field(None, min_length=8, max_length=120)

    @model_validator(mode="after")
    def validate_change(self):
        if self.action == "add_column" and self.column is None:
            raise ValueError("add_column requires a typed column")
        if self.action == "add_row" and self.row is None:
            raise ValueError("add_row requires a CRE row")
        if self.action == "attach_evidence" and (not self.row_id or not self.evidence_id):
            raise ValueError("attach_evidence requires row_id and evidence_id")
        return self


class TabularChangeResponse(_StrictModel):
    action: str
    tabular_id: str
    tabular_version: int
    column: TabularColumnResponse | None = None
    row: TabularRowResponse | None = None
    rows: list[TabularRowResponse] = Field(default_factory=list)
    source: TabularEvidenceResponse | None = None
    run: TabularRunResponse | None = None


class TabularAction(_StrictModel):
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
    expected_basis: str = Field(..., pattern=r"^[0-9a-f]{64}$")


class TabularSchedulePosition(_StrictModel):
    tabular_id: str
    basis_fingerprint: str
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
    tabular_id: str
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
            mode=self.mode,
            data_type=self.data_type,
            instruction=self.instruction,
            dependencies=self.dependency_column_keys,
            calculation=self.calculation,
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
        "can_edit": can_edit,
        "can_run": can_edit,
        "can_review": can_edit,
        "can_lock": can_edit,
        "can_promote": can_edit,
        "can_export": True,
        "can_manage_templates": is_admin,
    }


async def _validate_view_config(
    session,
    *,
    review: TabularTableRow,
    config: TabularViewConfig,
) -> dict[str, Any]:
    column_ids = set(
        (
            await session.scalars(
                select(TabularColumnRow.id).where(
                    TabularColumnRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    referenced = {
        *config.hidden_column_ids,
        *config.frozen_column_ids,
        *config.column_widths.keys(),
        *config.group_by_column_ids,
        *(item.column_id for item in config.sorts),
        *(item.column_id for item in config.filters),
    }
    unknown = sorted(referenced - column_ids - {"subject"})
    if unknown:
        raise HTTPException(422, "Tabular view references unknown columns")
    return config.model_dump(mode="json")


def _scrub_view_config_for_column(
    review: TabularTableRow,
    column_id: str,
) -> None:
    raw = dict(review.view_config or {})
    if not raw:
        return
    for key in ("hidden_column_ids", "frozen_column_ids", "group_by_column_ids"):
        raw[key] = [value for value in raw.get(key, []) if value != column_id]
    raw["sorts"] = [item for item in raw.get("sorts", []) if item.get("column_id") != column_id]
    raw["filters"] = [item for item in raw.get("filters", []) if item.get("column_id") != column_id]
    widths = dict(raw.get("column_widths", {}))
    widths.pop(column_id, None)
    raw["column_widths"] = widths
    review.view_config = raw


async def _load_deal(deal_id: str, auth: AuthContext, session, *, edit: bool = False) -> DealRow:
    return await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
        min_role="editor" if edit else "viewer",
    )


async def _load_review(
    deal_id: str,
    tabular_id: str,
    auth: AuthContext,
    session,
    *,
    edit: bool = False,
    production_change: bool = True,
) -> tuple[DealRow, TabularTableRow]:
    access = await require_tabular_access(
        tabular_id=tabular_id,
        auth=auth,
        session=session,
        min_role="editor" if edit else "viewer",
        expected_deal_id=deal_id,
        require_mutable=edit and production_change,
    )
    if access.deal is None:
        raise HTTPException(404, "Tabular result not found")
    return access.deal, access.review


async def _require_workspace_assignee(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str | None,
) -> None:
    if user_id is None:
        return
    member = await session.scalar(
        select(WorkspaceMemberRow.id).where(
            WorkspaceMemberRow.tenant_id == tenant_id,
            WorkspaceMemberRow.workspace_id == workspace_id,
            WorkspaceMemberRow.user_id == user_id,
        )
    )
    workspace_owner = None
    if member is None:
        workspace_owner = await session.scalar(
            select(WorkspaceRow.owner_id).where(
                WorkspaceRow.id == workspace_id,
                WorkspaceRow.tenant_id == tenant_id,
            )
        )
    if member is None and workspace_owner != user_id:
        raise HTTPException(422, "Assigned owner or reviewer must belong to this workspace")


async def _load_tabular(
    tabular_id,
    auth,
    session,
    *,
    edit=False,
    production_change=True,
):
    access = await require_tabular_access(
        tabular_id=tabular_id,
        auth=auth,
        session=session,
        min_role="editor" if edit else "viewer",
        require_mutable=edit and production_change,
    )
    return access.work, access.review


async def _load_review_authority_work(
    session,
    *,
    review: TabularTableRow,
) -> ProfessionalWorkRow:
    work = await session.get(ProfessionalWorkRow, review.professional_work_id)
    if (
        work is None
        or work.tenant_id != review.tenant_id
        or work.workspace_id != review.workspace_id
        or work.deal_context_id != review.deal_id
    ):
        raise HTTPException(409, "The Tabular work authority could not be resolved")
    return work


@router.get(
    "/tabular",
    response_model=TabularListResponse,
)
async def list_tabular(
    workspace_id: str = Query(..., min_length=1, max_length=36),
    deal_id: str | None = Query(None, min_length=1, max_length=36),
    include_archived: bool = False,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    member = await require_workspace_member(
        workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    statement = select(TabularTableRow).where(
        TabularTableRow.tenant_id == auth.tenant_id,
        TabularTableRow.workspace_id == workspace_id,
    )
    if deal_id is not None:
        await require_deal_access(
            deal_id=deal_id,
            auth=auth,
            session=session,
            expected_workspace_id=workspace_id,
        )
        statement = statement.where(TabularTableRow.deal_id == deal_id)
    if not include_archived:
        statement = statement.where(TabularTableRow.status != "archived")
    candidates = list(
        (
            await session.scalars(
                statement.order_by(
                    TabularTableRow.updated_at.desc(),
                )
            )
        ).all()
    )
    reviews: list[TabularTableRow] = []
    for candidate in candidates:
        try:
            access = await require_tabular_access(
                tabular_id=candidate.id,
                auth=auth,
                session=session,
                min_role="viewer",
            )
        except HTTPException as exc:
            if exc.status_code in {403, 404}:
                continue
            raise
        reviews.append(access.review)
    can_edit = auth.role in {"owner", "admin", "super_admin"} or getattr(member, "role", None) in {
        "owner",
        "admin",
        "editor",
    }
    return {
        "items": [
            await _serialize_review(
                session,
                review,
                can_edit=can_edit,
                is_admin=auth.role in {"owner", "admin", "super_admin"},
            )
            for review in reviews
        ]
    }


@router.get(
    "/tabular/{tabular_id}",
    response_model=TabularSummary,
)
async def get_tabular(
    tabular_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    work, review = await _load_tabular(
        tabular_id,
        auth,
        session,
    )
    member = await require_workspace_member(
        work.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    can_edit = auth.role in {"owner", "admin", "super_admin"} or getattr(member, "role", None) in {
        "owner",
        "admin",
        "editor",
    }
    return await _serialize_review(
        session,
        review,
        can_edit=can_edit,
        is_admin=auth.role in {"owner", "admin", "super_admin"},
    )


@router.patch(
    "/tabular/{tabular_id}",
    response_model=TabularSummary,
    include_in_schema=False,
)
async def update_tabular(
    tabular_id: str,
    body: TabularPatch,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    work, review = await _load_tabular(
        tabular_id,
        auth,
        session,
        edit=True,
    )
    await require_workspace_member(work.workspace_id, auth, session, min_role="editor")
    if review.version != body.expected_version:
        raise HTTPException(409, "Tabular work changed; reload before saving")
    for field in ("title", "purpose", "instructions", "status"):
        value = getattr(body, field)
        if value is not None:
            setattr(review, field, value)
    if body.owner_user_id is not None:
        await _require_workspace_assignee(
            session,
            tenant_id=work.tenant_id,
            workspace_id=work.workspace_id,
            user_id=body.owner_user_id,
        )
        review.owner_user_id = body.owner_user_id
    if body.view_config is not None:
        review.view_config = await _validate_view_config(
            session,
            review=review,
            config=body.view_config,
        )
    review.version += 1
    record_activity(
        session,
        review,
        activity_type="review_updated",
        actor_user_id=auth.user_id,
        target_type="review",
        target_id=review.id,
        summary="Updated Tabular work",
        metadata={"version": review.version},
    )
    await session.commit()
    await session.refresh(review)
    return await _serialize_review(
        session,
        review,
        can_edit=True,
        is_admin=auth.role in {"owner", "admin", "super_admin"},
    )


@router.delete(
    "/tabular/{tabular_id}",
    status_code=204,
    include_in_schema=False,
)
async def archive_tabular(
    tabular_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> Response:
    _, review = await _load_tabular(
        tabular_id,
        auth,
        session,
        edit=True,
    )
    if review.status == "running":
        raise HTTPException(409, "Cancel the active run before archiving this table")
    review.status = "archived"
    review.version += 1
    record_activity(
        session,
        review,
        activity_type="review_archived",
        actor_user_id=auth.user_id,
        target_type="review",
        target_id=review.id,
        summary="Archived Tabular work",
    )
    await session.commit()
    return Response(status_code=204)


@router.post(
    "/tabular/{tabular_id}/columns",
    response_model=TabularColumnResponse,
    status_code=201,
    include_in_schema=False,
)
async def add_tabular_column(
    tabular_id: str,
    body: TabularColumnCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    from cyrenza.cre.tabular_structure import add_work_schedule_column

    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    try:
        column = await add_work_schedule_column(
            session,
            work=work,
            review=review,
            user_id=auth.user_id,
            definition=body.model_dump(),
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "Column key or position already exists") from exc
    except TabularDomainError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.refresh(column)
    return _serialize_column(column)


@router.patch(
    "/tabular/{tabular_id}/columns/{column_id}",
    response_model=TabularColumnResponse,
    include_in_schema=False,
)
async def update_tabular_column(
    tabular_id: str,
    column_id: str,
    body: TabularColumnPatch,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    from cyrenza.cre.tabular_structure import update_work_schedule_column

    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    try:
        column = await update_work_schedule_column(
            session,
            work=work,
            review=review,
            column_id=column_id,
            user_id=auth.user_id,
            changes=body.model_dump(),
        )
        await session.commit()
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (TabularDomainError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.refresh(column)
    return _serialize_column(column)


@router.delete(
    "/tabular/{tabular_id}/columns/{column_id}",
    status_code=204,
    include_in_schema=False,
)
async def delete_tabular_column(
    tabular_id: str,
    column_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> Response:
    from cyrenza.cre.tabular_structure import delete_work_schedule_column

    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    try:
        await delete_work_schedule_column(
            session,
            work=work,
            review=review,
            column_id=column_id,
            user_id=auth.user_id,
        )
        _scrub_view_config_for_column(review, column_id)
        await session.commit()
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except TabularDomainError as exc:
        raise HTTPException(409, str(exc)) from exc
    return Response(status_code=204)


@router.post(
    "/tabular/{tabular_id}/rows",
    response_model=TabularRowResponse,
    status_code=201,
    include_in_schema=False,
)
async def add_tabular_subject(
    tabular_id: str,
    body: TabularSubjectCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    from cyrenza.cre.tabular_structure import add_work_schedule_row

    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    try:
        row = await add_work_schedule_row(
            session,
            work=work,
            review=review,
            user_id=auth.user_id,
            definition=body.model_dump(),
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "Row record_key or position already exists") from exc
    except TabularDomainError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.refresh(row)
    return {
        "id": row.id,
        "tabular_id": row.tabular_id,
        "record_key": row.record_key,
        "label": row.label,
        "subject_type": row.subject_type,
        "subject_id": row.subject_id,
        "position": row.position,
        "review_status": row.review_status,
        "assigned_user_id": row.assigned_user_id,
        "flag": row.flag,
        "is_locked": row.is_locked,
        "source_count": len(body.evidence_ids),
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


@router.patch(
    "/tabular/{tabular_id}/rows/{row_id}",
    response_model=TabularRowResponse,
    include_in_schema=False,
)
async def update_tabular_subject(
    tabular_id: str,
    row_id: str,
    body: TabularRowPatch,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    from cyrenza.cre.tabular_structure import bound_work_evidence_ids, update_work_schedule_row

    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    await require_workspace_member(work.workspace_id, auth, session, min_role="editor")
    if body.assigned_user_id is not None:
        await _require_workspace_assignee(
            session,
            tenant_id=review.tenant_id,
            workspace_id=review.workspace_id,
            user_id=body.assigned_user_id,
        )
    try:
        row = await update_work_schedule_row(
            session,
            work=work,
            review=review,
            row_id=row_id,
            user_id=auth.user_id,
            changes=body.model_dump(),
        )
        await session.commit()
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except TabularDomainError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.refresh(row)
    return {
        "id": row.id,
        "tabular_id": row.tabular_id,
        "record_key": row.record_key,
        "label": row.label,
        "subject_type": row.subject_type,
        "subject_id": row.subject_id,
        "position": row.position,
        "review_status": row.review_status,
        "assigned_user_id": row.assigned_user_id,
        "flag": row.flag,
        "is_locked": row.is_locked,
        "source_count": len(bound_work_evidence_ids(row=row, review=review)),
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


@router.delete(
    "/tabular/{tabular_id}/rows/{row_id}",
    status_code=204,
    include_in_schema=False,
)
async def delete_tabular_subject(
    tabular_id: str,
    row_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> Response:
    from cyrenza.cre.tabular_structure import delete_work_schedule_row

    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    try:
        await delete_work_schedule_row(
            session,
            work=work,
            review=review,
            row_id=row_id,
            user_id=auth.user_id,
        )
        await session.commit()
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except TabularDomainError as exc:
        raise HTTPException(409, str(exc)) from exc
    return Response(status_code=204)


@router.post(
    "/tabular/{tabular_id}/rows/{row_id}/evidence",
    response_model=TabularEvidenceResponse,
    status_code=201,
    include_in_schema=False,
)
async def add_tabular_subject_evidence(
    tabular_id: str,
    row_id: str,
    body: TabularEvidenceLinkCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    from cyrenza.cre.tabular_structure import bind_work_evidence

    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    row = await session.scalar(
        select(TabularSubjectRow).where(
            TabularSubjectRow.id == row_id,
            TabularSubjectRow.tabular_id == review.id,
        )
    )
    if row is None:
        raise HTTPException(404, "Tabular row not found")
    try:
        await bind_work_evidence(
            session,
            work=work,
            review=review,
            row=row,
            evidence_ids=[body.evidence_id],
            user_id=auth.user_id,
        )
    except TabularDomainError as exc:
        raise HTTPException(422, str(exc)) from exc
    evidence = await session.get(ProfessionalWorkEvidenceRow, body.evidence_id)
    file = await session.get(VaultFileRow, evidence.vault_file_id) if evidence else None
    await session.commit()
    return {
        "evidence_id": evidence.id,
        "row_id": row.id,
        "vault_file_id": evidence.vault_file_id,
        "vault_file_version": evidence.vault_file_version,
        "filename": file.filename if file else row.label,
        "source_hash": evidence.content_hash,
    }


@router.delete(
    "/tabular/{tabular_id}/rows/{row_id}/evidence/{evidence_id}",
    status_code=204,
    include_in_schema=False,
)
async def remove_tabular_evidence(
    tabular_id: str,
    row_id: str,
    evidence_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> Response:
    from cyrenza.cre.tabular_structure import unbind_work_evidence

    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    row = await session.scalar(
        select(TabularSubjectRow).where(
            TabularSubjectRow.id == row_id,
            TabularSubjectRow.tabular_id == review.id,
        )
    )
    if row is None:
        raise HTTPException(404, "Tabular row not found")
    try:
        await unbind_work_evidence(
            session,
            work=work,
            review=review,
            row=row,
            evidence_id=evidence_id,
            user_id=auth.user_id,
        )
        await session.commit()
    except TabularDomainError as exc:
        await session.rollback()
        raise HTTPException(409, str(exc)) from exc
    return Response(status_code=204)


@router.post(
    "/tabular/{tabular_id}/sync-evidence",
    response_model=list[TabularRowResponse],
    include_in_schema=False,
)
async def sync_tabular_evidence(
    tabular_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    from cyrenza.cre.tabular_structure import sync_work_evidence_rows

    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    try:
        rows = await sync_work_evidence_rows(
            session,
            work=work,
            review=review,
            user_id=auth.user_id,
        )
    except TabularDomainError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    for row in rows:
        await session.refresh(row)
    return [
        {
            "id": row.id,
            "tabular_id": row.tabular_id,
            "record_key": row.record_key,
            "label": row.label,
            "subject_type": row.subject_type,
            "subject_id": row.subject_id,
            "position": row.position,
            "review_status": row.review_status,
            "assigned_user_id": row.assigned_user_id,
            "flag": row.flag,
            "is_locked": row.is_locked,
            "source_count": 1,
            "created_by_user_id": row.created_by_user_id,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
        for row in rows
    ]


@router.post(
    "/tabular/{tabular_id}/changes",
    response_model=TabularChangeResponse,
    include_in_schema=False,
)
async def apply_tabular_change(
    tabular_id: str,
    body: TabularChangeRequest,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Apply one dynamic table change and populate only the affected cells."""
    from cyrenza.cre.tabular_structure import (
        add_work_schedule_column,
        add_work_schedule_row,
        bind_work_evidence,
        bound_work_evidence_ids,
        sync_work_evidence_rows,
    )

    work, review = await _load_tabular(
        tabular_id,
        auth,
        session,
        edit=True,
    )
    await require_workspace_member(
        work.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    changed_column = None
    changed_row = None
    changed_rows: list[TabularSubjectRow] = []
    changed_source = None
    target_column_ids: list[str] = []
    target_row_ids: list[str] = []
    try:
        if body.action == "add_column":
            if body.column is None:
                raise ValueError("add_column requires a column definition")
            changed_column = await add_work_schedule_column(
                session,
                work=work,
                review=review,
                user_id=auth.user_id,
                definition=body.column.model_dump(),
            )
            if changed_column.mode != "manual":
                target_column_ids = [changed_column.id]
                target_row_ids = list(
                    (
                        await session.scalars(
                            select(TabularSubjectRow.id).where(
                                TabularSubjectRow.tabular_id == review.id,
                            )
                        )
                    ).all()
                )
        elif body.action == "add_row":
            if body.row is None:
                raise ValueError("add_row requires a row definition")
            changed_row = await add_work_schedule_row(
                session,
                work=work,
                review=review,
                user_id=auth.user_id,
                definition=body.row.model_dump(),
            )
            target_row_ids = [changed_row.id]
            target_column_ids = list(
                (
                    await session.scalars(
                        select(TabularColumnRow.id).where(
                            TabularColumnRow.tabular_id == review.id,
                            TabularColumnRow.mode != "manual",
                        )
                    )
                ).all()
            )
        elif body.action == "attach_evidence":
            if not body.evidence_id:
                raise ValueError("attach_evidence requires evidence_id")
            changed_row = await session.scalar(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.id == body.row_id,
                    TabularSubjectRow.tabular_id == review.id,
                )
            )
            if changed_row is None:
                raise LookupError("Tabular row not found")
            await bind_work_evidence(
                session,
                work=work,
                review=review,
                row=changed_row,
                evidence_ids=[body.evidence_id],
                user_id=auth.user_id,
            )
            evidence = await session.get(
                ProfessionalWorkEvidenceRow,
                body.evidence_id,
            )
            file = await session.get(VaultFileRow, evidence.vault_file_id)
            changed_source = {
                "evidence_id": evidence.id,
                "row_id": changed_row.id,
                "vault_file_id": evidence.vault_file_id,
                "vault_file_version": evidence.vault_file_version,
                "filename": file.filename,
                "source_hash": evidence.content_hash,
            }
            target_row_ids = [changed_row.id]
            target_column_ids = list(
                (
                    await session.scalars(
                        select(TabularColumnRow.id).where(
                            TabularColumnRow.tabular_id == review.id,
                            TabularColumnRow.mode != "manual",
                        )
                    )
                ).all()
            )
        else:
            rows_before = list(
                (
                    await session.scalars(
                        select(TabularSubjectRow).where(
                            TabularSubjectRow.tabular_id == review.id,
                        )
                    )
                ).all()
            )
            evidence_before = {row.id: set(bound_work_evidence_ids(row=row, review=review)) for row in rows_before}
            changed_rows = await sync_work_evidence_rows(
                session,
                work=work,
                review=review,
                user_id=auth.user_id,
            )
            rows_after = list(
                (
                    await session.scalars(
                        select(TabularSubjectRow).where(
                            TabularSubjectRow.tabular_id == review.id,
                        )
                    )
                ).all()
            )
            target_row_ids = [
                row.id
                for row in rows_after
                if set(bound_work_evidence_ids(row=row, review=review)) != evidence_before.get(row.id, set())
            ]
            target_column_ids = list(
                (
                    await session.scalars(
                        select(TabularColumnRow.id).where(
                            TabularColumnRow.tabular_id == review.id,
                            TabularColumnRow.mode != "manual",
                        )
                    )
                ).all()
            )
        await session.flush()
    except LookupError as exc:
        await session.rollback()
        raise HTTPException(404, str(exc)) from exc
    except (IntegrityError, TabularDomainError, ValueError) as exc:
        await session.rollback()
        raise HTTPException(409, str(exc)) from exc

    run = None
    if body.execute and target_column_ids and target_row_ids:
        run_body = TabularRunCreate(
            idempotency_key=(body.idempotency_key or f"change-{body.action}-{uuid.uuid4()}"),
            column_ids=target_column_ids,
            row_ids=target_row_ids,
        )
        run = await _start_schedule_run(
            session,
            review=review,
            body=run_body,
            request=request,
            auth=auth,
        )
    else:
        await session.commit()
    await session.refresh(review)
    return {
        "action": body.action,
        "tabular_id": review.id,
        "tabular_version": review.version,
        "column": _serialize_column(changed_column) if changed_column else None,
        "row": await _serialize_row(session, changed_row) if changed_row else None,
        "rows": [await _serialize_row(session, row) for row in changed_rows],
        "source": changed_source,
        "run": run,
    }


@router.patch(
    "/tabular/{tabular_id}/cells/{cell_id}",
    response_model=TabularCellResponse,
    include_in_schema=False,
)
async def update_tabular_cell(
    tabular_id: str,
    cell_id: str,
    body: TabularCellPatch,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    from cyrenza.cre.tabular_structure import update_work_schedule_cell

    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    await require_workspace_member(work.workspace_id, auth, session, min_role="editor")
    if "assigned_user_id" in body.model_fields_set:
        await _require_workspace_assignee(
            session,
            tenant_id=review.tenant_id,
            workspace_id=review.workspace_id,
            user_id=body.assigned_user_id,
        )
    try:
        cell = await update_work_schedule_cell(
            session,
            work=work,
            review=review,
            cell_id=cell_id,
            user_id=auth.user_id,
            changes=body.model_dump(),
            fields_set=set(body.model_fields_set),
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except TabularDomainError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(cell)
    column = await session.get(TabularColumnRow, cell.column_id)
    return {
        "id": cell.id,
        "row_id": cell.row_id,
        "column_id": cell.column_id,
        "value": cell.value,
        "display_value": cell.display_value,
        "execution_status": cell.execution_status,
        "review_status": cell.review_status,
        "confidence": cell.confidence,
        "basis": cell.basis,
        "error": cell.error,
        "is_stale": cell.is_stale,
        "is_locked": cell.is_locked,
        "flag": cell.flag,
        "assigned_user_id": cell.assigned_user_id,
        "reviewed_by_user_id": cell.reviewed_by_user_id,
        "reviewed_at": cell.reviewed_at,
        "verified_by_user_id": cell.verified_by_user_id,
        "verified_at": cell.verified_at,
        "revision_number": cell.revision_number,
        "promoted_field_id": cell.promoted_field_id,
        **_cell_presentation(cell, column),
        "sources": _merge_cell_sources([], list(cell.provenance_sources or [])),
        "provenance_sources": list(cell.provenance_sources or []),
    }


@router.get("/tabular/{tabular_id}/grid", response_model=TabularGridResponse)
async def get_tabular_grid(
    tabular_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    search: str | None = Query(None, max_length=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    work, review = await _load_tabular(tabular_id, auth, session)
    member = await require_workspace_member(work.workspace_id, auth, session, min_role="viewer")
    return await _tabular_grid(
        session,
        review=review,
        auth=auth,
        can_edit=auth.role in {"owner", "admin", "super_admin"}
        or getattr(member, "role", None) in {"owner", "admin", "editor"},
        query=TabularGridQuery(offset=offset, limit=limit, search=search),
    )


@router.post(
    "/tabular/{tabular_id}/grid/query",
    response_model=TabularGridResponse,
)
async def query_tabular_grid(
    tabular_id: str,
    body: TabularGridQuery,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    work, review = await _load_tabular(
        tabular_id,
        auth,
        session,
    )
    member = await require_workspace_member(
        work.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    return await _tabular_grid(
        session,
        review=review,
        auth=auth,
        can_edit=(
            auth.role in {"owner", "admin", "super_admin"}
            or getattr(member, "role", None) in {"owner", "admin", "editor"}
        ),
        query=body,
    )


@router.get("/tabular/{tabular_id}/updates", response_class=Response,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Authorized live invalidations; initial/reconnected tabular_changed requires a grid refresh."}})
async def live_tabular_updates(
    tabular_id: str, request: Request,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    """Keep the same table current without exposing internal execution runs.

    This is a coalescing invalidation stream, not a delta log. On every new
    connection (including Last-Event-ID reconnect), refetch the current grid.
    """
    from contextlib import aclosing

    from cyrenza.cre.tabular_live import TabularNotifications, table_change_frames
    from cyrenza.db import get_session_factory
    from cyrenza.security.derived_access import guard_stream_output

    access = await require_tabular_access(tabular_id=tabular_id, auth=auth, session=session)
    workspace_id = access.work.workspace_id
    if not hasattr(request.app.state, "tabular_notifications"):
        request.app.state.tabular_notifications = TabularNotifications(
            session.get_bind().url.render_as_string(hide_password=False),
        )
    notifications = request.app.state.tabular_notifications
    factory = getattr(request.app.state, "session_factory_test", None) or get_session_factory()
    await session.rollback()  # Never hold a request read transaction open while waiting.
    guarded = guard_stream_output(
        table_change_frames(notifications, tenant_id=auth.tenant_id, tabular_id=tabular_id),
        auth=auth, session_factory=factory, stream_id="", workspace_id=workspace_id,
        references={("tabular", tabular_id)}, read_snapshot=False,
        resource_path=f"/v1/tabular/{tabular_id}/updates",
    )

    async def frames():
        async with aclosing(guarded):
            async for frame in guarded:
                # The shared guard terminates chat with message_stop. This is
                # a table subscription, not a new Assistant message.
                if not frame.startswith(b"event: message_stop"):
                    yield frame

    return SSEResponse(frames())


@router.get(
    "/tabular/{tabular_id}/output-context",
    response_model=dict[str, Any],
    include_in_schema=False,
)
async def get_tabular_output_context(
    tabular_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    _, review = await _load_tabular(tabular_id, auth, session)
    return await build_tabular_output_context(session, review)


@router.get(
    "/tabular/{tabular_id}/position",
    response_model=TabularSchedulePosition,
    include_in_schema=False,
)
async def get_tabular_position(
    tabular_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    _, review = await _load_tabular(tabular_id, auth, session)
    return await _schedule_position(session, review)


@router.get(
    "/tabular/{tabular_id}/cells/{cell_id}/revisions",
    response_model=list[TabularCellRevisionResponse],
    include_in_schema=False,
)
async def list_tabular_cell_revisions(
    tabular_id: str,
    cell_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    _, review = await _load_tabular(tabular_id, auth, session)
    cell = await session.scalar(
        select(TabularCellRow).where(
            TabularCellRow.id == cell_id,
            TabularCellRow.tabular_id == review.id,
        )
    )
    if cell is None:
        raise HTTPException(404, "Tabular cell not found")
    revisions = list(
        (
            await session.scalars(
                select(TabularCellRevisionRow)
                .where(
                    TabularCellRevisionRow.cell_id == cell.id,
                )
                .order_by(TabularCellRevisionRow.revision_number)
            )
        ).all()
    )
    return [
        {
            "id": row.id,
            "cell_id": row.cell_id,
            "revision_number": row.revision_number,
            "previous_value": row.previous_value,
            "value": row.value,
            "reason": row.reason,
            "changed_by_user_id": row.changed_by_user_id,
            "created_at": row.created_at,
        }
        for row in revisions
    ]


@router.post(
    "/tabular/{tabular_id}/review",
    response_model=TabularBulkActionResponse,
    include_in_schema=False,
)
async def review_tabular_cells(
    tabular_id: str,
    body: TabularAction,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    work, review = await _load_tabular(
        tabular_id,
        auth,
        session,
        edit=True,
    )
    await require_workspace_member(work.workspace_id, auth, session, min_role="editor")
    cells = list(
        (
            await session.scalars(
                select(TabularCellRow).where(
                    TabularCellRow.tabular_id == review.id,
                    TabularCellRow.id.in_(body.cell_ids),
                )
            )
        ).all()
    )
    if len(cells) != len(set(body.cell_ids)):
        raise HTTPException(422, "Every cell_id must belong to this table")
    if body.action == "assign":
        await _require_workspace_assignee(
            session,
            tenant_id=work.tenant_id,
            workspace_id=work.workspace_id,
            user_id=body.assigned_user_id,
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
    review.status = "ready" if position["can_accept"] else "needs_review"
    record_activity(
        session,
        review,
        activity_type=f"cells_{body.action}",
        actor_user_id=auth.user_id,
        target_type="review",
        target_id=review.id,
        summary=f"Applied {body.action} to {len(cells)} Tabular cells",
        metadata={"cell_ids": body.cell_ids, "note": body.note},
    )
    await session.commit()
    return {
        "updated": len(cells),
        "action": body.action,
        "review_status": review.status,
    }


@router.post(
    "/tabular/{tabular_id}/comments",
    response_model=TabularCommentResponse,
    status_code=201,
    include_in_schema=False,
)
async def create_tabular_comment(
    tabular_id: str,
    body: TabularCommentCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    work, review = await _load_tabular(
        tabular_id,
        auth,
        session,
        edit=True,
        production_change=False,
    )
    await require_workspace_member(work.workspace_id, auth, session, min_role="editor")
    for model, identifier in (
        (TabularSubjectRow, body.row_id),
        (TabularColumnRow, body.column_id),
        (TabularCellRow, body.cell_id),
    ):
        if (
            identifier
            and await session.scalar(
                select(model.id).where(
                    model.id == identifier,
                    model.tabular_id == review.id,
                )
            )
            is None
        ):
            raise HTTPException(422, "Comment target does not belong to this table")
    comment = TabularCommentRow(
        tenant_id=review.tenant_id,
        workspace_id=review.workspace_id,
        deal_id=review.deal_id,
        tabular_id=review.id,
        row_id=body.row_id,
        column_id=body.column_id,
        cell_id=body.cell_id,
        body=body.body,
        created_by_user_id=auth.user_id,
    )
    session.add(comment)
    await session.commit()
    await session.refresh(comment)
    return _serialize_comment(comment)


@router.get(
    "/tabular/{tabular_id}/comments",
    response_model=list[TabularCommentResponse],
    include_in_schema=False,
)
async def list_tabular_comments(
    tabular_id: str,
    status: Literal["open", "resolved", "all"] = "all",
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    _, review = await _load_tabular(tabular_id, auth, session)
    statement = select(TabularCommentRow).where(
        TabularCommentRow.tabular_id == review.id,
    )
    if status != "all":
        statement = statement.where(TabularCommentRow.status == status)
    comments = list(
        (
            await session.scalars(
                statement.order_by(
                    TabularCommentRow.created_at,
                )
            )
        ).all()
    )
    return [_serialize_comment(comment) for comment in comments]


@router.post(
    "/tabular/{tabular_id}/comments/{comment_id}/resolve",
    response_model=TabularCommentResponse,
    include_in_schema=False,
)
async def resolve_tabular_comment(
    tabular_id: str,
    comment_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    work, review = await _load_tabular(
        tabular_id,
        auth,
        session,
        edit=True,
        production_change=False,
    )
    await require_workspace_member(work.workspace_id, auth, session, min_role="editor")
    comment = await session.scalar(
        select(TabularCommentRow).where(
            TabularCommentRow.id == comment_id,
            TabularCommentRow.tabular_id == review.id,
        )
    )
    if comment is None:
        raise HTTPException(404, "Tabular comment not found")
    comment.status = "resolved"
    comment.resolved_by_user_id = auth.user_id
    comment.resolved_at = utcnow()
    await session.commit()
    await session.refresh(comment)
    return _serialize_comment(comment)


@router.get(
    "/tabular/{tabular_id}/activity",
    response_model=TabularActivityResponse,
    include_in_schema=False,
)
async def list_tabular_activity(
    tabular_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    _, review = await _load_tabular(tabular_id, auth, session)
    return await _tabular_activity(
        session,
        review=review,
        offset=offset,
        limit=limit,
    )


@router.post(
    "/tabular/{tabular_id}/runs",
    status_code=202,
    response_model=TabularRunResponse,
    include_in_schema=False,
)
async def start_tabular_update(
    tabular_id: str,
    body: TabularRunCreate,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    await require_workspace_member(work.workspace_id, auth, session, min_role="editor")
    return await _start_schedule_run(session, review=review, body=body, request=request, auth=auth)


@router.get(
    "/tabular/{tabular_id}/runs/{run_id}",
    response_model=TabularRunResponse,
    include_in_schema=False,
)
async def get_tabular_update(
    tabular_id: str,
    run_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    work, review = await _load_tabular(tabular_id, auth, session)
    await require_workspace_member(work.workspace_id, auth, session, min_role="viewer")
    run = await session.scalar(
        select(TabularRunRow).where(
            TabularRunRow.id == run_id,
            TabularRunRow.tabular_id == review.id,
        )
    )
    if run is None:
        raise HTTPException(404, "Tabular update not found")
    run, _ = await finalize_run_if_exhausted(session, run)
    await session.refresh(run)
    return _serialize_run(run)


@router.post(
    "/tabular/{tabular_id}/runs/{run_id}/cancel",
    response_model=TabularRunResponse,
    include_in_schema=False,
)
async def cancel_tabular_update(
    tabular_id: str,
    run_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    work, review = await _load_tabular(
        tabular_id,
        auth,
        session,
        edit=True,
    )
    await require_workspace_member(work.workspace_id, auth, session, min_role="editor")
    run = await session.scalar(
        select(TabularRunRow).where(
            TabularRunRow.id == run_id,
            TabularRunRow.tabular_id == review.id,
        )
    )
    if run is None:
        raise HTTPException(404, "Tabular run not found")
    if run.status not in TABULAR_RUN_TERMINAL:
        run.status = "cancelled"
        run.completed_at = utcnow()
        run.lease_owner_id = None
        run.lease_expires_at = None
        run.heartbeat_at = run.completed_at
        review.status = "cancelled"
        await append_run_event(session, run, "run_cancelled", {})
        await session.commit()
        await session.refresh(run)
    return _serialize_run(run)




@router.post(
    "/tabular/{tabular_id}/acceptance",
    response_model=TabularSchedulePosition,
    include_in_schema=False,
)
async def accept_tabular(
    tabular_id: str,
    body: TabularScheduleAcceptance,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    work, review = await _load_tabular(tabular_id, auth, session, edit=True)
    await require_workspace_member(work.workspace_id, auth, session, min_role="editor")
    return await _accept_schedule(session, review=review, auth=auth, body=body)


@router.get("/tabular/{tabular_id}/export")
async def export_tabular(
    tabular_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    work, review = await _load_tabular(tabular_id, auth, session)
    await require_workspace_member(work.workspace_id, auth, session, min_role="viewer")
    content = await export_review_xlsx(session, review)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="work-schedule.xlsx"'},
    )


def _serialize_column(row: TabularColumnRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "tabular_id": row.tabular_id,
        "key": row.key,
        "label": row.label,
        "instruction": row.instruction,
        "data_type": row.data_type,
        "mode": row.mode,
        "position": row.position,
        "is_required": row.is_required,
        "format_config": row.format_config or {},
        "dependency_column_ids": row.dependency_column_ids or [],
        "calculation": row.calculation or {},
        "conditions": row.conditions or [],
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _cell_presentation(
    cell: TabularCellRow,
    column: TabularColumnRow | None,
) -> dict[str, Any]:
    """Expose professional result meaning without leaking execution machinery."""
    if column is None:
        return {"result_kind": "value", "resource": None}
    if column.data_type == "resource":
        resource = dict(cell.value) if isinstance(cell.value, dict) else None
        return {"result_kind": "resource", "resource": resource}
    if column.data_type == "finding":
        return {"result_kind": "finding", "resource": None}
    if column.data_type == "source_collection":
        return {"result_kind": "source_collection", "resource": None}
    if column.mode == "deterministic_calculation":
        return {"result_kind": "calculation", "resource": None}
    if column.mode == "classification":
        return {"result_kind": "classification", "resource": None}
    if column.mode in {"analysis", "conditional"}:
        return {"result_kind": "interpretation", "resource": None}
    return {"result_kind": "value", "resource": None}


def _serialize_provenance_source(source: dict[str, Any]) -> dict[str, Any] | None:
    locator = dict(source.get("source_locator") or {})
    detail = dict(source.get("detail") or {})
    vault_file_id = source.get("vault_file_id") or locator.get("vault_file_id") or detail.get("file_id")
    source_type = str(source.get("source_type") or ("vault_file" if vault_file_id else "")).strip()
    source_id = str(source.get("source_id") or source.get("deal_document_id") or source.get("source_key") or vault_file_id or "").strip()
    if not source_type or not source_id:
        return None
    vault_file_version = (
        source.get("vault_file_version") or locator.get("vault_file_version") or detail.get("vault_file_version")
    )
    label = str(source.get("label") or source.get("filename") or locator.get("filename") or source_id)
    return {
        "id": source.get("id"),
        "source_type": source_type,
        "source_id": source_id,
        "label": label,
        "deal_document_id": source.get("deal_document_id"),
        "vault_file_id": str(vault_file_id) if vault_file_id else None,
        "vault_file_version": (int(vault_file_version) if vault_file_version is not None else None),
        "filename": source.get("filename") or label,
        "page_number": source.get("page_number") or locator.get("page_number") or locator.get("page"),
        "sheet_name": source.get("sheet_name") or locator.get("sheet_name") or locator.get("sheet"),
        "table_name": source.get("table_name") or locator.get("table"),
        "row_label": source.get("row_label") or locator.get("row"),
        "column_label": source.get("column_label") or locator.get("column_label"),
        "cell_range": source.get("cell_range") or locator.get("cell_range"),
        "bounding_box": source.get("bounding_box") or locator.get("bounding_box"),
        "source_locator": locator,
        "quoted_text": source.get("quoted_text"),
        "source_hash": source.get("source_hash") or detail.get("content_hash"),
    }


def _merge_cell_sources(
    stored: list[dict[str, Any]],
    provenance: list[dict[str, Any]],
    *,
    admitted_filenames: dict[tuple[str, int], str] | None = None,
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for candidate in [*stored, *provenance]:
        payload = _serialize_provenance_source(candidate)
        if payload is None:
            continue
        # Professional-source receipts carry exact file/version coordinates,
        # not presentation labels. Resolve names only from the admitted source
        # rows already authorized by this table's access boundary. Never use a
        # matching filename or the newest version as a substitute.
        file_id, file_version = payload.get("vault_file_id"), payload.get("vault_file_version")
        filename = (admitted_filenames or {}).get((file_id, file_version)) if (
            isinstance(file_id, str) and isinstance(file_version, int)
        ) else None
        if filename:
            payload["filename"] = payload["label"] = filename
        key = (
            payload["source_type"],
            payload["source_id"],
            str(payload.get("quoted_text") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        merged.append(payload)
    return merged


def _serialize_comment(comment: TabularCommentRow) -> dict[str, Any]:
    return {
        "id": comment.id,
        "tabular_id": comment.tabular_id,
        "row_id": comment.row_id,
        "column_id": comment.column_id,
        "cell_id": comment.cell_id,
        "body": comment.body,
        "status": comment.status,
        "created_by_user_id": comment.created_by_user_id,
        "resolved_by_user_id": comment.resolved_by_user_id,
        "resolved_at": comment.resolved_at,
        "created_at": comment.created_at,
        "updated_at": comment.updated_at,
    }


def _serialize_run(run: TabularRunRow) -> dict[str, Any]:
    return {
        "id": run.id,
        "tabular_id": run.tabular_id,
        "idempotency_key": run.idempotency_key,
        "status": run.status,
        "target_column_ids": run.target_column_ids or [],
        "target_row_ids": run.target_row_ids or [],
        "total_cells": run.total_cells,
        "completed_cells": run.completed_cells,
        "failed_cells": run.failed_cells,
        "skipped_cells": run.skipped_cells,
        "error": run.error,
        "created_by_user_id": run.created_by_user_id,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
    }


def _serialize_template(row: FirmTabularTemplateRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "name": row.name,
        "purpose": row.purpose,
        "row_subject_type": row.row_subject_type,
        "instructions": row.instructions,
        "source_strategy": row.source_strategy,
        "columns": row.column_definitions or [],
        "version": row.version,
        "is_active": row.is_active,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def _execute_run_background(
    run_id: str,
    tenant_id: str,
    session_factory=None,
) -> None:
    from cyrenza.db import get_worker_session_factory, set_current_tenant

    set_current_tenant(tenant_id)
    factory = session_factory or get_worker_session_factory()
    async with factory() as worker_session:
        try:
            await execute_run(worker_session, run_id)
        # rationale: the durable worker must convert any provider, parser, or
        # calculation failure into the persisted Tabular failure state.
        except Exception as exc:
            await worker_session.rollback()
            await fail_run(worker_session, run_id, exc)
            raise


async def _start_schedule_run(
    session,
    *,
    review: TabularTableRow,
    body: TabularRunCreate,
    request: Request,
    auth: AuthContext,
) -> dict[str, Any]:
    if review.status == "archived":
        raise HTTPException(409, "An archived table cannot be updated")
    existing = await session.scalar(
        select(TabularRunRow).where(
            TabularRunRow.tabular_id == review.id,
            TabularRunRow.idempotency_key == body.idempotency_key,
        )
    )
    if existing is not None:
        return _serialize_run(existing)
    columns = list(
        (
            await session.scalars(
                select(TabularColumnRow).where(
                    TabularColumnRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    rows = list(
        (
            await session.scalars(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    column_ids = set(body.column_ids or [column.id for column in columns])
    row_ids = set(body.row_ids or [row.id for row in rows])
    if not column_ids or not row_ids:
        raise HTTPException(409, "A table update requires at least one subject and one column")
    if not column_ids.issubset({column.id for column in columns}):
        raise HTTPException(422, "Every column must belong to this table")
    if not row_ids.issubset({row.id for row in rows}):
        raise HTTPException(422, "Every subject must belong to this table")
    executable_columns = [column for column in columns if column.id in column_ids and column.mode != "manual"]
    run = TabularRunRow(
        tenant_id=review.tenant_id,
        workspace_id=review.workspace_id,
        deal_id=review.deal_id,
        tabular_id=review.id,
        idempotency_key=body.idempotency_key,
        target_column_ids=[column.id for column in executable_columns],
        target_row_ids=sorted(row_ids),
        total_cells=len(executable_columns) * len(row_ids),
        created_by_user_id=auth.user_id,
    )
    session.add(run)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(
            select(TabularRunRow).where(
                TabularRunRow.tabular_id == review.id,
                TabularRunRow.idempotency_key == body.idempotency_key,
            )
        )
        if existing is not None:
            return _serialize_run(existing)
        raise
    await session.refresh(run)
    from cyrenza.observability.task_manager import spawn

    spawn(
        f"tabular_run:{run.id}",
        _execute_run_background(
            run.id,
            run.tenant_id,
            getattr(request.app.state, "session_factory_test", None),
        ),
    )
    return _serialize_run(run)


def _comparable_cell_value(cell: TabularCellRow | None) -> Any:
    if cell is None:
        return None
    if cell.value is not None:
        return cell.value
    return cell.display_value


def _matches_grid_filter(value: Any, item: TabularGridFilter) -> bool:
    if item.operator == "is_empty":
        return value is None or value == "" or value == []
    if item.operator == "is_not_empty":
        return value is not None and value != "" and value != []
    expected = item.value
    if item.operator in {"contains", "not_contains"}:
        matched = str(expected).casefold() in str(value or "").casefold()
        return matched if item.operator == "contains" else not matched
    if item.operator in {"equals", "not_equals"}:
        matched = value == expected or str(value or "").casefold() == str(expected or "").casefold()
        return matched if item.operator == "equals" else not matched
    try:
        if value is None or expected is None:
            raise TypeError
        left_number = float(value)
        right_number = float(expected)
        return {
            "greater_than": left_number > right_number,
            "greater_than_or_equal": left_number >= right_number,
            "less_than": left_number < right_number,
            "less_than_or_equal": left_number <= right_number,
        }[item.operator]
    except (TypeError, ValueError):
        left_text = str(value or "").casefold()
        right_text = str(expected or "").casefold()
    return {
        "greater_than": left_text > right_text,
        "greater_than_or_equal": left_text >= right_text,
        "less_than": left_text < right_text,
        "less_than_or_equal": left_text <= right_text,
    }[item.operator]


def _compare_grid_values(left: Any, right: Any) -> int:
    if left is None and right is None:
        return 0
    if left is None:
        return 1
    if right is None:
        return -1
    try:
        left_value: Any = float(left)
        right_value: Any = float(right)
    except (TypeError, ValueError):
        left_value = str(left).casefold()
        right_value = str(right).casefold()
    return (left_value > right_value) - (left_value < right_value)


async def _tabular_grid(
    session,
    *,
    review: TabularTableRow,
    auth: AuthContext,
    can_edit: bool,
    query: TabularGridQuery,
) -> dict[str, Any]:
    from cyrenza.cre.tabular_structure import bound_work_evidence_ids

    columns = list(
        (
            await session.scalars(
                select(TabularColumnRow)
                .where(TabularColumnRow.tabular_id == review.id)
                .order_by(TabularColumnRow.position)
            )
        ).all()
    )
    rows = list(
        (
            await session.scalars(
                select(TabularSubjectRow)
                .where(TabularSubjectRow.tabular_id == review.id)
                .order_by(TabularSubjectRow.position)
            )
        ).all()
    )
    if query.search:
        term = query.search.casefold()
        rows = [row for row in rows if term in row.label.casefold() or term in row.record_key.casefold()]
    all_row_ids = [row.id for row in rows]
    all_cells = list(
        (
            await session.scalars(
                select(TabularCellRow).where(
                    TabularCellRow.tabular_id == review.id,
                    TabularCellRow.row_id.in_(all_row_ids or ["-"]),
                )
            )
        ).all()
    )
    cells_by_key = {(cell.row_id, cell.column_id): cell for cell in all_cells}
    requested_columns = ({item.column_id for item in query.filters}
                         | {item.column_id for item in query.sorts} | set(query.group_by_column_ids))
    if requested_columns - {column.id for column in columns}:
        raise HTTPException(422, "Every requested column must belong to this table")

    for item in query.filters:
        rows = [
            row
            for row in rows
            if _matches_grid_filter(
                _comparable_cell_value(cells_by_key.get((row.id, item.column_id))),
                item,
            )
        ]

    effective_sorts = [
        TabularGridSort(column_id=column_id, direction="ascending")
        for column_id in query.group_by_column_ids
        if column_id not in {sort.column_id for sort in query.sorts}
    ] + query.sorts
    for sort in reversed(effective_sorts):
        direction = -1 if sort.direction == "descending" else 1
        column_id = sort.column_id

        def compare_rows(
            left_row: TabularSubjectRow,
            right_row: TabularSubjectRow,
            *,
            _direction: int = direction,
            _column_id: str = column_id,
        ) -> int:
            left = _comparable_cell_value(cells_by_key.get((left_row.id, _column_id)))
            right = _comparable_cell_value(cells_by_key.get((right_row.id, _column_id)))
            # Missing values remain last in both directions; never imply zero.
            if left is None or right is None:
                return _compare_grid_values(left, right)
            return _direction * _compare_grid_values(left, right)

        rows.sort(
            key=cmp_to_key(compare_rows)
        )

    total = len(rows)
    rows = rows[query.offset : query.offset + query.limit]
    row_ids = [row.id for row in rows]
    cells = [cell for cell in all_cells if cell.row_id in set(row_ids)]
    column_by_id = {column.id: column for column in columns}

    evidence_rows = await load_cell_evidence_rows(session, [cell.id for cell in cells])
    evidence_by_cell: dict[str, list[dict[str, Any]]] = {}
    for source, document, file in evidence_rows:
        evidence_by_cell.setdefault(source.cell_id, []).append(
            {
                "id": source.id,
                "source_type": "deal_document",
                "source_id": document.id,
                "label": file.filename,
                "deal_document_id": document.id,
                "vault_file_id": file.id,
                "vault_file_version": file.version,
                "filename": file.filename,
                "page_number": source.page_number,
                "sheet_name": source.sheet_name,
                "table_name": source.table_name,
                "row_label": source.row_label,
                "column_label": source.column_label,
                "cell_range": source.cell_range,
                "bounding_box": source.bounding_box,
                "source_locator": dict(source.source_locator or {}),
                "quoted_text": source.quoted_text,
                "source_hash": source.source_hash,
            }
        )

    serialized_deal_sources: list[dict[str, Any]] = []
    for row_source, document, file in await load_row_source_rows(session, row_ids):
        serialized_deal_sources.append(
            {
                "id": row_source.id,
                "row_id": row_source.row_id,
                "deal_document_id": document.id,
                "vault_file_id": file.id,
                "filename": file.filename,
                "document_kind": document.document_kind,
                "source_role": row_source.source_role,
                "source_locator": row_source.source_locator or {},
                "source_hash": row_source.source_hash,
                "position": row_source.position,
            }
        )

    work_sources: list[dict[str, Any]] = []
    if review.professional_work_id:
        for row in rows:
            for evidence_id in bound_work_evidence_ids(row=row, review=review):
                evidence = await session.get(ProfessionalWorkEvidenceRow, evidence_id)
                if evidence is None or evidence.professional_work_id != review.professional_work_id:
                    continue
                file = await session.get(VaultFileRow, evidence.vault_file_id)
                if file is None:
                    continue
                work_sources.append(
                    {
                        "evidence_id": evidence.id,
                        "row_id": row.id,
                        "vault_file_id": file.id,
                        "vault_file_version": evidence.vault_file_version,
                        "filename": file.filename,
                        "source_hash": evidence.content_hash,
                    }
                )

    admitted_filenames = {(source["vault_file_id"], source["vault_file_version"]): source["filename"]
                          for source in work_sources}
    serialized_rows = []
    for row in rows:
        payload = await _serialize_row(session, row)
        payload["group_values"] = {
            column_id: _comparable_cell_value(cells_by_key.get((row.id, column_id)))
            for column_id in query.group_by_column_ids
        }
        serialized_rows.append(payload)

    return {
        "tabular": await _serialize_review(
            session,
            review,
            can_edit=can_edit,
            is_admin=auth.role in {"owner", "admin", "super_admin"},
        ),
        "columns": [_serialize_column(column) for column in columns],
        "rows": serialized_rows,
        "cells": [
            {
                "id": cell.id,
                "row_id": cell.row_id,
                "column_id": cell.column_id,
                "value": cell.value,
                "display_value": cell.display_value,
                "execution_status": cell.execution_status,
                "review_status": cell.review_status,
                "confidence": cell.confidence,
                "basis": cell.basis,
                "error": cell.error,
                "is_stale": cell.is_stale,
                "is_locked": cell.is_locked,
                "flag": cell.flag,
                "assigned_user_id": cell.assigned_user_id,
                "reviewed_by_user_id": cell.reviewed_by_user_id,
                "reviewed_at": cell.reviewed_at,
                "verified_by_user_id": cell.verified_by_user_id,
                "verified_at": cell.verified_at,
                "revision_number": cell.revision_number,
                "promoted_field_id": cell.promoted_field_id,
                **_cell_presentation(cell, column_by_id.get(cell.column_id)),
                "sources": _merge_cell_sources(
                    evidence_by_cell.get(cell.id, []),
                    list(cell.provenance_sources or []),
                    admitted_filenames=admitted_filenames,
                ),
                "provenance_sources": list(cell.provenance_sources or []),
            }
            for cell in cells
        ],
        "row_sources": serialized_deal_sources,
        "subject_evidence": work_sources,
        "total_rows": total,
        "offset": query.offset,
        "limit": query.limit,
        "query": query.model_dump(mode="json"),
    }


async def _tabular_activity(
    session,
    *,
    review: TabularTableRow,
    offset: int,
    limit: int,
) -> dict[str, Any]:
    revisions = list(
        (
            await session.scalars(
                select(TabularCellRevisionRow).where(
                    TabularCellRevisionRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    comments = list(
        (
            await session.scalars(
                select(TabularCommentRow).where(
                    TabularCommentRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    events = list(
        (
            await session.scalars(
                select(TabularRunEventRow).where(
                    TabularRunEventRow.tabular_id == review.id,
                    TabularRunEventRow.event_type != "instruction_scope",
                )
            )
        ).all()
    )
    activities = list(
        (
            await session.scalars(
                select(TabularActivityRow).where(
                    TabularActivityRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    items = [
        {
            "id": row.id,
            "activity_type": "cell_revision",
            "actor_user_id": row.changed_by_user_id,
            "target_id": row.cell_id,
            "summary": row.reason,
            "metadata": {"revision_number": row.revision_number},
            "created_at": row.created_at,
        }
        for row in revisions
    ]
    items.extend(
        {
            "id": row.id,
            "activity_type": "comment",
            "actor_user_id": row.created_by_user_id,
            "target_id": row.cell_id or row.row_id or row.column_id,
            "summary": row.body,
            "metadata": {"status": row.status},
            "created_at": row.created_at,
        }
        for row in comments
    )
    items.extend(
        {
            "id": row.id,
            "activity_type": "run_event",
            "actor_user_id": None,
            "target_id": row.run_id,
            "summary": row.event_type,
            "metadata": row.payload or {},
            "created_at": row.created_at,
        }
        for row in events
    )
    items.extend(
        {
            "id": row.id,
            "activity_type": row.activity_type,
            "actor_user_id": row.actor_user_id,
            "target_id": row.target_id,
            "summary": row.summary,
            "metadata": row.metadata_ or {},
            "created_at": row.created_at,
        }
        for row in activities
    )
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return {
        "items": items[offset : offset + limit],
        "total": len(items),
        "offset": offset,
        "limit": limit,
    }




async def _accept_schedule(
    session,
    *,
    review: TabularTableRow,
    auth: AuthContext,
    body: TabularScheduleAcceptance,
) -> dict[str, Any]:
    # Use the existing authority-row lock shared by table mutations. Refresh
    # after acquiring it: an earlier identity-map read is not a reviewed basis.
    from cyrenza.cre.professional_work import require_mutable_tabular_work
    from cyrenza.cre.tabular import tabular_acceptance_basis

    await require_mutable_tabular_work(session, review=review)
    snapshot = await build_tabular_output_context(session, review)
    if snapshot["basis_fingerprint"] != body.expected_basis:
        raise HTTPException(409, "The table changed since review; inspect the current result before deciding")
    position = await _schedule_position(session, review, snapshot=snapshot)
    if body.decision == "accepted":
        if not position["can_accept"]:
            raise HTTPException(409, "Resolve the table's material exceptions before accepting it")
        review.status = "accepted"
        review.accepted_by_user_id = auth.user_id
        review.accepted_at = utcnow()
        review.acceptance_note = body.note
        review.acceptance_snapshot = {
            "tabular_version": review.version,
            "basis_fingerprint": snapshot["basis_fingerprint"],
            "basis": tabular_acceptance_basis(snapshot),
            "row_count": position["row_count"],
            "cell_count": position["cell_count"],
            "completed_cell_count": position["completed_cell_count"],
            "blocking_exception_count": 0,
            "firm_standard_evaluations": position["firm_standard_evaluations"],
            "firm_policy_version_ids": list(
                dict.fromkeys(evaluation["policy_version_id"] for evaluation in position["firm_standard_evaluations"])
            ),
        }
        summary = "Accepted the table"
    else:
        review.status = "needs_review"
        review.accepted_by_user_id = None
        review.accepted_at = None
        review.acceptance_note = body.note
        review.acceptance_snapshot = {
            "tabular_version": review.version,
            "basis_fingerprint": snapshot["basis_fingerprint"],
            "basis": tabular_acceptance_basis(snapshot),
            "returned": True,
            "blocking_exception_count": position["blocking_exception_count"],
        }
        summary = "Returned the table for correction"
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


async def _serialize_row(session, row: TabularSubjectRow) -> dict[str, Any]:
    from cyrenza.cre.tabular_structure import bound_work_evidence_ids

    deal_source_count = int(
        (
            await session.scalar(
                select(func.count())
                .select_from(TabularSubjectSourceRow)
                .where(
                    TabularSubjectSourceRow.row_id == row.id,
                )
            )
        )
        or 0
    )
    review = await session.get(TabularTableRow, row.tabular_id)
    work_source_count = len(bound_work_evidence_ids(row=row, review=review)) if review else 0
    return {
        "id": row.id,
        "tabular_id": row.tabular_id,
        "record_key": row.record_key,
        "label": row.label,
        "subject_type": row.subject_type,
        "subject_id": row.subject_id,
        "position": row.position,
        "review_status": row.review_status,
        "assigned_user_id": row.assigned_user_id,
        "flag": row.flag,
        "is_locked": row.is_locked,
        "source_count": deal_source_count + work_source_count,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def _serialize_review(
    session,
    review: TabularTableRow,
    *,
    can_edit: bool,
    is_admin: bool,
) -> dict[str, Any]:
    owners = await tabular_work_owners(session, review=review)
    can_edit = can_edit and not any(work.status in {"in_review", "accepted", "cancelled"} for work in owners)
    row_count = int(
        (
            await session.scalar(
                select(func.count()).select_from(TabularSubjectRow).where(TabularSubjectRow.tabular_id == review.id)
            )
        )
        or 0
    )
    column_count = int(
        (
            await session.scalar(
                select(func.count()).select_from(TabularColumnRow).where(TabularColumnRow.tabular_id == review.id)
            )
        )
        or 0
    )
    completed = int(
        (
            await session.scalar(
                select(func.count())
                .select_from(TabularCellRow)
                .where(
                    TabularCellRow.tabular_id == review.id,
                    TabularCellRow.execution_status.in_(["completed", "not_applicable"]),
                )
            )
        )
        or 0
    )
    position = await _schedule_position(session, review)
    attention = position["blocking_exception_count"]
    comments = int(
        (
            await session.scalar(
                select(func.count())
                .select_from(TabularCommentRow)
                .where(
                    TabularCommentRow.tabular_id == review.id,
                    TabularCommentRow.status == "open",
                )
            )
        )
        or 0
    )
    return {
        "id": review.id,
        "deal_id": review.deal_id,
        "workspace_id": review.workspace_id,
        "title": review.title,
        "purpose": review.purpose,
        "row_subject_type": review.row_subject_type,
        "subject_label": {
            "document_group": "Document group", "financial_line": "Line item",
            "loan_proposal": "Loan proposal", "comparable_transaction": "Comparable transaction",
            "firm_intelligence": "Firm knowledge", "performance_period": "Performance period",
            "research_result": "Research result", "market_record": "Market record",
            "draw": "Draw request", "custom": "Subject",
        }.get(review.row_subject_type, review.row_subject_type.replace("_", " ").capitalize()),
        "instructions": review.instructions,
        "status": review.status,
        "version": review.version,
        "row_count": row_count,
        "owner_user_id": review.owner_user_id,
        "accepted_by_user_id": review.accepted_by_user_id,
        "accepted_at": review.accepted_at,
        "acceptance_note": review.acceptance_note,
        "view_config": review.view_config or {},
        "column_count": column_count,
        "completed_cell_count": completed,
        "attention_cell_count": attention,
        "open_comment_count": comments,
        "context_source_count": len(review.context_sources or []),
        "created_by_user_id": review.created_by_user_id,
        "created_at": review.created_at,
        "updated_at": review.updated_at,
        "capabilities": {**_capabilities(can_edit, is_admin), "can_promote": can_edit and bool(review.deal_id)},
    }


async def _schedule_position(
    session,
    review: TabularTableRow,
    *,
    snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rows = list(
        (
            await session.scalars(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    cells = list(
        (
            await session.scalars(
                select(TabularCellRow).where(
                    TabularCellRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    snapshot = snapshot if snapshot is not None else await build_tabular_output_context(session, review)
    # A fresh human acceptance may bind a new Standard version, but not waive
    # its findings. The production gate still rejects the old acceptance.
    exceptions = [item for item in snapshot["exceptions"] if item["type"] != "standard_changed"]
    exception_cell_ids = [item["cell_id"] for item in exceptions if item.get("cell_id")]
    exception_row_ids = [item["row_id"] for item in exceptions if item.get("row_id")]
    completed = sum(1 for cell in cells if cell.execution_status in {"completed", "not_applicable"})
    standard_evaluations = snapshot["firm_standard_evaluations"]
    blocking_standard_evaluations = [
        evaluation
        for evaluation in standard_evaluations
        if evaluation["severity"] == "blocking"
        and evaluation["status"]
        in {
            "failed",
            "requires_exception_approval",
            "not_evaluated",
        }
    ]
    blocking_count = len(exceptions)
    return {
        "tabular_id": review.id,
        "basis_fingerprint": snapshot["basis_fingerprint"],
        "status": review.status,
        "row_count": len(rows),
        "cell_count": len(cells),
        "completed_cell_count": completed,
        "blocking_exception_count": blocking_count,
        "exception_cell_ids": sorted(set(exception_cell_ids)),
        "exception_row_ids": sorted(set(exception_row_ids)),
        "firm_standard_evaluations": standard_evaluations,
        "blocking_standard_evaluation_count": len(blocking_standard_evaluations),
        "can_accept": bool(
            rows and cells and completed and blocking_count == 0
            and review.status not in {"running", "archived", "cancelled"}
        ),
        "accepted_by_user_id": review.accepted_by_user_id,
        "accepted_at": review.accepted_at,
        "acceptance_note": review.acceptance_note,
    }


@router.get(
    "/tabular-templates",
    response_model=list[TabularTemplateResponse],
    include_in_schema=False,
)
async def list_tabular_templates(
    workspace_id: str = Query(..., min_length=1, max_length=36),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    await require_workspace_member(workspace_id, auth, session)
    rows = list(
        (
            await session.scalars(
                select(FirmTabularTemplateRow)
                .where(
                    FirmTabularTemplateRow.tenant_id == auth.tenant_id,
                    FirmTabularTemplateRow.workspace_id == workspace_id,
                    FirmTabularTemplateRow.is_active.is_(True),
                )
                .order_by(FirmTabularTemplateRow.name)
            )
        ).all()
    )
    return [_serialize_template(row) for row in rows]


@router.post(
    "/tabular-templates",
    response_model=TabularTemplateResponse,
    status_code=201,
    include_in_schema=False,
)
async def create_tabular_template(
    body: TabularTemplateCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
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
            column.calculation,
            column.conditions,
            key_name="column_key",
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
    prior_version = int(
        (
            await session.scalar(
                select(
                    func.coalesce(
                        func.max(FirmTabularTemplateRow.version),
                        0,
                    )
                ).where(
                    FirmTabularTemplateRow.workspace_id == body.workspace_id,
                    FirmTabularTemplateRow.name == body.name,
                )
            )
        )
        or 0
    )
    row = FirmTabularTemplateRow(
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        name=body.name,
        purpose=body.purpose,
        row_subject_type=body.row_subject_type,
        instructions=body.instructions,
        source_strategy=body.source_strategy,
        column_definitions=[column.model_dump() for column in body.columns],
        version=prior_version + 1,
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _serialize_template(row)
