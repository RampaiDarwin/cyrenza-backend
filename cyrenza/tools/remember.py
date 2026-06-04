"""``remember`` — agent-facing memory-save tool (Tranche 8 Loop C).

Lets an agent voluntarily save important context it detected during
a conversation. Examples:

* "User confirmed Q3 is their busy season" → scope=workspace.
* "The fiscal year ends March 31" → scope=tenant.
* "For this matter, the counterparty is Acme Corp" → scope=conversation.

The tool is a thin wrapper around :func:`cyrenza.memory.store.store_memory`
with ``trigger='remember_tool'`` so ops can distinguish agent-
initiated saves from automatic extraction.

Every call writes a ``tool_invocation_audit`` row so abuse (agents
dumping everything into memory) is easy to spot.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

_VALID_SCOPES = ("conversation", "workspace", "tenant")


class RememberTool(BaseTool):
    # Silent — memory writes are internal. The user feels the effect
    # when the agent recalls the saved fact in a later turn, not via
    # a "Remembering…" chip mid-stream.
    user_visible: bool = False

    @property
    def name(self) -> str:
        return "remember"

    @property
    def description(self) -> str:
        return (
            "Save a single important fact as a memory so future "
            "conversations have it available. Use SPARINGLY — only for "
            "facts that will be useful for weeks, not for trivia. "
            "\n"
            "USE FOR: 'user confirmed Q3 is busy season', 'fiscal year "
            "ends March 31', 'firm prefers DOCX over PDF for contracts'. "
            "\n"
            "DO NOT USE FOR: transient context (this conversation only), "
            "large blocks of text (use artifacts), or anything the user "
            "did NOT explicitly confirm. "
            "\n"
            "Scope: 'conversation' (only this chat), 'workspace' (this "
            "workspace), or 'tenant' (everyone at the firm). Default is "
            "'workspace'."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": (
                        "The fact to remember. One sentence. "
                        "Self-contained (understandable without this "
                        "conversation)."
                    ),
                },
                "scope": {
                    "type": "string",
                    "enum": list(_VALID_SCOPES),
                    "description": (
                        "Visibility scope. Default 'workspace'. Use "
                        "'tenant' only when the fact applies firm-wide."
                    ),
                    "default": "workspace",
                },
                "reason": {
                    "type": "string",
                    "description": (
                        "Short justification (why is this worth "
                        "remembering?). Captured for audit; not used "
                        "at recall time."
                    ),
                },
                "importance": {
                    "type": "number",
                    "description": (
                        "0.0-1.0. Default 0.7 (remember-tool calls are "
                        "agent-initiated, so we weight them above "
                        "automatic extractions)."
                    ),
                    "default": 0.7,
                },
            },
            "required": ["content", "reason"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.memory.store import store_memory
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            OUTCOME_SOFT_FAIL,
            record_invocation,
        )

        content = (args.get("content") or "").strip()
        reason = (args.get("reason") or "").strip()
        scope = str(args.get("scope") or "workspace").strip().lower()
        try:
            importance = float(args.get("importance", 0.7))
        except (TypeError, ValueError):
            importance = 0.7

        if not content:
            return ToolResult.error(
                "content is required", code=ErrorCode.VALIDATION,
            )
        if not reason:
            return ToolResult.error(
                "reason is required — explain WHY this is worth remembering.",
                code=ErrorCode.VALIDATION,
            )
        if scope not in _VALID_SCOPES:
            return ToolResult.error(
                f"scope must be one of {_VALID_SCOPES}",
                code=ErrorCode.VALIDATION,
            )
        if len(content) > 2_000:
            return ToolResult.error(
                "content too long — keep it to a single fact (<2000 chars).",
                code=ErrorCode.VALIDATION,
            )

        start = perf_counter()
        try:
            memory_id = await store_memory(
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                workspace_id=ctx.workspace_id,
                content=content,
                memory_type="fact",
                importance=min(1.0, max(0.0, importance)),
                agent_id=getattr(ctx, "agent_name", None),
                conversation_id=ctx.conversation_id,
                db=ctx.db,
                scope=scope,
                trigger="remember_tool",
                auto_generated=False,
            )
        # rationale: memory-save best-effort; absence of a new memory is acceptable
        except Exception as e:
            await record_invocation(
                ctx=ctx, tool_name="remember",
                input_summary={
                    "content": content[:120],
                    "scope": scope,
                    "reason": reason[:200],
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            return ToolResult.error(f"Failed to save memory: {e}")

        await record_invocation(
            ctx=ctx, tool_name="remember",
            input_summary={
                "memory_id": memory_id,
                "scope": scope,
                "content_chars": len(content),
                "reason": reason[:200],
                "importance": round(importance, 2),
            },
            duration_ms=int((perf_counter() - start) * 1000),
            outcome=OUTCOME_OK if memory_id else OUTCOME_SOFT_FAIL,
        )
        return ToolResult.success({
            "memory_id": memory_id,
            "scope": scope,
            "stored": True,
        })
