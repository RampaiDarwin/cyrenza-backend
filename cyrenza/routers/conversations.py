"""Conversation endpoints — list, detail, archive."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query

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
    project_assistant_message_metadata,
    project_assistant_results,
)
from cyrenza.security.citation_handle import (
    to_wire_citation as _to_wire_citation,
)

router = APIRouter(tags=["conversations"])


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
    return conversation


@router.get("/conversations", response_model=list[ConversationSummary])
async def list_conversations(
    auth: AuthContext = Depends(get_current_user),
    workspace_id: str = Query(...),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session=Depends(get_session),
):
    from sqlalchemy import func, select

    from cyrenza.models import ConversationRow, MessageRow

    # Workspace membership enforcement (read-only).
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")

    stmt = (
        select(ConversationRow)
        .where(
            ConversationRow.tenant_id == auth.tenant_id,
            ConversationRow.workspace_id == workspace_id,
            ConversationRow.user_id == auth.user_id,
            ConversationRow.status == ConversationStatus.ACTIVE.value,
        )
        .order_by(ConversationRow.updated_at.desc())
        .offset(offset)
        .limit(limit)
    )
    result = await session.execute(stmt)
    rows = result.scalars().all()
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
                if (projected_metadata := project_assistant_message_metadata(m.metadata_))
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
    )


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
