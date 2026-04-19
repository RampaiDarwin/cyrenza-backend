"""
The agentic loop — stream LLM, call tools, loop.

This is the core of Cyrenza. ~200 lines.

Flow:
1. Route message → agent
2. Load context (history + vault docs)
3. Build system prompt from agent spec
4. Stream LLM response
5. If tool calls → execute → feed results back → loop
6. When done → emit final events, persist, bill
"""

from __future__ import annotations

import asyncio

import structlog
import uuid
from typing import Any, AsyncGenerator

from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.agents.registry import AgentRegistry, LoadedAgent
from cyrenza.agents.router import route_to_agent
from cyrenza.auth.middleware import AuthContext
from cyrenza.billing.usage import record_usage
from cyrenza.config import get_settings
from cyrenza.exceptions import AllProvidersFailedError, ProviderError
from cyrenza.llm.providers import (
    BlockStart,
    BlockDelta,
    BlockStop,
    MessageEnd,
    stream_with_fallback,
)
from cyrenza.llm.registry import resolve_model, get_model, ModelInfo
from cyrenza.models import (
    ChatRequest,
    ChatResponse,
    ConversationRow,
    MessageRow,
    UsageInfo,
)
from cyrenza.pipeline.context import (
    compile_context,
    detect_continuation_intent,
    load_conversation_history,
    _estimate_tokens,
)
from cyrenza.pipeline.events import (
    ContentBlockType,
    StopReason,
    content_block_delta,
    content_block_start,
    content_block_stop,
    error_event,
    message_delta,
    message_start,
    message_stop,
    ping,
    safety_warning,
)
from cyrenza.pipeline.prompt import build_few_shot_messages, build_system_prompt
from cyrenza.pipeline.prov_streaming import StreamCitationBuffer
from cyrenza.tools.registry import ToolRegistry, get_tool_registry

logger = structlog.get_logger(__name__)

MAX_TOOL_ROUNDS = 25
TITLE_MAX_LEN = 60
MAX_CONTINUATIONS = 6          # Max retries when stop_reason=max_tokens mid-text
MAX_CONSECUTIVE_TOOL_ERRORS = 3  # Break loop after N consecutive tool failures
TOOL_RESULT_MAX_CHARS = 16_000  # ~4K tokens — cap individual tool results for LLM context
COMPACTION_THRESHOLD = 0.75     # Compact messages when input > 75% of context window
OLD_RESULT_TRUNCATE = 500       # Aggressive truncation for tool results from old rounds
# Tranche 7: thinking/visible contract — hard gate. Retry ONCE when
# the final visible output is <= thinking tokens. The stream-layer
# remediation prompt is below.
MAX_THINKING_VISIBLE_RETRIES = 1
_THINKING_VISIBLE_REMEDIATION = (
    "Your visible response was shorter than your thinking. The user can "
    "only see the visible response, not the thinking. Rewrite your "
    "visible response to include every analytical step, number, "
    "finding, and insight from your thinking block. Target at least 2x "
    "the thinking block in visible length. Do not truncate your "
    "conclusions; do not hedge. If your thinking arrived at a number "
    "or a recommendation, state it plainly in the visible response."
)


def _truncate_tool_result(content: str, max_chars: int = TOOL_RESULT_MAX_CHARS) -> str:
    """Cap a single tool result to prevent context window bloat.

    Full results are still emitted to the frontend via tool_result_event SSE —
    this truncation only affects what goes back into the LLM messages array.
    """
    if len(content) <= max_chars:
        return content
    return content[:max_chars] + (
        f"\n\n[Truncated — {len(content):,} chars total, showing first {max_chars:,}]"
    )


# T12.P1 — turn-level compact projection. Given a successful tool
# result's ``.data`` dict, return a list of per-row compact
# dictionaries keyed by a stable join identifier. Downstream tools
# look these up to enrich their output (create_artifact joins
# web_search / web_fetch_url metadata onto ArtifactProvenanceRow
# rows by url_hash). Per D8 the projection is thin — ~5-7 fields
# per row with title / snippet capped at 200 chars — so the turn's
# ctx stays under the 80KB budget even on deep research workflows.
def _compact_tool_result_for_turn_log(
    tool_name: str, data: dict | None,
) -> list[dict]:
    """Return compact projections for the tools whose results need
    turn-level join surface. Unknown tools return ``[]`` and the
    caller skips. Never raises — a bad data shape just produces an
    empty list."""
    if not isinstance(data, dict):
        return []
    out: list[dict] = []
    # D8 budget — every field cap stays in a single constant so a
    # regression (raw snippet, 5KB title) shows up against the
    # projection-size test.
    _SNIPPET_CAP = 200

    if tool_name == "web_search":
        for row in data.get("results") or []:
            if not isinstance(row, dict):
                continue
            url = row.get("url") or ""
            if not url:
                # No url → no join key → can't enrich. Skip.
                continue
            from cyrenza.tools.artifact_synthesis.provenance import (
                compute_url_hash,
            )
            out.append({
                "url_hash": compute_url_hash(url),
                "url": url,
                "title": (row.get("title") or "")[:200],
                "snippet": (row.get("snippet") or "")[:_SNIPPET_CAP],
                "published_at": row.get("date") or row.get("published_at"),
                "domain": row.get("domain") or "",
                "trust_tier": row.get("trust_tier"),
            })
    elif tool_name == "web_fetch_url":
        url = data.get("url") or ""
        if url:
            from cyrenza.tools.artifact_synthesis.provenance import (
                compute_url_hash,
            )
            out.append({
                "url_hash": compute_url_hash(url),
                "url": url,
                "title": (data.get("title") or "")[:200],
                "snippet": (data.get("text") or "")[:_SNIPPET_CAP],
                "published_at": data.get("published_at"),
                "domain": data.get("domain") or "",
            })
    return out


# Phrases the model sometimes leads a continuation with. We strip them
# iteratively when they appear at the start of a continuation round
# so the joined output reads cleanly. Conservative — every phrase in
# this list is a clear "I'm restating that I'm continuing" signal,
# not a real opening sentence.
_CONTINUATION_PREAMBLE_RE = __import__("re").compile(
    r"^\s*(?:"
    # Polite acknowledgements
    r"Sure[!,\.]?\s+|Of course[!,\.]?\s+|Certainly[!,\.]?\s+"
    r"|Absolutely[!,\.]?\s+|Got it[!,\.]?\s+|No problem[!,\.]?\s+"
    # "Continuing …" variants
    r"|Continuing[!,:\.\s]+(?:from\s+)?(?:where\s+I\s+left\s+off[,\.\s]+)?"
    r"|To continue[!,:\.\s]+(?:from\s+)?(?:where\s+I\s+left\s+off[,\.\s]+)?"
    r"|Picking up(?:\s+from\s+)?(?:\s+where\s+I\s+left\s+off)?[!,:\.\s]+"
    r"|Resuming[!,:\.\s]+(?:from\s+)?(?:where\s+I\s+left\s+off[,\.\s]+)?"
    r"|where\s+I\s+left\s+off[,\.\s]+"
    # "Let me / I'll continue" variants
    r"|Let me continue[!,:\.\s]+|Let me pick up[!,:\.\s]+"
    r"|I'?ll continue[!,:\.\s]+|I'?ll pick up[!,:\.\s]+"
    r"|I will continue[!,:\.\s]+"
    # Misc
    r"|As I was saying[!,:\.\s]+|As mentioned[!,:\.\s]+"
    r"|Apologies[!,:\.\s]+|Sorry[!,:\.\s]+"
    r")",
    __import__("re").IGNORECASE,
)
# Maximum suffix length we check for overlap. 200 chars is enough to
# catch a re-emitted sentence; bigger windows hurt performance and risk
# false positives on coincidentally repeated phrases.
_CONTINUATION_OVERLAP_WINDOW = 200
# Below this we don't trust the overlap — short repeated phrases
# could be coincidence rather than a real duplicate. 20 chars ≈ 3-4
# short words: long enough to dodge coincidence ("the deal", "in Q4")
# but short enough to catch a re-emitted figure like "twenty million
# dollars.".
_CONTINUATION_OVERLAP_MIN = 20


def _join_continuation(prior_text: str, new_text: str) -> tuple[str, dict | None]:
    """Concatenate ``new_text`` onto ``prior_text`` from a continuation round.

    Two cleanups, conservatively applied:

    1. **Preamble strip** — if ``new_text`` opens with a phrase like
       "Sure, continuing where I left off…", drop that phrase. The
       continuation prompt asks the model NOT to repeat itself, but
       chatty models still slip these in.
    2. **Overlap trim** — find the longest prefix of ``new_text``
       (≤ 200 chars) that matches the SUFFIX of ``prior_text``. Trim
       it from ``new_text`` so the join doesn't duplicate the last
       sentence of the prior round.

    Returns ``(joined_text, trim_info)``. ``trim_info`` is None when
    no trim was applied; otherwise a small dict with what was cut so
    the caller can log + meter.
    """
    if not new_text:
        return prior_text, None
    if not prior_text:
        return new_text, None

    trim_info: dict[str, Any] = {}
    candidate = new_text

    # 1. Preamble strip — applied iteratively so chained openings like
    #    "Sure, continuing where I left off, " are fully stripped (the
    #    regex matches one phrase at a time).
    total_preamble = 0
    for _ in range(4):
        pre_match = _CONTINUATION_PREAMBLE_RE.match(candidate)
        if not pre_match:
            break
        cut = pre_match.end()
        total_preamble += cut
        candidate = candidate[cut:]
    if total_preamble:
        trim_info["preamble_chars"] = total_preamble
        # After a preamble, chatty models often insert a dash / colon
        # separator before the real content: "Sure, continuing — the
        # next finding…". Strip those so the overlap detector can
        # see the real re-emitted text. Only applied when we actually
        # stripped a preamble, so we don't false-trim content that
        # legitimately starts with a dash.
        sep_match = __import__("re").match(
            r"^[\s\-–—:,]+", candidate,
        )
        if sep_match:
            sep_cut = sep_match.end()
            if sep_cut > 0:
                total_preamble += sep_cut
                trim_info["preamble_chars"] = total_preamble
                candidate = candidate[sep_cut:]

    # 2. Overlap trim. Walk from longest possible overlap down.
    #    The first match wins because longer matches are stronger
    #    evidence the model genuinely repeated itself.
    suffix = prior_text[-_CONTINUATION_OVERLAP_WINDOW:]
    max_check = min(len(candidate), len(suffix))
    overlap_len = 0
    for k in range(max_check, _CONTINUATION_OVERLAP_MIN - 1, -1):
        if suffix.endswith(candidate[:k]):
            overlap_len = k
            break
    if overlap_len:
        trim_info["overlap_chars"] = overlap_len
        candidate = candidate[overlap_len:]

    joined = prior_text + candidate
    return joined, trim_info if trim_info else None


def _estimate_messages_tokens(messages: list[dict], system_prompt: str) -> int:
    """Rough token estimate for the full messages payload (~4 chars/token)."""
    total = _estimate_tokens(system_prompt)
    for msg in messages:
        content = msg.get("content", "")
        if isinstance(content, str):
            total += _estimate_tokens(content)
        elif isinstance(content, list):
            for block in content:
                if isinstance(block, dict):
                    for key in ("text", "thinking", "content"):
                        val = block.get(key, "")
                        if val and isinstance(val, str):
                            total += _estimate_tokens(val)
                    inp = block.get("input")
                    if inp:
                        total += _estimate_tokens(str(inp))
    return total


async def _schedule_shadow_test_candidates(
    *,
    tenant_id: str,
    agent_spec: dict,
    agent_id: str,
    baseline_text: str,
    baseline_tool_calls: list[str],
    baseline_citation_count: int,
    message_id: str | None,
    request_context: list,
    workflow_context: Any,
    firm_knowledge_enabled: bool,
    memory_context: str | None,
    compiled_system_context: str,
    messages: list[dict],
    active_model_info: Any,
    llm_temperature: float,
    db: Any,
) -> None:
    """PR6 — schedule background candidate runs for every active
    shadow test against ``(tenant_id, agent_id)``. Bounded by
    ``settings.shadow_test_max_concurrent_per_tenant``; ``0`` disables.

    Each candidate run reuses the live ``messages`` list (so tool
    results stay in scope) and the same model, but rebuilds the
    system prompt with the test's ``candidate_overrides``. Tools are
    disabled on the candidate path — the diff captures TEXT
    divergence under the same input, not a parallel tool execution.
    """
    settings = get_settings()
    max_concurrent = int(
        getattr(settings, "shadow_test_max_concurrent_per_tenant", 5) or 0
    )
    if max_concurrent <= 0:
        return

    from cyrenza.db import _session_factory
    from cyrenza.learning.shadow_tester import (
        get_active_tests, schedule_candidate_run,
    )

    if _session_factory is None:
        return

    active = await get_active_tests(
        tenant_id=tenant_id, agent_id=agent_id, db=db,
    )
    if not active:
        return

    candidate_max_tokens = int(
        getattr(settings, "shadow_test_candidate_max_tokens", 2000) or 2000
    )

    for test in active[:max_concurrent]:
        candidate_prompt = build_system_prompt(
            agent_spec, [], request_context,
            workflow_context=workflow_context,
            firm_knowledge_enabled=firm_knowledge_enabled,
            prompt_overrides=list(test.candidate_overrides or []),
            memory_context=memory_context,
        )
        if compiled_system_context:
            candidate_prompt += "\n\n## CONTEXT\n" + compiled_system_context

        # Bind everything by default-arg so the closure captures the
        # current values, not the loop's last iteration (classic
        # closure-over-loop-variable trap).
        async def _runner(
            _candidate_prompt: str = candidate_prompt,
        ) -> tuple[str, list[str], int]:
            from cyrenza.llm.providers import (
                BlockDelta as _BD,
                stream_with_fallback as _swf,
            )
            text_parts: list[str] = []
            try:
                event_iter, _, _ = await _swf(
                    model=active_model_info,
                    system_prompt=_candidate_prompt,
                    messages=messages,
                    tools=None,
                    temperature=llm_temperature,
                    max_tokens=candidate_max_tokens,
                    thinking_budget=None,
                    thinking_effort=None,
                )
                async for ev in event_iter:
                    if isinstance(ev, _BD) and ev.delta_type == "text_delta":
                        text_parts.append(ev.text)
            # rationale: candidate run best-effort; failures must not affect user-visible delivery
            except Exception:
                pass
            return "".join(text_parts), [], 0

        await schedule_candidate_run(
            test=test,
            candidate_runner=_runner(),
            baseline_text=baseline_text,
            baseline_tool_calls=baseline_tool_calls,
            baseline_citation_count=baseline_citation_count,
            message_id=message_id,
            db_factory=_session_factory,
        )


def _compact_old_tool_results(messages: list[dict]) -> None:
    """Truncate tool results from older rounds to free context space.

    Keeps the last 2 tool-result messages fully intact (the model needs
    recent results for synthesis). Older results get truncated to short
    summaries. Modifies messages in-place.
    """
    tool_result_indices = []
    for i, msg in enumerate(messages):
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, list) and any(
            isinstance(b, dict) and b.get("type") == "tool_result" for b in content
        ):
            tool_result_indices.append(i)

    # Compact all but the last 2 tool-result messages
    for idx in tool_result_indices[:-2]:
        content = messages[idx].get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                original = str(block.get("content", ""))
                if len(original) > OLD_RESULT_TRUNCATE:
                    block["content"] = (
                        original[:OLD_RESULT_TRUNCATE]
                        + "\n[Compacted — older tool result]"
                    )


# Centralized tracer + metrics
def _get_tracer():
    from cyrenza.observability.tracing import get_tracer
    return get_tracer()






async def run_pipeline(
    request: ChatRequest,
    auth: AuthContext,
    registry: AgentRegistry,
    db: AsyncSession,
    redis: Redis,
    http_request: Any = None,
    stream_id: str | None = None,
) -> AsyncGenerator[bytes, None]:
    """
    The streaming pipeline. Yields SSE strings.
    Supports client disconnection detection via http_request.

    ``stream_id`` (Phase A1): when provided by the caller (the chat
    router does this so it can set the ``X-Stream-ID`` response
    header and set up the Redis-backed SSE accumulator before the
    first event), we reuse it; otherwise we generate one here
    (legacy call paths + tests).
    """
    import time as _time
    import structlog as _structlog
    from cyrenza.observability import metrics as _metrics
    settings = get_settings()
    if stream_id is None:
        stream_id = str(uuid.uuid4())
    message_id = str(uuid.uuid4())
    # HTTP-level request_id from the ASGI middleware. Threaded into
    # routing audit + MESSAGE_START so the debug-trace endpoint can
    # resolve from either id. Falls back to None in tests / non-HTTP
    # call paths (the routing-audit row accepts NULL).
    request_id: str | None = None
    if http_request is not None:
        try:
            request_id = (
                http_request.scope.get("state", {}).get("request_id")
            )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception:
            request_id = None
    _metrics.stream_started()

    # Track whether the stream completed normally (message_stop emitted).
    # Used by the finally block to persist partial content on unexpected exits
    # (e.g., generator GC when the SSE connection drops without triggering
    # the is_disconnected check).
    _stream_completed = False

    # Pipeline timing metrics (Item 24)
    pipeline_start = _time.monotonic()
    first_token_time: float | None = None
    tool_timings: list[dict] = []
    round_token_counts: list[dict] = []

    # Bind structured logging context
    _structlog.contextvars.bind_contextvars(
        stream_id=stream_id,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        request_id=request_id,
    )

    try:
        # Immediate connection acknowledgment — client knows the stream is alive
        yield ping(stream_id).to_sse()

        # 0. Pre-flight: check tenant quota
        from cyrenza.billing.usage import check_tenant_quota
        await check_tenant_quota(auth.tenant_id, db)

        # 1. Route to agent
        _tracer = _get_tracer()
        if _tracer:
            with _tracer.start_as_current_span("routing") as span:
                agent, route_decision = await _resolve_agent(
                    request, auth, registry, db=db,
                    stream_id=stream_id, request_id=request_id,
                )
                span.set_attribute("agent_id", agent.agent_id)
                span.set_attribute("industry", agent.industry)
                span.set_attribute("routing.source", route_decision.source)
                span.set_attribute("routing.confidence", route_decision.confidence)
        else:
            agent, route_decision = await _resolve_agent(
                request, auth, registry, db=db,
                stream_id=stream_id, request_id=request_id,
            )
        _structlog.contextvars.bind_contextvars(agent_id=agent.agent_id)

        # 2a. Resolve vault folder IDs → file IDs and merge with explicit file IDs
        all_vault_file_ids = list(request.vault_file_ids)
        if request.vault_folder_ids:
            from cyrenza.vault.resolver import resolve_folder_to_file_ids
            folder_file_ids = await resolve_folder_to_file_ids(
                folder_ids=request.vault_folder_ids,
                tenant_id=auth.tenant_id,
                workspace_id=request.workspace_id,
                db=db,
                auth=auth,
            )
            # Merge and deduplicate
            seen = set(all_vault_file_ids)
            for fid in folder_file_ids:
                if fid not in seen:
                    all_vault_file_ids.append(fid)
                    seen.add(fid)

        # 2a-bis. Workflow reference documents — files the workflow ALWAYS
        # consults on every run, regardless of what files the user provides.
        # Prepended so they show first in the LLM's view of available files.
        _wf_ctx = request.workflow_context
        if _wf_ctx and _wf_ctx.reference_document_ids:
            seen = set(all_vault_file_ids)
            prepended: list[str] = []
            for ref_id in _wf_ctx.reference_document_ids:
                if ref_id not in seen:
                    prepended.append(ref_id)
                    seen.add(ref_id)
            all_vault_file_ids = prepended + all_vault_file_ids

        # 2b. Collect inline files from request (top-level field + context dict fallback)
        inline_files: list[dict] = []
        if request.inline_files:
            inline_files = [f.model_dump() for f in request.inline_files]
        elif request.context.get("inline_files"):
            inline_files = request.context["inline_files"]

        # Tranche 8 Loop C — correction detection. Runs before prompt
        # assembly so the correction memory is available for recall on
        # THIS turn (the classifier checks the most recent assistant
        # message vs. the new user message).
        try:
            from cyrenza.memory.correction_detector import detect_correction
            from cyrenza.memory.store import store_correction
            _last_assistant = ""
            # Best-effort history lookup — the conversation row is
            # loaded below, but we can peek at the last assistant
            # message via the DB quickly. If it's absent (new
            # conversation) we skip the detector for this turn.
            try:
                from cyrenza.models import MessageRow as _MsgRow
                from sqlalchemy import select as _sel
                if request.conversation_id:
                    _last_stmt = (
                        _sel(_MsgRow.content)
                        .where(
                            _MsgRow.conversation_id == request.conversation_id,
                            _MsgRow.role == "assistant",
                        )
                        .order_by(_MsgRow.created_at.desc())
                        .limit(1)
                    )
                    _last_row = (await db.execute(_last_stmt)).scalar_one_or_none()
                    if _last_row:
                        _last_assistant = str(_last_row)
            # rationale: agentic loop — optional feature failures must degrade, not crash the stream
            except Exception:
                pass
            if _last_assistant:
                _detection = await detect_correction(
                    user_message=request.message,
                    assistant_previous=_last_assistant,
                )
                if _detection.is_correction:
                    await store_correction(
                        detection=_detection,
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        workspace_id=request.workspace_id,
                        conversation_id=request.conversation_id,
                        agent_id=getattr(agent, "agent_id", None),
                        user_role=getattr(auth, "role", "member") or "member",
                        db=db,
                    )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _corr_err:
            logger.debug(
                "correction_detection_skipped",
                error=str(_corr_err)[:200],
            )

        # Tranche 8 — resolve per-tenant context used by build_system_prompt:
        #   * firm_knowledge_enabled — Loop A directive block
        #   * prompt_overrides      — Loop B live override rows
        #   * memory_context        — Loop C proactive top-N memories
        # All resolved once and passed to both build_system_prompt calls.
        _t8_firm_knowledge_enabled = False
        _t8_prompt_overrides: list[Any] = []
        _t8_memory_context: str | None = None
        try:
            from cyrenza.knowledge.policies import get_tenant_settings
            _fk = await get_tenant_settings(
                tenant_id=auth.tenant_id, db=db,
            )
            _t8_firm_knowledge_enabled = _fk.enabled
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _fk_err:
            logger.debug(
                "firm_knowledge_settings_unavailable",
                error=str(_fk_err)[:120],
            )
        try:
            from cyrenza.learning.overrides import (
                load_live_overrides_for_agent,
            )
            _t8_prompt_overrides = await load_live_overrides_for_agent(
                tenant_id=auth.tenant_id,
                agent_id=getattr(agent, "agent_id", None) or "",
                db=db,
            )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _po_err:
            logger.debug(
                "prompt_overrides_load_failed",
                error=str(_po_err)[:120],
            )
        try:
            from cyrenza.memory.recall import (
                recall_for_system_prompt,
            )
            _t8_memory_context = await recall_for_system_prompt(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                workspace_id=request.workspace_id,
                conversation_id=request.conversation_id,
                query=request.message,
                db=db,
                top_n=5,
            )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _mem_err:
            logger.debug(
                "memory_recall_for_prompt_failed",
                error=str(_mem_err)[:120],
            )

        # 2c. Compile context — parallel fetch, PII redaction, budget packing, deterministic ordering
        compiled = await compile_context(
            tenant_id=auth.tenant_id,
            workspace_id=request.workspace_id,
            user_id=auth.user_id,
            conversation_id=request.conversation_id,
            vault_file_ids=all_vault_file_ids,
            query=request.message,
            system_prompt=build_system_prompt(
                agent.spec, [], request.context,
                workflow_context=_wf_ctx,
                firm_knowledge_enabled=_t8_firm_knowledge_enabled,
                prompt_overrides=_t8_prompt_overrides,
                memory_context=_t8_memory_context,
            ),
            db=db,
            inline_files=inline_files or None,
            # Phase 5 — thread the active agent_id through so memory recall
            # biases toward same-agent memories while still surfacing
            # cross-agent tenant-wide facts.
            agent_id=getattr(agent, "agent_id", None),
        )

        # Phase 6 — surface context compilation degradations as SSE
        # banners so the user sees *why* their answer may be thinner
        # than expected (vault-RAG timeout, budget exhaustion, heavy
        # PII redaction). Each reason maps to the canonical event
        # already consumed by FE banners.
        if compiled.degraded_reason:
            from cyrenza.pipeline.events import (
                safety_warning as _safety_warning,
                token_budget_warning as _token_budget_warning,
            )
            _degraded_detail = compiled.degraded_detail or {}
            if compiled.degraded_reason == "budget_exhausted":
                _used = int(_degraded_detail.get("used_tokens", compiled.total_tokens))
                _budget = int(_degraded_detail.get("budget", compiled.token_budget) or 1)
                _pct = min(100.0, (_used / _budget) * 100.0) if _budget else 100.0
                yield _token_budget_warning(
                    stream_id,
                    used_tokens=_used,
                    budget=_budget,
                    usage_pct=_pct,
                ).to_sse()
            elif compiled.degraded_reason == "vault_rag_unavailable":
                yield _safety_warning(
                    stream_id,
                    warning_type="vault_rag_unavailable",
                    message=(
                        "Vault semantic search was unavailable for this turn; "
                        "the assistant is working from file metadata only."
                    ),
                ).to_sse()
            elif compiled.degraded_reason == "pii_redacted":
                _redact_total = int(_degraded_detail.get("count", compiled.pii_redacted_count))
                yield _safety_warning(
                    stream_id,
                    warning_type="pii_redacted",
                    message=(
                        f"{_redact_total} PII value(s) were redacted from the "
                        "context before sending to the model."
                    ),
                ).to_sse()

        # 3. Build system prompt with compiled context injected
        # Workflow house_rules (if any) are injected by build_system_prompt.
        system_prompt = build_system_prompt(
            agent.spec, [], request.context,
            workflow_context=_wf_ctx,
            firm_knowledge_enabled=_t8_firm_knowledge_enabled,
            prompt_overrides=_t8_prompt_overrides,
            memory_context=_t8_memory_context,
        )
        if compiled.system_context:
            system_prompt += "\n\n## CONTEXT\n" + compiled.system_context

        # Load conversation for persistence reference + build messages
        conv, history, last_incomplete = await load_conversation_history(
            request.conversation_id, auth.tenant_id, db
        )

        # Ensure conversation exists before agentic loop (artifacts need the FK)
        if not conv:
            conv = ConversationRow(
                id=request.conversation_id or str(uuid.uuid4()),
                tenant_id=auth.tenant_id,
                workspace_id=request.workspace_id,
                user_id=auth.user_id,
                agent_id=agent.agent_id,
                # Use the fallback generator so the initial provisional
                # title is also stripped of markdown / quotes / prefixes
                # — the user message itself may carry "**urgent**:" or
                # "Title: …" patterns that would otherwise show in the
                # sidebar until the async LLM title arrives.
                title=_generate_title_fallback(
                    request.message or "", max_len=TITLE_MAX_LEN,
                ),
            )
            db.add(conv)
            await db.flush()

        # If the last assistant message was interrupted and the user is asking
        # to continue, replace their bare message with an explicit continuation
        # prompt so the LLM knows exactly where to resume.
        effective_message = request.message
        if last_incomplete and detect_continuation_intent(request.message):
            # Extract the tail of the interrupted response for context
            last_content = ""
            if history:
                last_msg = history[-1]
                raw = last_msg.get("content", "")
                if isinstance(raw, str):
                    last_content = raw
                elif isinstance(raw, list):
                    # Content blocks -- extract text blocks
                    last_content = " ".join(
                        b.get("text", "") for b in raw
                        if isinstance(b, dict) and b.get("type") == "text"
                    )
            tail = last_content[-300:] if len(last_content) > 300 else last_content
            effective_message = (
                "Your previous response was interrupted. "
                "Here is the last portion of what you generated:\n\n"
                f'"""\n{tail}\n"""\n\n'
                "Continue your response exactly where you left off. "
                "Do not repeat any content already generated. "
                "Maintain the same format, structure, and level of detail."
            )

        messages = _build_messages(
            history, effective_message, agent.spec,
            workflow_context=_wf_ctx,
        )

        # 4. Build tool definitions
        tool_registry = get_tool_registry()
        tool_defs = tool_registry.get_anthropic_tools(
            [t["tool_id"] for t in agent.tools]
        )

        # 5. Resolve model + thinking before emitting events
        # Resolve model: request override > agent capability tier > default
        capability_tier = agent.spec.get("model", {}).get("capability_tier", "advanced")
        if request.model:
            active_model_info = get_model(request.model)
        else:
            active_model_info = resolve_model(capability_tier)

        # Resolve thinking: enabled per agent archetype, automatic depth via adaptive thinking
        agent_model_cfg = agent.spec.get("model", {})
        _thinking_enabled = request.thinking if request.thinking is not None else agent_model_cfg.get("thinking", False)
        _thinking_budget: int | None = None
        _thinking_effort: str | None = None

        if _thinking_enabled and active_model_info.supports_thinking:
            if active_model_info.supports_adaptive_thinking:
                # Adaptive thinking (Opus 4.6, Sonnet 4.6): Claude self-allocates
                # reasoning depth per round. We signal effort level, not token count.
                # The model skips thinking on trivial rounds (calculator calls) and
                # thinks deeply on complex rounds (synthesis, analysis).
                _thinking_effort = "high"
            else:
                # Fixed-budget thinking (older models): compute based on input complexity
                if request.thinking_budget:
                    _thinking_budget = request.thinking_budget
                else:
                    _thinking_budget = _compute_thinking_budget(
                        base_budget=agent_model_cfg.get("thinking_budget") or settings.default_thinking_budget,
                        context_tokens=compiled.total_tokens,
                        num_files=len(all_vault_file_ids) + len(inline_files),
                        message_tokens=_estimate_tokens(request.message),
                    )
                _thinking_budget = min(_thinking_budget, settings.max_thinking_budget)

        # Emit routing decision — frontend can show which agent and why
        from cyrenza.pipeline.events import agent_routed, routing_ambiguous
        yield agent_routed(
            stream_id,
            agent_id=route_decision.agent_id,
            agent_name=route_decision.agent_name,
            industry=route_decision.industry,
            confidence=route_decision.confidence,
            reason=route_decision.reason,
            source=route_decision.source,
            confidence_tier=getattr(route_decision, "confidence_tier", ""),
            candidates=getattr(route_decision, "candidates", None),
            routing_version=getattr(route_decision, "routing_version", ""),
        ).to_sse()

        # If the router flagged this decision as ambiguous (noisy gate +
        # no workspace default), surface a disambiguation event so the
        # frontend can offer the user a choice between the top candidates.
        # The agent_routed event above still fires with the deterministic
        # fallback pick so the stream keeps working even if the user
        # ignores the disambiguation prompt.
        if getattr(route_decision, "is_ambiguous", False):
            _candidates = getattr(route_decision, "candidates", None) or []
            yield routing_ambiguous(
                stream_id,
                candidates=_candidates[:3],
                routing_version=getattr(route_decision, "routing_version", ""),
            ).to_sse()

        # Emit message_start
        _thinking_active = _thinking_budget is not None or _thinking_effort is not None
        yield message_start(
            stream_id, message_id, agent.agent_id,
            active_model_info.model_id,
            conversation_id=conv.id,
            thinking_enabled=_thinking_active,
            request_id=request_id,
        ).to_sse()

        # Agentic loop — provider-agnostic via llm/providers.py

        block_index = 0
        total_input_tokens = 0
        total_output_tokens = 0
        total_thinking_tokens = 0
        output_tokens_delivered = 0  # Only tokens actually sent to client (for billing)
        accumulated_text = ""
        accumulated_thinking = ""
        thinking_blocks: list[str] = []  # Per-round thinking for metadata persistence
        all_tool_calls: list[dict[str, Any]] = []
        continuation_count = 0  # Tracks consecutive max_tokens continuations
        _continuations_exhausted = False  # True when max_tokens continuations ran out
        consecutive_tool_errors = 0  # Break loop after MAX_CONSECUTIVE_TOOL_ERRORS
        # Phase 5 — per-turn per-tool rolling failure window. Survives
        # a single success in between failures (unlike the legacy
        # consecutive counter, which reset on any success and therefore
        # never caught flapping tools).
        from cyrenza.pipeline.tool_circuit import ToolCircuitTracker
        _tool_circuit = ToolCircuitTracker()
        _force_break_tool_loop = False
        # Tranche 7: number of visible/thinking retries the stream has
        # already issued this turn. One retry max before we log a
        # double-violation and ship what we have.
        _thinking_visible_retries_used = 0
        import json as _json

        # Fire title generation in parallel for new conversations.
        # Runs concurrently with the stream — emitted as soon as ready.
        # Also retry if the existing title looks like a truncation fallback
        # (ends with "..." at roughly TITLE_MAX_LEN) from a prior failed attempt.
        _title_task: asyncio.Task | None = None
        _title_emitted = False
        _title_task_start: float | None = None  # monotonic clock stamp for latency telemetry
        _needs_title = (
            conv
            and (
                conv.message_count <= 2
                or (
                    conv.title
                    and conv.title.endswith("...")
                    and len(conv.title) <= TITLE_MAX_LEN + 3
                )
            )
        )
        if _needs_title:
            _title_task_start = _time.monotonic()
            # noqa: supervised — result awaited below; failure surfaces via _title_task.exception()
            _title_task = asyncio.create_task(
                _generate_title_inline(request.message, settings.anthropic_api_key)
            )

        # Timing for disconnect checks and heartbeats
        last_disconnect_check = _time.monotonic()
        last_heartbeat = _time.monotonic()
        _DISCONNECT_CHECK_INTERVAL = 0.1  # 100ms

        # Phase A3 — pre-turn intent classification. Runs ONCE before
        # the agentic loop starts. The result drives tool_choice on
        # round 1 (force a tool when required_tools is non-empty) and
        # on the final round (force create_artifact when
        # artifact_expected and no artifact has been produced yet).
        # Fails open: on classifier outage the pipeline behaves
        # exactly as before (tool_choice=None => provider auto).
        try:
            from cyrenza.pipeline.intent_classifier import classify_intent
            _intent = await classify_intent(
                user_message=request.message or "",
                available_tools=[t.get("tool_id") for t in agent.tools if t.get("tool_id")],
            )
            logger.info(
                "intent_classified",
                intent=_intent.intent,
                required_tools=_intent.required_tools,
                artifact_expected=_intent.artifact_expected,
                confidence=_intent.confidence,
                source=_intent.source,
            )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _intent_err:
            logger.debug(
                "intent_classifier_exception",
                error=str(_intent_err)[:200],
            )
            from cyrenza.pipeline.intent_classifier import IntentClassification
            _intent = IntentClassification()

        # T12.P1 — turn-level tool-result log. Populated after every
        # tool execution with a COMPACT projection (url_hash, title,
        # snippet, published_at, domain, trust_tier — ~400 bytes per
        # row). Downstream tools in later rounds read this dict to
        # enrich their output; create_artifact joins it to populate
        # ArtifactProvenanceRow.provenance_detail with titles + URLs
        # so the rendered Sources appendix can show
        # "reuters.com — Fed Holds Rates Steady (2026-04-18)"
        # instead of just "reuters.com (accessed 2026-04-18)".
        # Closes D3.
        #
        # Shape: ``{tool_name: [compact_dict, ...]}``. Lives for the
        # lifetime of the turn — spans all MAX_TOOL_ROUNDS rounds.
        _turn_tool_results: dict[str, list[dict[str, Any]]] = {}

        # Phase 1 — per-turn streaming citation buffer. Parses every
        # [PROV:...] / [WEB:...] / [FACT:...] marker out of the
        # assistant's visible text as the stream arrives, replaces each
        # with an ordinal superscript ([^N] / [^WN] / [^FN]), and
        # accumulates a deduped list of citations for message_delta +
        # persistence. Dedup key is (kind, marker_id) so the 12-char
        # SHA256 prefix can safely collide across kinds. Lives the
        # whole turn — citations persist across multi-round tool use.
        citation_buffer = StreamCitationBuffer()

        for _round in range(MAX_TOOL_ROUNDS):
            round_text = ""
            round_thinking = ""
            round_thinking_signature = ""
            round_tool_calls: list[dict[str, Any]] = []
            stop_reason = StopReason.END_TURN
            _llm_temp = agent.spec.get("model", {}).get("temperature", 0.2)
            _llm_max = agent.spec.get("model", {}).get("max_tokens", settings.anthropic_max_tokens)

            # Per-round thinking strategy:
            #
            # ADAPTIVE (4.6 models): effort is consistent across rounds. The model
            # itself decides to skip thinking on trivial rounds (calculator) and
            # think deeply on complex rounds (synthesis). Consistent effort also
            # preserves Anthropic prompt caching across rounds.
            #
            # FIXED BUDGET (older models): scale down on subsequent rounds.
            # Round 0 gets full budget (planning). Later rounds get 25% with a
            # 2K floor — enough for analyzing tool results but not $6 per request.
            _round_thinking_budget = _thinking_budget
            _round_thinking_effort = _thinking_effort
            if _thinking_budget and _round > 0:
                _round_thinking_budget = max(_thinking_budget // 4, 2048)

            # --- Context management: estimate budget, compact if needed ---
            _est_input = _estimate_messages_tokens(messages, system_prompt)
            _ctx_ratio = _est_input / active_model_info.context_window if active_model_info.context_window else 0
            if _ctx_ratio > COMPACTION_THRESHOLD:
                _compact_old_tool_results(messages)
                _est_after = _estimate_messages_tokens(messages, system_prompt)
                logger.info("context_compacted", round=_round,
                            before_pct=f"{_ctx_ratio:.0%}",
                            before_tokens=_est_input,
                            after_tokens=_est_after)
                _est_input = _est_after
            if _est_input > active_model_info.context_window * 0.95:
                logger.warning("context_near_limit",
                               estimated_tokens=_est_input,
                               context_window=active_model_info.context_window,
                               round=_round)
                # Attempt to switch to a long-context model if available
                try:
                    from cyrenza.llm.registry import LONG_CONTEXT_MODEL, get_model
                    if active_model_info.model_id != LONG_CONTEXT_MODEL:
                        lc_model = get_model(LONG_CONTEXT_MODEL)
                        if lc_model and _est_input < lc_model.context_window * 0.85:
                            logger.info("switching_to_long_context_model",
                                        from_model=active_model_info.model_id,
                                        to_model=lc_model.model_id,
                                        est_tokens=_est_input,
                                        new_window=lc_model.context_window)
                            active_model_info = lc_model
                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                except Exception:
                    pass  # Registry may not define LONG_CONTEXT_MODEL

            # Phase A3 — compute tool_choice for this round from the
            # pre-turn intent. Only round 0 force-requires a tool; on
            # subsequent rounds the model handles follow-up reasoning
            # on the results it just got back, which should be free-form.
            _round_tool_choice = None
            if _round == 0 and tool_defs and _intent.has_required_tools:
                _round_tool_choice = "any"
                try:
                    from cyrenza.observability.metrics import (
                        record_tool_choice_forced,
                    )
                    record_tool_choice_forced(reason="required_tools")
                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                except Exception:
                    pass

            # Stream with automatic retry + provider fallback
            event_iter, active_model_info, active_provider = await stream_with_fallback(
                model=active_model_info,
                system_prompt=system_prompt,
                messages=messages,
                tools=tool_defs,
                temperature=_llm_temp,
                max_tokens=_llm_max,
                thinking_budget=_round_thinking_budget,
                thinking_effort=_round_thinking_effort,
                tool_choice=_round_tool_choice,
            )

            current_tool_id: str | None = None
            current_tool_name: str | None = None
            current_tool_input: str = ""

            # Direct iteration — no queue, no background task, no 1s polling
            try:
              async with asyncio.timeout(settings.streaming_timeout_seconds):
                async for event in event_iter:
                    now = _time.monotonic()

                    # Periodic disconnect check (~every 100ms wall time)
                    if http_request and (now - last_disconnect_check) >= _DISCONNECT_CHECK_INTERVAL:
                        last_disconnect_check = now
                        if await http_request.is_disconnected():
                            logger.info("client_disconnected", stream_id=stream_id,
                                        round=_round, accumulated_text_len=len(accumulated_text))
                            # Flush any pending marker-tail so partial
                            # content that just finished citing doesn't
                            # drop its last [^N]. The client already
                            # disconnected — these events are fire-and-
                            # forget but the accumulated_text we persist
                            # still needs the cleaned tail.
                            _d_tail, _d_cits = citation_buffer.flush()
                            if _d_tail:
                                round_text += _d_tail
                            _d_citations = citation_buffer.citations_as_dicts()
                            # Emit cleanup events so the frontend can finalize
                            # the message instead of being left in a broken
                            # streaming state. Persist partial content if any.
                            _in = total_input_tokens
                            _out = total_output_tokens
                            yield message_delta(
                                stream_id, StopReason.END_TURN,
                                input_tokens=_in, output_tokens=_out,
                                citations=_d_citations or None,
                            ).to_sse()
                            yield message_stop(stream_id).to_sse()
                            _stream_completed = True
                            _partial = accumulated_text + round_text
                            if _partial and conv:
                                try:
                                    await _persist(
                                        db=db, auth=auth, request=request,
                                        agent=agent, conv=conv,
                                        message_id=message_id,
                                        user_message=request.message,
                                        assistant_text=_partial,
                                        tool_calls=all_tool_calls,
                                        input_tokens=_in, output_tokens=_out,
                                        model_id=active_model_info.model_id,
                                        thinking_content=accumulated_thinking or None,
                                        thinking_tokens=total_thinking_tokens,
                                        inline_citations=_d_citations or None,
                                        stop_reason="disconnect",
                                        redactions=compiled.redaction_report or None,
                                    )
                                    await db.commit()
                                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                                except Exception:
                                    await db.rollback()
                            return

                    # Inline heartbeat
                    if (now - last_heartbeat) >= settings.sse_heartbeat_interval:
                        yield ping(stream_id).to_sse()
                        last_heartbeat = now

                    # Emit title as soon as the background task completes.
                    # Use commit() (not flush()) so the title is durably persisted
                    # even if the client disconnects before the stream's final
                    # commit runs — otherwise the write is rolled back on cancel.
                    if _title_task and not _title_emitted and _title_task.done():
                        try:
                            title = _title_task.result()
                            if title and conv:
                                conv.title = title
                                from cyrenza.pipeline.events import conversation_title_event
                                yield conversation_title_event(stream_id, conv.id, title).to_sse()
                                _title_emitted = True
                                await db.commit()
                                logger.info(
                                    "title_persisted",
                                    conversation_id=conv.id,
                                    title_source="llm",
                                    emission_point="midstream",
                                    latency_ms=(
                                        round((_time.monotonic() - _title_task_start) * 1000, 1)
                                        if _title_task_start else None
                                    ),
                                    title_length=len(title),
                                )
                            elif conv:
                                _fallback = _generate_title_fallback(request.message)
                                conv.title = _fallback
                                from cyrenza.pipeline.events import conversation_title_event
                                yield conversation_title_event(stream_id, conv.id, _fallback).to_sse()
                                _title_emitted = True
                                await db.commit()
                                logger.info(
                                    "title_persisted",
                                    conversation_id=conv.id,
                                    title_source="llm_none_fallback",
                                    emission_point="midstream",
                                    latency_ms=(
                                        round((_time.monotonic() - _title_task_start) * 1000, 1)
                                        if _title_task_start else None
                                    ),
                                    title_length=len(_fallback),
                                )
                        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                        except Exception as _te:
                            logger.debug("title_emit_failed_midstream", error=str(_te))

                    # Process unified provider events
                    if isinstance(event, BlockStart):
                        if event.block_type == "thinking":
                            yield content_block_start(stream_id, block_index, ContentBlockType.THINKING).to_sse()
                        elif event.block_type == "text":
                            yield content_block_start(stream_id, block_index, ContentBlockType.TEXT).to_sse()
                        elif event.block_type == "tool_use":
                            # Phase 5 — overlap guard. If a prior tool_use
                            # block is still open when a new one starts,
                            # the provider either double-emitted or the
                            # prior BlockStop was dropped. Rather than
                            # silently overwriting ``current_tool_id``
                            # (which used to leak the prior block's
                            # accumulated JSON into the new call), close
                            # the prior block cleanly, flush whatever
                            # JSON we have so the agentic loop sees a
                            # structurally valid call, and record the
                            # anomaly for alerting.
                            if current_tool_id and current_tool_name:
                                try:
                                    _prior_input = (
                                        _json.loads(current_tool_input)
                                        if current_tool_input else {}
                                    )
                                except _json.JSONDecodeError:
                                    _prior_input = {}
                                round_tool_calls.append({
                                    "id": current_tool_id,
                                    "name": current_tool_name,
                                    "input": _prior_input,
                                })
                                yield content_block_stop(
                                    stream_id, block_index,
                                    metadata={
                                        "tool_name": current_tool_name,
                                        "synthetic_close": True,
                                    },
                                ).to_sse()
                                block_index += 1
                                logger.warning(
                                    "tool_block_overlap",
                                    prior_tool=current_tool_name,
                                    new_tool=event.tool_name,
                                )
                                try:
                                    _metrics.record_provider_stream_anomaly(
                                        kind="tool_overlap",
                                    )
                                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                                except Exception:
                                    pass
                            current_tool_id = event.block_id
                            current_tool_name = event.tool_name
                            current_tool_input = ""
                            yield content_block_start(
                                stream_id, block_index, ContentBlockType.TOOL_USE,
                                id=event.block_id, name=event.tool_name,
                            ).to_sse()

                    elif isinstance(event, BlockDelta):
                        if event.delta_type == "thinking_delta":
                            round_thinking += event.thinking
                            yield content_block_delta(stream_id, block_index, "thinking_delta", thinking=event.thinking).to_sse()
                        elif event.delta_type == "signature_delta":
                            round_thinking_signature += event.signature
                        elif event.delta_type == "text_delta":
                            if first_token_time is None:
                                first_token_time = _time.monotonic()
                            # Phase 1 — feed the raw text to the citation
                            # buffer. Returns clean text (markers replaced
                            # with [^N]/[^WN]/[^FN]) plus any citations
                            # seen for the first time in this chunk. The
                            # buffer may hold a trailing fragment if it
                            # looks like an in-progress marker; in that
                            # case clean_text is shorter than event.text
                            # and the remainder flows on the next chunk.
                            clean_text, new_citations = citation_buffer.feed(event.text)
                            if clean_text:
                                round_text += clean_text
                                output_tokens_delivered += _estimate_tokens(clean_text)
                                yield content_block_delta(stream_id, block_index, "text_delta", text=clean_text).to_sse()
                            for _cit in new_citations:
                                yield content_block_delta(
                                    stream_id, block_index, "citation_delta",
                                    citation=_cit.as_dict(),
                                ).to_sse()
                                try:
                                    _metrics.record_stream_citation_emitted(kind=_cit.kind)
                                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                                except Exception:
                                    pass
                        elif event.delta_type == "input_json_delta":
                            current_tool_input += event.partial_json
                            yield content_block_delta(stream_id, block_index, "input_json_delta", partial_json=event.partial_json).to_sse()

                    elif isinstance(event, BlockStop):
                        if current_tool_id and current_tool_name:
                            _parse_error: str | None = None
                            try:
                                tool_input = _json.loads(current_tool_input) if current_tool_input else {}
                            except _json.JSONDecodeError as _je:
                                # Phase 8 — don't silently run the tool
                                # with empty args. Flag the call so the
                                # executor injects a synthetic error
                                # tool_result and the model gets a
                                # targeted retry hint.
                                tool_input = {}
                                _parse_error = (
                                    f"Tool arguments failed to parse as "
                                    f"JSON: {_je.msg}. Retry the call "
                                    f"with valid JSON."
                                )
                                try:
                                    from cyrenza.observability.metrics import (
                                        record_tool_json_parse_failed,
                                    )
                                    record_tool_json_parse_failed(tool_name=current_tool_name)
                                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                                except Exception:
                                    pass
                            _call_entry = {
                                "id": current_tool_id,
                                "name": current_tool_name,
                                "input": tool_input,
                            }
                            if _parse_error:
                                _call_entry["_parse_error"] = _parse_error
                            round_tool_calls.append(_call_entry)
                            current_tool_id = None
                            current_tool_name = None
                            current_tool_input = ""
                        yield content_block_stop(stream_id, block_index).to_sse()
                        block_index += 1

                    elif isinstance(event, MessageEnd):
                        total_input_tokens += event.input_tokens
                        total_output_tokens += event.output_tokens
                        round_token_counts.append({"round": _round, "input": event.input_tokens, "output": event.output_tokens, "model_id": active_model_info.model_id})
                        if event.stop_reason == "tool_use":
                            stop_reason = StopReason.TOOL_USE
                        elif event.stop_reason == "max_tokens":
                            stop_reason = StopReason.MAX_TOKENS

                        # Flush any in-progress tool block cut off by max_tokens
                        if current_tool_id and current_tool_name:
                            _parse_error_mt: str | None = None
                            try:
                                tool_input = _json.loads(current_tool_input) if current_tool_input else {}
                            except _json.JSONDecodeError as _je_mt:
                                logger.warning("truncated_tool_json", tool=current_tool_name,
                                               input_len=len(current_tool_input))
                                tool_input = {}
                                _parse_error_mt = (
                                    "Tool arguments were truncated by "
                                    "max_tokens before valid JSON could "
                                    f"be assembled ({_je_mt.msg}). Retry "
                                    "with a shorter argument payload."
                                )
                                try:
                                    from cyrenza.observability.metrics import (
                                        record_tool_json_parse_failed,
                                    )
                                    record_tool_json_parse_failed(tool_name=current_tool_name)
                                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                                except Exception:
                                    pass
                            _call_entry_mt = {
                                "id": current_tool_id,
                                "name": current_tool_name,
                                "input": tool_input,
                            }
                            if _parse_error_mt:
                                _call_entry_mt["_parse_error"] = _parse_error_mt
                            round_tool_calls.append(_call_entry_mt)
                            current_tool_id = None
                            current_tool_name = None
                            current_tool_input = ""
                            yield content_block_stop(stream_id, block_index).to_sse()
                            block_index += 1

            except (ProviderError, Exception) as stream_err:
                # Close any open content block before emitting error
                if round_text or round_thinking:
                    yield content_block_stop(stream_id, block_index).to_sse()
                    block_index += 1
                _has_partial = bool(accumulated_text or round_text)
                _err_code = stream_err.code if isinstance(stream_err, ProviderError) else "provider_interrupted"
                yield error_event(
                    stream_id,
                    "The AI provider connection was interrupted. Your partial response has been saved.",
                    _err_code,
                    recoverable=True,
                    partial_content=_has_partial,
                ).to_sse()
                logger.warning("provider_interrupted_mid_stream", error=str(stream_err), stream_id=stream_id)
                # Capture partial round content before breaking. Apply
                # the continuation join even on the interrupted path —
                # a provider drop mid-continuation can still leave
                # duplicated text from the previous round.
                if continuation_count > 0 or _thinking_visible_retries_used > 0:
                    accumulated_text, _trim = _join_continuation(
                        accumulated_text, round_text,
                    )
                    if _trim:
                        logger.info(
                            "continuation_join_trim_interrupt",
                            **_trim,
                        )
                        try:
                            from cyrenza.observability.metrics import (
                                record_continuation_join_trim,
                            )
                            record_continuation_join_trim(
                                agent_id=getattr(agent, "agent_id", "unknown"),
                                preamble_chars=int(_trim.get("preamble_chars", 0)),
                                overlap_chars=int(_trim.get("overlap_chars", 0)),
                            )
                        # rationale: metric tick best-effort; never block stream finalisation
                        except Exception:
                            pass
                else:
                    accumulated_text += round_text
                if round_thinking:
                    accumulated_thinking += round_thinking
                    thinking_blocks.append(round_thinking)
                    total_thinking_tokens += _estimate_tokens(round_thinking)
                break

            # Continuation rounds (max_tokens or T7 thinking-visible
            # retry) sometimes re-emit the last sentence of the prior
            # round, or open with "Sure, continuing where I left off…".
            # Strip both before persisting. Tool-call multi-rounds use
            # plain concat — the model's NEW analysis after a tool
            # result is genuinely new text.
            if continuation_count > 0 or _thinking_visible_retries_used > 0:
                accumulated_text, _trim = _join_continuation(
                    accumulated_text, round_text,
                )
                if _trim:
                    logger.info("continuation_join_trim", **_trim)
                    try:
                        from cyrenza.observability.metrics import (
                            record_continuation_join_trim,
                        )
                        record_continuation_join_trim(
                            agent_id=getattr(agent, "agent_id", "unknown"),
                            preamble_chars=int(_trim.get("preamble_chars", 0)),
                            overlap_chars=int(_trim.get("overlap_chars", 0)),
                        )
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception:
                        pass
            else:
                accumulated_text += round_text
            if round_thinking:
                accumulated_thinking += round_thinking
                thinking_blocks.append(round_thinking)
                total_thinking_tokens += _estimate_tokens(round_thinking)

            # Token budget check — use max single-round input (not sum, since each
            # round re-sends the full context) plus cumulative output tokens.
            max_round_input = max((r["input"] for r in round_token_counts), default=0)
            effective_tokens = max_round_input + total_output_tokens
            if effective_tokens > settings.max_tokens_per_request:
                logger.warning("token_budget_exceeded",
                               effective=effective_tokens,
                               max_round_input=max_round_input,
                               total_output=total_output_tokens,
                               budget=settings.max_tokens_per_request)
                yield error_event(
                    stream_id, "Token budget exceeded for this request", "budget_exceeded",
                    recoverable=True, partial_content=bool(accumulated_text),
                ).to_sse()
                # Don't break yet — fall through to message_delta/message_stop/persist
                break

            # Decide whether to continue the agentic loop
            if not round_tool_calls:
                # MAX_TOKENS with partial text: model was cut off mid-response.
                # Append what we have and ask the model to continue — up to
                # MAX_CONTINUATIONS times to prevent infinite loops.
                if (stop_reason == StopReason.MAX_TOKENS
                        and round_text
                        and continuation_count < MAX_CONTINUATIONS):
                    continuation_count += 1
                    logger.info("max_tokens_continuation",
                                round=_round,
                                continuation=continuation_count,
                                text_len=len(round_text))
                    # Append partial assistant message so model has context
                    cont_content: list[dict[str, Any]] = []
                    if round_thinking:
                        _tb: dict[str, Any] = {
                            "type": "thinking", "thinking": round_thinking,
                        }
                        if round_thinking_signature:
                            _tb["signature"] = round_thinking_signature
                        cont_content.append(_tb)
                    cont_content.append({"type": "text", "text": round_text})
                    messages.append({"role": "assistant", "content": cont_content})
                    messages.append({
                        "role": "user",
                        "content": (
                            "Continue your response exactly where you left off. "
                            "Do not repeat what you already said."
                        ),
                    })
                    continue  # Next iteration of the agentic loop

                # Exhausted continuations — output is truncated but we can't
                # keep looping. Emit a warning so the frontend knows.
                if stop_reason == StopReason.MAX_TOKENS and round_text:
                    _continuations_exhausted = True
                    logger.warning(
                        "max_tokens_continuations_exhausted",
                        round=_round,
                        continuation_count=continuation_count,
                        max_continuations=MAX_CONTINUATIONS,
                        accumulated_text_len=len(accumulated_text),
                    )
                    from cyrenza.pipeline.events import token_budget_warning
                    yield token_budget_warning(
                        stream_id,
                        usage_pct=100,
                        message="Response reached maximum output length. Some content may be truncated.",
                    ).to_sse()

                # Silent truncation: max_tokens with zero visible output.
                # Thinking consumed the entire budget — emit a warning so
                # the user knows the model processed but couldn't produce text.
                if stop_reason == StopReason.MAX_TOKENS and not round_text:
                    yield error_event(
                        stream_id,
                        "The model used its full output budget on reasoning "
                        "and could not produce a visible response. "
                        "Try simplifying the request or disabling extended thinking.",
                        "thinking_budget_exhausted",
                        recoverable=True,
                        partial_content=bool(accumulated_text),
                    ).to_sse()
                    logger.warning(
                        "stream_ended_no_output",
                        round=_round,
                        thinking_tokens=_estimate_tokens(round_thinking) if round_thinking else 0,
                        accumulated_text_len=len(accumulated_text),
                    )

                # Tranche 7 hard gate: visible > thinking contract.
                # If we've produced a final visible output that is <=
                # thinking tokens, inject a remediation user message
                # and loop once more. The remediation tells the model
                # exactly what's wrong; we accept whatever comes back.
                # Max one retry — a degenerate model will happily
                # violate twice, and we'd rather ship once than loop.
                if (
                    _thinking_active
                    and total_thinking_tokens > 0
                    and output_tokens_delivered <= total_thinking_tokens
                    and _thinking_visible_retries_used < MAX_THINKING_VISIBLE_RETRIES
                    and round_text  # nothing to work with otherwise
                ):
                    _thinking_visible_retries_used += 1
                    logger.warning(
                        "thinking_visible_contract_retry",
                        agent_id=agent.agent_id,
                        retry_num=_thinking_visible_retries_used,
                        thinking_tokens=total_thinking_tokens,
                        visible_tokens=output_tokens_delivered,
                    )
                    try:
                        _metrics.record_thinking_visible_retry(
                            agent_id=agent.agent_id,
                        )
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception:
                        pass
                    # Append the just-finished assistant turn and the
                    # remediation user message, then continue the loop.
                    _retry_assistant: list[dict[str, Any]] = []
                    if round_thinking:
                        _rt_tb: dict[str, Any] = {
                            "type": "thinking", "thinking": round_thinking,
                        }
                        if round_thinking_signature:
                            _rt_tb["signature"] = round_thinking_signature
                        _retry_assistant.append(_rt_tb)
                    if round_text:
                        _retry_assistant.append(
                            {"type": "text", "text": round_text}
                        )
                    messages.append({
                        "role": "assistant", "content": _retry_assistant,
                    })
                    messages.append({
                        "role": "user",
                        "content": _THINKING_VISIBLE_REMEDIATION,
                    })
                    continue  # Loop for the retry turn.
                break

            # Tools were called — execute them regardless of stop_reason
            # (covers TOOL_USE, MAX_TOKENS mid-tool-call, and provider bugs
            #  where stop_reason is END_TURN despite tool calls)
            if stop_reason == StopReason.MAX_TOKENS:
                logger.info("max_tokens_with_pending_tools", round=_round,
                            tools=[tc["name"] for tc in round_tool_calls])

            # Execute tool calls and feed results back
            all_tool_calls.extend(round_tool_calls)
            continuation_count = 0  # Reset — tool calls indicate real forward progress

            # Build assistant message with thinking + text + tool_use blocks
            # Anthropic requires thinking blocks with signature in conversation
            # history — without the signature, the API rejects the request (400).
            assistant_content: list[dict[str, Any]] = []
            if round_thinking:
                thinking_block: dict[str, Any] = {"type": "thinking", "thinking": round_thinking}
                if round_thinking_signature:
                    thinking_block["signature"] = round_thinking_signature
                assistant_content.append(thinking_block)
            if round_text:
                assistant_content.append({"type": "text", "text": round_text})
            for tc in round_tool_calls:
                assistant_content.append({
                    "type": "tool_use",
                    "id": tc["id"],
                    "name": tc["name"],
                    "input": tc["input"],
                })
            messages.append({"role": "assistant", "content": assistant_content})

            # Execute tools and build tool_result message
            tool_results: list[dict[str, Any]] = []
            # Tranche 6 Phase C: track whether we've already injected a
            # routing nudge this turn so we don't spam the agent with
            # the same notice on every subsequent vault_fetch_file call.
            _routing_nudge_already_injected = False
            for tc in round_tool_calls:
                # Heartbeat before potentially long tool execution
                now = _time.monotonic()
                if (now - last_heartbeat) >= settings.sse_heartbeat_interval:
                    yield ping(stream_id).to_sse()
                    last_heartbeat = now

                # Phase 8 — malformed tool_use JSON caught at BlockStop /
                # MessageEnd (see stream.py ~1180 / ~1210) is tagged with
                # `_parse_error`. Short-circuit here: skip both the
                # loop-detection guard and the registry invocation; synth
                # a tool_result with the guidance so the model can retry
                # with valid JSON instead of us silently running the tool
                # on empty args.
                if tc.get("_parse_error"):
                    _pe = tc["_parse_error"]
                    from cyrenza.pipeline.events import (
                        tool_executing_event as _tool_executing_event_pe,
                    )
                    yield _tool_executing_event_pe(
                        stream_id=stream_id,
                        tool_use_id=tc["id"],
                        tool_name=tc["name"],
                        input_args=tc["input"],
                    ).to_sse()
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tc["id"],
                        "content": f"Error (tool_input_parse_error): {_pe}",
                        "is_error": True,
                    })
                    yield content_block_stop(stream_id, block_index - 1, metadata={
                        "tool_name": tc["name"],
                        "success": False,
                        "execution_time_ms": 0.0,
                        "error_code": "tool_input_parse_error",
                    }).to_sse()
                    continue

                # Tranche 6 Phase C: loop-detection guard.
                # `all_tool_calls` already carries every prior call
                # this turn (line 552). Combine with the in-progress
                # round_tool_calls up to (but not including) this one
                # so we catch same-round loops too.
                from cyrenza.pipeline.tool_routing import (
                    detect_loop_pattern, should_refuse_loop,
                )
                _calls_so_far = (
                    list(all_tool_calls)
                    + [rtc for rtc in round_tool_calls if rtc["id"] != tc["id"]]
                )
                _routing = detect_loop_pattern(
                    tool_calls=_calls_so_far, tool_name_of_next_call=tc["name"],
                )
                if _routing.should_refuse:
                    try:
                        from cyrenza.observability.metrics import (
                            record_batch_routing_redirected,
                        )
                        record_batch_routing_redirected(
                            from_tool=tc["name"], to_tool="batch_process",
                            agent_id=getattr(agent, "agent_id", None),
                        )
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception:
                        pass
                    # Hard ceiling: return an error in-line and DON'T
                    # invoke the tool. The model sees the error in the
                    # tool_result and pivots next round.
                    result = type("ToolResult", (), {
                        "is_error": True,
                        "error_message": _routing.error_message,
                        "error_code": "routing_loop_ceiling",
                        "data": {},
                        "execution_time_ms": 0.0,
                        "to_content_string": lambda self: (
                            f"Error (routing_loop_ceiling): {_routing.error_message}"
                        ),
                    })()
                    logger.warning(
                        "tool_loop_hard_refuse",
                        tool_name=tc["name"],
                        prior_count=_routing.call_count,
                        agent_id=getattr(agent, "agent_id", None),
                    )
                    # Audit the refusal for observability.
                    try:
                        from cyrenza.tools.tool_audit import (
                            OUTCOME_REDIRECTED, record_invocation,
                        )
                        await record_invocation(
                            ctx=type("_Ctx", (), {
                                "tenant_id": auth.tenant_id,
                                "user_id": auth.user_id,
                                "conversation_id": conv.id if conv else None,
                                "message_id": message_id,
                                "agent_id": getattr(agent, "agent_id", None),
                            })(),
                            tool_name=tc["name"],
                            input_summary={
                                "prior_calls": _routing.call_count,
                                "refusal_reason": "loop_hard_ceiling",
                            },
                            duration_ms=0,
                            outcome=OUTCOME_REDIRECTED,
                            error=_routing.error_message,
                        )
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception:
                        pass
                    # Emit the result and skip the normal execute path.
                    from cyrenza.pipeline.events import tool_executing_event as _tool_executing_event
                    yield _tool_executing_event(
                        stream_id=stream_id,
                        tool_use_id=tc["id"],
                        tool_name=tc["name"],
                        input_args=tc["input"],
                    ).to_sse()
                    _result_is_error = True
                    result_str = _routing.error_message
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tc["id"],
                        "content": result_str,
                        "is_error": True,
                    })
                    # Emit content_block_stop to close the tool block.
                    yield content_block_stop(stream_id, block_index - 1, metadata={
                        "tool_name": tc["name"],
                        "success": False,
                        "execution_time_ms": 0.0,
                    }).to_sse()
                    continue

                if _routing.should_warn and not _routing_nudge_already_injected:
                    # Soft nudge: we inject the notice into ``messages``
                    # as a system-shaped prefix to the next user message.
                    # The agent sees it next round.
                    _routing_nudge_already_injected = True
                    logger.info(
                        "tool_loop_nudge_injected",
                        tool_name=tc["name"],
                        prior_count=_routing.call_count,
                        agent_id=getattr(agent, "agent_id", None),
                    )
                    try:
                        from cyrenza.observability.metrics import (
                            record_batch_routing_redirected,
                        )
                        record_batch_routing_redirected(
                            from_tool=tc["name"], to_tool="batch_process_nudge",
                            agent_id=getattr(agent, "agent_id", None),
                        )
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception:
                        pass
                    # Append as an extra system-style user-turn suffix.
                    # Messages is appended after this loop (line 1123),
                    # so we stash on a local and splice after.
                    _pending_routing_nudge = _routing.nudge_message

                # Emit tool_executing immediately before the actual tool call.
                # The earlier content_block_start(tool_use) fired when the LLM
                # first declared the block; that can precede real execution by
                # seconds while input_json_delta chunks accumulate. Frontends
                # use this event to show an accurate "running" spinner and to
                # attribute wall-clock time to the correct tool.
                from cyrenza.pipeline.events import tool_executing_event as _tool_executing_event
                yield _tool_executing_event(
                    stream_id=stream_id,
                    tool_use_id=tc["id"],
                    tool_name=tc["name"],
                    input_args=tc["input"],
                ).to_sse()

                # Phase 5 — per-tool rolling-window circuit. If this
                # tool has already failed ``window_size`` times within
                # ``window_seconds`` this turn, short-circuit to an
                # error ToolResult instead of executing again. This
                # replaces the old ``consecutive_tool_errors`` gate
                # that reset on any success (and therefore missed
                # flapping-tool patterns like "fail, fail, succeed on
                # unrelated tool, fail again").
                if _tool_circuit.is_open(tc["name"]):
                    try:
                        _metrics.record_tool_circuit_open(tool_name=tc["name"])
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception:
                        pass
                    logger.warning(
                        "tool_circuit_open_short_circuit",
                        tool_name=tc["name"],
                        agent_id=getattr(agent, "agent_id", None),
                    )
                    _circuit_error_msg = (
                        f"Tool '{tc['name']}' has failed repeatedly this "
                        "turn. Skipping further invocations — retry in a "
                        "later turn or use an alternate tool."
                    )
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tc["id"],
                        "content": _circuit_error_msg,
                        "is_error": True,
                    })
                    tc["result_content"] = _circuit_error_msg
                    tc["result_is_error"] = True
                    tc["execution_time_ms"] = 0.0
                    yield content_block_stop(
                        stream_id, block_index - 1,
                        metadata={
                            "tool_name": tc["name"],
                            "success": False,
                            "circuit_open": True,
                        },
                    ).to_sse()
                    continue

                # PR3.D2 — span lifetime is bracketed by try/finally below
                # so cancellation, tool exceptions, and the happy path all
                # close the span. Mirrors the LLM-span pattern in
                # llm/providers.py where _llm_span.end() runs in finally.
                _tool_span = _tracer.start_span(f"tool:{tc['name']}", attributes={"tool.name": tc["name"]}) if _tracer else None
                _tool_span_closed = False

                # Phase 7 — per-invocation progress channel. Bounded
                # maxsize=16 (drop-oldest on overflow in emit_progress)
                # keeps memory bounded even if the tool goes chatty and
                # the SSE drain falls behind. A sibling drain task pulls
                # events and buffers them on a local list; the main
                # coroutine yields them after the tool returns so we
                # don't interleave SSE writes with the registry.execute
                # call's own await points.
                _progress_q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)
                _progress_events: list[dict[str, Any]] = []
                _drain_stop = asyncio.Event()

                async def _drain_progress() -> None:
                    while not _drain_stop.is_set() or not _progress_q.empty():
                        try:
                            ev = await asyncio.wait_for(
                                _progress_q.get(), timeout=0.1,
                            )
                        except asyncio.TimeoutError:
                            continue
                        _progress_events.append(ev)

                # noqa: supervised — _drain_task is awaited via cancel/wait_for in the finally block
                _drain_task = asyncio.create_task(_drain_progress())

                try:
                    result = await tool_registry.execute(
                        tool_id=tc["name"],
                        args=tc["input"],
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        workspace_id=request.workspace_id,
                        db=db,
                        redis=redis,
                        conversation_id=conv.id if conv else None,
                        message_id=message_id,
                        accumulated_text=accumulated_text,
                        agent_prompt=system_prompt,
                        agent_name=agent.name,
                        # T11.P3 — industry routing needs the agent's
                        # industry slug on ToolContext. Was missing from
                        # HEAD; added alongside T12.P1 so the
                        # industry-default backend map (finance → SEC
                        # EDGAR, legal → regulatory, etc.) actually
                        # fires in production instead of always falling
                        # back to general.
                        agent_industry=getattr(agent, "industry", "") or "",
                        workflow_template_id=(
                            _wf_ctx.output_template_id if _wf_ctx else None
                        ),
                        # T12.P1 — let the tool see prior tool results
                        # from this turn. create_artifact reads this to
                        # enrich provenance_detail with web_search
                        # metadata by url_hash.
                        tool_results_this_turn=_turn_tool_results,
                        progress_queue=_progress_q,
                        tool_use_id=tc["id"],
                    )
                except BaseException:
                    # PR3.D2 — close the OTel span on the exception
                    # path before propagating. The happy-path close
                    # below also runs through the same _tool_span_closed
                    # idempotency guard, so the span ends exactly once
                    # regardless of which path we took.
                    if _tool_span and not _tool_span_closed:
                        try:
                            _tool_span.set_attribute("tool.success", False)
                            _tool_span.set_attribute("tool.error", "exception_or_cancel")
                        except Exception:
                            pass
                        try:
                            _tool_span.end()
                        # rationale: span end best-effort; never escalate observability failures
                        except Exception:
                            pass
                        _tool_span_closed = True
                    raise
                finally:
                    _drain_stop.set()
                    try:
                        await asyncio.wait_for(_drain_task, timeout=0.5)
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception:
                        _drain_task.cancel()

                # Emit any buffered progress events as proper SSE
                # *after* the tool returns. Doing it this way keeps the
                # stream_id/tool_use_id correlation stable and avoids
                # awaiting the queue inside the yield loop above, which
                # would require turning the tool call into a task —
                # orders of magnitude more churn for no user benefit
                # since progress is a hint, not a contract.
                if _progress_events:
                    from cyrenza.pipeline.events import (
                        tool_progress_event as _tool_progress_event,
                    )
                    for _pev in _progress_events:
                        yield _tool_progress_event(
                            stream_id=stream_id,
                            tool_use_id=_pev.get("tool_use_id", tc["id"]),
                            tool_name=_pev.get("tool_name", tc["name"]),
                            phase=_pev.get("phase", "working"),
                            percent=_pev.get("percent"),
                            message=_pev.get("message"),
                        ).to_sse()
                if _tool_span and not _tool_span_closed:
                    try:
                        _tool_span.set_attribute("tool.success", not result.is_error)
                        _tool_span.set_attribute("tool.duration_ms", result.execution_time_ms)
                    # rationale: span attribute set best-effort; span must still close in finally
                    except Exception:
                        pass
                    finally:
                        try:
                            _tool_span.end()
                        # rationale: span end best-effort; never escalate observability failures
                        except Exception:
                            pass
                        _tool_span_closed = True
                # Truncate for LLM context — full result already sent to
                # frontend via tool_result_event SSE above.
                result_str = _truncate_tool_result(result.to_content_string())
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tc["id"],
                    "content": result_str,
                    "is_error": result.is_error,
                })

                # T12.P1 — stash a COMPACT projection of the result
                # on the turn-level log so downstream tools (e.g.
                # create_artifact) can join against it by url_hash.
                # Only web_search / web_fetch_url are projected
                # today; _compact_tool_result_for_turn_log is the
                # registry for future tools that want to feed the
                # join surface.
                if not result.is_error:
                    try:
                        _compact = _compact_tool_result_for_turn_log(
                            tc["name"], result.data,
                        )
                        if _compact:
                            _turn_tool_results.setdefault(
                                tc["name"], []
                            ).extend(_compact)
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception as _turn_log_err:
                        logger.debug(
                            "turn_tool_results_stash_failed",
                            tool_name=tc["name"],
                            error=str(_turn_log_err)[:200],
                        )

                # Persist the FULL tool output on the tool_call entry so the
                # /tool-results lookup endpoint can serve it later. Capped at
                # 256KB per result to bound message row size — anything bigger
                # should be served as an artifact, not raw tool output.
                # Note: tc is a shared reference between round_tool_calls and
                # all_tool_calls, so this mutation propagates to persistence.
                MAX_PERSISTED_TOOL_RESULT_BYTES = 256 * 1024
                full_output = result.to_content_string()
                full_size = len(full_output.encode("utf-8"))
                if full_size > MAX_PERSISTED_TOOL_RESULT_BYTES:
                    # Truncate at byte boundary safely
                    truncated = full_output.encode("utf-8")[:MAX_PERSISTED_TOOL_RESULT_BYTES]
                    # Drop incomplete trailing UTF-8 sequence
                    persisted = truncated.decode("utf-8", errors="ignore")
                    tc["result_truncated"] = True
                else:
                    persisted = full_output
                    tc["result_truncated"] = False
                tc["result_content"] = persisted
                tc["result_is_error"] = result.is_error
                tc["result_full_size_bytes"] = full_size
                tc["execution_time_ms"] = round(result.execution_time_ms, 1)

                # Track tool timing + success for Prometheus metrics.
                tool_timings.append({
                    "tool": tc["name"],
                    "ms": round(result.execution_time_ms, 1),
                    "success": not result.is_error,
                })

                # Track tool errors — break loop if the global
                # consecutive counter saturates (protects against
                # every tool in the chain failing in a row). The
                # per-tool rolling window (_tool_circuit) handles the
                # per-tool flapping case; the two gates are additive.
                if result.is_error:
                    consecutive_tool_errors += 1
                    _tool_circuit.record_failure(tc["name"])
                    if consecutive_tool_errors >= MAX_CONSECUTIVE_TOOL_ERRORS:
                        logger.warning(
                            "consecutive_tool_failures",
                            count=consecutive_tool_errors,
                            last_tool=tc["name"],
                        )
                        yield error_event(
                            stream_id,
                            f"Tool '{tc['name']}' failed {consecutive_tool_errors} "
                            "times consecutively. Stopping to prevent further errors.",
                            "tool_loop_failure",
                            recoverable=True,
                        ).to_sse()
                        _force_break_tool_loop = True
                        break
                else:
                    consecutive_tool_errors = 0
                    _tool_circuit.record_success(tc["name"])

                # Emit tool result with full content for frontend dropdown
                from cyrenza.pipeline.events import tool_result_event
                yield tool_result_event(
                    stream_id=stream_id,
                    tool_use_id=tc["id"],
                    tool_name=tc["name"],
                    input_args=tc["input"],
                    output=result.to_content_string(),
                    is_error=result.is_error,
                    execution_time_ms=result.execution_time_ms,
                ).to_sse()

                # Emit tool result metadata in a content_block_stop
                yield content_block_stop(stream_id, block_index - 1, metadata={
                    "tool_name": tc["name"],
                    "success": not result.is_error,
                    "execution_time_ms": result.execution_time_ms,
                }).to_sse()

                # Emit structured artifact events for frontend rendering
                if tc["name"] == "create_artifact" and not result.is_error:
                    # Tranche 6 defensive gate: every field the FE needs
                    # to render the artifact must be present and truthy.
                    # If the tool claimed success but the data is
                    # incomplete, convert to an error SSE so the FE
                    # surfaces a clear failure instead of a silent
                    # no-op. This catches the "announces but no
                    # artifact" class of bugs at the stream boundary.
                    _required = ("artifact_id", "title", "format",
                                 "size_bytes", "download_url", "filename")
                    _missing = [
                        f for f in _required
                        if not result.data.get(f)
                    ]
                    if _missing:
                        logger.warning(
                            "artifact_event_skipped_incomplete_result",
                            tool_name=tc["name"],
                            missing_fields=_missing,
                            agent_id=getattr(agent, "agent_id", None),
                        )
                        try:
                            from cyrenza.observability.metrics import (
                                record_artifact_integrity_gate,
                            )
                            record_artifact_integrity_gate("missing_fields")
                        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                        except Exception:
                            pass
                        # Turn the tool result into an error so the
                        # FE surfaces a clear failure. The tool-result
                        # message already went out above; here we
                        # emit the user-visible signal via a safety
                        # warning block.
                        from cyrenza.pipeline.events import safety_warning
                        yield safety_warning(
                            stream_id,
                            warning_type="artifact_generation_failed",
                            message=(
                                "The artifact tool reported success but "
                                "produced incomplete output ("
                                f"missing: {', '.join(_missing)}). "
                                "No file was generated."
                            ),
                        ).to_sse()
                    else:
                        from cyrenza.pipeline.events import artifact_block_start, artifact_block_stop
                        yield artifact_block_start(
                            stream_id, block_index,
                            title=result.data.get("title", ""),
                            format=result.data.get("format", ""),
                            artifact_id=result.data.get("artifact_id", ""),
                        ).to_sse()
                        yield artifact_block_stop(
                            stream_id, block_index,
                            artifact_id=result.data.get("artifact_id", ""),
                            title=result.data.get("title", ""),
                            format=result.data.get("format", ""),
                            size_bytes=result.data.get("size_bytes", 0),
                            download_url=result.data.get("download_url", ""),
                            filename=result.data.get("filename", ""),
                        ).to_sse()
                        block_index += 1

                # Heartbeat after tool execution
                now = _time.monotonic()
                if (now - last_heartbeat) >= settings.sse_heartbeat_interval:
                    yield ping(stream_id).to_sse()
                    last_heartbeat = now

            messages.append({"role": "user", "content": tool_results})

            # Tranche 6 Phase C: if the loop-detector flagged a nudge
            # this turn, append it as a system-shaped note so the next
            # round sees the routing guidance. Appended AFTER
            # tool_results so the model reads the results first, then
            # the guidance.
            _pending_nudge = locals().get("_pending_routing_nudge")
            if _pending_nudge:
                messages.append({
                    "role": "user",
                    "content": [{"type": "text", "text": _pending_nudge}],
                })
                # Consume it so subsequent rounds don't re-inject.
                _pending_routing_nudge = None

            # If consecutive tool errors forced a break, exit the agentic loop
            if _force_break_tool_loop:
                break

        else:
            # The for loop exhausted MAX_TOOL_ROUNDS without a normal break.
            # This means the agent is stuck in a tool loop. Force one final
            # round with tools disabled so the model MUST produce a text response.
            logger.warning("max_tool_rounds_reached", rounds=MAX_TOOL_ROUNDS, agent_id=agent.agent_id)
            try:
                event_iter, active_model_info, active_provider = await stream_with_fallback(
                    model=active_model_info,
                    system_prompt=system_prompt,
                    messages=messages,
                    tools=None,  # No tools — force text output
                    temperature=_llm_temp,
                    max_tokens=_llm_max,
                    thinking_budget=_round_thinking_budget,
                    thinking_effort=_round_thinking_effort,
                )
                # PR4.E1 — defensive: tools=None means the provider
                # MUST NOT emit tool_use blocks. If a future provider
                # quirk emits one anyway, we'd silently drop the call;
                # log + meter + emit a safety_warning so the regression
                # is visible. Tracked across all events in this final
                # round; non-zero on exit triggers the warning.
                _unexpected_tool_use_seen = 0
                async for event in event_iter:
                    if isinstance(event, BlockStart) and event.block_type == "text":
                        yield content_block_start(stream_id, block_index, ContentBlockType.TEXT).to_sse()
                    elif isinstance(event, BlockStart) and event.block_type == "tool_use":
                        _unexpected_tool_use_seen += 1
                    elif isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                        # Phase 1 — same citation-buffer treatment as
                        # the main streaming path above. Forced
                        # completion is still the model's visible
                        # output, so any markers it emits need the
                        # same substitution + aggregation.
                        clean_text, new_citations = citation_buffer.feed(event.text)
                        if clean_text:
                            accumulated_text += clean_text
                            output_tokens_delivered += _estimate_tokens(clean_text)
                            yield content_block_delta(stream_id, block_index, "text_delta", text=clean_text).to_sse()
                        for _cit in new_citations:
                            yield content_block_delta(
                                stream_id, block_index, "citation_delta",
                                citation=_cit.as_dict(),
                            ).to_sse()
                            try:
                                _metrics.record_stream_citation_emitted(kind=_cit.kind)
                            # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                            except Exception:
                                pass
                    elif isinstance(event, BlockStop):
                        yield content_block_stop(stream_id, block_index).to_sse()
                        block_index += 1
                    elif isinstance(event, MessageEnd):
                        total_input_tokens += event.input_tokens
                        total_output_tokens += event.output_tokens
                if _unexpected_tool_use_seen:
                    logger.warning(
                        "max_rounds_unexpected_tool_use",
                        agent_id=agent.agent_id,
                        count=_unexpected_tool_use_seen,
                    )
                    try:
                        from cyrenza.observability.metrics import (
                            record_max_rounds_unexpected_tool_use,
                        )
                        record_max_rounds_unexpected_tool_use(
                            agent_id=agent.agent_id,
                            count=_unexpected_tool_use_seen,
                        )
                    # rationale: metric tick best-effort; never block the stream
                    except Exception:
                        pass
                    yield safety_warning(
                        stream_id,
                        warning_type="max_rounds_tool_use_dropped",
                        message=(
                            f"Provider emitted {_unexpected_tool_use_seen} "
                            "tool_use block(s) on the forced final round "
                            "(tools=None). Tool calls were not executed."
                        ),
                    ).to_sse()
            # rationale: agentic loop — optional feature failures must degrade, not crash the stream
            except Exception as e:
                logger.warning("forced_completion_failed", error=str(e))

        # Phase 1 — drain the citation buffer. Any text that was held
        # back as a possibly-incomplete marker gets one more chance to
        # close; genuinely truncated markers surface as raw text so the
        # user doesn't lose visible tokens.
        _tail_clean, _tail_citations = citation_buffer.flush()
        if _tail_clean:
            accumulated_text += _tail_clean
            output_tokens_delivered += _estimate_tokens(_tail_clean)
            yield content_block_delta(stream_id, block_index, "text_delta", text=_tail_clean).to_sse()
        for _cit in _tail_citations:
            yield content_block_delta(
                stream_id, block_index, "citation_delta",
                citation=_cit.as_dict(),
            ).to_sse()
            try:
                _metrics.record_stream_citation_emitted(kind=_cit.kind)
            # rationale: agentic loop — optional feature failures must degrade, not crash the stream
            except Exception:
                pass

        # Aggregate citation list for message_delta + persistence.
        _inline_citations: list[dict[str, Any]] = citation_buffer.citations_as_dicts()

        # Orphan detection — chunk_id (PROV) / url_hash (WEB) / fact_id
        # (FACT) cross-check against every tool result returned this turn.
        # A marker whose identifier didn't appear in any tool result means
        # the model invented the reference. Flagged on the citation dict
        # so the FE can render [?] and the metric lets ops chart the rate.
        if _inline_citations:
            _seen_ids: dict[str, set[str]] = {
                "prov": set(), "web": set(), "fact": set(),
            }
            for _results in _turn_tool_results.values():
                for _r in _results:
                    if not isinstance(_r, dict):
                        continue
                    if (_cid := _r.get("chunk_id")):
                        _seen_ids["prov"].add(str(_cid))
                    if (_uh := _r.get("url_hash")):
                        _seen_ids["web"].add(str(_uh))
                    if (_fid := _r.get("fact_id")):
                        _seen_ids["fact"].add(str(_fid))
            for _cit_dict in _inline_citations:
                _kind = _cit_dict.get("kind", "prov")
                _ident = (
                    _cit_dict.get("chunk_id") if _kind == "prov"
                    else _cit_dict.get("url_hash") if _kind == "web"
                    else _cit_dict.get("fact_id")
                )
                if _ident and _ident not in _seen_ids.get(_kind, set()):
                    _cit_dict["orphan"] = True
                    try:
                        _metrics.record_stream_citation_orphan(kind=_kind)
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception:
                        pass
                    logger.warning(
                        "stream_citation_orphan",
                        kind=_kind,
                        identifier=str(_ident)[:16],
                        marker_id=_cit_dict.get("marker_id", ""),
                        agent_id=agent.agent_id,
                    )

        # Phase 2 — persist + commit BEFORE message_stop. The pre-Phase-2
        # order put persist after message_stop, so a generator tear-down
        # between delivery and persistence silently dropped the message.
        # Now the message is durable on disk before the client sees
        # completion. Provenance serialization is narrowed into its own
        # try-block so a malformed record cannot poison the persist path.
        _prov: list[dict] | None = None
        try:
            if compiled and compiled.provenance_records:
                from dataclasses import asdict
                _prov = [asdict(p) for p in compiled.provenance_records]
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _prov_err:
            logger.warning(
                "provenance_serialization_failed",
                error=str(_prov_err),
                conversation_id=conv.id if conv else None,
            )
            _prov = None

        _persist_start = _time.monotonic()
        try:
            await _persist(
                db=db,
                auth=auth,
                request=request,
                agent=agent,
                conv=conv,
                message_id=message_id,
                user_message=request.message,
                assistant_text=accumulated_text,
                tool_calls=all_tool_calls,
                input_tokens=total_input_tokens,
                output_tokens=total_output_tokens,
                model_id=active_model_info.model_id if active_model_info else None,
                vault_file_ids=all_vault_file_ids or None,
                vault_folder_ids=list(request.vault_folder_ids) if request.vault_folder_ids else None,
                inline_files=inline_files or None,
                thinking_content=accumulated_thinking or None,
                thinking_tokens=total_thinking_tokens,
                provenance_records=_prov,
                inline_citations=_inline_citations or None,
                thinking_blocks=thinking_blocks if thinking_blocks else None,
                stop_reason="max_tokens" if _continuations_exhausted else "end_turn",
                redactions=compiled.redaction_report or None if compiled else None,
            )
            await db.commit()
            _persist_ok = True
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _persist_err:
            await db.rollback()
            _persist_ok = False
            logger.error(
                "conversation_persist_failed", error=str(_persist_err),
                conversation_id=conv.id if conv else None,
            )
        finally:
            try:
                _metrics.record_stream_persist_pre_stop_ms(
                    agent_id=agent.agent_id,
                    ms=(_time.monotonic() - _persist_start) * 1000.0,
                )
            # rationale: agentic loop — optional feature failures must degrade, not crash the stream
            except Exception:
                pass

        # 6. Emit message_delta, title (if not yet emitted), and message_stop
        yield message_delta(
            stream_id, StopReason.END_TURN,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            citations=_inline_citations or None,
        ).to_sse()

        # If the parallel title task hasn't completed yet, await it briefly.
        # This is a fallback — normally it's already emitted mid-stream.
        # All title writes here use commit() (not flush()) so the title is
        # durably persisted on disk before the stream returns.
        if _title_task and not _title_emitted:
            try:
                title = await asyncio.wait_for(_title_task, timeout=5.0)
                if title and conv:
                    conv.title = title
                    from cyrenza.pipeline.events import conversation_title_event
                    yield conversation_title_event(stream_id, conv.id, title).to_sse()
                    _title_emitted = True
                    await db.commit()
                    logger.info(
                        "title_persisted",
                        conversation_id=conv.id,
                        title_source="llm",
                        emission_point="post_stream",
                        latency_ms=(
                            round((_time.monotonic() - _title_task_start) * 1000, 1)
                            if _title_task_start else None
                        ),
                        title_length=len(title),
                    )
                elif conv and not _title_emitted:
                    # LLM returned None (all models failed) -- use message fallback
                    _fallback = _generate_title_fallback(request.message)
                    conv.title = _fallback
                    from cyrenza.pipeline.events import conversation_title_event
                    yield conversation_title_event(stream_id, conv.id, _fallback).to_sse()
                    _title_emitted = True
                    await db.commit()
                    logger.info(
                        "title_persisted",
                        conversation_id=conv.id,
                        title_source="llm_none_fallback",
                        emission_point="post_stream",
                        latency_ms=(
                            round((_time.monotonic() - _title_task_start) * 1000, 1)
                            if _title_task_start else None
                        ),
                        title_length=len(_fallback),
                    )
            except (asyncio.TimeoutError, Exception) as _te:
                logger.warning("title_generation_failed_using_fallback", error=str(_te))
                if conv and not _title_emitted:
                    _fallback = _generate_title_fallback(request.message)
                    conv.title = _fallback
                    from cyrenza.pipeline.events import conversation_title_event
                    yield conversation_title_event(stream_id, conv.id, _fallback).to_sse()
                    _title_emitted = True
                    await db.commit()
                    logger.info(
                        "title_persisted",
                        conversation_id=conv.id,
                        title_source="exception_fallback",
                        emission_point="post_stream",
                        latency_ms=(
                            round((_time.monotonic() - _title_task_start) * 1000, 1)
                            if _title_task_start else None
                        ),
                        title_length=len(_fallback),
                        error=str(_te),
                    )

        yield message_stop(stream_id).to_sse()
        _stream_completed = True

        # Emit pipeline metrics (Item 24)
        pipeline_duration = (_time.monotonic() - pipeline_start) * 1000
        ttft = ((first_token_time - pipeline_start) * 1000) if first_token_time else None
        # Phase 4 — surface the thinking-visible retry count as its
        # own metric so dashboards can tell "12 rounds" (agentic loop)
        # apart from "2 retries" (contract re-prompts). Before this
        # change the retry path did ``continue`` without incrementing
        # ``_round``, so the round counter silently undercounted the
        # real provider round-trips.
        _retry_rounds_used = _thinking_visible_retries_used
        assert len(round_token_counts) + _retry_rounds_used <= (
            MAX_TOOL_ROUNDS + MAX_THINKING_VISIBLE_RETRIES
        ), (
            "round + retry counters exceeded bound — a new retry path "
            "is leaking. See pipeline/stream.py Phase 4 comment."
        )
        logger.info(
            "pipeline_metrics",
            time_to_first_token_ms=round(ttft, 1) if ttft else None,
            total_stream_duration_ms=round(pipeline_duration, 1),
            total_rounds=len(round_token_counts),
            thinking_visible_retry_rounds=_retry_rounds_used,
            total_input_tokens=total_input_tokens,
            total_output_tokens_consumed=total_output_tokens,  # What the LLM generated
            output_tokens_delivered=output_tokens_delivered,    # What reached the client (billed)
            thinking_tokens=total_thinking_tokens,
            thinking_enabled=_thinking_active,
            thinking_mode="adaptive" if _thinking_effort else ("budget" if _thinking_budget else "off"),
            tool_executions=tool_timings,
            round_tokens=round_token_counts,
            agent_id=agent.agent_id,
        )

        # Record Prometheus metrics
        _metrics.record_pipeline_duration(agent.agent_id, pipeline_duration / 1000)
        _metrics.record_tokens(
            active_model_info.model_id, total_input_tokens, output_tokens_delivered,
        )
        for tt in tool_timings:
            _metrics.record_tool_call(tt["tool"], tt.get("success", True), tt["ms"] / 1000)
        # PR-I4: tenant-sliced parallels (cardinality-capped).
        _metrics.record_pipeline_duration_by_tenant(
            tenant_id=auth.tenant_id,
            agent_id=agent.agent_id,
            duration_seconds=pipeline_duration / 1000,
        )
        _metrics.record_llm_tokens_by_tenant(
            tenant_id=auth.tenant_id,
            model_id=active_model_info.model_id,
            input_tokens=total_input_tokens,
            output_tokens=output_tokens_delivered,
        )
        for tt in tool_timings:
            _metrics.record_tool_duration_by_tenant(
                tenant_id=auth.tenant_id,
                tool_name=tt["tool"],
                success=tt.get("success", True),
                duration_seconds=tt["ms"] / 1000,
            )
        _metrics.stream_ended()

        # Thinking-vs-visible compliance audit. The system prompt
        # carries a HARD contract: visible response MUST be longer
        # than the thinking block. When this is violated, the agent
        # did deep reasoning without surfacing it as work product —
        # exactly the bug the user raised. Log loudly + record a
        # metric so we can dashboard + alert on chronic violators.
        if _thinking_active and total_thinking_tokens > 0:
            _visible_tokens = output_tokens_delivered or 0
            _ratio = (
                round(_visible_tokens / total_thinking_tokens, 3)
                if total_thinking_tokens else None
            )
            _violated = _visible_tokens <= total_thinking_tokens
            if _violated:
                # Tranche 7: the hard gate already got one retry.
                # Landing here with a violation means the retry also
                # violated — a double-violation. Ship what we have;
                # don't loop indefinitely.
                _event = (
                    "thinking_visible_contract_double_violation"
                    if _thinking_visible_retries_used > 0
                    else "thinking_exceeds_visible_contract_violation"
                )
                logger.warning(
                    _event,
                    agent_id=agent.agent_id,
                    thinking_tokens=total_thinking_tokens,
                    visible_tokens=_visible_tokens,
                    visible_to_thinking_ratio=_ratio,
                    model=active_model_info.model_id,
                    retries_used=_thinking_visible_retries_used,
                )
            else:
                logger.info(
                    "thinking_visible_ratio",
                    agent_id=agent.agent_id,
                    thinking_tokens=total_thinking_tokens,
                    visible_tokens=_visible_tokens,
                    visible_to_thinking_ratio=_ratio,
                    retries_used=_thinking_visible_retries_used,
                )
            try:
                _metrics.record_thinking_visible_ratio(
                    agent_id=agent.agent_id,
                    ratio=_ratio if _ratio is not None else 0.0,
                    violated=_violated,
                )
            # rationale: agentic loop — optional feature failures must degrade, not crash the stream
            except Exception:
                pass

        # 7. (Phase 2) Persist happened BEFORE message_stop above — see the
        # "Persist + commit BEFORE message_stop" block. The post-stop slot
        # is reserved for billing + background tasks only, neither of
        # which can lose the assistant message.

        # 8. Record billing/usage — separate from conversation persistence
        #    A billing failure must NEVER roll back saved messages.
        try:
            # Pass per-round usage for accurate multi-model billing
            _round_usage = [
                {"model_id": r.get("model_id", active_model_info.model_id),
                 "input_tokens": r["input"], "output_tokens": r["output"]}
                for r in round_token_counts if r.get("input", 0) + r.get("output", 0) > 0
            ] or None

            await record_usage(
                tenant_id=auth.tenant_id,
                workspace_id=request.workspace_id,
                user_id=auth.user_id,
                agent_id=agent.agent_id,
                conversation_id=request.conversation_id or (conv.id if conv else None),
                model_id=active_model_info.model_id if active_model_info else settings.anthropic_model,
                input_tokens=total_input_tokens,
                output_tokens=output_tokens_delivered,
                db=db,
                message_id=message_id,
                round_usage=_round_usage,
            )
            await db.commit()
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as e:
            await db.rollback()
            logger.error("usage_recording_failed", error=str(e),
                         conversation_id=conv.id if conv else None)

        # 9. Background tasks (non-critical — fire and forget)
        try:
            # Title generation is now inline (before message_stop) — no background task needed.

            # Extract and store memories from this conversation.
            # Phase 5: no more silent [:4000] truncation. Long assistant
            # responses are digested via a cheap LLM so mid-response facts
            # make it into the memory store.
            if accumulated_text and conv:
                from cyrenza.memory.store import (
                    _build_extraction_text,
                    extract_and_store_memories,
                )

                async def _extract_with_digest():
                    try:
                        conversation_text = await _build_extraction_text(
                            user_message=request.message,
                            assistant_text=accumulated_text,
                        )
                        await extract_and_store_memories(
                            conversation_id=conv.id,
                            tenant_id=auth.tenant_id,
                            user_id=auth.user_id,
                            workspace_id=request.workspace_id,
                            agent_id=agent.agent_id,
                            conversation_text=conversation_text,
                        )
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception as e:
                        logger.warning("memory_extraction_background_failed", error=str(e))

                from cyrenza.observability.task_manager import spawn as _spawn_task
                _spawn_task(
                    f"memory_extract:{request.conversation_id or 'no-conv'}",
                    _extract_with_digest(),
                )

            # PR6 — shadow-test dual-emit. After the user-visible
            # response completes, find every active shadow test for
            # (tenant, agent_id) and schedule a background candidate
            # run per test. The candidate uses the SAME messages
            # (tool calls already executed) and the SAME model, but
            # with the test's candidate_overrides applied to the
            # system prompt. The diff is recorded on
            # ShadowDiffRow + ticks
            # cyrenza_shadow_diff_recorded_total{test_id}.
            #
            # Bounded by settings.shadow_test_max_concurrent_per_tenant
            # (default 5). Set to 0 to disable.
            try:
                if accumulated_text and conv:
                    await _schedule_shadow_test_candidates(
                        tenant_id=auth.tenant_id,
                        agent_spec=agent.spec,
                        agent_id=agent.agent_id,
                        baseline_text=accumulated_text,
                        baseline_tool_calls=[
                            tc.get("name", "") for tc in all_tool_calls
                        ],
                        baseline_citation_count=(
                            len(citation_buffer.citations_as_dicts())
                            if citation_buffer is not None else 0
                        ),
                        message_id=message_id,
                        request_context=request.context,
                        workflow_context=_wf_ctx,
                        firm_knowledge_enabled=_t8_firm_knowledge_enabled,
                        memory_context=_t8_memory_context,
                        compiled_system_context=compiled.system_context,
                        messages=messages,
                        active_model_info=active_model_info,
                        llm_temperature=_llm_temp,
                        db=db,
                    )
            # rationale: agentic loop — optional feature failures must degrade, not crash the stream
            except Exception as _shadow_err:
                logger.debug(
                    "shadow_test_schedule_failed",
                    error=str(_shadow_err)[:200],
                )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as e:
            logger.warning("background_task_launch_failed", error=str(e))

    except TimeoutError:
        logger.error("pipeline_timeout", seconds=settings.streaming_timeout_seconds, stream_id=stream_id)
        _has_partial = bool(locals().get("accumulated_text", ""))
        yield error_event(
            stream_id, "Request timed out", "timeout",
            recoverable=True, partial_content=_has_partial,
        ).to_sse()
        _in = locals().get("total_input_tokens", 0)
        _out = locals().get("total_output_tokens", 0)
        # Phase 1 — surface any already-parsed citations on the error
        # message_delta so the FE can still render the source drawer
        # for partial output.
        _t_cb = locals().get("citation_buffer")
        _t_citations = _t_cb.citations_as_dicts() if _t_cb is not None else None
        yield message_delta(
            stream_id, StopReason.ERROR,
            input_tokens=_in, output_tokens=_out,
            citations=_t_citations or None,
        ).to_sse()
        yield message_stop(stream_id).to_sse()
        _stream_completed = True
        # Persist whatever was accumulated before the error
        _partial = locals().get("accumulated_text", "")
        if _partial:
            try:
                await _persist(
                    db=db, auth=auth, request=request,
                    agent=locals().get("agent"), conv=locals().get("conv"),
                    message_id=message_id, user_message=request.message,
                    assistant_text=_partial,
                    tool_calls=locals().get("all_tool_calls", []),
                    input_tokens=_in, output_tokens=_out,
                    model_id=active_model_info.model_id if locals().get("active_model_info") else None,
                    thinking_content=locals().get("accumulated_thinking") or None,
                    thinking_tokens=locals().get("total_thinking_tokens", 0),
                    provenance_records=locals().get("_prov"),
                    inline_citations=_t_citations or None,
                    stop_reason="timeout",
                    redactions=(
                        locals().get("compiled").redaction_report
                        if locals().get("compiled") is not None
                        else None
                    ) or None,
                )
                await db.commit()
            # rationale: agentic loop — optional feature failures must degrade, not crash the stream
            except Exception:
                await db.rollback()
    except (RuntimeError, AllProvidersFailedError) as e:
        logger.error("all_providers_failed", error=str(e))
        _has_partial = bool(locals().get("accumulated_text", ""))
        yield error_event(
            stream_id, "All LLM providers unavailable", "provider_error",
            recoverable=False, partial_content=_has_partial,
        ).to_sse()
        yield message_delta(stream_id, StopReason.ERROR, input_tokens=0, output_tokens=0).to_sse()
        yield message_stop(stream_id).to_sse()
        _stream_completed = True
    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
    except Exception as e:
        logger.exception("pipeline_error", error=str(e))
        _has_partial = bool(locals().get("accumulated_text", ""))
        yield error_event(
            stream_id, "Internal error", "internal_error",
            recoverable=False, partial_content=_has_partial,
        ).to_sse()
        _in = locals().get("total_input_tokens", 0)
        _out = locals().get("total_output_tokens", 0)
        _e_cb = locals().get("citation_buffer")
        _e_citations = _e_cb.citations_as_dicts() if _e_cb is not None else None
        yield message_delta(
            stream_id, StopReason.ERROR,
            input_tokens=_in, output_tokens=_out,
            citations=_e_citations or None,
        ).to_sse()
        yield message_stop(stream_id).to_sse()
        _stream_completed = True
        # Persist partial content if any was generated
        _partial = locals().get("accumulated_text", "")
        if _partial:
            try:
                await _persist(
                    db=db, auth=auth, request=request,
                    agent=locals().get("agent"), conv=locals().get("conv"),
                    message_id=message_id, user_message=request.message,
                    assistant_text=_partial,
                    tool_calls=locals().get("all_tool_calls", []),
                    input_tokens=_in, output_tokens=_out,
                    model_id=active_model_info.model_id if locals().get("active_model_info") else None,
                    thinking_content=locals().get("accumulated_thinking") or None,
                    thinking_tokens=locals().get("total_thinking_tokens", 0),
                    provenance_records=locals().get("_prov"),
                    inline_citations=_e_citations or None,
                    stop_reason="error",
                    redactions=(
                        locals().get("compiled").redaction_report
                        if locals().get("compiled") is not None
                        else None
                    ) or None,
                )
                await db.commit()
            # rationale: agentic loop — optional feature failures must degrade, not crash the stream
            except Exception:
                await db.rollback()
    finally:
        # Safety net: if the generator was torn down without completing
        # (e.g., SSE connection dropped, framework stopped consuming),
        # persist whatever content was accumulated. This catches the gap
        # between is_disconnected checks and covers framework-level GC.
        if not _stream_completed:
            _partial = locals().get("accumulated_text", "")
            _conv = locals().get("conv")
            _agent = locals().get("agent")
            if _partial and _conv and _agent:
                logger.warning(
                    "stream_generator_torn_down",
                    stream_id=stream_id,
                    accumulated_text_len=len(_partial),
                    conversation_id=_conv.id,
                )
                _sn_cb = locals().get("citation_buffer")
                _sn_citations = _sn_cb.citations_as_dicts() if _sn_cb is not None else None
                try:
                    await _persist(
                        db=db, auth=auth, request=request,
                        agent=_agent, conv=_conv,
                        message_id=message_id,
                        user_message=request.message,
                        assistant_text=_partial,
                        tool_calls=locals().get("all_tool_calls", []),
                        input_tokens=locals().get("total_input_tokens", 0),
                        output_tokens=locals().get("total_output_tokens", 0),
                        model_id=locals().get("active_model_info").model_id if locals().get("active_model_info") else None,
                        thinking_content=locals().get("accumulated_thinking") or None,
                        thinking_tokens=locals().get("total_thinking_tokens", 0),
                        inline_citations=_sn_citations or None,
                        stop_reason="disconnect",
                        redactions=(
                            locals().get("compiled").redaction_report
                            if locals().get("compiled") is not None
                            else None
                        ) or None,
                    )
                    await db.commit()
                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                except Exception:
                    try:
                        await db.rollback()
                    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                    except Exception:
                        pass  # DB session may already be closed


async def run_pipeline_sync(
    request: ChatRequest,
    auth: AuthContext,
    registry: AgentRegistry,
    db: AsyncSession,
    redis: Redis,
) -> ChatResponse:
    """Non-streaming: collect full response and return as JSON."""
    text_parts: list[str] = []
    usage = UsageInfo()

    async for sse in run_pipeline(request, auth, registry, db, redis):
        # Parse SSE to extract text deltas and usage
        import json as _json
        sse_str = sse.decode("utf-8") if isinstance(sse, bytes) else sse
        for line in sse_str.strip().split("\n"):
            if line.startswith("data: "):
                try:
                    data = _json.loads(line[6:])
                    delta = data.get("delta", {})
                    if delta.get("type") == "text_delta":
                        text_parts.append(delta.get("text", ""))
                    if "usage" in data:
                        u = data["usage"]
                        usage.input_tokens = u.get("input_tokens", 0)
                        usage.output_tokens = u.get("output_tokens", 0)
                        usage.total_tokens = usage.input_tokens + usage.output_tokens
                except _json.JSONDecodeError:
                    pass

    return ChatResponse(
        conversation_id=request.conversation_id or "",
        message_id=str(uuid.uuid4()),
        agent_id=request.agent_id or "",
        content="".join(text_parts),
        usage=usage,
    )


# ---------------------------------------------------------------------------
# Background: title generation (Item 26)
# ---------------------------------------------------------------------------

# Models love rendering titles as "**Bold**", "`code`", "Title: …",
# or "[Topic](link)". Strip every common markdown / prefix pattern
# before the title hits ``ConversationRow.title`` — the FE renders
# titles as plain text and any leftover markdown shows up raw.
_TITLE_PREFIX_RE = __import__("re").compile(
    r"^\s*(?:title|conversation|chat|topic|subject)\s*[:\-–—]\s*",
    __import__("re").IGNORECASE,
)
_TITLE_MD_LINK_RE = __import__("re").compile(
    r"\[([^\]]+)\]\((?:[^)]*)\)"
)
# Bare bracket notation "[SOX] compliance" — keep the text, drop the
# brackets. Applied AFTER the full markdown-link pass so real links
# are handled first (their inner text is already unwrapped by then).
# Conservative: inner text must be short + alphanumeric-ish so we
# don't strip legitimate bracketed content like citation fragments.
_TITLE_BARE_BRACKET_RE = __import__("re").compile(
    r"\[([A-Za-z0-9][A-Za-z0-9 _.\-]{0,30})\]"
)
_TITLE_CODE_FENCE_RE = __import__("re").compile(
    r"^\s*```[a-zA-Z]*\s*|\s*```\s*$"
)
_TITLE_MD_CHARS_RE = __import__("re").compile(r"[*_`#~>]")
_TITLE_TRAILING_PUNCT_RE = __import__("re").compile(
    r"[\s\.,;:!?\-–—]+$"
)
_TITLE_LEADING_PUNCT_RE = __import__("re").compile(
    r"^[\s\.,;:!?\-–—]+"
)
_TITLE_QUOTE_CHARS = '"\'\u201c\u201d\u2018\u2019\u00ab\u00bb'


def clean_conversation_title(raw: str, *, max_len: int = TITLE_MAX_LEN) -> str:
    """Sanitise a generated conversation title.

    Strips markdown emphasis / code fences / link syntax / common
    prefixes ("Title:", "Conversation:") / wrapping quotes / trailing
    punctuation. Truncates to ``max_len`` and trims again so we never
    leave a hanging hyphen at the end.

    Returns the sanitised string. Returns "" when the input is empty
    or becomes empty after cleaning — callers fall back to the
    user-message snippet in that case.
    """
    if not raw:
        return ""
    s = str(raw).strip()
    # Code fences first — they may wrap the entire title.
    s = _TITLE_CODE_FENCE_RE.sub("", s).strip()
    # Markdown links: keep the visible text, drop the URL.
    s = _TITLE_MD_LINK_RE.sub(r"\1", s)
    # Bare brackets: "[SOX] compliance" → "SOX compliance". Inner
    # text must be short + alphanumeric-ish to avoid false strips.
    s = _TITLE_BARE_BRACKET_RE.sub(r"\1", s)
    # Strip markdown emphasis / heading / blockquote chars BEFORE
    # the prefix check, so "**Title**: foo" reduces to "Title: foo"
    # which the prefix regex can then catch.
    s = _TITLE_MD_CHARS_RE.sub("", s)
    # Common LLM prefix: "Title: ...", "Conversation: ...". Loop
    # twice because nested forms ("Title: Conversation: …") show up.
    for _ in range(2):
        prev = s
        s = _TITLE_PREFIX_RE.sub("", s).strip()
        if s == prev:
            break
    # Wrapping quotes (straight + curly + guillemets). Loop because
    # models sometimes nest: "**'Title'**".
    for _ in range(3):
        prev = s
        s = s.strip().strip(_TITLE_QUOTE_CHARS)
        if s == prev:
            break
    # Collapse whitespace runs.
    s = " ".join(s.split())
    # Trim leading + trailing punctuation that often survives.
    s = _TITLE_LEADING_PUNCT_RE.sub("", s)
    s = _TITLE_TRAILING_PUNCT_RE.sub("", s)
    # Truncate AFTER cleanup so we don't slice mid-markdown-pair.
    if len(s) > max_len:
        s = s[:max_len].rstrip()
        # Avoid ending mid-word.
        if " " in s and not s.endswith(("…", "...")):
            s = s.rsplit(" ", 1)[0]
    return s.strip()


_TITLE_SYSTEM_PROMPT = (
    "Generate a concise 4-7 word title that captures the topic of "
    "this conversation. Hard rules:\n"
    "- Reply with ONLY the title text. No preamble, no quotes, no "
    "trailing punctuation.\n"
    "- Use plain text. NEVER include markdown — no **bold**, "
    "*italic*, `backticks`, # heading marks, > blockquotes, "
    "underscores, or [bracket](link) syntax.\n"
    "- No 'Title:' or 'Conversation:' prefix.\n"
    "- Title case (Capitalised Words). No emojis.\n"
    "Examples:\n"
    "  Q3 Earnings Review\n"
    "  Sea Point CMA Build\n"
    "  Vendor Contract Risk Review"
)


async def _generate_title_inline(user_message: str, api_key: str) -> str | None:
    """Generate a short conversation title using the cheapest available model.

    Tries the background model first, then walks the fallback chain.
    Returns the title string or None on failure — never raises. The
    returned title has been sanitised by :func:`clean_conversation_title`
    so callers can persist it directly.
    """
    from cyrenza.llm.registry import BACKGROUND_MODEL, get_model as _get_model, get_fallback_models
    from cyrenza.llm.providers import get_provider

    msgs = [{"role": "user", "content": user_message[:500]}]

    # Try background model first, then its fallback chain
    bg_model = _get_model(BACKGROUND_MODEL)
    models_to_try = [bg_model] + get_fallback_models(bg_model.provider)

    for model in models_to_try:
        try:
            provider = get_provider(model.provider)
            title_text = ""
            event_iter = provider.stream(
                model=model,
                system_prompt=_TITLE_SYSTEM_PROMPT,
                messages=msgs,
                tools=None,
                temperature=0.3,
                max_tokens=30,
            )
            async for event in event_iter:
                if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                    title_text += event.text

            title = clean_conversation_title(title_text)
            if title:
                logger.debug("title_generated", title=title, model=model.model_id)
                return title
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as e:
            logger.debug("title_generation_failed", model=model.model_id, error=str(e))
            continue

    logger.warning("title_generation_all_failed", models=[m.model_id for m in models_to_try])
    return None


def _generate_title_fallback(user_message: str, max_len: int = TITLE_MAX_LEN) -> str:
    """Generate a fallback title from the user message.

    Uses first sentence boundary within max_len, or truncates with
    ellipsis. Always passes through :func:`clean_conversation_title`
    so a user message that happens to contain markdown ("**urgent**:
    review this") doesn't leak markdown into the title bar.
    """
    text = (user_message or "").strip()
    if not text:
        return "New conversation"
    candidate = ""
    for sep in (".", "?", "!", "\n"):
        idx = text.find(sep, 0, max_len)
        if idx != -1:
            candidate = text[: idx + 1]
            break
    if not candidate:
        candidate = text[:max_len] + ("..." if len(text) > max_len else "")
    cleaned = clean_conversation_title(candidate, max_len=max_len)
    return cleaned or "New conversation"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _fetch_attachment_industry_hint(
    vault_file_ids: list[str],
    tenant_id: str,
    db: Any,
    max_files: int = 20,
) -> str | None:
    """
    Peek at attached vault file filenames to infer an industry routing hint.

    This is a CHEAP probe that runs BEFORE routing so Phase 3 can use the
    hint as an additive bias. Only one SELECT of filename + tenant_id filter
    for tenant safety. Content inspection is out of scope (Tier 3 future work).

    Returns the inferred industry string (e.g., "legal") or None if there's
    no confident hint. See `cyrenza/agents/routing_pre_and_post.py` for
    the pattern dictionary.
    """
    if not vault_file_ids or not db:
        return None

    try:
        from sqlalchemy import select
        from cyrenza.agents.routing_pre_and_post import (
            infer_industry_from_filenames,
        )
        from cyrenza.models import VaultFileRow

        ids = list(vault_file_ids)[:max_files]  # cap to avoid N+1 pathology
        stmt = select(VaultFileRow.filename).where(
            VaultFileRow.id.in_(ids),
            VaultFileRow.tenant_id == tenant_id,
            VaultFileRow.deleted_at.is_(None),
        )
        result = await db.execute(stmt)
        filenames = [row[0] for row in result.all() if row[0]]
        hint = infer_industry_from_filenames(filenames)
        return hint.industry
    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
    except Exception as _e:
        logger.debug(
            "attachment_hint_probe_failed",
            error=str(_e)[:200],
        )
        return None


async def _build_tenant_context(
    request: ChatRequest,
    auth: AuthContext,
    db: Any,
    *,
    stream_id: str | None = None,
    request_id: str | None = None,
) -> "TenantContext":
    """
    Assemble the TenantContext that the router needs for tenant-safe routing.

    Reads:
      - auth.tenant_id / user_id
      - TenantRow.enabled_industries + settings.disabled_agents
      - WorkspaceRow.settings.default_agent_id + .default_industry (or .industry)
      - Attachment filenames (for industry hint)

    The result is a frozen dataclass that the router never mutates. It's the
    single source of tenant-scoped truth for one routing call.
    """
    from cyrenza.agents.router import TenantContext
    from cyrenza.models import TenantRow, WorkspaceRow

    enabled_industries: list[str] = []
    disabled_agents: list[str] = []
    workspace_default_agent: str | None = None
    workspace_industry: str | None = None

    # Tenant-level entitlements
    if db and auth.tenant_id:
        try:
            tenant = await db.get(TenantRow, auth.tenant_id)
            if tenant:
                enabled_industries = list(tenant.enabled_industries or [])
                disabled_agents = list(
                    (tenant.settings or {}).get("disabled_agents", [])
                )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _e:
            logger.debug("tenant_context_load_failed", error=str(_e)[:200])

    # Workspace-level defaults
    if db and request.workspace_id:
        try:
            ws = await db.get(WorkspaceRow, request.workspace_id)
            if ws:
                ws_settings = ws.settings or {}
                workspace_default_agent = ws_settings.get("default_agent_id")
                workspace_industry = (
                    ws_settings.get("default_industry") or ws.industry
                )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _e:
            logger.debug("workspace_context_load_failed", error=str(_e)[:200])

    # Attachment industry hint
    attachment_hint = await _fetch_attachment_industry_hint(
        vault_file_ids=list(request.vault_file_ids or []),
        tenant_id=auth.tenant_id,
        db=db,
    )

    return TenantContext(
        tenant_id=auth.tenant_id,
        enabled_industries=enabled_industries,
        disabled_agents=disabled_agents,
        workspace_id=request.workspace_id,
        workspace_industry=workspace_industry,
        workspace_default_agent=workspace_default_agent,
        attachment_industry_hint=attachment_hint,
        user_id=auth.user_id,
        conversation_id=request.conversation_id,
        stream_id=stream_id,
        request_id=request_id,
    )


async def _resolve_agent(
    request: ChatRequest,
    auth: AuthContext,
    registry: AgentRegistry,
    db: Any = None,
    *,
    stream_id: str | None = None,
    request_id: str | None = None,
) -> tuple[LoadedAgent, "RouteDecision"]:
    """
    Resolve which agent handles this request.

    Resolution priority (each step validates tenant membership):
      1. Explicit `request.agent_id` — tenant-validated before return
      2. Conversation continuation lock — tenant re-validated on every turn;
         bypassable via `request.override_routing=True`
      3. Auto-route via route_to_agent — tenant filtering enforced in the
         router itself (Phase 2 of the cascade)

    Returns (agent, routing_decision) so the pipeline can stream routing
    metadata to the frontend and persist it to the audit table.
    """
    from cyrenza.agents.router import RouteDecision, TenantContext

    # Build the tenant context once — the router will use it for filtering
    # and the decision handlers below use it for defense-in-depth validation.
    tenant_ctx = await _build_tenant_context(
        request, auth, db,
        stream_id=stream_id, request_id=request_id,
    )

    # Helper: does `agent_id` belong to the tenant's allowed set? We lean on
    # registry.get_for_tenant so tenant filtering has a single source of truth.
    def _agent_in_allowed_set(agent_id: str) -> bool:
        allowed = registry.get_for_tenant(
            enabled_industries=tenant_ctx.enabled_industries,
            disabled_agents=tenant_ctx.disabled_agents,
        )
        return any(a.agent_id == agent_id for a in allowed)

    # 1. Explicit agent_id (tenant-validated)
    if request.agent_id:
        agent = registry.get(request.agent_id)
        if not agent:
            raise ValueError(f"Agent '{request.agent_id}' not found")
        if not _agent_in_allowed_set(agent.agent_id):
            raise ValueError(
                f"Agent '{request.agent_id}' is not enabled for your tenant"
            )
        decision = RouteDecision(
            agent_id=agent.agent_id,
            agent_name=agent.name,
            industry=agent.industry,
            confidence=1.0,
            reason="User selected agent",
            source="explicit",
            confidence_tier="high",
        )
        return agent, decision

    # 2. Conversation continuation (tenant re-validated; override bypassable)
    if (
        request.conversation_id
        and db
        and not getattr(request, "override_routing", False)
    ):
        from cyrenza.models import ConversationRow
        try:
            conv = await db.get(ConversationRow, request.conversation_id)
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception:
            conv = None
        if (
            conv
            and conv.agent_id
            and conv.tenant_id == auth.tenant_id
            and _agent_in_allowed_set(conv.agent_id)
        ):
            existing_agent = registry.get(conv.agent_id)
            if existing_agent:
                decision = RouteDecision(
                    agent_id=existing_agent.agent_id,
                    agent_name=existing_agent.name,
                    industry=existing_agent.industry,
                    confidence=1.0,
                    reason="Continuing conversation with same agent",
                    source="continuation",
                    confidence_tier="high",
                )
                return existing_agent, decision

    # 3. Auto-route via the new router (tenant filter enforced inside)
    agent, decision = await route_to_agent(
        request.message,
        registry,
        tenant_ctx=tenant_ctx,
        db=db,
    )

    # Defense-in-depth: verify the chosen agent really is in the allowed set.
    # Phase 2 guarantees this, but we double-check here because a mistake
    # slipping through means we'd leak a non-entitled agent to the user.
    if not _agent_in_allowed_set(agent.agent_id):
        logger.error(
            "routing_tenant_filter_bypass",
            chosen=agent.agent_id,
            tenant_id=auth.tenant_id,
        )
        raise ValueError(
            f"Routing returned agent '{agent.agent_id}' "
            "outside the tenant's allowed set"
        )

    return agent, decision


def _compute_thinking_budget(
    base_budget: int,
    context_tokens: int,
    num_files: int,
    message_tokens: int,
) -> int:
    """
    Scale thinking budget with input complexity.

    The base_budget (from archetype config) is the starting point for a simple
    single-message, no-file request. We scale up when the task is more complex:
    - More context tokens → more material to reason about
    - More files → more cross-referencing needed
    - Longer messages → more nuanced instructions to parse

    Returns a budget between base_budget and 3x base_budget.
    """
    budget = base_budget

    # Scale for context volume: +50% at 10K tokens, +100% at 50K+
    if context_tokens > 50_000:
        budget = int(budget * 2.0)
    elif context_tokens > 20_000:
        budget = int(budget * 1.5)
    elif context_tokens > 5_000:
        budget = int(budget * 1.25)

    # Scale for multi-file cross-referencing: +25% per file beyond 1, up to +100%
    if num_files > 1:
        file_multiplier = min(2.0, 1.0 + (num_files - 1) * 0.25)
        budget = int(budget * file_multiplier)

    # Scale for complex instructions: +25% for long messages (500+ tokens)
    if message_tokens > 500:
        budget = int(budget * 1.25)

    # Cap at 3x base to avoid runaway budgets
    return min(budget, base_budget * 3)


def _build_messages(
    history: list[dict[str, Any]],
    user_message: str,
    agent_spec: dict[str, Any],
    workflow_context: Any = None,
) -> list[dict[str, Any]]:
    """Assemble the message list: few-shot + history + new message.

    When `workflow_context` is provided (request came from a saved workflow),
    the workflow's golden examples are appended to the few-shot list AFTER
    the agent's built-in examples — same role/content shape.
    """
    messages: list[dict[str, Any]] = []

    # Few-shot examples (agent's built-ins + workflow golden examples)
    few_shot = build_few_shot_messages(agent_spec, workflow_context=workflow_context)
    messages.extend(few_shot)

    # Conversation history
    messages.extend(history)

    # New user message
    messages.append({"role": "user", "content": user_message})

    return messages




def _compute_message_idempotency_key(
    *,
    conversation_id: str,
    role: str,
    sequence: int,
    tenant_id: str,
    content: str,
) -> str:
    """Phase 2 — stable hash that collides iff a retry sends the same
    ``(conv, role, sequence, tenant, content)`` tuple. Length capped
    at 32 hex chars so the column stays short; collision-safe at our
    scale because the five fields already uniquely identify the turn."""
    import hashlib as _hashlib
    _content_digest = _hashlib.sha256((content or "").encode("utf-8")).hexdigest()[:32]
    seed = f"{conversation_id}|{role}|{sequence}|{tenant_id}|{_content_digest}"
    return _hashlib.sha256(seed.encode("utf-8")).hexdigest()[:32]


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
    """Persist conversation and messages to Postgres.

    Phase 2 — every assistant insert carries an ``idempotency_key``
    (see :func:`_compute_message_idempotency_key`). On conflict with
    the ``ux_messages_idempotency_key`` partial unique index the
    insert is rolled back and the existing row is returned as if the
    insert succeeded, so retries of the same turn are transparent.
    """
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
            # Store metadata only — not the base64 content
            user_attachments["inline_files"] = [
                {
                    "filename": f.get("filename", ""),
                    "content_type": f.get("content_type", ""),
                    "size_bytes": f.get("size_bytes", 0),
                }
                for f in inline_files
            ]

    # Save user message
    _user_key = _compute_message_idempotency_key(
        conversation_id=conv.id,
        role="user",
        sequence=next_seq,
        tenant_id=auth.tenant_id,
        content=user_message or "",
    )
    user_msg = MessageRow(
        conversation_id=conv.id,
        tenant_id=auth.tenant_id,
        role="user",
        content=user_message,
        sequence=next_seq,
        token_count=input_tokens,
        attachments=user_attachments,
        idempotency_key=_user_key,
    )
    db.add(user_msg)

    # Save assistant message
    asst_metadata: dict[str, Any] = {
        # Agent identity — used by frontend for avatar gradients, agent name
        # display, and industry-based styling after page reload.
        "agent_id": agent.agent_id,
        "agent_name": agent.name,
        "industry": agent.industry,
    }
    if provenance_records:
        asst_metadata["citations"] = provenance_records
    # Phase 1 — inline PROV/WEB/FACT markers the assistant emitted in its
    # visible text. Stored alongside raw markers in ``content`` so the
    # client can re-render clickable superscripts on conversation reload.
    # ``citations`` (above) is every chunk fed into context; this list
    # is only what was actually cited — a strict subset at most.
    if inline_citations:
        asst_metadata["inline_citations"] = inline_citations
    if thinking_blocks and len(thinking_blocks) > 1:
        # Per-round thinking blocks — frontend renders each block in its
        # segment position instead of showing the full accumulated text
        # at every thinking disclosure.
        asst_metadata["thinking_blocks"] = thinking_blocks
    # Phase 6 — per-kind PII redaction counts from context compile.
    # Non-zero report is stored alongside the message so compliance
    # audits can answer "did this conversation carry any SSNs/emails?"
    # without scanning raw content.
    if redactions:
        asst_metadata["redactions"] = redactions

    _asst_key = _compute_message_idempotency_key(
        conversation_id=conv.id,
        role="assistant",
        sequence=next_seq + 1,
        tenant_id=auth.tenant_id,
        content=assistant_text or "",
    )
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
        idempotency_key=_asst_key,
    )
    db.add(assistant_msg)

    # Update conversation
    conv.message_count = next_seq + 1
    conv.total_tokens = (conv.total_tokens or 0) + input_tokens + output_tokens
    if model_id:
        meta = conv.metadata_ or {}
        meta["last_model"] = model_id
        conv.metadata_ = meta

    try:
        await db.flush()  # Caller commits the transaction (persist + billing together)
    except IntegrityError as _ie:
        # Duplicate key on (idempotency_key) — a retry of the same
        # turn. Roll back this flush's work and tick the metric.
        # Caller sees success; downstream reads see the row inserted
        # by the first attempt.
        await db.rollback()
        try:
            _metrics.record_stream_persist_idempotency_conflict()
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception:
            pass
        logger.info(
            "stream_persist_idempotency_conflict",
            conversation_id=conv.id,
            error=str(_ie)[:200],
        )
