"""Post-loop persistence for the agentic pipeline.

Extracted from ``pipeline/stream.py`` in Phase D1 (2026-04-16). This
module owns the single ``_persist`` coroutine that writes conversation
and message rows to Postgres after the agentic loop completes.
"""

from __future__ import annotations

import uuid
import structlog
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.agents.registry import LoadedAgent
from cyrenza.auth.middleware import AuthContext
from cyrenza.models import ChatRequest, ConversationRow, MessageRow
from cyrenza.pipeline.context_builder import TITLE_MAX_LEN, _generate_title_fallback

logger = structlog.get_logger(__name__)


async def _persist(
    db: AsyncSession,
    auth: AuthContext,
    request: ChatRequest,
    agent: LoadedAgent,
    conv: ConversationRow | None,
    message_id: str,
    user_message: str,
    assistant_text: str,
    tool_calls: list[dict[str, Any]],
    input_tokens: int,
    output_tokens: int,
    model_id: str | None = None,
    vault_file_ids: list[str] | None = None,
    vault_folder_ids: list[str] | None = None,
    inline_files: list[dict] | None = None,
    thinking_content: str | None = None,
    thinking_tokens: int = 0,
    provenance_records: list[dict] | None = None,
    inline_citations: list[dict] | None = None,
    thinking_blocks: list[str] | None = None,
    stop_reason: str = "end_turn",
    redactions: dict[str, int] | None = None,
) -> None:
    """Persist conversation and messages to Postgres."""
    # conv is already created before the agentic loop (for artifact FK).
    # If somehow still None, create it now as a safety net.
    if not conv:
        conv = ConversationRow(
            id=request.conversation_id or str(uuid.uuid4()),
            tenant_id=auth.tenant_id,
            workspace_id=request.workspace_id,
            user_id=auth.user_id,
            agent_id=agent.agent_id,
            # Sanitised so the safety-net title also never carries
            # markdown / quotes / "Title:" prefixes through to the FE.
            title=_generate_title_fallback(
                user_message or "", max_len=TITLE_MAX_LEN,
            ),
        )
        db.add(conv)

    # Get next sequence number
    next_seq = conv.message_count + 1

    # Build user message attachments (vault files, folders, inline files)
    user_attachments: dict[str, Any] | None = None
    if vault_file_ids or vault_folder_ids or inline_files:
        user_attachments = {}
        if vault_file_ids:
            user_attachments["vault_file_ids"] = vault_file_ids
        if vault_folder_ids:
            user_attachments["vault_folder_ids"] = vault_folder_ids
        if inline_files:
            # Store metadata only -- not the base64 content
            user_attachments["inline_files"] = [
                {
                    "filename": f.get("filename", ""),
                    "content_type": f.get("content_type", ""),
                    "size_bytes": f.get("size_bytes", 0),
                }
                for f in inline_files
            ]

    # Save user message
    user_msg = MessageRow(
        conversation_id=conv.id,
        tenant_id=auth.tenant_id,
        role="user",
        content=user_message,
        sequence=next_seq,
        token_count=input_tokens,
        attachments=user_attachments,
    )
    db.add(user_msg)

    # Save assistant message
    asst_metadata: dict[str, Any] = {
        # Agent identity -- used by frontend for avatar gradients, agent name
        # display, and industry-based styling after page reload.
        "agent_id": agent.agent_id,
        "agent_name": agent.name,
        "industry": agent.industry,
    }
    if provenance_records:
        asst_metadata["citations"] = provenance_records
    # Phase E2 — inline [PROV:...] markers the assistant emitted in its
    # visible text. Stored alongside raw markers in ``content`` so the
    # client can re-render clickable superscripts on conversation reload.
    # ``citations`` (above) is every chunk fed into context; this list
    # is only what was actually cited — a strict subset at most.
    if inline_citations:
        asst_metadata["inline_citations"] = inline_citations
    if thinking_blocks and len(thinking_blocks) > 1:
        # Per-round thinking blocks -- frontend renders each block in its
        # segment position instead of showing the full accumulated text
        # at every thinking disclosure.
        asst_metadata["thinking_blocks"] = thinking_blocks
    # Phase 6 — per-kind PII redaction counts from context compile. We
    # store the non-zero report alongside the message so compliance
    # audits can answer "did this conversation carry any SSNs/emails?"
    # without scanning the raw content.
    if redactions:
        asst_metadata["redactions"] = redactions

    assistant_msg = MessageRow(
        id=message_id,
        conversation_id=conv.id,
        tenant_id=auth.tenant_id,
        role="assistant",
        content=assistant_text,
        agent_id=agent.agent_id,
        model=model_id,
        tool_calls=tool_calls if tool_calls else None,
        thinking_content=thinking_content or None,
        thinking_tokens=thinking_tokens,
        stop_reason=stop_reason,
        sequence=next_seq + 1,
        token_count=output_tokens,
        metadata_=asst_metadata if asst_metadata else {},
    )
    db.add(assistant_msg)

    # Update conversation
    conv.message_count = next_seq + 1
    conv.total_tokens = (conv.total_tokens or 0) + input_tokens + output_tokens
    if model_id:
        meta = conv.metadata_ or {}
        meta["last_model"] = model_id
        conv.metadata_ = meta

    await db.flush()  # Caller commits the transaction (persist + billing together)
