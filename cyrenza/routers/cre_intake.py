"""Durable Deal Intake endpoints before a transaction becomes authoritative."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import SSEResponse, require_workspace_member
from cyrenza.cre.deal_documents import (
    VALID_DOCUMENT_KINDS,
    schedule_deal_document_ingestion,
)
from cyrenza.cre.deal_intake import (
    TERMINAL_INTAKE_STATUSES,
    append_intake_event,
    attach_vault_file,
    begin_intake_preparation,
    confirm_intake,
    intake_file_rows,
    prepare_intake,
    refresh_intake_summary,
)
from cyrenza.models import (
    DealIntakeEventRow,
    DealIntakeFileRow,
    DealIntakeRow,
    VaultFileRow,
)

router = APIRouter(tags=["cre-deal-intake"])

IntakeStatus = Literal[
    "draft", "receiving", "processing", "needs_confirmation", "ready",
    "confirming", "completed", "failed", "cancelled",
]
SourceProvider = Literal["local", "google_drive", "onedrive", "gmail", "outlook"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DealIntakeCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    idempotency_key: str = Field(..., min_length=8, max_length=64)
    source_type: Literal["local", "connected_source", "manual", "mixed"] = "local"
    proposal: dict[str, Any] = Field(default_factory=dict)


class DealIntakeFileCreate(_StrictModel):
    vault_file_id: str = Field(..., min_length=1, max_length=36)
    source_provider: SourceProvider = "local"
    source_reference: str | None = Field(None, max_length=1000)
    source_path: str | None = Field(None, max_length=2000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DealIntakeFileUpdate(_StrictModel):
    document_kind: str | None = Field(None, max_length=48)
    is_duplicate: bool | None = None
    requires_confirmation: bool = False
    attention_reason: str | None = Field(None, max_length=1000)


class DealIntakePrepare(_StrictModel):
    proposal: dict[str, Any] = Field(default_factory=dict)


class DealIntakeConnectedImport(_StrictModel):
    connector_id: str = Field(..., min_length=1, max_length=36)
    resource_ids: list[str] = Field(..., min_length=1, max_length=100)
    idempotency_key: str = Field(..., min_length=8, max_length=64)


class DealIntakePropertyProposalResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str | None = None
    asset_class: str | None = None
    property_code: str | None = None
    status: str | None = None
    address_line_1: str | None = None
    address_line_2: str | None = None
    city: str | None = None
    region: str | None = None
    postal_code: str | None = None
    country_code: str | None = None
    gross_leasable_area: Decimal | None = None
    area_unit: str | None = None
    currency: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DealIntakeProposalResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str | None = None
    deal_type: str | None = None
    property_id: str | None = None
    property: DealIntakePropertyProposalResponse | None = None
    deal_code: str | None = None
    stage: str | None = None
    currency: str | None = None
    target_price: Decimal | None = None
    as_of_date: str | None = None
    target_close_date: str | None = None
    assigned_user_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PossibleVersionGroupResponse(BaseModel):
    document_kind: str
    count: int


class DealIntakeDocumentSummaryResponse(BaseModel):
    file_count: int = 0
    by_document_kind: dict[str, int] = Field(default_factory=dict)
    duplicate_count: int = 0
    unclassified_count: int = 0
    possible_version_groups: list[PossibleVersionGroupResponse] = Field(
        default_factory=list,
    )
    missing_expected_evidence: list[str] = Field(default_factory=list)


class DealIntakeAttentionResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    intake_file_id: str | None = None
    vault_file_id: str | None = None
    reason: str


class DealIntakeProcessingErrorResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    operation: str | None = None
    message: str


class DealIntakeResponse(BaseModel):
    intake_id: str
    workspace_id: str
    status: IntakeStatus
    source_type: str
    proposal: DealIntakeProposalResponse
    document_summary: DealIntakeDocumentSummaryResponse
    attention_items: list[DealIntakeAttentionResponse]
    processing_errors: list[DealIntakeProcessingErrorResponse]
    confirmed_deal_id: str | None = None
    created_by_user_id: str
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DealIntakeFileResponse(BaseModel):
    intake_file_id: str
    vault_file_id: str
    filename: str
    source_provider: str
    source_reference: str | None = None
    source_path: str | None = None
    document_kind: str | None = None
    classification_confidence: Decimal | None = None
    is_duplicate: bool
    requires_confirmation: bool
    attention_reason: str | None = None
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class DealIntakeDetailResponse(BaseModel):
    intake: DealIntakeResponse
    files: list[DealIntakeFileResponse]


class DealIntakeListResponse(BaseModel):
    count: int
    intakes: list[DealIntakeResponse]


class DealIntakeConfirmationResponse(BaseModel):
    intake: DealIntakeResponse
    deal_id: str
    property_id: str | None = None


@router.post("/deal-intakes", status_code=201, response_model=DealIntakeDetailResponse)
async def create_deal_intake(
    body: DealIntakeCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(body.workspace_id, auth, session, min_role="editor")
    existing = await session.scalar(select(DealIntakeRow).where(
        DealIntakeRow.tenant_id == auth.tenant_id,
        DealIntakeRow.workspace_id == body.workspace_id,
        DealIntakeRow.created_by_user_id == auth.user_id,
        DealIntakeRow.idempotency_key == body.idempotency_key,
    ))
    if existing:
        return await _detail_payload(session, existing)
    row = DealIntakeRow(
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        source_type=body.source_type,
        proposal=body.proposal,
        idempotency_key=body.idempotency_key,
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(select(DealIntakeRow).where(
            DealIntakeRow.tenant_id == auth.tenant_id,
            DealIntakeRow.workspace_id == body.workspace_id,
            DealIntakeRow.created_by_user_id == auth.user_id,
            DealIntakeRow.idempotency_key == body.idempotency_key,
        ))
        if existing is None:
            raise
        return await _detail_payload(session, existing)
    await append_intake_event(
        session, intake=row, event_type="intake_created", payload={"source_type": body.source_type},
    )
    await session.commit()
    await session.refresh(row)
    return await _detail_payload(session, row)


@router.get("/deal-intakes", response_model=DealIntakeListResponse)
async def list_deal_intakes(
    workspace_id: str = Query(..., min_length=1),
    status: IntakeStatus | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    stmt = select(DealIntakeRow).where(
        DealIntakeRow.tenant_id == auth.tenant_id,
        DealIntakeRow.workspace_id == workspace_id,
    )
    if status:
        stmt = stmt.where(DealIntakeRow.status == status)
    rows = list((await session.scalars(
        stmt.order_by(DealIntakeRow.updated_at.desc()).limit(limit)
    )).all())
    return {"count": len(rows), "intakes": [_serialize_intake(row) for row in rows]}


@router.get("/deal-intakes/{intake_id}", response_model=DealIntakeDetailResponse)
async def get_deal_intake(
    intake_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    intake = await _load_intake(intake_id, auth, session)
    return await _detail_payload(session, intake)


@router.post(
    "/deal-intakes/{intake_id}/files",
    status_code=201,
    response_model=DealIntakeDetailResponse,
)
async def add_deal_intake_file(
    intake_id: str,
    body: DealIntakeFileCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    intake = await _load_intake(intake_id, auth, session, min_role="editor")
    await require_workspace_member(
        intake.workspace_id, auth, session, min_role="editor",
    )
    _ensure_mutable(intake)
    vault_file = await session.get(VaultFileRow, body.vault_file_id)
    if (
        vault_file is None
        or vault_file.tenant_id != auth.tenant_id
        or vault_file.workspace_id != intake.workspace_id
        or vault_file.deleted_at is not None
        or vault_file.status in {"rejected", "failed"}
    ):
        raise HTTPException(404, "Vault file not found")
    await attach_vault_file(
        session,
        intake=intake,
        vault_file=vault_file,
        source_provider=body.source_provider,
        source_reference=body.source_reference,
        source_path=body.source_path,
        metadata=body.metadata,
    )
    await session.commit()
    await session.refresh(intake)
    return await _detail_payload(session, intake)


@router.post(
    "/deal-intakes/{intake_id}/connected-imports",
    status_code=202,
    response_model=DealIntakeDetailResponse,
)
async def import_connected_deal_evidence(
    intake_id: str,
    body: DealIntakeConnectedImport = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    intake = await _load_intake(intake_id, auth, session, min_role="editor")
    await require_workspace_member(
        intake.workspace_id, auth, session, min_role="editor",
    )
    _ensure_mutable(intake)

    from cyrenza.connectors.selection import SUPPORTED_SELECTION_CONNECTORS
    from cyrenza.cre.connected_intake import (
        import_already_completed,
        run_connected_intake_import,
    )
    from cyrenza.models import ConnectorConfigRow

    if await import_already_completed(
        session,
        intake_id=intake.id,
        idempotency_key=body.idempotency_key,
    ):
        return await _detail_payload(session, intake)
    if intake.status == "processing":
        raise HTTPException(409, "This Deal intake is already processing evidence")

    connector = await session.get(ConnectorConfigRow, body.connector_id)
    if (
        connector is None
        or connector.tenant_id != auth.tenant_id
        or connector.workspace_id != intake.workspace_id
        or not connector.is_active
        or connector.connector_type not in SUPPORTED_SELECTION_CONNECTORS
    ):
        raise HTTPException(404, "Connected source not found")

    existing_file_count = int((intake.document_summary or {}).get("file_count") or 0)
    intake.source_type = "mixed" if existing_file_count else "connected_source"
    intake.status = "processing"
    await append_intake_event(
        session,
        intake=intake,
        event_type="connected_import_started",
        payload={
            "idempotency_key": body.idempotency_key,
            "connector_id": connector.id,
            "source_provider": connector.connector_type,
            "selected_count": len(body.resource_ids),
            "resource_ids": body.resource_ids,
            "requested_by_user_id": auth.user_id,
        },
    )
    await session.commit()

    from cyrenza.observability.task_manager import spawn as _spawn_task

    _spawn_task(
        f"deal_intake_connected_import:{intake.id}",
        run_connected_intake_import(
            intake_id=intake.id,
            connector_id=connector.id,
            resource_ids=body.resource_ids,
            idempotency_key=body.idempotency_key,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
        ),
    )
    await session.refresh(intake)
    return await _detail_payload(session, intake)


@router.patch(
    "/deal-intakes/{intake_id}/files/{intake_file_id}",
    response_model=DealIntakeDetailResponse,
)
async def update_deal_intake_file(
    intake_id: str,
    intake_file_id: str,
    body: DealIntakeFileUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    intake = await _load_intake(intake_id, auth, session, min_role="editor")
    _ensure_mutable(intake)
    row = await session.get(DealIntakeFileRow, intake_file_id)
    if row is None or row.tenant_id != auth.tenant_id or row.intake_id != intake.id:
        raise HTTPException(404, "Deal intake file not found")
    if body.document_kind is not None:
        if body.document_kind not in VALID_DOCUMENT_KINDS:
            raise HTTPException(422, "Unsupported CRE document kind")
        row.document_kind = body.document_kind
        row.classification_confidence = Decimal("1.0000")
    if body.is_duplicate is not None:
        row.is_duplicate = body.is_duplicate
    row.requires_confirmation = body.requires_confirmation
    row.attention_reason = body.attention_reason
    await refresh_intake_summary(session, intake)
    await append_intake_event(
        session,
        intake=intake,
        event_type="attention_resolved",
        payload={"intake_file_id": row.id, "document_kind": row.document_kind},
    )
    await session.commit()
    await session.refresh(intake)
    return await _detail_payload(session, intake)


@router.post(
    "/deal-intakes/{intake_id}/prepare",
    response_model=DealIntakeDetailResponse,
)
async def prepare_deal_intake(
    intake_id: str,
    body: DealIntakePrepare = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    intake = await _load_intake(intake_id, auth, session, min_role="editor")
    _ensure_mutable(intake)
    await begin_intake_preparation(session, intake=intake)
    await session.commit()
    await prepare_intake(
        session,
        intake=intake,
        proposal_updates=body.proposal,
        emit_started=False,
    )
    await session.commit()
    await session.refresh(intake)
    return await _detail_payload(session, intake)


@router.post(
    "/deal-intakes/{intake_id}/confirm",
    response_model=DealIntakeConfirmationResponse,
)
async def confirm_deal_intake(
    intake_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    intake = await _load_intake(
        intake_id, auth, session, min_role="editor", for_update=True,
    )
    deal, property_row, linked = await confirm_intake(
        session, intake=intake, user_id=auth.user_id,
    )
    for document, vault_file in linked:
        schedule_deal_document_ingestion(document, vault_file)
    return {
        "intake": _serialize_intake(intake),
        "deal_id": deal.id,
        "property_id": property_row.id if property_row else None,
    }


@router.post(
    "/deal-intakes/{intake_id}/cancel",
    response_model=DealIntakeDetailResponse,
)
async def cancel_deal_intake(
    intake_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    intake = await _load_intake(intake_id, auth, session, min_role="editor")
    if intake.status == "completed":
        raise HTTPException(409, "A completed Deal intake cannot be cancelled")
    intake.status = "cancelled"
    await append_intake_event(session, intake=intake, event_type="intake_cancelled", payload={})
    await session.commit()
    await session.refresh(intake)
    return await _detail_payload(session, intake)


@router.get("/deal-intakes/{intake_id}/events")
async def stream_deal_intake_events(
    intake_id: str,
    request: Request,
    after: int = Query(0, ge=0),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    intake = await _load_intake(intake_id, auth, session)
    header_sequence = request.headers.get("last-event-id")
    if header_sequence and header_sequence.isdigit():
        after = max(after, int(header_sequence))

    async def events():
        sequence = after
        idle_ticks = 0
        while True:
            rows = list((await session.scalars(
                select(DealIntakeEventRow)
                .where(
                    DealIntakeEventRow.intake_id == intake.id,
                    DealIntakeEventRow.sequence > sequence,
                )
                .order_by(DealIntakeEventRow.sequence)
            )).all())
            for row in rows:
                sequence = row.sequence
                data = json.dumps({
                    "intake_id": intake.id,
                    "sequence": row.sequence,
                    **dict(row.payload or {}),
                }, default=str)
                yield f"event: {row.event_type}\nid: {row.sequence}\ndata: {data}\n\n"
            await session.refresh(intake)
            if intake.status in TERMINAL_INTAKE_STATUSES and not rows:
                break
            if await request.is_disconnected():
                break
            idle_ticks += 1
            if idle_ticks % 30 == 0:
                yield ": keepalive\n\n"
            await asyncio.sleep(0.5)

    return SSEResponse(events())


async def _load_intake(
    intake_id: str,
    auth: AuthContext,
    session,
    *,
    min_role: str = "viewer",
    for_update: bool = False,
) -> DealIntakeRow:
    stmt = select(DealIntakeRow).where(
        DealIntakeRow.id == intake_id,
        DealIntakeRow.tenant_id == auth.tenant_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    row = await session.scalar(stmt)
    if row is None:
        raise HTTPException(404, "Deal intake not found")
    await require_workspace_member(row.workspace_id, auth, session, min_role=min_role)
    return row


async def _detail_payload(session, intake: DealIntakeRow) -> dict[str, Any]:
    rows = await intake_file_rows(session, intake.id)
    return {
        "intake": _serialize_intake(intake),
        "files": [_serialize_intake_file(row, vault_file) for row, vault_file in rows],
    }


def _serialize_intake(row: DealIntakeRow) -> dict[str, Any]:
    return {
        "intake_id": row.id,
        "workspace_id": row.workspace_id,
        "status": row.status,
        "source_type": row.source_type,
        "proposal": row.proposal or {},
        "document_summary": row.document_summary or {},
        "attention_items": row.attention_items or [],
        "processing_errors": row.processing_errors or [],
        "confirmed_deal_id": row.confirmed_deal_id,
        "created_by_user_id": row.created_by_user_id,
        "completed_at": row.completed_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_intake_file(row: DealIntakeFileRow, vault_file: VaultFileRow) -> dict[str, Any]:
    return {
        "intake_file_id": row.id,
        "vault_file_id": row.vault_file_id,
        "filename": vault_file.filename,
        "source_provider": row.source_provider,
        "source_reference": row.source_reference,
        "source_path": row.source_path,
        "document_kind": row.document_kind,
        "classification_confidence": row.classification_confidence,
        "is_duplicate": row.is_duplicate,
        "requires_confirmation": row.requires_confirmation,
        "attention_reason": row.attention_reason,
        "metadata": row.metadata_ or {},
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _ensure_mutable(intake: DealIntakeRow) -> None:
    if intake.status in TERMINAL_INTAKE_STATUSES:
        raise HTTPException(409, f"Deal intake is {intake.status}")
