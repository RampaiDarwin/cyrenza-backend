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

import re
from time import perf_counter
from typing import Any

import structlog

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

_log = structlog.get_logger(__name__)

# FIRM marker grammar (mirror of provenance.FIRM_RE, kept local so this
# tool has no synthesis-layer import): artifact_id [A-Za-z0-9_-]{4,48},
# qualifier [A-Za-z0-9_- ]{1,40}.
_FIRM_QUALIFIER_BAD = re.compile(r"[^A-Za-z0-9_\- ]+")


def _build_firm_marker(artifact_id: str, matter_or_topic: str, topic: str) -> str:
    """Assemble a ready-to-paste ``[FIRM:artifact_id:qualifier]`` marker.

    2026-06-13: firm_knowledge_check used to hand the model the
    artifact_id + qualifier as SEPARATE fields and tell it to "construct"
    the marker — i.e. transcribe a 36-char UUID by hand. Two live
    compounding-demo runs failed exactly there: the model emitted a
    near-miss id that the FIRM resolution gate (correctly) rejected as
    fabricated. web_search never had this problem because it ships a
    finished ``citation_marker``; this brings FIRM to parity so the
    model pastes instead of transcribes.

    Returns "" when the artifact_id can't satisfy the grammar — the
    caller drops the field so the model never sees a degenerate marker
    to hallucinate off of. The qualifier is sanitised to the allowed
    charset and falls back to the query topic, then to ``firm-prior``,
    so it is always a valid 1-40 char segment.
    """
    aid = (artifact_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]{4,48}", aid):
        return ""

    def _clean(s: str) -> str:
        s = _FIRM_QUALIFIER_BAD.sub(" ", (s or "")).strip()
        return re.sub(r"\s+", " ", s)[:40].strip()

    qualifier = _clean(matter_or_topic) or _clean(topic) or "firm-prior"
    return f"[FIRM:{aid}:{qualifier}]"


class FirmKnowledgeCheckTool(BaseTool):
    # Silent — firm-knowledge verification is the agent's MEMORY of
    # the firm. Announcing "Searching firm knowledge..." as a chip
    # turns memory into theater. The effect surfaces in the response
    # quality (FIRM citations, "we previously concluded X" phrasing).
    user_visible: bool = False

    @property
    def name(self) -> str:
        return "firm_knowledge_check"

    @property
    def description(self) -> str:
        return (
            "Check whether the firm has previously produced, concluded, "
            "committed to, or addressed something on a given topic. Returns "
            "matching firm-generated artifacts (artifact_id, title, "
            "snippet, score, and a ready-to-paste citation_marker) — "
            "NOT general firm knowledge or industry research.\n\n"
            "REQUIRED before any categorical claim about firm history. "
            "Use whenever you would otherwise write: 'we previously "
            "concluded X', 'the firm's position on Y is Z', 'this matter "
            "has [not] addressed W', 'we have [no] prior memos on Q'. "
            "If the tool returns hits, cite each used hit by PASTING its "
            "``citation_marker`` field verbatim — never retype or "
            "reconstruct the artifact_id; a mistyped id is rejected as a "
            "fabricated citation. If it "
            "returns no hits, say 'I cannot find X in the firm-knowledge "
            "base for this matter' — never 'X does not exist.'\n\n"
            "Do NOT use for: general industry research (web_search), "
            "reading a specific known document (vault_fetch_file), or "
            "broad semantic search across mixed sources (vault_search). "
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
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            record_invocation,
        )

        topic = (args.get("topic") or "").strip()
        if not topic:
            return ToolResult.error(
                message="topic is required",
                code=ErrorCode.VALIDATION,
            )
        top_k = min(int(args.get("top_k", 8) or 8), 20)
        matter_id = (args.get("matter_id") or "").strip() or None
        started = perf_counter()

        # Conversation-scoped negative cache. If a prior turn of this
        # SAME conversation already ran the same firm_knowledge_check
        # and got zero hits, short-circuit with the cached "no prior
        # firm work for this topic" verdict — instant, no DB or
        # embedding spend. The agent will still see the same advice
        # string ("I cannot find X…") it would have written from a
        # fresh empty result.
        cache_args = {
            "topic": topic.lower(),
            "matter_id": matter_id,
        }
        try:
            from cyrenza.tools._conversation_negative_cache import (
                is_cached_empty as _is_cached_empty,
            )
            _cached_empty = await _is_cached_empty(
                redis=ctx.redis,
                tenant_id=ctx.tenant_id,
                conversation_id=ctx.conversation_id,
                tool_name="firm_knowledge_check",
                args=cache_args,
            )
        # rationale: negative-cache lookup is best-effort; fall through to fresh execution on failure
        except Exception:
            _cached_empty = False

        if _cached_empty:
            elapsed_ms = (perf_counter() - started) * 1000
            await record_invocation(
                ctx=ctx, tool_name="firm_knowledge_check",
                outcome=OUTCOME_OK, duration_ms=int(elapsed_ms),
                input_summary={
                    "topic": topic[:120],
                    "top_k": top_k,
                    "matter_id": matter_id,
                    "hit_count": 0,
                    "denial_class": "absent_results",
                    "served_from_negative_cache": True,
                },
            )
            return ToolResult.success(
                data={
                    "hits": [],
                    "hit_count": 0,
                    "topic": topic,
                    "advice": (
                        "Already verified earlier in this conversation: "
                        "no prior firm-generated artifacts on this topic. "
                        "Do not re-check — say 'I cannot find X in the "
                        "firm-knowledge base for this matter.'"
                    ),
                    "cached_from_prior_turn": True,
                },
                execution_time_ms=elapsed_ms,
                # Phase D — silent tools don't render chips at all,
                # but ``preview_text`` flows through to the persisted
                # MessageRow.tool_calls record so the FE's working-log
                # rebuild surface (and admin debug tools) can see
                # that this call short-circuited on the cache.
                preview_text="checked previously · no firm-prior work",
            )

        try:
            from cyrenza.knowledge.retrieval import firm_knowledge_search
            from cyrenza.rag.embeddings import embed_text

            # embed_text is synchronous (returns list[float] directly).
            # Earlier code awaited it, which raises
            # TypeError: object list can't be used in 'await' expression
            # — masquerading as a "tool failure" on every call. This was
            # the underlying cause of the firm_knowledge_check failures
            # observed across every workflow + chat turn.
            query_vector = embed_text(topic)

            # Phase H/I follow-on — matter-preferential ranking.
            # When the chat is matter-anchored, we still want to surface
            # firm-prior work from the same matter at the top of
            # results. The underlying firm_knowledge_search isn't
            # matter-aware natively, so we ask for a wider batch and
            # re-rank: matching-matter hits first, rest after. This
            # keeps Verification-Before-Denial relevant ("we did this
            # on this matter before") without losing access to prior
            # firm work on adjacent matters.
            from cyrenza.matters.retrieval_scoping import (
                matter_context_from_tool_context,
            )
            ent_type, ent_id = matter_context_from_tool_context(ctx)

            # If the caller passed an explicit matter_id, honour it as a
            # hard filter (legacy contract). Otherwise, use the chat's
            # matter scope to rerank without dropping cross-matter hits.
            effective_matter_id = matter_id or ent_id

            search_top_k = top_k
            if effective_matter_id and not matter_id:
                # Soft scope: pull more so the rerank has enough to fill.
                search_top_k = min(top_k * 3, 60)

            hits = await firm_knowledge_search(
                query_vector=query_vector,
                query_text=topic,
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                workspace_id=ctx.workspace_id,
                top_k=search_top_k,
                firm_only=True,
                db=ctx.db,
            )
            # Hard filter (caller passed matter_id explicitly).
            if matter_id and hits:
                hits = [
                    h for h in hits
                    if (h.get("matter_id") or h.get("matter") or "")
                    == matter_id
                ]
            elif effective_matter_id and hits:
                # Soft rerank — same-matter hits to the top, others
                # follow. Order within each bucket is preserved so
                # the relevance ranking still informs the tail.
                same_matter = [
                    h for h in hits
                    if (h.get("matter_id") or h.get("matter") or "")
                    == effective_matter_id
                ]
                other = [
                    h for h in hits
                    if (h.get("matter_id") or h.get("matter") or "")
                    != effective_matter_id
                ]
                hits = (same_matter + other)[:top_k]

            shaped = []
            for h in hits:
                artifact_id = (
                    h.get("artifact_id")
                    or h.get("source_file_id")
                    or h.get("id")
                    or ""
                )
                matter_or_topic = (
                    h.get("matter_id") or h.get("matter") or ""
                )
                row = {
                    "artifact_id": artifact_id,
                    "title": (
                        h.get("title")
                        or h.get("filename")
                        or "(untitled)"
                    ),
                    "snippet": (
                        h.get("content") or h.get("text") or ""
                    )[:280],
                    "score": float(h.get("score", 0.0) or 0.0),
                    "matter_id_or_topic": matter_or_topic,
                }
                # Ready-to-paste marker (parity with web_search). Only
                # attach when valid — a dropped field can't be
                # hallucinated off of.
                marker = _build_firm_marker(artifact_id, matter_or_topic, topic)
                if marker:
                    row["citation_marker"] = marker
                shaped.append(row)
            elapsed_ms = (perf_counter() - started) * 1000

            advice = (
                f"Found {len(shaped)} prior firm-generated artifact(s). "
                f"To cite one, PASTE its ``citation_marker`` field "
                f"verbatim — do NOT retype or reconstruct the "
                f"artifact_id; a mistyped id is rejected as a fabricated "
                f"citation."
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
                # Cache the empty verdict for the rest of this
                # conversation so subsequent same-topic checks
                # short-circuit instead of re-embedding + re-querying.
                try:
                    from cyrenza.tools._conversation_negative_cache import (
                        mark_empty as _mark_empty,
                    )
                    await _mark_empty(
                        redis=ctx.redis,
                        tenant_id=ctx.tenant_id,
                        conversation_id=ctx.conversation_id,
                        tool_name="firm_knowledge_check",
                        args=cache_args,
                    )
                # rationale: cache write best-effort; tool result already shaped
                except Exception:
                    pass
            return ToolResult.success(
                data={
                    "hits": shaped,
                    "hit_count": len(shaped),
                    "topic": topic,
                    "advice": advice,
                },
                execution_time_ms=elapsed_ms,
            )
        # rationale: fail-soft — the agent should still respond with
        # verification-language ("let me check") even when the tool itself
        # has a transient failure. Returning a structured error preserves
        # that behaviour without claiming "no prior work exists".
        # rationale: structured-error fail-soft preserves verification-language behaviour
        except Exception as e:  # noqa: BLE001
            elapsed_ms = (perf_counter() - started) * 1000
            # Phase G diagnostic — surface the actual exception so we can
            # tell which downstream call (embed_text / firm_knowledge_search /
            # record_invocation) is breaking the tool.
            _log.warning(
                "firm_knowledge_check_caught_exception",
                exc_type=type(e).__name__,
                error=str(e)[:300],
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                topic=topic[:80],
            )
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
                message=(
                    f"firm_knowledge_check failed: {e}. "
                    "Treat this as INCONCLUSIVE — do NOT proceed to "
                    "deny prior firm work; instead use verification "
                    "language ('let me check the matter file')."
                ),
                code=ErrorCode.PROVIDER,
            )
