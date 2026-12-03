"""Conversation endpoints — list, detail, archive."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StrictBool

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.models import (
    AssistantCitationOut,
    AssistantMessageMetadataOut,
    AssistantResultOut,
    ConversationDetail,
    ConversationStatus,
    ConversationSummary,
    MessageOut,
    MessageRole,
)
from cyrenza.pipeline.presentation import (
    project_assistant_results,
    project_assistant_row_metadata,
)
from cyrenza.security.citation_handle import (
    to_wire_citation as _to_wire_citation,
)
from cyrenza.security.derived_access import require_conversation_evidence_access

router = APIRouter(tags=["conversations"])


class ConversationPinUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_pinned: StrictBool


class ConversationPinState(BaseModel):
    conversation_id: str
    is_pinned: bool


async def _visible_table_ids(conversations, auth, session) -> dict[str, str | None]:
    """Project only authorized table identity, never selection or raw metadata."""
    from cyrenza.security.tabular_access import require_tabular_access

    checked: dict[tuple[str, str], str | None] = {}
    identities: dict[str, str | None] = {}
    for conversation in conversations:
        raw = (conversation.metadata_ or {}).get("active_tabular_context")
        table_id = raw.get("tabular_id") if isinstance(raw, dict) else None
        if not isinstance(table_id, str) or not 1 <= len(table_id) <= 36:
            identities[conversation.id] = None
            continue
        key = (conversation.workspace_id, table_id)
        if key not in checked:
            checked[key] = None
            try:
                access = await require_tabular_access(tabular_id=table_id, auth=auth, session=session)
                if access.review.workspace_id == conversation.workspace_id:
                    checked[key] = table_id
            except HTTPException as exc:
                if exc.status_code not in {403, 404, 409}:
                    raise
        identities[conversation.id] = checked[key]
    return identities


def _project_citations(
    values: list[dict] | None,
    *,
    tenant_id: str,
) -> list[AssistantCitationOut]:
    """Admit only citations that satisfy the bounded public source contract."""

    projected: list[AssistantCitationOut] = []
    for value in values or []:
        if not isinstance(value, dict):
            continue
        try:
            projected.append(
                AssistantCitationOut.model_validate(
                    _to_wire_citation(value, tenant_id=tenant_id),
                )
            )
        except ValueError:
            continue
    return projected


async def _owned_conversation_or_404(
    conversation_id: str,
    auth: AuthContext,
    session,
):
    """Return only a conversation owned by the authenticated person.

    Shared workspace membership grants access to authoritative workspace work;
    it does not make another professional's private Assistant conversation a
    shared record. Deliberately saved Vault material, Deal work, and governed
    outputs remain discoverable through their own contracts.
    """
    from cyrenza.models import ConversationRow

    conversation = await session.get(ConversationRow, conversation_id)
    if conversation is None or conversation.tenant_id != auth.tenant_id or conversation.user_id != auth.user_id:
        raise HTTPException(404, "Conversation not found")
    await require_workspace_member(
        conversation.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    await require_conversation_evidence_access(conversation=conversation, auth=auth, session=session)
    if conversation.collection_id:
        from cyrenza.collections import require_collection

        await require_collection(conversation.collection_id, auth=auth, session=session,
                                 workspace_id=conversation.workspace_id)
    return conversation


@router.get("/conversations", response_model=list[ConversationSummary])
async def list_conversations(
    auth: AuthContext = Depends(get_current_user),
    workspace_id: str = Query(...),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    include_archived: bool = Query(False),
    tabular_id: str | None = Query(None, min_length=1, max_length=36),
    deal_id: str | None = Query(None, min_length=1, max_length=36),
    collection_id: str | None = Query(None, min_length=1, max_length=36),
    session=Depends(get_session),
):
    from sqlalchemy import func, select

    from cyrenza.models import ConversationRow, MessageRow

    # Workspace membership enforcement (read-only).
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    if collection_id:
        from cyrenza.collections import require_collection

        await require_collection(collection_id, auth=auth, session=session, workspace_id=workspace_id)

    if tabular_id is not None:
        from cyrenza.security.tabular_access import require_tabular_access

        access = await require_tabular_access(tabular_id=tabular_id, auth=auth, session=session)
        if access.review.workspace_id != workspace_id:
            raise HTTPException(404, "Tabular result not found")

    stmt = (
        select(ConversationRow)
        .where(
            ConversationRow.tenant_id == auth.tenant_id,
            ConversationRow.workspace_id == workspace_id,
            ConversationRow.user_id == auth.user_id,
            ConversationRow.status.in_([ConversationStatus.ACTIVE.value, ConversationStatus.ARCHIVED.value]),
        )
        .order_by(
            func.coalesce(ConversationRow.metadata_["is_pinned"].as_boolean(), False).desc(),
            ConversationRow.updated_at.desc(),
        )
    )
    if not include_archived:
        stmt = stmt.where(ConversationRow.status == ConversationStatus.ACTIVE.value)
    if tabular_id is not None:
        stmt = stmt.where(ConversationRow.metadata_["active_tabular_context"]["tabular_id"].as_string() == tabular_id)
    if deal_id is not None:
        stmt = stmt.where(ConversationRow.deal_id == deal_id)
    if collection_id is not None:
        stmt = stmt.where(ConversationRow.collection_id == collection_id)
    rows: list[ConversationRow] = []
    checked: set[tuple[str, str]] = set()
    scanned = 0
    visible = 0
    while len(rows) < limit:
        candidates = (await session.scalars(stmt.offset(scanned).limit(200))).all()
        for candidate in candidates:
            try:
                await require_conversation_evidence_access(conversation=candidate, auth=auth, session=session, checked=checked)
            except HTTPException as exc:
                if exc.status_code != 404:
                    raise
                continue
            if visible >= offset:
                rows.append(candidate)
            visible += 1
            if len(rows) == limit:
                break
        if len(candidates) < 200:
            break
        scanned += len(candidates)
    visible_tables = await _visible_table_ids(rows, auth, session)
    public_message_counts: dict[str, int] = {}
    if rows:
        count_result = await session.execute(
            select(MessageRow.conversation_id, func.count(MessageRow.id))
            .where(
                MessageRow.tenant_id == auth.tenant_id,
                MessageRow.conversation_id.in_([row.id for row in rows]),
                MessageRow.role.in_(
                    [
                        MessageRole.USER.value,
                        MessageRole.ASSISTANT.value,
                    ]
                ),
            )
            .group_by(MessageRow.conversation_id)
        )
        public_message_counts = {conversation_id: int(count) for conversation_id, count in count_result.all()}
    return [
        ConversationSummary(
            conversation_id=r.id,
            title=r.title,
            deal_id=r.deal_id,
            collection_id=r.collection_id,
            tabular_id=visible_tables.get(r.id),
            is_pinned=(r.metadata_ or {}).get("is_pinned") is True,
            is_archived=r.status == ConversationStatus.ARCHIVED.value,
            message_count=public_message_counts.get(r.id, 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetail,
    response_model_exclude_none=True,
    response_model_exclude_unset=True,
)
async def get_conversation(
    conversation_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from sqlalchemy import func, select

    from cyrenza.assistant.user_actions import get_latest_pending_user_action
    from cyrenza.models import (
        MessageRow,
        PendingUserActionOut,
    )

    conv = await _owned_conversation_or_404(
        conversation_id,
        auth,
        session,
    )
    # Keep membership enforcement explicit at every public read boundary.
    # The ownership loader also checks this defensively, but the endpoint-level
    # call makes the security contract independently auditable.
    await require_workspace_member(
        conv.workspace_id,
        auth,
        session,
        min_role="viewer",
    )

    msg_stmt = (
        select(MessageRow)
        .where(
            MessageRow.conversation_id == conversation_id,
            MessageRow.tenant_id == auth.tenant_id,
            MessageRow.role.in_(
                [
                    MessageRole.USER.value,
                    MessageRole.ASSISTANT.value,
                ]
            ),
        )
        .order_by(MessageRow.sequence)
        .offset(offset)
        .limit(limit)
    )
    count_stmt = select(func.count(MessageRow.id)).where(
        MessageRow.conversation_id == conversation_id,
        MessageRow.tenant_id == auth.tenant_id,
        MessageRow.role.in_(
            [
                MessageRole.USER.value,
                MessageRole.ASSISTANT.value,
            ]
        ),
    )
    msg_result, count_result, pending_action = await asyncio.gather(
        session.execute(msg_stmt),
        session.execute(count_stmt),
        get_latest_pending_user_action(
            session,
            tenant_id=auth.tenant_id,
            workspace_id=conv.workspace_id,
            conversation_id=conversation_id,
        ),
    )

    messages = [
        MessageOut(
            message_id=m.id,
            role=m.role,
            content=m.content,
            results=[AssistantResultOut.model_validate(result) for result in project_assistant_results(m.tool_calls)],
            attachments=m.attachments,
            # 2026-05-20 — persist-time raw citations are converted
            # to the opaque-handle wire shape at read time so file_ids
            # never leave the backend, even on conversation reload.
            citations=_project_citations(m.citations, tenant_id=m.tenant_id),
            metadata=(
                AssistantMessageMetadataOut.model_validate(projected_metadata)
                if (projected_metadata := project_assistant_row_metadata(m))
                else None
            ),
            created_at=m.created_at,
        )
        for m in msg_result.scalars().all()
    ]

    pending_action_out = None
    if pending_action is not None:
        request_payload = pending_action.request_payload or {}
        pending_action_out = PendingUserActionOut(
            choice_id=pending_action.id,
            prompt_text=pending_action.prompt_text,
            options=pending_action.options or [],
            default_option_id=pending_action.default_option_id,
            allow_freeform=pending_action.allow_freeform,
            action_kind=pending_action.action_kind,
            reason=pending_action.reason,
            required_document_kinds=request_payload.get("required_document_kinds", []),
            accepted_extensions=request_payload.get("accepted_extensions", []),
            multiple=bool(request_payload.get("multiple", True)),
            target=pending_action.target or {},
            message_id=pending_action.message_id,
            requested_at=pending_action.created_at,
        )

    return ConversationDetail(
        conversation_id=conv.id,
        title=conv.title,
        messages=messages,
        pending_user_action=pending_action_out,
        total_messages=int(count_result.scalar_one()),
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        deal_id=conv.deal_id,
        collection_id=conv.collection_id,
        tabular_id=(await _visible_table_ids([conv], auth, session)).get(conv.id),
        is_pinned=(conv.metadata_ or {}).get("is_pinned") is True,
        is_archived=conv.status == ConversationStatus.ARCHIVED.value,
    )


@router.put("/conversations/{conversation_id}/pin", response_model=ConversationPinState)
async def pin_conversation(
    conversation_id: str,
    body: ConversationPinUpdate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Persist an owner's navigation preference without exposing raw metadata."""
    from cyrenza.workspaces.queries import persist_conversation_pin

    conv = await _owned_conversation_or_404(conversation_id, auth, session)
    await require_workspace_member(conv.workspace_id, auth, session, min_role="editor")
    await session.refresh(conv, with_for_update=True)
    # Pinning is navigation, not a new professional-work update. Preserve the
    # activity timestamp and other authorized conversation context.
    await persist_conversation_pin(session, conv, is_pinned=body.is_pinned)
    await session.commit()
    return ConversationPinState(conversation_id=conv.id, is_pinned=body.is_pinned)


@router.post("/conversations/{conversation_id}/restore", status_code=204)
async def restore_conversation(
    conversation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Undo a retained archive; never grant access to another person's work."""
    conv = await _owned_conversation_or_404(conversation_id, auth, session)
    await require_workspace_member(conv.workspace_id, auth, session, min_role="editor")
    conv.status = ConversationStatus.ACTIVE.value
    await session.commit()


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    conv = await _owned_conversation_or_404(
        conversation_id,
        auth,
        session,
    )

    await require_workspace_member(
        conv.workspace_id,
        auth,
        session,
        min_role="editor",
    )

    conv.status = ConversationStatus.ARCHIVED.value
    await session.commit()


@router.put("/conversations/{conversation_id}/title")
async def update_conversation_title(
    conversation_id: str,
    body: dict,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Update a conversation's title. Used for user-initiated renames."""
    conv = await _owned_conversation_or_404(
        conversation_id,
        auth,
        session,
    )

    await require_workspace_member(
        conv.workspace_id,
        auth,
        session,
        min_role="editor",
    )

    new_title = (body.get("title") or "").strip()
    if not new_title:
        raise HTTPException(422, "Title cannot be empty")
    if len(new_title) > 500:
        raise HTTPException(422, "Title too long (max 500 chars)")

    previous_title = conv.title
    conv.title = new_title
    await session.commit()

    return {
        "conversation_id": conversation_id,
        "title": new_title,
        "previous_title": previous_title,
    }
