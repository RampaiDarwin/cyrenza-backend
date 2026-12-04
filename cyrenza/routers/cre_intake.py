"""Durable Deal Intake endpoints before a transaction becomes authoritative."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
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
    proposal_is_complete,
    refresh_intake_summary,
)
from cyrenza.models import (
    ConversationRow,
    DealIntakeEventRow,
    DealIntakeFileRow,
    DealIntakeRow,
    UserActionRequestRow,
    VaultFileRow,
)

router = APIRouter(tags=["cre-deal-intake"])

IntakeStatus = Literal[
    "draft",
    "receiving",
    "processing",
    "needs_user_input",
    "ready_for_confirmation",
    "confirming",
    "confirmed",
    "failed",
    "cancelled",
]
SourceProvider = Literal["local", "google_drive", "onedrive", "gmail", "outlook"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DealIntakeCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    idempotency_key: str = Field(..., min_length=8, max_length=64)
    evidence_mode: Literal["none", "local", "connected", "mixed"] = "none"
    conversation_id: str = Field(..., min_length=1, max_length=36)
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


class DealIntakeConfirm(_StrictModel):
    proposal_version: int | None = Field(None, ge=0)
    conversation_id: str | None = Field(None, min_length=1, max_length=36)
    user_action_request_id: str | None = Field(None, min_length=1, max_length=36)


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
    subject_label: str | None = None
    deal_code: str | None = None
    stage: str | None = None
    currency: str | None = None
    headline_amount_type: str | None = None
    headline_amount: Decimal | None = None
    target_price: Decimal | None = None
    as_of_date: str | None = None
    target_close_date: str | None = None
    assigned_user_id: str | None = None
    origin: dict[str, Any] | None = None
    participants: list[dict[str, Any]] = Field(default_factory=list)
    critical_dates: list[dict[str, Any]] = Field(default_factory=list)
    instruction: str | None = None
    duplicate_candidates: list[dict[str, Any]] = Field(default_factory=list)
    duplicate_resolution: Literal["create_new"] | None = None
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
    conversation_id: str | None = None
    status: IntakeStatus
    evidence_mode: str
    proposal: DealIntakeProposalResponse
    proposal_version: int
    evidence_summary: DealIntakeDocumentSummaryResponse
    required_questions: list[dict[str, Any]]
    can_confirm: bool
    confirmation_summary: dict[str, Any]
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


@router.post(
    "/deal-intakes",
    status_code=201,
    response_model=DealIntakeDetailResponse,
    include_in_schema=False,
)
async def create_deal_intake(
    body: DealIntakeCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(body.workspace_id, auth, session, min_role="editor")
    conversation = await session.scalar(
        select(ConversationRow).where(
            ConversationRow.id == body.conversation_id,
            ConversationRow.tenant_id == auth.tenant_id,
            ConversationRow.workspace_id == body.workspace_id,
            ConversationRow.user_id == auth.user_id,
        )
    )
    if conversation is None:
        raise HTTPException(404, "Assistant conversation not found")
    existing = await session.scalar(
        select(DealIntakeRow).where(
            DealIntakeRow.tenant_id == auth.tenant_id,
            DealIntakeRow.workspace_id == body.workspace_id,
            DealIntakeRow.created_by_user_id == auth.user_id,
            DealIntakeRow.idempotency_key == body.idempotency_key,
        )
    )
    if existing:
        if existing.conversation_id != body.conversation_id:
            raise HTTPException(409, "Deal intake idempotency key belongs to another conversation")
        return await _detail_payload(session, existing)
    row = DealIntakeRow(
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        evidence_mode=body.evidence_mode,
        conversation_id=body.conversation_id,
        proposal=body.proposal,
        idempotency_key=body.idempotency_key,
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(
            select(DealIntakeRow).where(
                DealIntakeRow.tenant_id == auth.tenant_id,
                DealIntakeRow.workspace_id == body.workspace_id,
                DealIntakeRow.created_by_user_id == auth.user_id,
                DealIntakeRow.idempotency_key == body.idempotency_key,
            )
        )
        if existing is None:
            raise
        if existing.conversation_id != body.conversation_id:
            raise HTTPException(
                409,
                "Deal intake idempotency key belongs to another conversation",
            ) from None
        return await _detail_payload(session, existing)
    await append_intake_event(
        session,
        intake=row,
        event_type="intake_created",
        payload={"evidence_mode": body.evidence_mode, "created_via": "assistant"},
    )
    await session.commit()
    await session.refresh(row)
    return await _detail_payload(session, row)


@router.get(
    "/deal-intakes",
    response_model=DealIntakeListResponse,
    include_in_schema=False,
)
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
    rows = list((await session.scalars(stmt.order_by(DealIntakeRow.updated_at.desc()).limit(limit))).all())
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
    include_in_schema=False,
)
async def add_deal_intake_file(
    intake_id: str,
    body: DealIntakeFileCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    intake = await _load_intake(intake_id, auth, session, min_role="editor")
    await require_workspace_member(
        intake.workspace_id,
        auth,
        session,
        min_role="editor",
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
    include_in_schema=False,
)
async def import_connected_deal_evidence(
    intake_id: str,
    body: DealIntakeConnectedImport = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    intake = await _load_intake(intake_id, auth, session, min_role="editor")
    await require_workspace_member(
        intake.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    _ensure_mutable(intake)

    from cyrenza.connectors.selection import SUPPORTED_SELECTION_CONNECTORS
    from cyrenza.cre.connected_intake import start_connected_intake_import
    from cyrenza.models import ConnectorConfigRow

    connector = await session.get(ConnectorConfigRow, body.connector_id)
    if (
        connector is None
        or connector.tenant_id != auth.tenant_id
        or connector.workspace_id != intake.workspace_id
        or not connector.is_active
        or connector.connector_type not in SUPPORTED_SELECTION_CONNECTORS
    ):
        raise HTTPException(404, "Connected source not found")

    try:
        await start_connected_intake_import(
            session,
            intake=intake,
            connector=connector,
            resource_ids=body.resource_ids,
            idempotency_key=body.idempotency_key,
            user_id=auth.user_id,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.refresh(intake)
    return await _detail_payload(session, intake)


@router.patch(
    "/deal-intakes/{intake_id}/files/{intake_file_id}",
    response_model=DealIntakeDetailResponse,
    include_in_schema=False,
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
    include_in_schema=False,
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
    body: DealIntakeConfirm | None = Body(default=None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    body = body or DealIntakeConfirm(
        proposal_version=None,
        conversation_id=None,
        user_action_request_id=None,
    )
    intake = await _load_intake(
        intake_id,
        auth,
        session,
        min_role="editor",
        for_update=True,
    )
    if body.proposal_version is not None and body.proposal_version != int(intake.proposal_version or 0):
        raise HTTPException(409, "The Deal proposal changed; review the current proposal before confirming")

    conversation, action = await _assistant_action_boundary(
        intake=intake,
        body=body,
        operation="confirm",
        auth=auth,
        session=session,
    )

    deal, property_row, linked, _professional_work_id = await confirm_intake(
        session,
        intake=intake,
        user_id=auth.user_id,
    )
    if conversation is not None:
        conversation.deal_id = deal.id
    if action is not None:
        action.status = "resolved"
        action.selected_option_id = "confirm"
        action.resolved_by_user_id = auth.user_id
        action.resolved_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(intake)
    await session.refresh(deal)
    for document, vault_file, processing_run in linked:
        if processing_run is not None:
            schedule_deal_document_ingestion(
                document,
                vault_file,
                run_id=processing_run.id,
            )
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
    body: DealIntakeConfirm | None = Body(default=None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    body = body or DealIntakeConfirm(
        proposal_version=None,
        conversation_id=None,
        user_action_request_id=None,
    )
    intake = await _load_intake(
        intake_id,
        auth,
        session,
        min_role="editor",
        for_update=True,
    )
    if intake.status == "confirmed":
        raise HTTPException(409, "A confirmed Deal intake cannot be cancelled")
    _conversation, action = await _assistant_action_boundary(
        intake=intake,
        body=body,
        operation="cancel",
        auth=auth,
        session=session,
    )
    intake.status = "cancelled"
    if action is not None:
        action.status = "resolved"
        action.selected_option_id = "cancel"
        action.resolved_by_user_id = auth.user_id
        action.resolved_at = datetime.now(UTC)
    await append_intake_event(session, intake=intake, event_type="intake_cancelled", payload={})
    await session.commit()
    await session.refresh(intake)
    return await _detail_payload(session, intake)


@router.get("/deal-intakes/{intake_id}/events", include_in_schema=False)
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
            rows = list(
                (
                    await session.scalars(
                        select(DealIntakeEventRow)
                        .where(
                            DealIntakeEventRow.intake_id == intake.id,
                            DealIntakeEventRow.sequence > sequence,
                        )
                        .order_by(DealIntakeEventRow.sequence)
                    )
                ).all()
            )
            for row in rows:
                sequence = row.sequence
                data = json.dumps(
                    {
                        "intake_id": intake.id,
                        "sequence": row.sequence,
                        **dict(row.payload or {}),
                    },
                    default=str,
                )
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


async def _assistant_action_boundary(
    *,
    intake: DealIntakeRow,
    body: DealIntakeConfirm,
    operation: Literal["confirm", "cancel"],
    auth: AuthContext,
    session,
) -> tuple[ConversationRow | None, UserActionRequestRow | None]:
    """Bind an assistant proposal mutation to the exact authenticated action."""
    if not intake.conversation_id:
        return None, None
    if body.conversation_id and body.conversation_id != intake.conversation_id:
        raise HTTPException(409, "Deal confirmation belongs to a different conversation")
    if body.proposal_version is None:
        raise HTTPException(409, "Review the current Deal proposal before continuing")
    if int(body.proposal_version) != int(intake.proposal_version or 0):
        raise HTTPException(409, "The Deal proposal changed; review the current proposal before continuing")
    if not body.user_action_request_id:
        raise HTTPException(409, "Bringing a Deal to Cyrenza requires its authenticated confirmation action")

    conversation = await session.scalar(
        select(ConversationRow)
        .where(
            ConversationRow.id == intake.conversation_id,
            ConversationRow.tenant_id == auth.tenant_id,
            ConversationRow.workspace_id == intake.workspace_id,
            ConversationRow.user_id == auth.user_id,
        )
        .with_for_update()
    )
    if conversation is None:
        raise HTTPException(404, "Assistant conversation not found")
    action = await session.scalar(
        select(UserActionRequestRow)
        .where(
            UserActionRequestRow.id == body.user_action_request_id,
            UserActionRequestRow.tenant_id == auth.tenant_id,
            UserActionRequestRow.workspace_id == intake.workspace_id,
            UserActionRequestRow.conversation_id == intake.conversation_id,
            UserActionRequestRow.requested_by_user_id == auth.user_id,
        )
        .with_for_update()
    )
    resolved_retry = (
        action is not None
        and action.status == "resolved"
        and action.selected_option_id == operation
        and (
            (operation == "confirm" and intake.status == "confirmed")
            or (operation == "cancel" and intake.status == "cancelled")
        )
    )
    if action is None or (action.status != "pending" and not resolved_retry):
        raise HTTPException(409, "Deal confirmation is no longer pending")
    target = dict(action.target or {})
    raw_target_version = target.get("proposal_version")
    try:
        target_version = int(raw_target_version) if raw_target_version is not None else -1
    except (TypeError, ValueError):
        target_version = -1
    if (
        target.get("object_type") != "deal_intake"
        or target.get("object_id") != intake.id
        or target.get("capability") != "confirm_deal_context"
        or target_version != int(intake.proposal_version or 0)
    ):
        raise HTTPException(409, "Deal confirmation does not match the current proposal")
    return conversation, action


async def _detail_payload(session, intake: DealIntakeRow) -> dict[str, Any]:
    rows = await intake_file_rows(session, intake.id)
    return {
        "intake": _serialize_intake(intake),
        "files": [_serialize_intake_file(row, vault_file) for row, vault_file in rows],
    }


def _serialize_intake(row: DealIntakeRow) -> dict[str, Any]:
    proposal = dict(row.proposal or {})
    internal_work = proposal.pop("professional_work", None)
    if isinstance(internal_work, dict):
        proposal["instruction"] = (
            internal_work.get("instructions")
            or internal_work.get("purpose")
            or internal_work.get("title")
        )
    required_questions = _required_questions(row, proposal)
    evidence_summary = dict(row.document_summary or {})
    return {
        "intake_id": row.id,
        "workspace_id": row.workspace_id,
        "conversation_id": row.conversation_id,
        "status": row.status,
        "evidence_mode": row.evidence_mode,
        "proposal": proposal,
        "proposal_version": int(row.proposal_version or 0),
        "evidence_summary": evidence_summary,
        "required_questions": required_questions,
        "can_confirm": proposal_is_complete(proposal) and not required_questions,
        "confirmation_summary": {
            "name": proposal.get("name"),
            "deal_type": proposal.get("deal_type"),
            "subject": (
                proposal.get("property_id")
                or (proposal.get("property") or {}).get("name")
                or proposal.get("subject_label")
            ),
            "stage": proposal.get("stage"),
            "owner_user_id": proposal.get("assigned_user_id"),
            "evidence_count": int(evidence_summary.get("file_count") or 0),
            "instruction": proposal.get("instruction"),
        },
        "document_summary": evidence_summary,
        "attention_items": row.attention_items or [],
        "processing_errors": row.processing_errors or [],
        "confirmed_deal_id": row.confirmed_deal_id,
        "created_by_user_id": row.created_by_user_id,
        "completed_at": row.completed_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _required_questions(
    row: DealIntakeRow,
    proposal: dict[str, Any],
) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    if not proposal.get("deal_type"):
        questions.append(
            {
                "field": "deal_type",
                "reason": "material_choice",
                "prompt": "What kind of CRE transaction or capital matter is this?",
            }
        )
    property_data = dict(proposal.get("property") or {})
    if not (
        proposal.get("property_id")
        or proposal.get("subject_label")
        or (property_data.get("name") and property_data.get("asset_class"))
    ):
        questions.append(
            {
                "field": "subject",
                "reason": "clarification",
                "prompt": "What Property, Property group, requirement or provisional subject does this Deal concern?",
            }
        )
    if proposal.get("headline_amount") is not None and not proposal.get("currency"):
        questions.append(
            {
                "field": "currency",
                "reason": "clarification",
                "prompt": "What currency applies to the proposed headline amount?",
            }
        )
    if proposal.get("duplicate_candidates") and proposal.get("duplicate_resolution") != "create_new":
        questions.append(
            {
                "field": "duplicate_resolution",
                "reason": "material_choice",
                "prompt": "Does this evidence belong to an existing Deal, or should Cyrenza create a separate Deal?",
            }
        )
    for item in list(row.attention_items or []):
        questions.append(
            {
                "field": str(item.get("field") or "property_match"),
                "reason": "material_choice",
                "prompt": str(item.get("reason") or "Resolve this Deal identity question."),
                **({"options": item["candidates"]} if item.get("candidates") else {}),
            }
        )
    return questions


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
