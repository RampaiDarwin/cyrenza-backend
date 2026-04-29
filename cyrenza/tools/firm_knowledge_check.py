"""firm_knowledge_check tool — Verification-Before-Denial guardrail.

Added 2026-04 to give agents a dedicated tool for "what has the firm
previously produced / concluded / committed to on this topic?" The
tool's existence and name signal to the model that this check is
non-optional before making categorical claims about firm history.

Behaviour:

* Restricted to firm-generated content (``source_type='firm_generated'``)
  via the ``firm_only=True`` flag on
  :func:`cyrenza.knowledge.retrieval.firm_knowledge_search`.
* Returns at most ``top_k`` hits ranked by firm-knowledge boost score.
* Each hit carries the artifact_id needed to construct a ``[FIRM:...]``
  citation marker, plus a snippet for context.
* Tenant-scoped — never returns content from other tenants.

Contract for agents (documented in description):

> "Before stating that the firm has NOT previously produced X, run
>  firm_knowledge_check first. Categorical denials of prior firm work
>  without this check are out of bounds per the
>  Verification-Before-Denial guardrail."
"""
from __future__ import annotations

from time import perf_counter
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class FirmKnowledgeCheckTool(BaseTool):
    @property
    def name(self) -> str:
        return "firm_knowledge_check"

    @property
    def description(self) -> str:
        return (
            "Check whether the firm has previously produced, concluded, "
            "committed to, or addressed something on a given topic. Returns "
            "matching firm-generated artifacts (artifact_id, title, "
            "snippet, score) — NOT general firm knowledge or industry "
            "research.\n\n"
            "REQUIRED before any categorical claim about firm history. "
            "Use whenever you would otherwise write: 'we previously "
            "concluded X', 'the firm's position on Y is Z', 'this matter "
            "has [not] addressed W', 'we have [no] prior memos on Q'. "
            "If the tool returns hits, cite each used hit inline with "
            "[FIRM:<artifact_id>:<matter_or_topic>] markers. If it "
            "returns no hits, say 'I cannot find X in the firm-knowledge "
            "base for this matter' — never 'X does not exist.'\n\n"
            "Do NOT use for: general industry research (web_search), "
            "reading a specific known document (vault_fetch_file), or "
            "broad semantic search across mixed sources (rag_query). "
            "This tool is purpose-built for verifying prior firm work."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": (
                        "Free-text description of the firm work being "
                        "checked. Examples: 'cap-table allocation for "
                        "Project Atlas', 'fairness opinion methodology "
                        "for ABC Corp 2024 deal', 'firm position on "
                        "338(h)(10) elections'. Be specific — narrow "
                        "topics produce sharper hits."
                    ),
                },
                "matter_id": {
                    "type": "string",
                    "description": (
                        "Optional matter_id filter. When provided, "
                        "restricts hits to artifacts associated with "
                        "this matter. Use when the question is "
                        "matter-scoped ('has this deal addressed X')."
                    ),
                },
                "top_k": {
                    "type": "integer",
                    "description": (
                        "Max number of prior firm artifacts to return. "
                        "Default 8, max 20. Keep small — the agent "
                        "only needs enough hits to verify presence/"
                        "absence and cite the most relevant prior work."
                    ),
                    "default": 8,
                },
            },
            "required": ["topic"],
        }

    async def execute(
        self, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL, OUTCOME_OK, record_invocation,
        )

        topic = (args.get("topic") or "").strip()
        if not topic:
            return ToolResult.error(
                error="topic is required",
                error_code=ErrorCode.VALIDATION,
            )
        top_k = min(int(args.get("top_k", 8) or 8), 20)
        matter_id = (args.get("matter_id") or "").strip() or None
        started = perf_counter()
        try:
            from cyrenza.knowledge.retrieval import firm_knowledge_search
            from cyrenza.rag.embeddings import embed_text

            query_vector = await embed_text(topic)
            hits = await firm_knowledge_search(
                query_vector=query_vector,
                query_text=topic,
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                workspace_id=ctx.workspace_id,
                top_k=top_k,
                firm_only=True,
                db=ctx.db,
            )
            # Optional matter_id post-filter (the underlying search isn't
            # matter-aware in v4 — applied here so the tool contract still
            # honours the filter when the caller is matter-scoped).
            if matter_id and hits:
                hits = [
                    h for h in hits
                    if (h.get("matter_id") or h.get("matter") or "")
                    == matter_id
                ]

            shaped = []
            for h in hits:
                shaped.append({
                    "artifact_id": (
                        h.get("artifact_id")
                        or h.get("source_file_id")
                        or h.get("id")
                        or ""
                    ),
                    "title": (
                        h.get("title")
                        or h.get("filename")
                        or "(untitled)"
                    ),
                    "snippet": (
                        h.get("content") or h.get("text") or ""
                    )[:280],
                    "score": float(h.get("score", 0.0) or 0.0),
                    "matter_id_or_topic": (
                        h.get("matter_id") or h.get("matter") or ""
                    ),
                })
            elapsed_ms = (perf_counter() - started) * 1000

            advice = (
                f"Found {len(shaped)} prior firm-generated artifact(s). "
                f"Cite each used hit inline with "
                f"[FIRM:<artifact_id>:<matter_id_or_topic>]."
                if shaped else
                "No prior firm-generated artifacts found for this topic. "
                "Say 'I cannot find X in the firm-knowledge base for "
                "this matter' — do not state 'X does not exist.'"
            )

            await record_invocation(
                ctx=ctx, tool_name="firm_knowledge_check",
                outcome=OUTCOME_OK, duration_ms=int(elapsed_ms),
                input_summary={
                    "topic": topic[:120],
                    "top_k": top_k,
                    "matter_id": matter_id,
                    "hit_count": len(shaped),
                    # Item #10: flag the absent-result outcome so the
                    # denial-class metric + audit trail picks it up.
                    "denial_class": "absent_results"
                    if len(shaped) == 0 else None,
                },
            )
            if len(shaped) == 0:
                try:
                    from cyrenza.observability.metrics import (
                        record_agent_denial_class,
                    )
                    record_agent_denial_class(
                        denial_class="absent_results",
                        tool_name="firm_knowledge_check",
                    )
                # rationale: metric best-effort; never block tool result
                except Exception:
                    pass
            return ToolResult.ok(
                data={
                    "hits": shaped,
                    "hit_count": len(shaped),
                    "topic": topic,
                    "advice": advice,
                },
                preview=(
                    f"firm_knowledge_check('{topic[:60]}'): "
                    f"{len(shaped)} hit(s)"
                ),
            )
        # rationale: fail-soft — the agent should still respond with
        # verification-language ("let me check") even when the tool itself
        # has a transient failure. Returning a structured error preserves
        # that behaviour without claiming "no prior work exists".
        except Exception as e:  # noqa: BLE001
            elapsed_ms = (perf_counter() - started) * 1000
            await record_invocation(
                ctx=ctx, tool_name="firm_knowledge_check",
                outcome=OUTCOME_HARD_FAIL, duration_ms=int(elapsed_ms),
                input_summary={
                    "topic": topic[:120],
                    "denial_class": "tool_error",
                },
                error=str(e)[:300],
            )
            try:
                from cyrenza.observability.metrics import (
                    record_agent_denial_class,
                )
                record_agent_denial_class(
                    denial_class="tool_error",
                    tool_name="firm_knowledge_check",
                )
            # rationale: metric best-effort; never block error path
            except Exception:
                pass
            return ToolResult.error(
                error=(
                    f"firm_knowledge_check failed: {e}. "
                    "Treat this as INCONCLUSIVE — do NOT proceed to "
                    "deny prior firm work; instead use verification "
                    "language ('let me check the matter file')."
                ),
                error_code=ErrorCode.PROVIDER,
            )
