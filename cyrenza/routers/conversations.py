"""Conversation endpoints — list, detail, archive."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query

from cyrenza.app_deps import get_current_user, get_session, AuthContext
from cyrenza.models import (
    ConversationDetail,
    ConversationSummary,
    ConversationStatus,
    MessageOut,
    MessageRole,
)

router = APIRouter(tags=["conversations"])


@router.get("/conversations", response_model=list[ConversationSummary])
async def list_conversations(
    auth: AuthContext = Depends(get_current_user),
    workspace_id: str = Query(...),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session=Depends(get_session),
):
    from sqlalchemy import select
    from cyrenza.models import ConversationRow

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
    return [
        ConversationSummary(
            conversation_id=r.id,
            title=r.title,
            agent_id=r.agent_id,
            message_count=r.message_count,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from sqlalchemy import select
    from cyrenza.models import ConversationRow, MessageRow, ArtifactRow, ArtifactOut

    conv = await session.get(ConversationRow, conversation_id)
    if not conv or conv.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Conversation not found")

    msg_stmt = (
        select(MessageRow)
        .where(
            MessageRow.conversation_id == conversation_id,
            MessageRow.tenant_id == auth.tenant_id,
        )
        .order_by(MessageRow.sequence)
        .offset(offset)
        .limit(limit)
    )
    art_stmt = (
        select(ArtifactRow)
        .where(
            ArtifactRow.conversation_id == conversation_id,
            ArtifactRow.tenant_id == auth.tenant_id,
        )
        .order_by(ArtifactRow.created_at)
    )
    msg_result, art_result = await asyncio.gather(
        session.execute(msg_stmt),
        session.execute(art_stmt),
    )

    messages = [
        MessageOut(
            message_id=m.id,
            role=MessageRole(m.role),
            content=m.content,
            agent_id=m.agent_id,
            model=m.model,
            tool_calls=m.tool_calls or [],
            thinking_content=m.thinking_content,
            thinking_tokens=m.thinking_tokens or 0,
            attachments=m.attachments,
            metadata=m.metadata_ or {},
            created_at=m.created_at,
        )
        for m in msg_result.scalars().all()
    ]

    artifacts = [
        ArtifactOut(
            artifact_id=a.id,
            message_id=a.message_id,
            title=a.title,
            format=a.format,
            size_bytes=a.size_bytes,
            download_url=a.download_url,
            created_at=a.created_at,
        )
        for a in art_result.scalars().all()
    ]

    conv_model = (conv.metadata_ or {}).get("last_model")

    return ConversationDetail(
        conversation_id=conv.id,
        title=conv.title,
        agent_id=conv.agent_id,
        model=conv_model,
        messages=messages,
        artifacts=artifacts,
        total_messages=conv.message_count,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.get(
    "/conversations/{conversation_id}/messages/{message_id}/tool-results/{tool_use_id}"
)
async def get_tool_result(
    conversation_id: str,
    message_id: str,
    tool_use_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """
    Fetch the un-truncated content for a single tool call on a persisted
    assistant message.

    The SSE `tool_result` event truncates `output` to 4KB to keep stream
    payloads small and reports the real size in `full_size_bytes`. When the
    frontend wants to show the full output (the "Show full" disclosure on the
    tool-call card), it calls this endpoint with the IDs from the SSE event.

    Tool results are persisted on `message.tool_calls[i].result_content`,
    capped at 256KB per tool call. If a tool produced more than 256KB the
    response will set `truncated: true` and the content will be the first
    256KB. Outputs that big should be served as artifacts; this endpoint is
    for "I want to see the full vault_search dump", not "I want to download
    a multi-megabyte CSV".

    Returns 404 if the conversation, message, or tool_use_id can't be found
    (or belongs to another tenant). Returns 410 Gone if the message exists
    but the tool call has no persisted result_content (legacy data from
    before this column was added).
    """
    from cyrenza.models import ConversationRow, MessageRow

    # Tenant isolation: load the conversation first
    conv = await session.get(ConversationRow, conversation_id)
    if not conv or conv.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Conversation not found")

    msg = await session.get(MessageRow, message_id)
    if (
        not msg
        or msg.conversation_id != conversation_id
        or msg.tenant_id != auth.tenant_id
    ):
        raise HTTPException(404, "Message not found")

    tool_calls = msg.tool_calls or []
    matched = next(
        (tc for tc in tool_calls if tc.get("id") == tool_use_id),
        None,
    )
    if not matched:
        raise HTTPException(404, "Tool call not found on this message")

    # Legacy messages persisted before result_content was added
    if "result_content" not in matched:
        raise HTTPException(
            410,
            "This tool result is from before full output persistence shipped "
            "and is no longer available. Re-run the request to capture it.",
        )

    return {
        "tool_use_id": tool_use_id,
        "tool_name": matched.get("name"),
        "input": matched.get("input", {}),
        "output": matched.get("result_content", ""),
        "is_error": matched.get("result_is_error", False),
        "full_size_bytes": matched.get("result_full_size_bytes", 0),
        "truncated": matched.get("result_truncated", False),
        "execution_time_ms": matched.get("execution_time_ms", 0),
    }


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import ConversationRow

    conv = await session.get(ConversationRow, conversation_id)
    if not conv or conv.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Conversation not found")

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
    from cyrenza.models import ConversationRow

    conv = await session.get(ConversationRow, conversation_id)
    if not conv or conv.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Conversation not found")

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


# ---------------------------------------------------------------------------
# Trust surface — read-only endpoints for Slice 3
# ---------------------------------------------------------------------------


@router.get("/conversations/{conversation_id}/execution-trace")
async def get_execution_trace(
    conversation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Phase-by-phase execution trace for orchestrated conversations.

    Returns the execution plan + ordered phase logs so the frontend can
    render a clickable trace timeline. Returns null (200) for conversations
    that used the standard agentic loop without orchestration.
    """
    from sqlalchemy import select
    from cyrenza.models import ConversationRow, ExecutionPlanRow, ExecutionPhaseLogRow

    conv = await session.get(ConversationRow, conversation_id)
    if not conv or conv.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Conversation not found")

    plan_stmt = (
        select(ExecutionPlanRow)
        .where(
            ExecutionPlanRow.conversation_id == conversation_id,
            ExecutionPlanRow.tenant_id == auth.tenant_id,
        )
        .order_by(ExecutionPlanRow.created_at.desc())
        .limit(1)
    )
    plan = (await session.execute(plan_stmt)).scalar_one_or_none()
    if not plan:
        return {"execution_trace": None}

    phase_stmt = (
        select(ExecutionPhaseLogRow)
        .where(ExecutionPhaseLogRow.execution_id == plan.id)
        .order_by(ExecutionPhaseLogRow.created_at)
    )
    phases = (await session.execute(phase_stmt)).scalars().all()

    return {
        "execution_trace": {
            "execution_id": plan.id,
            "agent_id": plan.agent_id,
            "complexity_score": plan.complexity_score,
            "status": plan.status,
            "total_tokens": plan.total_tokens,
            "duration_ms": plan.duration_ms,
            "created_at": plan.created_at,
            "completed_at": plan.completed_at,
            "phases": [
                {
                    "phase_id": p.phase_id,
                    "phase_type": p.phase_type,
                    "status": p.status,
                    "tool_calls": p.tool_calls or [],
                    "tokens_used": p.tokens_used,
                    "duration_ms": p.duration_ms,
                    "attempt_count": p.attempt_count,
                    "output_preview": (p.output or "")[:500],
                    "error": p.error,
                    "created_at": p.created_at,
                    "completed_at": p.completed_at,
                }
                for p in phases
            ],
        },
    }


@router.get("/conversations/{conversation_id}/tool-calls")
async def get_tool_calls(
    conversation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Chronological list of all tool invocations across the conversation.

    Flattens tool_calls from all assistant messages into one timeline.
    Output content is truncated to 4KB preview (use the existing
    /tool-results/{id} endpoint for full content).
    """
    from sqlalchemy import select
    from cyrenza.models import ConversationRow, MessageRow

    conv = await session.get(ConversationRow, conversation_id)
    if not conv or conv.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Conversation not found")

    msg_stmt = (
        select(MessageRow)
        .where(
            MessageRow.conversation_id == conversation_id,
            MessageRow.tenant_id == auth.tenant_id,
            MessageRow.role == "assistant",
            MessageRow.tool_calls.isnot(None),
        )
        .order_by(MessageRow.sequence)
    )
    messages = (await session.execute(msg_stmt)).scalars().all()

    flat: list[dict] = []
    for msg in messages:
        for tc in (msg.tool_calls or []):
            result_content = tc.get("result_content", "")
            flat.append({
                "tool_use_id": tc.get("id"),
                "message_id": msg.id,
                "tool_name": tc.get("name"),
                "input": tc.get("input", {}),
                "output_preview": result_content[:4096] if result_content else "",
                "is_error": tc.get("result_is_error", False),
                "execution_time_ms": tc.get("execution_time_ms", 0),
                "full_size_bytes": tc.get("result_full_size_bytes", 0),
                "truncated": len(result_content) > 4096 if result_content else False,
            })

    return {"tool_calls": flat, "total_count": len(flat)}


@router.get("/conversations/{conversation_id}/citations")
async def get_citations(
    conversation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Source provenance — which vault files, RAG chunks, and memories
    contributed to responses in this conversation.

    Reads from metadata_.citations on assistant messages. Returns empty
    list for conversations created before provenance persistence was added.
    """
    from sqlalchemy import select
    from cyrenza.models import ConversationRow, MessageRow

    conv = await session.get(ConversationRow, conversation_id)
    if not conv or conv.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Conversation not found")

    msg_stmt = (
        select(MessageRow)
        .where(
            MessageRow.conversation_id == conversation_id,
            MessageRow.tenant_id == auth.tenant_id,
            MessageRow.role == "assistant",
        )
        .order_by(MessageRow.sequence)
    )
    messages = (await session.execute(msg_stmt)).scalars().all()

    all_citations: list[dict] = []
    seen_source_ids: set[str] = set()
    for msg in messages:
        metadata = msg.metadata_ or {}
        for c in metadata.get("citations", []):
            source_id = c.get("source_id", "")
            if source_id and source_id not in seen_source_ids:
                seen_source_ids.add(source_id)
                all_citations.append({
                    "source_type": c.get("source_type", ""),
                    "source_id": source_id,
                    "source_name": c.get("source_name", ""),
                    "document_id": c.get("document_id", ""),
                    "chunk_id": c.get("chunk_id", ""),
                    "confidence": c.get("confidence", 1.0),
                })

    return {"citations": all_citations, "total_sources": len(all_citations)}
