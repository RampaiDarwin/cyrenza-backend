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
import re
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC
from typing import Any

import structlog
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
    BlockDelta,
    BlockStart,
    BlockStop,
    MessageEnd,
    stream_with_fallback,
)
from cyrenza.llm.registry import get_model, resolve_model
from cyrenza.models import (
    ChatRequest,
    ChatResponse,
    ConversationRow,
    MessageRow,
    UsageInfo,
)
from cyrenza.pipeline.context import (
    _estimate_tokens,
    compile_context,
    detect_continuation_intent,
    load_conversation_history,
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
)
from cyrenza.pipeline.prompt import build_few_shot_messages, build_system_prompt
from cyrenza.pipeline.prov_streaming import StreamCitationBuffer
from cyrenza.tools.registry import get_tool_registry

logger = structlog.get_logger(__name__)

MAX_TOOL_ROUNDS = 25
TITLE_MAX_LEN = 60
MAX_CONTINUATIONS = 6          # Max retries when stop_reason=max_tokens mid-text
MAX_CONSECUTIVE_TOOL_ERRORS = 3  # Break loop after N consecutive tool failures
TOOL_RESULT_MAX_CHARS = 16_000  # ~4K tokens — cap individual tool results for LLM context
COMPACTION_THRESHOLD = 0.75     # Compact messages when input > 75% of context window
OLD_RESULT_TRUNCATE = 500       # Aggressive truncation for tool results from old rounds
PROVIDER_THROTTLE_MAX_WAIT_SECONDS = 60  # cap one provider backoff at ~1 Azure 429 window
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


async def _sleep_with_keepalive(
    stream_id: str, total_seconds: float, *, tick: float = 2.0,
):
    """Sleep through a provider backoff while emitting periodic ``ping``
    keepalives, so a long Azure-throttle wait reads as a live "still
    working" stream instead of a frozen spinner (the "demo looks hung"
    failure the deep audit flagged). Yields SSE ping frames; the caller
    re-yields them. The wait is capped at ~one Azure 429 window
    (``PROVIDER_THROTTLE_MAX_WAIT_SECONDS``) so a second retry can no
    longer stretch to 90s+. The real cure for the wait itself is flipping
    off the rate-limited Azure deployment to Claude/Bedrock — this just
    keeps the stream honest while it lasts.
    """
    remaining = max(
        0.0, min(float(total_seconds), float(PROVIDER_THROTTLE_MAX_WAIT_SECONDS)),
    )
    while remaining > 0:
        await asyncio.sleep(min(tick, remaining))
        remaining -= tick
        yield ping(stream_id).to_sse()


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
    # 2026-05-19 — vault projections. Pre-2026-05-19 only web tools
    # projected to the turn log, so PROV citation orphan detection
    # found ZERO vault chunk_ids and flagged every vault citation as
    # orphan. The projections below give the orphan detector real
    # chunk_ids and also carry the metadata (filename, page,
    # section_path, preview) that the citation_delta enrichment
    # step in pipeline/_finalization.py uses to render footnotes
    # without an extra API call.
    elif tool_name == "vault_search":
        for hit in data.get("results") or []:
            if not isinstance(hit, dict):
                continue
            chunk_id = hit.get("chunk_id") or ""
            if not chunk_id:
                continue
            out.append({
                "chunk_id": str(chunk_id),
                "source_file_id": str(hit.get("file_id") or ""),
                "filename": (hit.get("filename") or "")[:200],
                "page": int(hit.get("page") or 0),
                "section_path": (hit.get("section_path") or "")[:200],
                "preview": (hit.get("snippet") or "")[:_SNIPPET_CAP],
            })
    elif tool_name == "vault_fetch_chunks":
        file_id = data.get("file_id") or ""
        filename = data.get("filename") or ""
        for ch in data.get("chunks") or []:
            if not isinstance(ch, dict):
                continue
            chunk_id = ch.get("chunk_id") or ""
            if not chunk_id:
                continue
            out.append({
                "chunk_id": str(chunk_id),
                "source_file_id": str(file_id),
                "filename": filename[:200],
                "page": int(ch.get("page") or 0),
                "section_path": (ch.get("section_path") or "")[:200],
                "preview": (ch.get("content") or "")[:_SNIPPET_CAP],
            })
    elif tool_name == "vault_fetch_file":
        # Two modes: ``single_file`` (no per-chunk granularity — synthetic
        # whole-file entry; chunk_id == source_file_id, page 0) and
        # ``indexed_chunks`` (per-chunk entries already embedded as
        # [SRC:chunk_id:file_id:page] tags in the assembled content;
        # we don't enumerate them here because vault_fetch_chunks /
        # vault_search are the canonical chunk-level surfaces).
        file_id = data.get("file_id") or ""
        if file_id and data.get("mode") == "single_file":
            content_preview = (data.get("content") or "")
            # Strip the leading "[SRC:...]\nfilename: ...\n\n" header
            # this tool prepends so the preview is real body text.
            if content_preview.startswith("[SRC:"):
                _, _, rest = content_preview.partition("\n\n")
                content_preview = rest or content_preview
            out.append({
                "chunk_id": str(file_id),
                "source_file_id": str(file_id),
                "filename": (data.get("filename") or "")[:200],
                "page": 0,
                "section_path": "whole document",
                "preview": content_preview[:_SNIPPET_CAP],
            })
    return out


# Phrases the model sometimes leads a continuation with. We strip them
# iteratively when they appear at the start of a continuation round
# so the joined output reads cleanly. Conservative — every phrase in
# this list is a clear "I'm restating that I'm continuing" signal,
# not a real opening sentence.
#
# 2026-05 — the "Picking up where I left off" / "Resuming where I left
# off" / "Let me pick up" variants were removed. They existed because
# the prompt's memory section once embedded the literal example
# "Picking up from where we left this" as a stock opening; the regex
# was intended to clean that up but actually matched a different
# phrase ("I left off" vs "we left this"), so it was ineffective AND
# the prompt was generating filler the cleanup couldn't catch. Both
# problems were resolved by fixing the prompt to forbid stock opening
# phrases — see prompt.py RELEVANT MEMORIES section. The remaining
# entries cover legitimate internal-continuation filler ("Sure, ..."
# / "Continuing, ...") that the BE asks for via a continue-this-turn
# system message.
_CONTINUATION_PREAMBLE_RE = __import__("re").compile(
    r"^\s*(?:"
    # Polite acknowledgements
    r"Sure[!,\.]?\s+|Of course[!,\.]?\s+|Certainly[!,\.]?\s+"
    r"|Absolutely[!,\.]?\s+|Got it[!,\.]?\s+|No problem[!,\.]?\s+"
    # "Continuing …" variants
    r"|Continuing[!,:\.\s]+|To continue[!,:\.\s]+"
    # "Let me / I'll continue" variants
    r"|Let me continue[!,:\.\s]+|I'?ll continue[!,:\.\s]+"
    r"|I will continue[!,:\.\s]+"
    # "Picking up …" variants (the iteration loop chains these
    # with the "where I left off" entry below)
    r"|Picking up[!,:\.\s]+|Picking back up[!,:\.\s]+"
    # "where I left off" trailing fragment — chains after
    # "Continuing" / "Picking up" via the iteration loop
    r"|where I left off[!,:\.\s]+|from where I left off[!,:\.\s]+"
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
        get_active_tests,
        schedule_candidate_run,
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
            )
            from cyrenza.llm.providers import (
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
    # Bound when the conversation is created/loaded below; initialise up
    # front so early best-effort blocks can test `conv` without UnboundLocalError.
    conv: ConversationRow | None = None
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

        # Phase A3 — pre-turn intent classification. Runs ONCE before
        # the agentic loop AND before plan-mode resolution so the
        # `artifact_expected` signal can drive the "auto" plan-mode
        # policy. Result also drives tool_choice on round 1 and the
        # final round (see uses below).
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

        # Phase G — Plan Mode resolution (active flag).
        # Phase derivation needs conversation history; deferred until after
        # history is loaded below. Active flag depends only on policies,
        # workflow deliverable type, and the intent classifier signal,
        # so it can be resolved here.
        from cyrenza.pipeline.plan_mode import (
            clamp_tools_for_phase as _clamp_tools_for_phase,
        )
        from cyrenza.pipeline.plan_mode import (
            derive_plan_phase as _derive_plan_phase,
        )
        from cyrenza.pipeline.plan_mode import (
            resolve_plan_mode as _resolve_plan_mode,
        )
        _wf_deliverable_type: str | None = None
        _wf_plan_policy: str | None = None
        if _wf_ctx is not None:
            try:
                # Look up the workflow row to get the catalog deliverable_type
                # and the spec.plan_mode_policy override, both stable per
                # revision so a single read is sufficient.
                from cyrenza.models import WorkflowRow as _WfRow
                _wf_row = await db.get(_WfRow, _wf_ctx.workflow_id)
                if _wf_row is not None:
                    _wf_deliverable_type = (
                        _wf_row.catalog_deliverable_type or None
                    )
                    # WorkflowRevisionRow.spec carries plan_mode_policy if
                    # the workflow YAML pinned one. We read it lazily off
                    # the current revision id.
                    if _wf_row.current_revision_id:
                        from cyrenza.models import (
                            WorkflowRevisionRow as _WfRev,
                        )
                        _rev = await db.get(_WfRev, _wf_row.current_revision_id)
                        if _rev is not None and isinstance(_rev.spec, dict):
                            _wf_plan_policy = (
                                _rev.spec.get("plan_mode_policy") or None
                            )
            # rationale: agentic loop — optional feature failures must degrade, not crash the stream
            except Exception as _wf_pm_err:
                logger.debug(
                    "plan_mode_workflow_lookup_failed",
                    error=str(_wf_pm_err)[:200],
                )

        # Phase C (2026-05-15) — complexity signals for the auto
        # trigger. Without these, ``auto`` fires on every artifact-
        # expected turn including casual one-pagers. With them,
        # planning only kicks in when there's also a misframing-risk
        # signal: ≥2 attached files, message ≥200 chars, or routing
        # confidence below the high-confidence tier.
        # Inline files initialisation happens further down; read
        # straight from the request here so the count is correct
        # without coupling to that initialisation order.
        _inline_file_count = (
            len(request.inline_files or [])
            if getattr(request, "inline_files", None)
            else len((request.context or {}).get("inline_files", []) or [])
        )
        _attached_file_count = len(all_vault_file_ids) + _inline_file_count
        _message_length_chars = len(
            getattr(request, "message", "") or ""
        )
        _routing_below_high = (
            (getattr(route_decision, "confidence_tier", "") or "").lower()
            != "high"
        )
        _plan_mode_active = _resolve_plan_mode(
            request_skip_planning=bool(
                getattr(request, "skip_planning", False)
            ),
            user_pref_skip_planning=bool(
                (getattr(auth, "preferences", None) or {}).get(
                    "skip_planning_default", False,
                )
            ),
            workflow_policy=_wf_plan_policy,
            agent_policy=getattr(agent, "plan_mode_policy", "auto"),
            intent_artifact_expected=bool(
                getattr(_intent, "artifact_expected", False)
            ),
            workflow_deliverable_type=_wf_deliverable_type,
            attached_file_count=_attached_file_count,
            message_length_chars=_message_length_chars,
            routing_confidence_below_high=_routing_below_high,
        )
        # Phase C (2026-05-15) — request "scope is clear" when the
        # caller supplied ≥2 attached vault files AND a named catalog
        # deliverable_type. Drives the slim planning prompt block so
        # well-scoped requests skip the 80–200-word visible reading
        # framing and jump straight to the structured plan. The
        # planning prompt block still warns the model to fall back to
        # the full Part 1 + Part 2 shape if reflection reveals the
        # request isn't actually clear.
        _planning_scope_clear = bool(
            _attached_file_count >= 2 and _wf_deliverable_type
        )
        # Phase derived after history loads below; default "off" until then.
        _plan_mode_phase: str = "off"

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
                from sqlalchemy import select as _sel

                from cyrenza.models import MessageRow as _MsgRow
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
                    # Phase H.6 — when the chat is matter-anchored, tag
                    # the correction with the matter's entity so future
                    # recall on this matter preferentially surfaces it.
                    _corr_ent_type = (
                        getattr(request, "entity_type", None) or ""
                    ).strip().lower() or None
                    _corr_ent_id = (
                        getattr(request, "entity_id", None) or ""
                    ).strip() or None
                    await store_correction(
                        detection=_detection,
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        workspace_id=request.workspace_id,
                        conversation_id=request.conversation_id,
                        agent_id=getattr(agent, "agent_id", None),
                        user_role=getattr(auth, "role", "member") or "member",
                        entity_type=_corr_ent_type,
                        entity_id=_corr_ent_id,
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
        #   * firm_positions        — Capability 3 approved POVs
        #     (Phase B, 2026-05-15) — the previously-write-only
        #     FirmKnowledgePOVRow now feeds the FIRM CURRENT POSITIONS
        #     system-prompt block.
        # All resolved once and passed to both build_system_prompt calls.
        _t8_firm_knowledge_enabled = False
        _t8_prompt_overrides: list[Any] = []
        _t8_memory_context: str | None = None
        _t8_firm_positions: list[Any] = []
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
        # Phase B (2026-05-15) — approved Capability 3 firm POVs for
        # the agent's industry. Empty when the tenant has no approved
        # POVs in this industry; build_system_prompt no-ops on empty.
        try:
            from cyrenza.knowledge.retrieval import firm_pov_retrieve
            _t8_firm_positions = await firm_pov_retrieve(
                tenant_id=auth.tenant_id,
                industry=(
                    getattr(agent, "industry", None) or ""
                ),
                db=db,
            )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _fp_err:
            logger.debug(
                "firm_positions_load_failed",
                error=str(_fp_err)[:120],
            )

        # 2026-05 Tier 2 / workstream 2: house-style fingerprint at the
        # system-prompt layer. The same FirmHouseStyleRow consumed at
        # synthesis time (boilerplate / section aliases / heading depth)
        # also carries voice + drafting conventions + preferred_positions
        # — those three shape every visible response, not just artifacts.
        _t2_firm_house_style: dict | None = None
        try:
            from cyrenza.tools.artifact_synthesis.template_resolver import (
                get_house_style,
            )
            _t2_firm_house_style = await get_house_style(
                tenant_id=auth.tenant_id, db=db,
            )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _hs_err:
            logger.debug(
                "house_style_load_failed",
                error=str(_hs_err)[:120],
            )

        # Phase H Week 3 — matter state load.
        #
        # The matter is the SSoT for engagement identity. When the
        # ChatRequest carries an entity context (entity_type +
        # entity_id), we resolve the matter and load the full view
        # (workplan + recent conversations + recent artifacts +
        # delegated work in flight). The render function turns this
        # into the ## MATTER STATE block the agent reads at the top of
        # its system prompt.
        #
        # When no entity context is set, this whole branch is a no-op
        # and `_phase_h_matter_state_block` stays empty — the prompt
        # builder skips the section.
        _phase_h_matter_state_block: str = ""
        _phase_h_matter = None
        try:
            _ent_type = (
                getattr(request, "entity_type", None) or ""
            ).strip().lower()
            _ent_id = (getattr(request, "entity_id", None) or "").strip()
            if _ent_type and _ent_id:
                from cyrenza.matters import (
                    load_matter_view,
                    load_pending_surfaces,
                    render_matter_state_block,
                    render_pending_surfaces_block,
                    resolve_matter,
                )
                _phase_h_matter = await resolve_matter(
                    tenant_id=auth.tenant_id,
                    entity_type=_ent_type,
                    entity_id=_ent_id,
                    db=db,
                    workspace_id=request.workspace_id,
                    assigned_agent_id=getattr(agent, "agent_id", None),
                )
                _phase_h_view = await load_matter_view(
                    matter=_phase_h_matter, db=db,
                )
                _phase_h_state_block = render_matter_state_block(
                    _phase_h_view,
                )

                # Phase H Week 8 — drop-in: any unacked async surfaces
                # for this matter render as a "while you were away"
                # banner ABOVE the matter-state block. The agent reads
                # them and acknowledges them at the top of its response
                # before answering the user's prompt.
                _pending_surfaces = await load_pending_surfaces(
                    matter_id=_phase_h_matter.id,
                    tenant_id=auth.tenant_id,
                    db=db,
                    limit=5,
                )
                _surfaces_block = render_pending_surfaces_block(
                    _pending_surfaces,
                )

                if _surfaces_block:
                    _phase_h_matter_state_block = (
                        _surfaces_block + "\n" + _phase_h_state_block
                    )
                else:
                    _phase_h_matter_state_block = _phase_h_state_block

                # Phase H Week 3 — link this conversation to the matter
                # (idempotent upsert of MatterConversationLinkRow). Lets
                # the cross-conversation matter view answer "what
                # conversations have touched Project Triton?" and "what
                # matter is this conversation about?" without parsing
                # message text.
                if conv is not None:
                    try:
                        from cyrenza.matters.linking import (
                            link_conversation_to_matter,
                        )
                        await link_conversation_to_matter(
                            matter_id=_phase_h_matter.id,
                            conversation_id=conv.id,
                            tenant_id=auth.tenant_id,
                            db=db,
                        )
                    # rationale: linking is best-effort; failure must not crash the turn
                    except Exception as _link_err:
                        logger.debug(
                            "matter_conversation_link_failed",
                            error=str(_link_err)[:200],
                        )
        # rationale: agentic loop — Phase H is additive; failures must degrade silently
        except Exception as _matter_err:
            logger.debug(
                "matter_view_load_failed",
                error=str(_matter_err)[:200],
            )
            _phase_h_matter_state_block = ""
            _phase_h_matter = None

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
                firm_house_style=_t2_firm_house_style,
                matter_state_block=_phase_h_matter_state_block,
                audience=getattr(request, "preferred_audience", None),
                firm_povs=_t8_firm_positions,
                planning_scope_clear=_planning_scope_clear,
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
            )
            from cyrenza.pipeline.events import (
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

        # Load conversation for persistence reference + build messages.
        # Loaded BEFORE the final system_prompt assembly so plan-mode
        # phase derivation can read prior assistant messages.
        conv, history, last_incomplete = await load_conversation_history(
            request.conversation_id, auth.tenant_id, db
        )

        # Phase G — Plan Mode phase derivation (now that history is loaded).
        # The phase decides which prompt block (planning vs executing) is
        # appended to the system prompt and whether write tools get clamped.
        if _plan_mode_active:
            _plan_mode_phase = _derive_plan_phase(
                plan_mode_active=True,
                conversation_messages=history or [],
                current_user_message=request.message or "",
            )

        # Vault workspace overview — give the agent a discoverable roadmap of
        # what's in the user's vault. Without this the agent often reports
        # "I don't see any files" because the prompt only surfaces ATTACHED
        # files (and a typical chat prompt has none). Top-level folders +
        # file counts is enough to let the agent target vault_search /
        # vault_fetch_folder intelligently.
        _vault_overview: list[dict[str, Any]] = []
        try:
            from sqlalchemy import func as _vfunc
            from sqlalchemy import select as _vsel

            from cyrenza.models import (
                VaultFileRow as _VFile,
            )
            from cyrenza.models import (
                VaultFolderRow as _VF,
            )
            _folders_stmt = (
                _vsel(_VF)
                .where(
                    _VF.workspace_id == request.workspace_id,
                    _VF.tenant_id == auth.tenant_id,
                    _VF.parent_id.is_(None),
                    _VF.deleted_at.is_(None),
                )
                .limit(40)
            )
            _folders = (await db.execute(_folders_stmt)).scalars().all()
            for _f in _folders:
                _count_stmt = _vsel(_vfunc.count(_VFile.id)).where(
                    _VFile.folder_id == _f.id,
                    _VFile.deleted_at.is_(None),
                )
                _count = (await db.execute(_count_stmt)).scalar() or 0
                _vault_overview.append({
                    "id": _f.id,
                    "name": _f.name,
                    "file_count": int(_count),
                })
        # rationale: vault overview best-effort — agent can still vault_search if missing
        except Exception as _vo_err:
            logger.debug(
                "vault_overview_fetch_failed",
                error=str(_vo_err)[:200],
            )

        # 3. Build system prompt with compiled context + plan-mode block injected.
        # Workflow house_rules (if any) are injected by build_system_prompt.
        system_prompt = build_system_prompt(
            agent.spec, [], request.context,
            workflow_context=_wf_ctx,
            firm_knowledge_enabled=_t8_firm_knowledge_enabled,
            prompt_overrides=_t8_prompt_overrides,
            memory_context=_t8_memory_context,
            plan_mode_phase=_plan_mode_phase,
            vault_overview=_vault_overview,
            firm_house_style=_t2_firm_house_style,
            matter_state_block=_phase_h_matter_state_block,
            audience=getattr(request, "preferred_audience", None),
            firm_povs=_t8_firm_positions,
            planning_scope_clear=_planning_scope_clear,
        )
        if compiled.system_context:
            # Delimiter shared with cache_control.cacheable_system_blocks
            # so the Anthropic provider splits the cacheable agent prefix
            # from this volatile per-turn context at exactly this boundary
            # (north-star pillar 5 — prompt caching). CONTEXT_CACHE_DELIMITER
            # is "\n\n## CONTEXT\n", preserving the prior wire format.
            from cyrenza.llm.cache_control import CONTEXT_CACHE_DELIMITER
            system_prompt += CONTEXT_CACHE_DELIMITER + compiled.system_context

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

        # 2026-05-11 — structured-decision choice consumption. When the
        # user clicked a ChoicePicker option in the prior turn, the FE
        # sends ``choice_response`` on the next ChatRequest. Append a
        # short structured block to the visible user message so the
        # model has BOTH the human-readable answer (which the user
        # typed/clicked) AND the structured (choice_id, option_id) so
        # it can branch deterministically. Invisible to the user
        # since this only affects the model-visible message, not the
        # persisted MessageRow.content.
        _choice = getattr(request, "choice_response", None)
        if _choice is not None:
            try:
                _cr_choice_id = getattr(_choice, "choice_id", "") or ""
                _cr_option_id = getattr(_choice, "option_id", "") or ""
                _cr_free = getattr(_choice, "freeform_text", None) or ""
                if _cr_choice_id and _cr_option_id:
                    _structured_tail = (
                        f"\n\n[STRUCTURED_CHOICE_RESPONSE choice_id="
                        f"{_cr_choice_id} option_id={_cr_option_id}"
                        + (f' freeform="{_cr_free[:200]}"' if _cr_free else "")
                        + "]"
                    )
                    effective_message = (request.message or "") + _structured_tail
                    logger.info(
                        "choice_response_consumed",
                        choice_id=_cr_choice_id,
                        option_id=_cr_option_id,
                        stream_id=stream_id,
                    )
            # rationale: structured-choice consumption is advisory; never break the stream
            except Exception as _ce:
                logger.debug(
                    "choice_response_parse_failed",
                    error=str(_ce)[:200],
                )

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

        # 2026-05-11 — fast-path single-turn. When the intent classifier
        # is confident the turn is conversational (no deliverable, no
        # required tools, plain chat) we suppress the entire toolkit AND
        # cap the agentic loop at 1 round. The user gets a single-call
        # streaming response, no thinking-dot-then-chip-then-thinking-
        # dot cadence. The classifier already gates on a high confidence
        # threshold, so misclassification is rare; on the rare miss the
        # agent simply answers in prose without a tool, which is
        # acceptable for conversational turns.
        #
        # Skips: agentic loop multi-round overhead, plan-mode entirely,
        # tool-chip noise, narration_template work. The result IS the
        # response — fastest viable path for "what is X?" style turns.
        _is_fast_path = bool(
            getattr(_intent, "intent", "") == "chat"
            and not getattr(_intent, "artifact_expected", False)
            and not getattr(_intent, "has_required_tools", False)
            and float(getattr(_intent, "confidence", 0.0) or 0.0) >= 0.7
            # Don't fast-path when the workflow context wants planning.
            # Workflows are explicit deliverables; chat-classification
            # would be a misread.
            and _wf_ctx is None
            # 2026-06-10 (live smoke P0, round 2): don't fast-path inside an
            # active plan-mode arc. The EXECUTING turn's user message is
            # typically just "Proceed." — the classifier reads that as chat
            # and the fast path then strips every tool, caps the loop at one
            # round, and forces plan mode off, downgrading the heaviest turn
            # of the arc (the one that owes the deliverable) to a prose reply.
            and not _plan_mode_active
        )
        _fast_path_max_rounds = 1 if _is_fast_path else MAX_TOOL_ROUNDS
        if _is_fast_path:
            tool_defs = []
            # Plan mode is meaningless without tools; force it off so
            # the prompt assembly skips the planning/executing blocks.
            _plan_mode_active = False
            _plan_mode_phase = "off"
            logger.info(
                "fast_path_enabled",
                intent=_intent.intent,
                confidence=_intent.confidence,
                stream_id=stream_id,
            )

        # Phase G — Plan Mode tool clamp. During the PLANNING phase only
        # read-only tools are exposed to the model, so the agent can't
        # accidentally start synthesizing while it's supposed to be
        # producing a plan. The full toolkit is restored automatically
        # in the EXECUTING phase.
        if _plan_mode_phase == "planning":
            tool_defs = _clamp_tools_for_phase(tool_defs, "planning")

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
        from cyrenza.pipeline.events import (
            agent_routed,
            routing_ambiguous,
        )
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

        # 2026-05-11 — routing ambiguity is the router's problem, not
        # the user's. The previous build emitted a ChoicePicker event
        # asking the user to pick which specialist should handle the
        # turn; that violates the "users never pick agents" rule.
        # The router's deterministic fallback already fired on the
        # ``agent_routed`` event above, the conversation continues
        # without interrupting the user, and routing-confidence tuning
        # is where genuinely ambiguous decisions get fixed — not at
        # the per-turn UX surface.
        #
        # The legacy ``routing_ambiguous`` event is still emitted as
        # telemetry only (no FE-facing choice) so admin dashboards
        # can track low-confidence routing rate. Existing FE consumers
        # of that event should treat it as an admin signal, not a
        # user-facing affordance.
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
            plan_mode=_plan_mode_active,
            plan_phase=_plan_mode_phase,
            agent_name=agent.name,
        ).to_sse()

        # Agentic loop — provider-agnostic via llm/providers.py

        block_index = 0
        total_input_tokens = 0
        total_output_tokens = 0
        total_thinking_tokens = 0
        output_tokens_delivered = 0  # Only tokens actually sent to client (for billing)
        accumulated_text = ""
        accumulated_thinking = ""
        # 2026-05 Tier 3 — "Show your work" gate. When False, thinking
        # blocks are suppressed in the SSE stream (the agent still
        # thinks; the FE doesn't render the monologue). Tracks whether
        # the currently-open block is a thinking block so we can gate
        # the matching content_block_stop too.
        _show_thinking = bool(getattr(request, "show_thinking", True))
        _in_thinking_block = False
        # Phase G FE-recovery: incremental persistence to
        # streaming_message_snapshots. Started lazily on first text
        # emission. Best-effort throughout; never breaks the stream.
        _snapshot_started = False
        thinking_blocks: list[str] = []  # Per-round thinking for metadata persistence
        all_tool_calls: list[dict[str, Any]] = []
        continuation_count = 0  # Tracks consecutive max_tokens continuations
        _malformed_provider_rounds = 0  # Rounds retried for markup-in-text flakes
        _provider_round_retries = 0  # Rounds retried after transient provider failure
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
        # Discipline (2026-05): number of announce-without-tool retries
        # already issued this turn. See ``_announce_without_tool.py``.
        # Capped at MAX_ANNOUNCE_REMEDIATION_RETRIES (1) — a model
        # that violates twice has demonstrated it isn't going to self-
        # correct.
        _announce_remediation_retries_used = 0
        # 2026-05-11 — production-gate retries used this turn. Closes the
        # gap where an agent that owes a deliverable (produces non-empty +
        # artifact_expected) ends the turn without calling create_artifact.
        # See cyrenza/pipeline/_production_gate.py.
        _production_gate_retries_used = 0
        # 2026-05-11 — past-tense fabrication retries used this turn.
        # Catches "I searched the vault" / "I found three items" claims
        # made in turns with zero tool calls. Mirror of the announce-
        # without-tool gate but past-tense; gated whole-turn (not per
        # round) so legitimate recap prose doesn't false-positive.
        _past_tense_remediation_retries_used = 0
        # #28 (2026-06-05) — Verification-Before-Denial retries used this
        # turn. Catches a categorical denial of prior firm work made
        # without a firm_knowledge_check this turn. See
        # cyrenza/pipeline/_denial_verification_gate.py.
        _denial_verification_retries_used = 0
        # #45 (2026-06-05) — production-gate hard-force. When the gate fires
        # it sets this one-shot flag; the NEXT round pins
        # tool_choice=create_artifact (the prose nudge alone gets ignored —
        # proven live: the model just narrates more). The seatbelt, not the
        # motor — the real fix is prompt craft + the right model so the
        # model produces the deliverable unforced.
        _force_create_artifact_next_round = False
        import json as _json

        # Fire title generation in parallel for new conversations.
        # Runs concurrently with the stream — emitted as soon as ready.
        # Also retry if the existing title looks like a truncation fallback
        # (ends with "..." at roughly TITLE_MAX_LEN) from a prior failed attempt.
        _title_task: asyncio.Task | None = None
        _title_emitted = False
        _title_task_start: float | None = None  # monotonic clock stamp for latency telemetry
        # Title generation should fire ONLY when the conversation has no
        # real title yet — either because (a) the conversation is brand
        # new (message_count == 0 at the start of the turn) or (b) the
        # existing title is the fallback "First-N-chars-of-message..."
        # truncation form from a prior failed attempt. The earlier
        # ``<= 2`` condition fired again on the SECOND turn (because
        # message_count was 2 from turn 1's user+assistant pair),
        # producing a fresh title-regeneration round on every other turn
        # and giving the user the "title keeps changing" experience.
        _existing_is_truncation_fallback = (
            conv
            and conv.title
            and conv.title.endswith("...")
            and len(conv.title) <= TITLE_MAX_LEN + 3
        )
        _needs_title = (
            conv
            and (
                conv.message_count == 0
                or _existing_is_truncation_fallback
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

        # Per-text-block streaming guard. Suppresses duplicate
        # ``Flags:`` lines BEFORE they leave the SSE wire so the FE
        # never renders the duplication a violating model emits.
        # See :class:`cyrenza.pipeline._visible_surgery.LiveTextGuard`.
        # Reset on every text BlockStart (line ~1583).
        from cyrenza.pipeline._visible_surgery import LiveTextGuard
        live_text_guard: LiveTextGuard | None = None
        # 2026-05-11 — cross-block Flags dedup state. Set True once
        # any text block in this turn has emitted a Flags line; later
        # blocks construct their guard with this flag so duplicate
        # Flags lines across blocks get stripped instead of shipped.
        _turn_emitted_flags: bool = False

        # Fast-path turns cap the loop at 1 round (no tools available
        # means no second round to handle tool results). See
        # ``_is_fast_path`` above.
        _effective_max_rounds = _fast_path_max_rounds
        for _round in range(_effective_max_rounds):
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
                    from cyrenza.llm.registry import LONG_CONTEXT_MODEL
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
            # Anthropic API rejects tool_choice forcing when thinking is
            # enabled ("Thinking may not be enabled when tool_choice
            # forces tool use"). Skip the forcing in that case — intent
            # classifier hint is best-effort, not load-bearing.
            _thinking_active_this_round = bool(
                _round_thinking_budget or _round_thinking_effort
            )
            if (
                _round == 0
                and tool_defs
                and _intent.has_required_tools
                and not _thinking_active_this_round
            ):
                _round_tool_choice = "any"
                try:
                    from cyrenza.observability.metrics import (
                        record_tool_choice_forced,
                    )
                    record_tool_choice_forced(reason="required_tools")
                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                except Exception:
                    pass

            # 2026-06-11 (XLSX live proof round 4): LAST-ROUND RESERVATION.
            # Single-call-per-round models (Azure DeepSeek emits ONE
            # calculator call per round) can burn the entire round budget
            # on arithmetic and hit MAX_TOOL_ROUNDS without ever reaching
            # create_artifact — and the cap exit bypasses the production
            # gate entirely (the gate only guards the natural toolless
            # exit). Reserve the FINAL round: when a deliverable is owed
            # and create_artifact hasn't succeeded yet, pin it now via the
            # existing #45 force path below.
            if (
                _round == _effective_max_rounds - 1
                and not _force_create_artifact_next_round
                and _plan_mode_phase != "planning"
                and (
                    bool(getattr(_intent, "artifact_expected", False))
                    or _plan_mode_phase == "executing"
                )
                and getattr(agent, "produces", None)
                and not any(
                    t.get("name") == "create_artifact"
                    and not t.get("result_is_error")
                    for t in all_tool_calls
                )
            ):
                logger.warning(
                    "last_round_reserved_for_create_artifact",
                    round=_round,
                    agent_id=agent.agent_id,
                )
                _force_create_artifact_next_round = True
                # Pinning the tool is not enough — without instruction the
                # model emits a near-empty call (proven live: a 2-cell
                # workbook). Tell it to pack the full computed analysis.
                _primary_type = (getattr(agent, "produces", None) or ["report"])[0]
                messages.append({
                    "role": "user",
                    "content": (
                        "<system-reminder>FINAL ROUND — produce the deliverable "
                        "NOW via create_artifact. Pack EVERYTHING you have "
                        f"computed into a complete {_primary_type}: findings "
                        "with key_metrics, tables carrying ALL rows you "
                        "extracted (the full schedule, not a sample), risks, "
                        "recommendations, data_sources, assumptions. For xlsx "
                        "output also pass table_data with the full sheets. Do "
                        "not reply in prose; do not call any other tool."
                        "</system-reminder>"
                    ),
                })

            # #45 — production-gate hard-force. The gate fired last round and
            # the model ignored the prose nudge (proven live: it narrated
            # more instead of producing). Compel create_artifact THIS round.
            # Thinking must be off — providers reject forced tool_choice while
            # extended thinking is enabled. One-shot: consumed here.
            if _force_create_artifact_next_round:
                _force_create_artifact_next_round = False
                _has_create_artifact = any(
                    (t.get("name") == "create_artifact") for t in (tool_defs or [])
                )
                if _has_create_artifact:
                    _round_thinking_budget = None
                    _round_thinking_effort = None
                    _round_tool_choice = {"type": "tool", "name": "create_artifact"}
                    try:
                        from cyrenza.observability.metrics import (
                            record_tool_choice_forced,
                        )
                        record_tool_choice_forced(reason="production_gate")
                    # rationale: agentic loop — optional metric must not crash the stream
                    except Exception:
                        pass
                    logger.info(
                        "production_gate_force_create_artifact",
                        agent_id=agent.agent_id,
                        round=_round,
                    )

            # Stream with automatic retry + provider fallback.
            # 2026-06-11 (XLSX live proof round 5): this await sits BEFORE
            # the round's try-block — when the whole chain fails at call
            # setup (AllProvidersFailedError), the exception used to sail
            # past every loop guard straight to the top-level handler and
            # kill the turn. Same bounded round-retry as the mid-stream
            # path; nothing has streamed yet, so the replay is clean.
            try:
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
            # rationale: agentic loop — bounded same-round retry on transient provider failure; degrades to an error event when exhausted
            except Exception as _swf_err:
                # `continue` on the final allowed round would silently end
                # the loop with no output and no error event — retry only
                # while rounds remain.
                if _provider_round_retries < 2 and _round < _effective_max_rounds - 1:
                    _provider_round_retries += 1
                    logger.warning(
                        "provider_round_retry",
                        round=_round,
                        retry=_provider_round_retries,
                        at="call_setup",
                        error=str(_swf_err)[:120],
                    )
                    # Azure throttling needs a real pause: 429/RateLimit
                    # windows run ~60s — 8s retries just burn the budget
                    # inside the same window (live-observed 2026-06-11). But
                    # a SILENT 45-90s sleep froze the demo; emit keepalive
                    # pings through the wait (capped at one window) so the
                    # stream stays visibly alive. Real cure = the Claude/
                    # Bedrock flip off the rate-limited Azure deployment.
                    _err_s = str(_swf_err)
                    _is_429 = "429" in _err_s or "RateLimit" in _err_s
                    async for _ka in _sleep_with_keepalive(
                        stream_id,
                        (45 if _is_429 else 8) * _provider_round_retries,
                    ):
                        yield _ka
                    continue
                logger.error(
                    "provider_call_setup_failed",
                    round=_round,
                    error=str(_swf_err)[:200],
                )
                yield error_event(
                    stream_id,
                    "The AI provider is unavailable right now. Please retry shortly.",
                    "all_providers_failed",
                    recoverable=True,
                    partial_content=bool(accumulated_text),
                ).to_sse()
                break

            current_tool_id: str | None = None
            current_tool_name: str | None = None
            current_tool_input: str = ""

            # Direct iteration — no queue, no background task, no 1s polling
            try:
              async with asyncio.timeout(settings.streaming_timeout_seconds):
                async for event in event_iter:
                    now = _time.monotonic()

                    # Periodic disconnect check (~every 100ms wall time).
                    # In a background workflow run there is no http_request,
                    # so this branch is skipped — cancellation for that path
                    # is signaled via the Redis ``workflow_cancel:{stream_id}``
                    # key (set by POST /v1/workflows/runs/{id}/cancel) and
                    # checked on the same interval below.
                    if (
                        not http_request
                        and (now - last_disconnect_check) >= _DISCONNECT_CHECK_INTERVAL
                    ):
                        last_disconnect_check = now
                        cancel_flag = None
                        try:
                            # Two cancel keys: per-stream (set by routes that
                            # know the stream_id) and per-conversation (set
                            # by the cancel endpoint when only conv_id is on
                            # the run row). Either fires the cancel.
                            cancel_flag = await redis.get(
                                f"workflow_cancel:{stream_id}"
                            )
                            if (not cancel_flag) and conv is not None:
                                cancel_flag = await redis.get(
                                    f"workflow_cancel:conv:{conv.id}"
                                )
                        # rationale: cancel polling best-effort; redis outage must not break stream
                        except Exception:
                            cancel_flag = None
                        if cancel_flag:
                            logger.info(
                                "workflow_cancel_signal_received",
                                stream_id=stream_id,
                                round=_round,
                            )
                            _force_break_tool_loop = True
                            break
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
                                        stream_id=stream_id,
                                    )
                                    await db.commit()
                                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                                except Exception:
                                    await db.rollback()
                            # Phase G FE-recovery: mark snapshot interrupted
                            # so the /state endpoint shows status='interrupted'
                            # rather than 'streaming' (which would imply still
                            # active). Best-effort.
                            if _snapshot_started:
                                try:
                                    from cyrenza.pipeline.stream_persistence import (
                                        mark_snapshot_interrupted as _ss_interrupt,
                                    )
                                    await _ss_interrupt(
                                        session=db,
                                        stream_id=stream_id,
                                        final_content=_partial or None,
                                        reason="client_disconnected",
                                    )
                                    await db.commit()
                                # rationale: snapshot persistence is best-effort; never break the stream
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
                            _in_thinking_block = True
                            if _show_thinking:
                                yield content_block_start(stream_id, block_index, ContentBlockType.THINKING).to_sse()
                        elif event.block_type == "text":
                            _in_thinking_block = False
                            # Fresh guard for this text block. The
                            # cross-block flag tells the new guard
                            # whether an earlier text block in THIS
                            # turn already shipped a Flags line — if
                            # so, this block strips its own Flags
                            # entirely so the user doesn't see two.
                            live_text_guard = LiveTextGuard(
                                already_emitted_flags=_turn_emitted_flags,
                            )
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
                                # 2026-05 ordering fix: tool_use blocks defer
                                # their content_block_stop to _tool_execution.py
                                # (see normal-BlockStop branch for rationale).
                                # The prior tool will be executed below and the
                                # executor emits its single close with metadata.
                                # The FE keeps both tool cards "preparing" until
                                # the executor runs and stops them in sequence.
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
                            _in_thinking_block = False
                            # Phase H.8 follow-up — bake the
                            # display_label onto content_block_start so
                            # the FE has the agent-specific bullet the
                            # MOMENT the tool block opens, not seconds
                            # later when tool_executing fires (after
                            # input_json_delta has finished streaming).
                            # The label here is computed with empty args
                            # because the input JSON hasn't streamed yet
                            # — that still produces the correct
                            # tool-name-only label ("Searching the web",
                            # "Reading a vault file") and the agent's
                            # narration_template for tool-name only
                            # placeholders. ``tool_executing_event``
                            # later refines the label with the actual
                            # args.
                            try:
                                from cyrenza.pipeline.tool_display import (
                                    make_tool_display_label as _mk_label_cb,
                                )
                                _agent_spec_cb = (
                                    getattr(agent, "spec", None) or {}
                                )
                                _ntpl_cb = (
                                    _agent_spec_cb.get(
                                        "narration_templates"
                                    ) or {}
                                )
                                _initial_label = _mk_label_cb(
                                    event.tool_name, {}, _ntpl_cb,
                                )
                            # rationale: display label is advisory; failure must not break the stream
                            except Exception:
                                _initial_label = ""
                            # Silent-tool gate (2026-05-11) — suppress
                            # the user-facing chip SSE for internal
                            # mechanisms (firm_knowledge_check,
                            # remember, calculator, delegate_agent, etc.).
                            # The tool still executes; only the chip
                            # frame is skipped. block_index advances
                            # so downstream blocks keep their indices.
                            try:
                                _registry_check = get_tool_registry()
                                _tool_visible = _registry_check.is_user_visible(
                                    event.tool_name,
                                )
                            # rationale: registry lookup advisory; default visible on failure
                            except Exception:
                                _tool_visible = True
                            if _tool_visible:
                                yield content_block_start(
                                    stream_id, block_index, ContentBlockType.TOOL_USE,
                                    id=event.block_id, name=event.tool_name,
                                    display_label=_initial_label,
                                ).to_sse()

                    elif isinstance(event, BlockDelta):
                        if event.delta_type == "thinking_delta":
                            round_thinking += event.thinking
                            if _show_thinking:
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
                                # round_text is the SERVER-SIDE
                                # accumulator (drives surgery,
                                # persistence, audit). It captures
                                # everything the model emitted, even
                                # bytes the live guard suppresses
                                # from the SSE wire.
                                round_text += clean_text
                                output_tokens_delivered += _estimate_tokens(clean_text)
                                # Live-stream guard: yields only the
                                # portion of clean_text that has not
                                # crossed into the buffered post-Flags
                                # tail. Suppressed bytes flush at
                                # block close as a single deduped
                                # text_delta.
                                emit_text = (
                                    live_text_guard.feed(clean_text)
                                    if live_text_guard is not None
                                    else clean_text
                                )
                                if emit_text:
                                    yield content_block_delta(stream_id, block_index, "text_delta", text=emit_text).to_sse()
                                # Phase G FE-recovery: incremental persistence.
                                # Lazy-start the snapshot row on the first text
                                # delta we ship, then throttled UPDATE on each
                                # subsequent delta. Both are best-effort.
                                if conv is not None:
                                    try:
                                        from cyrenza.pipeline.stream_persistence import (
                                            start_snapshot as _ss_start,
                                        )
                                        from cyrenza.pipeline.stream_persistence import (
                                            update_snapshot as _ss_update,
                                        )
                                        if not _snapshot_started:
                                            await _ss_start(
                                                session=db,
                                                stream_id=stream_id,
                                                tenant_id=auth.tenant_id,
                                                conversation_id=conv.id,
                                                message_id=message_id,
                                                user_id=auth.user_id,
                                                agent_id=agent.agent_id,
                                                model=getattr(
                                                    active_model_info,
                                                    "model_id", None,
                                                ),
                                            )
                                            _snapshot_started = True
                                        await _ss_update(
                                            session=db,
                                            stream_id=stream_id,
                                            content=accumulated_text + round_text,
                                            tool_calls=all_tool_calls or None,
                                            thinking_content=(
                                                accumulated_thinking or None
                                            ),
                                        )
                                    # rationale: snapshot persistence is best-effort; never break the stream
                                    except Exception:
                                        pass
                            for _cit in new_citations:
                                # 2026-05-19 — enrich each citation
                                # dict mid-stream so the FE drawer can
                                # render filename / section_path /
                                # preview as soon as the citation_delta
                                # arrives (no follow-up REST lookup).
                                # 2026-05-20 — also convert to the
                                # opaque-handle wire shape so file_ids
                                # never reach the FE.
                                from cyrenza.pipeline._finalization import (
                                    enrich_citation_dict as _enr,
                                )
                                from cyrenza.security.citation_handle import (
                                    to_wire_citation as _twc,
                                )
                                yield content_block_delta(
                                    stream_id, block_index, "citation_delta",
                                    citation=_twc(
                                        _enr(
                                            _cit.as_dict(), _turn_tool_results,
                                        ),
                                        tenant_id=auth.tenant_id,
                                    ),
                                ).to_sse()
                                try:
                                    _metrics.record_stream_citation_emitted(kind=_cit.kind)
                                # rationale: agentic loop — optional feature failures must degrade, not crash the stream
                                except Exception:
                                    pass
                        elif event.delta_type == "input_json_delta":
                            current_tool_input += event.partial_json
                            # Silent-tool gate — same logic as the
                            # content_block_start for tool_use. The
                            # JSON delta stream is part of the chip;
                            # suppress it for silent tools.
                            try:
                                _registry_check = get_tool_registry()
                                _tool_visible_delta = _registry_check.is_user_visible(
                                    current_tool_name or "",
                                )
                            # rationale: streaming pipeline best-effort; partial output preferred over a thrown turn
                            except Exception:
                                _tool_visible_delta = True
                            if _tool_visible_delta:
                                yield content_block_delta(stream_id, block_index, "input_json_delta", partial_json=event.partial_json).to_sse()

                    elif isinstance(event, BlockStop):
                        _was_tool_block = bool(current_tool_id and current_tool_name)
                        if _was_tool_block:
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
                        if not _was_tool_block:
                            # 2026-05 ordering fix: tool_use blocks defer
                            # their content_block_stop to _tool_execution.py,
                            # which emits a single close AFTER the tool runs
                            # (with rich metadata: success, duration, error_code).
                            # Emitting one here too produced a duplicate
                            # content_block_stop for the same index — between
                            # the two stops, tool_executing / tool_progress /
                            # tool_result events arrived for an already-closed
                            # block, scrambling the FE working log. Text and
                            # thinking blocks still close here; tool blocks
                            # close after their tool runs.
                            #
                            # 2026-05 Tier 3 — gate thinking blocks behind
                            # the show_thinking flag so the FE never sees a
                            # naked content_block_stop for an index it never
                            # received the matching content_block_start for.
                            _was_thinking_block = _in_thinking_block
                            _in_thinking_block = False
                            # Text block close — flush the live
                            # guard and emit any deduped tail as a
                            # final text_delta BEFORE the block stop.
                            # Order is critical: a delta after stop
                            # would be a protocol violation.
                            if (
                                not _was_thinking_block
                                and live_text_guard is not None
                            ):
                                _tail, _suppressed = live_text_guard.flush()
                                # 2026-05-11 — if this block emitted
                                # a Flags line, flip the turn-level
                                # flag so the NEXT text block's guard
                                # treats any Flags line as duplicate.
                                if live_text_guard.emitted_flags_this_block:
                                    _turn_emitted_flags = True
                                if _tail:
                                    yield content_block_delta(
                                        stream_id, block_index,
                                        "text_delta", text=_tail,
                                    ).to_sse()
                                if _suppressed > 0:
                                    try:
                                        logger.info(
                                            "live_text_guard_suppressed",
                                            stream_id=stream_id,
                                            suppressed_chars=_suppressed,
                                            tail_chars=len(_tail),
                                            agent_id=getattr(agent, "agent_id", None),
                                        )
                                    # rationale: best-effort log; never crash the stream
                                    except Exception:
                                        pass
                                live_text_guard = None
                            if _show_thinking or not _was_thinking_block:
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
                            # 2026-05 ordering fix: tool_use blocks defer
                            # their content_block_stop to _tool_execution.py
                            # (see normal-BlockStop branch above for rationale).
                            # MAX_TOKENS-cut-off path is no exception — the
                            # executor will short-circuit on the _parse_error
                            # flag and emit the single close with metadata.
                            block_index += 1

            except (ProviderError, Exception) as stream_err:
                # 2026-06-11 (XLSX live proof rounds 2-3, P1): one transient
                # Azure flake mid-loop killed the WHOLE turn — the fallback
                # chain holds only credit-dead models, so AllProvidersFailed
                # here is usually a blip, not an outage. Retry the round
                # same-model (bounded, backoff). Mid-round partial text is
                # handled exactly like the proven MAX_TOKENS continuation:
                # capture the partial into the message list and let the
                # model resume — the continuation join deduplicates the
                # seam. Unexecuted tool calls from the dead round simply
                # get re-decided by the model on the retry. Retry only while
                # rounds remain — a `continue` on the final round would
                # silently end the loop with no error event.
                if _provider_round_retries < 2 and _round < _effective_max_rounds - 1:
                    _provider_round_retries += 1
                    logger.warning(
                        "provider_round_retry",
                        round=_round,
                        retry=_provider_round_retries,
                        had_text=bool(round_text),
                        had_tool_calls=bool(round_tool_calls),
                        error=str(stream_err)[:120],
                    )
                    if round_text:
                        continuation_count += 1
                        from cyrenza.pipeline._continuation import (
                            build_continuation_messages as _build_cont_retry,
                        )
                        messages.extend(_build_cont_retry(
                            round_thinking=round_thinking,
                            round_thinking_signature=round_thinking_signature,
                            round_text=round_text,
                        ))
                    async for _ka in _sleep_with_keepalive(
                        stream_id, 4 * _provider_round_retries,
                    ):
                        yield _ka
                    continue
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
                    from cyrenza.pipeline._continuation import (
                        apply_continuation_join as _apply_join,
                    )
                    accumulated_text = _apply_join(
                        accumulated_text, round_text,
                        agent_id=getattr(agent, "agent_id", "unknown"),
                        on_interrupt=True,
                    )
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
                from cyrenza.pipeline._continuation import (
                    apply_continuation_join as _apply_join,
                )
                accumulated_text = _apply_join(
                    accumulated_text, round_text,
                    agent_id=getattr(agent, "agent_id", "unknown"),
                    on_interrupt=False,
                )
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
                # 2026-06-11 (XLSX live proof): Azure DeepSeek sometimes
                # flakes its internal tool-call syntax into the TEXT channel
                # (raw <｜DSML｜...> markup) instead of a structured call.
                # Without this guard the loop reads "text, no tool calls",
                # exits naturally, and raw markup ships as the final
                # message. Treat it as a transient provider fault: strip
                # the garbage from the accumulator and re-run the round.
                from cyrenza.pipeline._retry_decision import (
                    is_malformed_provider_markup as _is_malformed_markup,
                )
                if (
                    round_text
                    and _is_malformed_markup(round_text)
                    and _malformed_provider_rounds < 2
                ):
                    _malformed_provider_rounds += 1
                    if accumulated_text.endswith(round_text):
                        accumulated_text = accumulated_text[: -len(round_text)]
                    logger.warning(
                        "malformed_provider_round_retried",
                        round=_round,
                        retry=_malformed_provider_rounds,
                        text_head=round_text[:80],
                    )
                    continue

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
                    # Append partial assistant + continuation user-turn.
                    from cyrenza.pipeline._continuation import (
                        build_continuation_messages as _build_cont,
                    )
                    messages.extend(_build_cont(
                        round_thinking=round_thinking,
                        round_thinking_signature=round_thinking_signature,
                        round_text=round_text,
                    ))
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
                    # Append assistant turn + thinking-visible remediation.
                    from cyrenza.pipeline._continuation import (
                        build_thinking_visible_retry_messages as _build_retry,
                    )
                    messages.extend(_build_retry(
                        round_thinking=round_thinking,
                        round_thinking_signature=round_thinking_signature,
                        round_text=round_text,
                        remediation_text=_THINKING_VISIBLE_REMEDIATION,
                    ))
                    continue  # Loop for the retry turn.

                # Discipline gate (2026-05): announce-without-tool.
                # If the round's visible text announced a tool call
                # ("I'll search…" / "let me check…") but this round
                # called no tools, fire one remediation retry. Catches
                # the failure mode where the model writes a
                # confident-sounding preamble that promises work it
                # never does. Conservative regex — only forward-
                # leaning intent phrases match; past-tense narration
                # ("I searched…") doesn't trigger.
                from cyrenza.pipeline._announce_without_tool import (
                    MAX_ANNOUNCE_REMEDIATION_RETRIES,
                )
                from cyrenza.pipeline._announce_without_tool import (
                    build_remediation_messages as _build_announce_retry,
                )
                from cyrenza.pipeline._announce_without_tool import (
                    detect as _detect_announce,
                )
                _announce_check = _detect_announce(
                    round_text=round_text,
                    round_had_tool_calls=bool(round_tool_calls),
                )
                if (
                    _announce_check.triggered
                    and _announce_remediation_retries_used
                    < MAX_ANNOUNCE_REMEDIATION_RETRIES
                ):
                    _announce_remediation_retries_used += 1
                    logger.warning(
                        "announce_without_tool_retry",
                        agent_id=agent.agent_id,
                        matched_phrase=_announce_check.matched_phrase,
                        retry_num=_announce_remediation_retries_used,
                    )
                    try:
                        _metrics.record_announce_without_tool_retry(
                            agent_id=agent.agent_id,
                        )
                    # rationale: agentic loop — optional metric must not crash the stream
                    except Exception:
                        pass
                    messages.extend(_build_announce_retry(
                        round_thinking=round_thinking,
                        round_thinking_signature=round_thinking_signature,
                        round_text=round_text,
                    ))
                    continue

                # 2026-05-11 — Production-gate retry.
                # Agent declared ``produces`` AND user asked for a
                # deliverable AND no successful create_artifact call
                # appeared this turn — force one more round that names
                # the artifact_type the model owes. Closes the gap
                # where the never-fail-artifact contract only fires on
                # synthesis failures, not on the model skipping the
                # tool call entirely.
                from cyrenza.pipeline._production_gate import (
                    MAX_PRODUCTION_GATE_RETRIES,
                )
                from cyrenza.pipeline._production_gate import (
                    DetectionResult as _ProdGateResult,
                )
                from cyrenza.pipeline._production_gate import (
                    build_remediation_messages as _build_prod_retry,
                )
                from cyrenza.pipeline._production_gate import (
                    detect as _detect_prod_gate,
                )
                # 2026-06-10 (live smoke, P0/P1): the gate must stand down
                # during the PLANNING phase. A planning turn is REQUIRED to
                # end without an artifact, and the clamp has removed
                # create_artifact from tool_defs — firing the gate here
                # pinned tool_choice to a tool the provider couldn't see,
                # burning the forced round into all_providers_failed.
                if _plan_mode_phase == "planning":
                    _prod_check = _ProdGateResult(triggered=False)
                else:
                    _prod_check = _detect_prod_gate(
                        agent=agent,
                        # Arc-aware expectation (2026-06-10): on an EXECUTING
                        # plan-mode turn the user message is just "Proceed."
                        # — the intent classifier calls that chat, disarming
                        # the gate on exactly the turn that owes the
                        # deliverable. An executing arc on a produces-bearing
                        # agent expects an artifact by construction.
                        intent_artifact_expected=bool(
                            getattr(_intent, "artifact_expected", False)
                        ) or _plan_mode_phase == "executing",
                        # 2026-06-10 (6b walk): pass the authoritative per-call
                        # log. _turn_tool_results is a dict keyed by tool name
                        # holding COMPACT projections (web tools only) — it can
                        # never contain a create_artifact row, and iterating it
                        # yielded string keys, crashing the gate mid-turn.
                        turn_tool_results=all_tool_calls,
                        round_had_tool_calls=bool(round_tool_calls),
                    )
                if (
                    _prod_check.triggered
                    and _production_gate_retries_used
                    < MAX_PRODUCTION_GATE_RETRIES
                ):
                    _production_gate_retries_used += 1
                    # #45 — the prose nudge alone gets ignored; pin
                    # tool_choice=create_artifact on the retry round so the
                    # deliverable actually ships.
                    _force_create_artifact_next_round = True
                    logger.warning(
                        "production_gate_retry",
                        agent_id=agent.agent_id,
                        primary_produces=_prod_check.primary_produces,
                        retry_num=_production_gate_retries_used,
                    )
                    try:
                        _metrics.record_production_gate_retry(
                            agent_id=agent.agent_id,
                        )
                    # rationale: agentic loop — optional metric must not crash the stream
                    except Exception:
                        pass
                    messages.extend(_build_prod_retry(
                        round_thinking=round_thinking,
                        round_thinking_signature=round_thinking_signature,
                        round_text=round_text,
                        primary_produces=_prod_check.primary_produces,
                    ))
                    continue
                elif _prod_check.triggered:
                    # Retries exhausted: the forced tool_choice=create_artifact
                    # round was ignored (a weak / free-tier model ships prose and
                    # returns 0 output on the forced round — proven live with
                    # gemini-2.5-flash-lite). Deterministic backstop — render the
                    # prose the model DID produce into the owed deliverable so the
                    # turn ships a document, not a chat dump. Fully guarded; never
                    # breaks the turn.
                    try:
                        from cyrenza.pipeline._deliverable_backstop import (
                            render_owed_deliverable,
                        )
                        _bs = await render_owed_deliverable(
                            accumulated_text=accumulated_text,
                            artifact_type=_prod_check.primary_produces,
                            agent=agent,
                            auth=auth,
                            request=request,
                            db=db,
                            redis=redis,
                            conv=conv,
                            message_id=message_id,
                            registry=registry,
                        )
                        if _bs and _bs.get("ok"):
                            logger.warning(
                                "deliverable_backstop_shipped",
                                agent_id=agent.agent_id,
                                artifact_id=_bs.get("artifact_id"),
                            )
                    # rationale: backstop is best-effort; never break the turn
                    except Exception as _bs_err:
                        logger.error(
                            "deliverable_backstop_wire_failed",
                            error=str(_bs_err)[:200],
                        )

                # 2026-05-11 — Past-tense fabrication retry.
                # Mirrors the future-tense announce-without-tool gate
                # above. Fires when the assistant text claims to have
                # done tool work ("I searched the vault…", "I found
                # three items…") AND the FULL turn had no tool calls.
                # The conservative gate (whole-turn, not per-round)
                # prevents false positives on legitimate recap prose.
                from cyrenza.pipeline._announce_without_tool import (
                    MAX_PAST_TENSE_REMEDIATION_RETRIES,
                )
                from cyrenza.pipeline._announce_without_tool import (
                    build_past_tense_remediation_messages as _build_past_retry,
                )
                from cyrenza.pipeline._announce_without_tool import (
                    detect_past_tense_fabrication as _detect_past_tense,
                )
                _past_check = _detect_past_tense(
                    assistant_text=accumulated_text,
                    turn_had_any_tool_calls=bool(_turn_tool_results),
                )
                if (
                    _past_check.triggered
                    and _past_tense_remediation_retries_used
                    < MAX_PAST_TENSE_REMEDIATION_RETRIES
                ):
                    _past_tense_remediation_retries_used += 1
                    logger.warning(
                        "past_tense_fabrication_retry",
                        agent_id=agent.agent_id,
                        matched_phrase=_past_check.matched_phrase,
                        retry_num=_past_tense_remediation_retries_used,
                    )
                    try:
                        _metrics.record_past_tense_fabrication_retry(
                            agent_id=agent.agent_id,
                        )
                    # rationale: optional metric — never crash the stream
                    except Exception:
                        pass
                    messages.extend(_build_past_retry(
                        round_thinking=round_thinking,
                        round_thinking_signature=round_thinking_signature,
                        round_text=round_text,
                    ))
                    continue

                # #28 (2026-06-05) — Verification-Before-Denial gate.
                # Fires when the visible text makes a categorical denial
                # of prior firm work ("we have not previously advised on
                # X", "the firm has no prior matters involving Y") AND no
                # firm-knowledge verification tool fired this turn. One
                # retry forces the model to run firm_knowledge_check (and
                # ground/correct) or soften the categorical denial. The
                # post-finalize chat reviewer remains the nuanced backstop.
                from cyrenza.pipeline._denial_verification_gate import (
                    MAX_DENIAL_VERIFICATION_RETRIES,
                    VERIFICATION_TOOL_NAMES,
                )
                from cyrenza.pipeline._denial_verification_gate import (
                    build_remediation_messages as _build_denial_retry,
                )
                from cyrenza.pipeline._denial_verification_gate import (
                    detect as _detect_denial,
                )
                _denial_check = _detect_denial(
                    assistant_text=accumulated_text,
                    turn_called_verification_tool=any(
                        name in _turn_tool_results
                        for name in VERIFICATION_TOOL_NAMES
                    ),
                )
                if (
                    _denial_check.triggered
                    and _denial_verification_retries_used
                    < MAX_DENIAL_VERIFICATION_RETRIES
                ):
                    _denial_verification_retries_used += 1
                    logger.warning(
                        "denial_without_verification_retry",
                        agent_id=agent.agent_id,
                        matched_phrase=_denial_check.matched_phrase,
                        retry_num=_denial_verification_retries_used,
                    )
                    try:
                        _metrics.record_denial_verification_retry(
                            agent_id=agent.agent_id,
                        )
                    # rationale: optional metric — never crash the stream
                    except Exception:
                        pass
                    messages.extend(_build_denial_retry(
                        round_thinking=round_thinking,
                        round_thinking_signature=round_thinking_signature,
                        round_text=round_text,
                    ))
                    continue
                # R8 — observe rounds used at the loop's NATURAL exit (the model
                # stopped calling tools). Forced-completion + error breakouts are
                # excluded on purpose — they aren't the model's own stop-signal.
                try:
                    _metrics.record_pipeline_rounds(agent.agent_id, _round + 1)
                # rationale: optional metric — never crash the stream
                except Exception:
                    pass
                break

            # PR-S1: per-round tool execution lives in a sibling
            # module. The helper yields SSE strings AND a final
            # :class:`ToolExecutionOutcome` sentinel — the caller
            # picks via isinstance, then updates loop-local scalars
            # (block_index, last_heartbeat, consecutive_tool_errors,
            # _force_break_tool_loop) from the sentinel. Mutating
            # state (messages, all_tool_calls, tool_timings,
            # _turn_tool_results, _tool_circuit, the per-tool tc
            # dicts) is modified in place by the helper so the rest
            # of the pipeline sees the same mutations the inline
            # block produced.
            from cyrenza.pipeline._tool_execution import (
                ToolExecutionOutcome as _ToolExecutionOutcome,
            )
            from cyrenza.pipeline._tool_execution import (
                execute_round_tool_calls as _execute_round_tool_calls,
            )
            _tool_outcome: _ToolExecutionOutcome | None = None
            async for _tool_ev in _execute_round_tool_calls(
                round_tool_calls=round_tool_calls,
                round_thinking=round_thinking,
                round_thinking_signature=round_thinking_signature,
                round_text=round_text,
                messages=messages,
                all_tool_calls=all_tool_calls,
                tool_timings=tool_timings,
                turn_tool_results=_turn_tool_results,
                circuit_tracker=_tool_circuit,
                block_index=block_index,
                last_heartbeat=last_heartbeat,
                consecutive_tool_errors=consecutive_tool_errors,
                stream_id=stream_id,
                agent=agent,
                auth=auth,
                request=request,
                db=db,
                redis=redis,
                conv=conv,
                message_id=message_id,
                accumulated_text=accumulated_text,
                system_prompt=system_prompt,
                workflow_context=_wf_ctx,
                settings=settings,
                tool_registry=tool_registry,
                tracer=_tracer,
                truncate_max_chars=TOOL_RESULT_MAX_CHARS,
                compact_for_turn_log=_compact_tool_result_for_turn_log,
                round_no=_round,
                stop_reason=stop_reason,
                stop_reason_max_tokens=StopReason.MAX_TOKENS,
                phase_h_matter_id=(
                    _phase_h_matter.id if _phase_h_matter else None
                ),
                phase_h_entity_type=(
                    _phase_h_matter.entity_type if _phase_h_matter else None
                ),
                phase_h_entity_id=(
                    _phase_h_matter.entity_id if _phase_h_matter else None
                ),
            ):
                if isinstance(_tool_ev, _ToolExecutionOutcome):
                    _tool_outcome = _tool_ev
                    break
                yield _tool_ev

            if _tool_outcome is not None:
                block_index = _tool_outcome.new_block_index
                last_heartbeat = _tool_outcome.new_last_heartbeat
                consecutive_tool_errors = _tool_outcome.new_consecutive_tool_errors
                _force_break_tool_loop = _tool_outcome.force_break
            # Tools called → real forward progress; reset any
            # max_tokens continuation counter so the next round
            # starts fresh.
            continuation_count = 0


            # If consecutive tool errors forced a break, exit the agentic loop
            if _force_break_tool_loop:
                break

        else:
            # PR-S3 — forced-completion round extracted to
            # _finalization.py. The for loop exhausted
            # MAX_TOOL_ROUNDS without a normal break, so we force
            # one final stream with tools=None and the helper
            # yields the SSE frames + a sentinel carrying updated
            # token + block_index state.
            from cyrenza.pipeline._finalization import (
                ForcedCompletionOutcome as _FCO,
            )
            from cyrenza.pipeline._finalization import (
                run_forced_completion_round as _run_fc,
            )
            # Stash MAX_TOOL_ROUNDS on the agent object so the helper's
            # log line stays informative without inventing a parameter.
            agent._max_tool_rounds_for_log = MAX_TOOL_ROUNDS  # noqa: SLF001
            _fc_outcome: _FCO | None = None
            async for _fc_ev in _run_fc(
                active_model_info=active_model_info,
                system_prompt=system_prompt,
                messages=messages,
                llm_temp=_llm_temp,
                llm_max=_llm_max,
                thinking_budget=_round_thinking_budget,
                thinking_effort=_round_thinking_effort,
                citation_buffer=citation_buffer,
                accumulated_text=accumulated_text,
                output_tokens_delivered=output_tokens_delivered,
                total_input_tokens=total_input_tokens,
                total_output_tokens=total_output_tokens,
                block_index=block_index,
                stream_id=stream_id,
                agent=agent,
                estimate_tokens=_estimate_tokens,
                metrics=_metrics,
                stream_with_fallback=stream_with_fallback,
                tenant_id=auth.tenant_id,
                turn_tool_results=_turn_tool_results,
            ):
                if isinstance(_fc_ev, _FCO):
                    _fc_outcome = _fc_ev
                    break
                yield _fc_ev
            if _fc_outcome is not None:
                block_index = _fc_outcome.new_block_index
                accumulated_text = _fc_outcome.new_accumulated_text
                output_tokens_delivered = _fc_outcome.new_output_tokens_delivered
                total_input_tokens = _fc_outcome.new_total_input_tokens
                total_output_tokens = _fc_outcome.new_total_output_tokens

        # PR-S3 — citation flush + orphan detection extracted to
        # _finalization.py. Drains the citation buffer's held-back
        # text, emits final citation_delta frames, then cross-checks
        # every emitted marker's identifier against tool results
        # this turn. Orphan markers get ``orphan=True`` on the
        # citation dict + tick cyrenza_stream_citation_orphan_total.
        from cyrenza.pipeline._finalization import (
            CitationFlushOutcome as _CFO,
        )
        from cyrenza.pipeline._finalization import (
            flush_citation_buffer_with_orphan_detection as _flush_cit,
        )
        _cit_outcome: _CFO | None = None
        async for _cit_ev in _flush_cit(
            citation_buffer=citation_buffer,
            accumulated_text=accumulated_text,
            output_tokens_delivered=output_tokens_delivered,
            block_index=block_index,
            stream_id=stream_id,
            agent=agent,
            turn_tool_results=_turn_tool_results,
            estimate_tokens=_estimate_tokens,
            metrics=_metrics,
            tenant_id=auth.tenant_id,
        ):
            if isinstance(_cit_ev, _CFO):
                _cit_outcome = _cit_ev
                break
            yield _cit_ev
        if _cit_outcome is not None:
            accumulated_text = _cit_outcome.new_accumulated_text
            output_tokens_delivered = _cit_outcome.new_output_tokens_delivered
            _inline_citations: list[dict[str, Any]] = _cit_outcome.inline_citations
        else:
            _inline_citations = []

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

        # M3.4 — the memory-spine manifest: what the firm/individual/
        # agent-learned/conversation layers actually recalled for this
        # turn. Persisted to MessageRow.metadata so the transparency view
        # reads the true record rather than recomputing it.
        _ctx_manifest: dict | None = None
        try:
            if compiled and compiled.fragments:
                from cyrenza.pipeline.context import build_context_manifest
                _ctx_manifest = build_context_manifest(compiled)
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _manifest_err:
            logger.warning(
                "context_manifest_build_failed",
                error=str(_manifest_err),
                conversation_id=conv.id if conv else None,
            )
            _ctx_manifest = None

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
                context_manifest=_ctx_manifest,
                inline_citations=_inline_citations or None,
                thinking_blocks=thinking_blocks if thinking_blocks else None,
                stop_reason="max_tokens" if _continuations_exhausted else "end_turn",
                redactions=compiled.redaction_report or None if compiled else None,
                stream_id=stream_id,
                turn_tool_results=_turn_tool_results,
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

        # Gate 9 (2026-05-11) — chat-path reviewer. Inline haiku-tier
        # judge inspects the finalized assistant text for discipline
        # violations the artifact reviewer can't see: tool-result
        # omission, categorical denials without firm_knowledge_check,
        # unverified factual claims, prose tool announcements.
        # Spawned as a background task via task_manager so the haiku
        # call (~50-200ms) doesn't block the user's perceived
        # completion. Fail-open inside the function — judge errors
        # log + tick a metric but never crash the stream.
        #
        # Verdict signal — written by the background reviewer task,
        # read between message_delta and message_stop. If the haiku
        # call returns within the wait window, the verdict ships as
        # an SSE event so the FE can render the badge in-flight; if
        # it times out, the verdict still persists to
        # MessageRow.metadata_ for the next conversation reload.
        _chat_review_verdict_holder: dict[str, Any] = {}
        _chat_review_event = asyncio.Event()
        try:
            if (
                getattr(settings, "chat_reviewer_enabled", True)
                and not _is_fast_path
                and accumulated_text
            ):
                import random as _random
                _sample_rate = float(
                    getattr(settings, "chat_reviewer_sample_rate", 1.0)
                )
                if _sample_rate >= 1.0 or _random.random() < _sample_rate:
                    from cyrenza.observability import task_manager as _tm
                    from cyrenza.pipeline._chat_reviewer import (
                        review_chat_response as _review_chat,
                    )
                    from cyrenza.pipeline._chat_reviewer import (
                        should_skip_review as _should_skip_review,
                    )
                    _artifact_shipped = any(
                        any(t.get("success") for t in lst)
                        for name, lst in _turn_tool_results.items()
                        if name == "create_artifact"
                    )
                    _skip, _skip_reason = _should_skip_review(
                        assistant_text=accumulated_text,
                        artifact_was_produced=_artifact_shipped,
                        is_fast_path=_is_fast_path,
                    )
                    if _skip:
                        try:
                            _metrics.record_chat_reviewer_run(
                                agent_id=agent.agent_id,
                                verdict=f"skipped_{_skip_reason}",
                            )
                        # rationale: metric tick best-effort; never crash the stream
                        except Exception:
                            pass
                    else:
                        # Build the judge stream_fn — closes over the
                        # provider chain so the haiku call goes through
                        # the same fallback chain as everything else.
                        # config.chat_reviewer_model always defines this (the
                        # env-default layer owns the model id — no scattered
                        # literal here per the model-tier-discipline gate).
                        _judge_model = str(settings.chat_reviewer_model)

                        async def _judge_stream_fn(
                            *, messages: list[dict], system_prompt: str, model: str,
                        ) -> str:
                            """Run the judge through the provider fallback
                            chain. Returns the raw response text."""
                            from cyrenza.llm.providers import (
                                BlockDelta,
                            )
                            from cyrenza.llm.providers import (
                                stream_with_fallback as _swf,
                            )
                            from cyrenza.llm.registry import get_model
                            _model_info = get_model(model)
                            event_iter, _used_model, _used_provider = await _swf(
                                model=_model_info,
                                system_prompt=system_prompt,
                                messages=messages,
                                tools=None,
                                temperature=0.0,
                                max_tokens=2000,
                                thinking_budget=None,
                                thinking_effort=None,
                            )
                            chunks: list[str] = []
                            async for ev in event_iter:
                                if (
                                    isinstance(ev, BlockDelta)
                                    and ev.delta_type == "text_delta"
                                ):
                                    chunks.append(ev.text)
                            return "".join(chunks)

                        # Snapshot ids needed inside the background
                        # task — the closure shouldn't capture
                        # request-scoped objects (db session etc.) by
                        # reference because they may close before the
                        # task finishes. message_id + agent.agent_id
                        # are immutable strings.
                        _captured_message_id = message_id
                        _captured_agent_id = agent.agent_id
                        _captured_text = accumulated_text
                        _captured_tools = list(_turn_tool_results.keys())

                        async def _run_chat_reviewer() -> None:
                            _t0 = _time.monotonic()
                            try:
                                verdict = await _review_chat(
                                    assistant_text=_captured_text,
                                    tools_called=_captured_tools,
                                    agent_id=_captured_agent_id,
                                    judge_model=_judge_model,
                                    stream_fn=_judge_stream_fn,
                                )
                            # rationale: reviewer-coroutine top-level guard; logged + observable, never crash
                            except Exception as _rerr:
                                logger.warning(
                                    "chat_reviewer_exception",
                                    error=str(_rerr)[:200],
                                    agent_id=_captured_agent_id,
                                )
                                # Signal completion even on failure so the
                                # awaiter in the main path doesn't wait the
                                # full timeout for nothing.
                                _chat_review_event.set()
                                return
                            # Stash the verdict so the main path can read
                            # it after the event fires. The holder is
                            # written before set() to avoid a race where
                            # the awaiter wakes and reads an empty dict.
                            _chat_review_verdict_holder["verdict"] = verdict
                            _chat_review_event.set()
                            _dur = _time.monotonic() - _t0
                            try:
                                _metrics.record_chat_reviewer_duration(
                                    agent_id=_captured_agent_id, seconds=_dur,
                                )
                                _metrics.record_chat_reviewer_run(
                                    agent_id=_captured_agent_id,
                                    verdict=verdict.review_status,
                                )
                                for _issue in verdict.issues:
                                    _metrics.record_chat_reviewer_issue(
                                        agent_id=_captured_agent_id,
                                        issue_class=_issue.issue_class,
                                        severity=_issue.severity,
                                    )
                            # rationale: metric tick best-effort
                            except Exception:
                                pass
                            if not verdict.passed and verdict.issues:
                                logger.warning(
                                    "chat_reviewer_flagged",
                                    agent_id=_captured_agent_id,
                                    message_id=_captured_message_id,
                                    issue_count=len(verdict.issues),
                                    issue_classes=[
                                        i.issue_class for i in verdict.issues
                                    ],
                                    has_major=verdict.has_major_issues,
                                )
                            # Persist the verdict to MessageRow.metadata_
                            # so the admin endpoint and the FE badge
                            # can read it on conversation reload.
                            # Uses a fresh session — the request session
                            # has already committed + may be closing.
                            try:
                                from sqlalchemy import select as _sel

                                from cyrenza.db import get_session_factory
                                from cyrenza.models import MessageRow
                                _factory = get_session_factory()
                                async with _factory() as _bg_session:
                                    _row = (await _bg_session.execute(
                                        _sel(MessageRow).where(
                                            MessageRow.id == _captured_message_id,
                                        )
                                    )).scalar_one_or_none()
                                    if _row is not None:
                                        # Merge the verdict into the existing
                                        # metadata blob rather than overwriting.
                                        _new_meta = dict(_row.metadata_ or {})
                                        _new_meta["chat_review"] = verdict.to_dict()
                                        _row.metadata_ = _new_meta
                                        await _bg_session.commit()
                            # rationale: verdict persistence is best-effort;
                            # the metric ticks above are the durable signal
                            except Exception as _persist_err:
                                logger.warning(
                                    "chat_reviewer_persist_failed",
                                    error=str(_persist_err)[:200],
                                    message_id=_captured_message_id,
                                )

                        _tm.spawn(
                            "chat_reviewer",
                            _run_chat_reviewer(),
                        )
        # rationale: chat-reviewer is fail-open at every level — block
        # only the chat-reviewer wiring itself, never the stream
        except Exception as _cr_err:
            logger.warning(
                "chat_reviewer_wiring_failed",
                error=str(_cr_err)[:200],
            )

        # Phase G — flag if the agent halted at a `## CHECKPOINT` marker
        # mid-execution. The FE renders a confirm/redirect affordance so
        # the user can resume the plan with one click.
        from cyrenza.pipeline.plan_mode import (
            has_pending_checkpoint as _has_pending_checkpoint,
        )
        _awaiting_checkpoint = bool(
            _plan_mode_active
            and _plan_mode_phase == "executing"
            and _has_pending_checkpoint(accumulated_text)
        )

        # 6. Emit message_delta, title (if not yet emitted), and message_stop.
        # 2026-05-20 — citations crossing the wire are converted to the
        # opaque-handle shape. Raw chunk_id / source_file_id never leave
        # the backend; the FE resolves preview URLs via the handle
        # endpoint instead.
        from cyrenza.security.citation_handle import to_wire_citation as _twc
        _wire_citations = (
            [_twc(c, tenant_id=auth.tenant_id) for c in _inline_citations]
            if _inline_citations else None
        )
        yield message_delta(
            stream_id, StopReason.END_TURN,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            citations=_wire_citations,
            awaiting_checkpoint_confirmation=_awaiting_checkpoint,
            # Real model + provider that served the turn (post-fallback).
            # The FE rebinds the message header to this value so a
            # GPT-5.4 fallback turn doesn't display as claude-opus-4-6.
            model_used=(
                active_model_info.model_id
                if active_model_info else None
            ),
            provider_used=(
                getattr(active_model_info, "provider", None)
                if active_model_info else None
            ),
            # M3.4 — ride the spine manifest on the final frame so the
            # "Memory used" card renders on the live turn, not just on reload.
            context_manifest=locals().get("_ctx_manifest"),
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
            except (TimeoutError, Exception) as _te:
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

        # Gate 9 (2026-05-11) — wait briefly for the chat-reviewer
        # verdict so the FE can render the badge in-flight. If the
        # haiku call lands within the window we emit a
        # chat_review_verdict SSE event; if not, the verdict still
        # persists to MessageRow.metadata_ for the next conversation
        # reload. Window is short (1.5s) — past it we accept the
        # background-only path rather than holding the stream open.
        try:
            _crv_wait = float(
                getattr(settings, "chat_reviewer_inflight_wait_seconds", 1.5)
            )
            if _crv_wait > 0 and not _chat_review_event.is_set():
                try:
                    await asyncio.wait_for(
                        _chat_review_event.wait(),
                        timeout=_crv_wait,
                    )
                except TimeoutError:
                    pass
            _crv = _chat_review_verdict_holder.get("verdict")
            if _crv is not None and _crv.issues:
                from cyrenza.pipeline.events import chat_review_verdict
                yield chat_review_verdict(
                    stream_id,
                    message_id=message_id,
                    review_status=_crv.review_status,
                    judge_model=_crv.judge_model,
                    issues=[i.to_dict() for i in _crv.issues],
                ).to_sse()
        # rationale: in-flight badge delivery is best-effort; never block message_stop
        except Exception as _crv_err:
            logger.warning(
                "chat_review_inflight_delivery_failed",
                error=str(_crv_err)[:200],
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
        _t_active = locals().get("active_model_info")
        yield message_delta(
            stream_id, StopReason.ERROR,
            input_tokens=_in, output_tokens=_out,
            citations=_t_citations or None,
            model_used=(_t_active.model_id if _t_active else None),
            provider_used=(getattr(_t_active, "provider", None) if _t_active else None),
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
                    context_manifest=locals().get("_ctx_manifest"),
                    inline_citations=_t_citations or None,
                    stop_reason="timeout",
                    redactions=(
                        locals().get("compiled").redaction_report
                        if locals().get("compiled") is not None
                        else None
                    ) or None,
                    stream_id=stream_id,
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
                    context_manifest=locals().get("_ctx_manifest"),
                    inline_citations=_e_citations or None,
                    stop_reason="error",
                    redactions=(
                        locals().get("compiled").redaction_report
                        if locals().get("compiled") is not None
                        else None
                    ) or None,
                    stream_id=stream_id,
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
                        stream_id=stream_id,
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
    # Capture the REAL ids the streaming pipeline assigns. The conversation may
    # be created mid-stream (when the request carries no conversation_id) and
    # the assistant message id + routed agent are both decided inside
    # run_pipeline. Pre-remediation this returned ``request.conversation_id or
    # ""`` + a random ``uuid4()`` message_id + ``request.agent_id or ""``, so
    # non-streaming chat / workflow runs / scheduled runs / MCP all got back ids
    # that referenced nothing real — breaking continuity and any follow-up that
    # needs the message/conversation/agent. ``message_start`` carries all three.
    conversation_id = request.conversation_id or ""
    message_id = ""
    agent_id = request.agent_id or ""
    error_message = ""

    import json as _json

    async for sse in run_pipeline(request, auth, registry, db, redis):
        sse_str = sse.decode("utf-8") if isinstance(sse, bytes) else sse
        event_type = ""
        for line in sse_str.strip().split("\n"):
            if line.startswith("event: "):
                event_type = line[7:].strip()
                continue
            if not line.startswith("data: "):
                continue
            try:
                data = _json.loads(line[6:])
            except _json.JSONDecodeError:
                continue
            delta = data.get("delta")
            if isinstance(delta, dict) and delta.get("type") == "text_delta":
                text_parts.append(delta.get("text", ""))
            if isinstance(data.get("usage"), dict):
                u = data["usage"]
                usage.input_tokens = u.get("input_tokens", 0)
                usage.output_tokens = u.get("output_tokens", 0)
                usage.total_tokens = usage.input_tokens + usage.output_tokens
            if event_type == "message_start":
                msg = data.get("message") or {}
                conversation_id = msg.get("conversation_id") or conversation_id
                message_id = msg.get("id") or message_id
                agent_id = msg.get("agent_id") or agent_id
            if event_type in ("stream_error", "error"):  # EventType.ERROR.value == "stream_error"
                error_message = (
                    data.get("error_message") or data.get("error_code") or "stream error"
                )

    content = "".join(text_parts)
    # A fatal stream error with no content (e.g. all LLM providers failed / quota
    # exhausted) used to return a silent empty 200. Surface it on response.error
    # (mirroring the streaming `error` SSE) and log loudly so the sync path —
    # chat, workflow runs, scheduled runs, MCP — never hides a total brain outage
    # behind a blank success.
    final_error = error_message if (error_message and not content.strip()) else None
    if final_error:
        logger.error(
            "sync_pipeline_no_content",
            error=final_error,
            agent_id=agent_id,
            conversation_id=conversation_id,
        )
    return ChatResponse(
        conversation_id=conversation_id,
        # Belt-and-suspenders: the pipeline always emits message_start, so a
        # synthetic id is only used if the stream produced none at all.
        message_id=message_id or str(uuid.uuid4()),
        agent_id=agent_id,
        content=content,
        usage=usage,
        error=final_error,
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
    from cyrenza.llm.providers import get_provider
    from cyrenza.llm.registry import BACKGROUND_MODEL, get_fallback_models, live_equivalent_model
    from cyrenza.llm.registry import get_model as _get_model

    msgs = [{"role": "user", "content": user_message[:500]}]

    # Background model + its fallback chain, each routed through
    # live_equivalent_model and deduped. Without the redirect a gemini/local
    # mode tries OpenAI ids (gpt-5.4-mini, gpt-4o) against the redirected
    # endpoint and 404s — the title_generation_all_failed noise the walk showed.
    bg_model = _get_model(BACKGROUND_MODEL)
    _seen: set[str] = set()
    models_to_try = []
    for _m in [bg_model, *get_fallback_models(bg_model.provider)]:
        _lm = live_equivalent_model(_m)
        if _lm.model_id not in _seen:
            _seen.add(_lm.model_id)
            models_to_try.append(_lm)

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
) -> TenantContext:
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
) -> tuple[LoadedAgent, RouteDecision]:
    """
    Resolve which agent handles this request.

    Resolution priority (each step validates tenant membership):
      1. Explicit ``request.agent_id`` — tenant-validated before return
      2. Conversation continuation lock — tenant re-validated on every turn;
         bypassable via ``request.override_routing=True``
      3. **Matter-assigned ownership (Phase H.5)** — when the request carries
         matter context (``entity_type`` + ``entity_id``) and the resolved
         matter has ``assigned_agent_id`` set, route to that agent. This is
         what makes a matter feel like a real engagement: one specialist
         owns it across every turn, every async cycle, every surface.
         Bypassable via ``request.override_routing=True`` so users can
         explicitly pull in a different specialist when the work crosses
         domain lines.
      4. Auto-route via route_to_agent — tenant filtering enforced in the
         router itself (Phase 2 of the cascade)

    Returns (agent, routing_decision) so the pipeline can stream routing
    metadata to the frontend and persist it to the audit table.
    """
    from cyrenza.agents.router import RouteDecision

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

    # 2.5. Matter-pinned ownership (Phase H.5).
    # If the request is anchored to a matter (entity_type + entity_id) and
    # the matter has an assigned agent, that agent owns the matter — every
    # turn routes to it. The exception is `override_routing=True`, which is
    # the per-turn escape hatch users hit when they want a different
    # specialist's view ("get me the corporate take on this clause").
    _ent_type = (getattr(request, "entity_type", None) or "").strip().lower()
    _ent_id = (getattr(request, "entity_id", None) or "").strip()
    if (
        _ent_type and _ent_id and db
        and not getattr(request, "override_routing", False)
    ):
        try:
            from cyrenza.matters import resolve_matter as _resolve_matter
            _pinned_matter = await _resolve_matter(
                tenant_id=auth.tenant_id,
                entity_type=_ent_type,
                entity_id=_ent_id,
                db=db,
                workspace_id=request.workspace_id,
                # Don't stamp an agent here — we're reading, not creating
                # the relationship. First-touch creation downstream still
                # writes assigned_agent_id when the field is null.
                assigned_agent_id=None,
            )
        # rationale: agentic loop — matter-pin is best-effort; fall through
        # to standard routing on any resolver hiccup
        except Exception as exc:
            logger.debug(
                "phase_h_matter_pin_resolve_failed",
                error=str(exc)[:200],
                tenant_id=auth.tenant_id,
                entity_type=_ent_type,
                entity_id=_ent_id,
            )
            _pinned_matter = None

        if (
            _pinned_matter is not None
            and _pinned_matter.assigned_agent_id
            and _agent_in_allowed_set(_pinned_matter.assigned_agent_id)
        ):
            pinned_agent = registry.get(_pinned_matter.assigned_agent_id)
            if pinned_agent is not None:
                decision = RouteDecision(
                    agent_id=pinned_agent.agent_id,
                    agent_name=pinned_agent.name,
                    industry=pinned_agent.industry,
                    confidence=1.0,
                    reason=(
                        f"Matter {_pinned_matter.id} is assigned to "
                        f"{pinned_agent.agent_id}"
                    ),
                    source="matter_pinned",
                    confidence_tier="high",
                )
                return pinned_agent, decision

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


_VAULT_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)


async def _scrub_visible_file_ids(
    text: str, tenant_id: str, db: AsyncSession,
) -> str:
    """Replace any file_id UUID that leaks into visible/persisted text
    with the matching vault filename. Belt-and-suspenders for the
    prompt-side discipline at ``pipeline/context.py``: even if a model
    echoes a UUID from its TOOL_INPUTS block, the user-facing text and
    the persisted MessageRow.content end up with the filename instead.

    Unknown UUIDs (not owned by this tenant) are replaced with a
    generic ``[file]`` placeholder rather than left raw, so a leaked
    foreign-tenant UUID can never appear in user-visible output.
    """
    if not text:
        return text
    found = {m.lower() for m in _VAULT_UUID_RE.findall(text)}
    if not found:
        return text
    name_by_id: dict[str, str] = {}
    # rationale: scrubber best-effort — DB errors degrade to generic [file] rather than blocking the turn
    try:
        from sqlalchemy import select as _vsel

        from cyrenza.models import VaultFileRow as _VFile
        stmt = _vsel(_VFile.id, _VFile.filename).where(
            _VFile.id.in_(list(found)),
            _VFile.tenant_id == tenant_id,
        )
        rows = (await db.execute(stmt)).all()
        for r in rows:
            name_by_id[str(r[0]).lower()] = r[1]
    # rationale: scrubber best-effort — DB errors degrade to generic [file] rather than blocking the turn
    except Exception as _scrub_err:
        logger.debug("scrub_file_ids_lookup_failed", error=str(_scrub_err)[:200])

    def _sub(m: re.Match[str]) -> str:
        return name_by_id.get(m.group(0).lower(), "[file]")

    return _VAULT_UUID_RE.sub(_sub, text)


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
    context_manifest: dict | None = None,
    inline_citations: list[dict] | None = None,
    thinking_blocks: list[str] | None = None,
    stop_reason: str = "end_turn",
    redactions: dict[str, int] | None = None,
    stream_id: str | None = None,
    # Tier-1 fix — turn-scoped tool results, including
    # dynamic-response tool calls (declare_multi_stage_plan,
    # declare_incomplete, emit_audience_variant). The persistence path
    # reads these to queue follow-on jobs and persist audience
    # variants. Callers that don't pass this default to the legacy
    # marker parser only.
    turn_tool_results: dict[str, list[dict[str, Any]]] | None = None,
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
    # M3.4 — the memory-spine manifest (what each layer recalled for this
    # turn). Distinct from ``citations``: citations is the provenance of
    # what was cited; the manifest is the layered "what I drew on" view
    # the transparency surface reads back.
    if context_manifest:
        asst_metadata["context_manifest"] = context_manifest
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

    # Phase H.6/H.7 — capture follow-up directives. Two sources, in
    # priority order:
    #   1. Tool calls (declare_multi_stage_plan, declare_incomplete,
    #      emit_audience_variant) — schema-validated, the canonical
    #      mechanism going forward.
    #   2. Inline marker parser ([PLAN:...]/[INCOMPLETE:...]/
    #      [AUDIENCE_VARIANT:...]) — legacy fallback for agents that
    #      haven't picked up the tools yet. The parser also strips
    #      stray markers from prose so the user-visible text is clean.
    from types import SimpleNamespace as _SN

    from cyrenza.pipeline._response_followups import parse_followup_intents

    # 2026-05-11 — visible-text surgery. Strip the four known
    # discipline-failure patterns BEFORE any other parsing runs, so
    # the followup-intent parser + marker stripper see clean prose
    # and the persisted message never contains them. Patterns
    # stripped: inline tool-arg JSON fences, tool-narration
    # preambles ("Reviewing the folder…"), duplicate Flags lines,
    # continuity-opener phrases ("Picking up from where we left
    # off…"). Empty-text and clean-text are no-ops.
    from cyrenza.pipeline._visible_surgery import apply_visible_surgery
    from cyrenza.tools.dynamic_response import get_captured_followups
    _surgery_text, _surgery_report = apply_visible_surgery(assistant_text or "")
    if _surgery_report.any_surgery_applied:
        logger.info(
            "visible_text_surgery_applied",
            agent_id=getattr(agent, "agent_id", None),
            model=model_id,
            inline_args_fences_stripped=_surgery_report.inline_args_fences_stripped,
            narration_lines_stripped=_surgery_report.narration_lines_stripped,
            continuity_opener_stripped=_surgery_report.continuity_opener_stripped,
            duplicate_flags_collapsed=_surgery_report.duplicate_flags_collapsed,
        )
        assistant_text = _surgery_text

    _followup_intents = parse_followup_intents(assistant_text or "")
    if _followup_intents.has_followups:
        assistant_text = _followup_intents.cleaned_text

    # Tool-call captures override / supplement marker output. When a
    # tool fired, that's the authoritative source; markers if any
    # stripped from prose still cleaned the visible text but their
    # parsed entries are NOT used (avoids double-queueing).
    _captured = None
    if turn_tool_results is not None:
        _captured = get_captured_followups(_SN(
            tool_results_this_turn=turn_tool_results,
        ))
        if (
            _captured.plan_stages
            or _captured.incomplete_intents
        ):
            # Tool path is canonical — replace marker output entirely.
            from cyrenza.pipeline._response_followups import (
                FollowupIntents as _FI,
            )
            from cyrenza.pipeline._response_followups import (
                IncompleteIntent as _II,
            )
            from cyrenza.pipeline._response_followups import (
                PlanStage as _PS,
            )
            _followup_intents = _FI(
                cleaned_text=assistant_text,
                plan_stages=[
                    _PS(
                        stage_index=s.stage_index,
                        eta_label=f"{s.eta_seconds}s",
                        eta_seconds=s.eta_seconds,
                        description=s.description,
                    )
                    for s in _captured.plan_stages
                ],
                incomplete_intents=[
                    _II(
                        waiting_on=i.waiting_on,
                        eta_seconds=i.eta_seconds,
                        promised_delivery=i.promised_delivery,
                    )
                    for i in _captured.incomplete_intents
                ],
            )

    _asst_key = _compute_message_idempotency_key(
        conversation_id=conv.id,
        role="assistant",
        sequence=next_seq + 1,
        tenant_id=auth.tenant_id,
        content=assistant_text or "",
    )

    # Phase H.6 — stamp matter_revision_at_write so the FE can later
    # compute "may be stale" badges by comparing to the matter's current
    # workplan revision. Best-effort read: if the request isn't matter-
    # anchored or the matter doesn't exist yet, the column stays NULL
    # and the staleness UI silently does nothing for this message.
    #
    # Tier-1 fix: this path uses a READ-ONLY matter lookup. The matter
    # is created by the chat pipeline's earlier ``resolve_matter`` (the
    # canonical create site) and by the routing override; if neither
    # ran, we don't create one here. A typo'd entity_id in a chat
    # request never pollutes the matters list with a permanent row.
    _matter_revision_at_write: int | None = None
    _ent_type_persist = (
        getattr(request, "entity_type", None) or ""
    ).strip().lower()
    _ent_id_persist = (getattr(request, "entity_id", None) or "").strip()
    if _ent_type_persist and _ent_id_persist:
        try:
            from cyrenza.matters import load_workplan as _lw
            from cyrenza.matters.resolver import find_matter as _fm
            _m = await _fm(
                tenant_id=auth.tenant_id,
                entity_type=_ent_type_persist,
                entity_id=_ent_id_persist,
                db=db,
            )
            if _m is not None:
                _wp = await _lw(_m.id, db=db)
                if _wp is not None:
                    _matter_revision_at_write = int(_wp.revision)
        # rationale: best-effort matter-revision stamp; missing stamp
        # only disables the staleness UI for this message, never blocks
        # persist
        except Exception as _exc:
            logger.debug(
                "phase_h6_matter_revision_stamp_failed",
                error=str(_exc)[:200],
            )

    # Phase H.6 — pick up the audience the request asked for so the
    # FE can show the audience badge + drive the toggle path.
    _audience: str | None = (
        getattr(request, "preferred_audience", None) or None
    )

    # Phase H.6 — when the response declared follow-ups, mark the
    # parent's followup_status='pending' so the FE renders the right
    # status badge until the follow-on lands.
    _followup_status: str | None = None
    if _followup_intents.has_followups:
        _followup_status = "pending"

    # 2026-05-11 — audience_variants persistence removed along with
    # the audience-variants feature (CLAUDE.md principle #1).

    # 2026-05-19 — final UUID scrubber. The prompt is disciplined to
    # keep file_ids out of visible text (see ``pipeline/context.py``'s
    # TOOL_INPUTS block); this is the belt-and-suspenders pass so the
    # persisted ``MessageRow.content`` cannot leak a UUID even if the
    # model echoes one. Unknown UUIDs degrade to a generic ``[file]``.
    assistant_text = await _scrub_visible_file_ids(
        assistant_text, auth.tenant_id, db,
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
        # 2026-05-20 — first-class citation persistence. Mirrors what
        # ``metadata_["inline_citations"]`` carries today (kept for
        # back-compat) but exposes the resolved list as a queryable
        # top-level column so a conversation reload can paint the
        # citation drawer without scanning the metadata grab-bag.
        citations=inline_citations if inline_citations else None,
        thinking_content=thinking_content or None,
        thinking_tokens=thinking_tokens,
        stop_reason=stop_reason,
        sequence=next_seq + 1,
        token_count=output_tokens,
        metadata_=asst_metadata if asst_metadata else {},
        idempotency_key=_asst_key,
        matter_revision_at_write=_matter_revision_at_write,
        audience=_audience,
        followup_status=_followup_status,
    )
    db.add(assistant_msg)

    # Phase H.6 — queue follow-on jobs. Stage 1 is delivered inline
    # (this assistant_msg); stages 2..N + every incomplete intent
    # become AsyncWorkQueueRow items. The matter must be linked for
    # the queue's matter_id FK; non-matter-anchored chats can't queue
    # follow-ons (the agent shouldn't be emitting them in that case
    # but we silently drop rather than crash).
    if (
        _followup_intents.has_followups
        and _ent_type_persist
        and _ent_id_persist
    ):
        try:
            from datetime import datetime as _dt
            from datetime import timedelta as _td

            from cyrenza.matters.resolver import find_matter as _fm_q
            from cyrenza.models import AsyncWorkQueueRow as _AWQR
            # Tier-1 fix: read-only matter lookup at the queue write
            # site too. The matter must already exist (the chat
            # pipeline's earlier resolve_matter is the canonical create
            # site). If it doesn't exist here, the agent emitted a
            # follow-up directive on a turn that wasn't matter-anchored
            # — skip the queue write rather than create a row.
            _matter_for_queue = await _fm_q(
                tenant_id=auth.tenant_id,
                entity_type=_ent_type_persist,
                entity_id=_ent_id_persist,
                db=db,
            )
            if _matter_for_queue is None:
                raise RuntimeError(
                    "matter not found for follow-up queue write"
                )
            _now_q = _dt.now(UTC)
            # Multi-stage: stage 2..N (stage 1 was the inline response).
            for stage in _followup_intents.plan_stages:
                if stage.stage_index <= 1:
                    continue
                claim_after = (
                    _now_q + _td(seconds=stage.eta_seconds)
                    if stage.eta_seconds and stage.eta_seconds > 0
                    else _now_q
                )
                db.add(_AWQR(
                    tenant_id=auth.tenant_id,
                    matter_id=_matter_for_queue.id,
                    agent_id=agent.agent_id,
                    trigger_kind="multi_stage_followup",
                    trigger_payload={
                        "parent_message_id": message_id,
                        "conversation_id": conv.id,
                        "stage_index": stage.stage_index,
                        "stage_description": stage.description,
                        "eta_label": stage.eta_label,
                        "audience": _audience,
                    },
                    status="queued",
                    claim_after_at=claim_after,
                ))
            # Incomplete: one queue entry per declared intent.
            for intent in _followup_intents.incomplete_intents:
                claim_after = (
                    _now_q + _td(seconds=intent.eta_seconds)
                    if intent.eta_seconds and intent.eta_seconds > 0
                    else _now_q
                )
                db.add(_AWQR(
                    tenant_id=auth.tenant_id,
                    matter_id=_matter_for_queue.id,
                    agent_id=agent.agent_id,
                    trigger_kind="incomplete_followup",
                    trigger_payload={
                        "parent_message_id": message_id,
                        "conversation_id": conv.id,
                        "waiting_on": intent.waiting_on,
                        "promised_delivery": intent.promised_delivery,
                        "audience": _audience,
                    },
                    status="queued",
                    claim_after_at=claim_after,
                ))
        # rationale: best-effort followup queue write; failure here only
        # means the user doesn't get the promised follow-on, which is
        # equivalent to the legacy behaviour — never block persist
        except Exception as _exc:
            logger.debug(
                "phase_h6_followup_queue_failed",
                error=str(_exc)[:200],
            )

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
            from cyrenza.observability import metrics as _metrics
            _metrics.record_stream_persist_idempotency_conflict()
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception:
            pass
        logger.info(
            "stream_persist_idempotency_conflict",
            conversation_id=conv.id,
            error=str(_ie)[:200],
        )

    # Phase G FE-recovery: finalize the streaming-snapshot row so the
    # /state endpoint serves status='completed' (vs. 'streaming' which
    # would imply still-active). The canonical assistant message just
    # landed above; the snapshot is now closing cohesion. Best-effort —
    # snapshot persistence must never break finalization.
    if stream_id:
        try:
            from cyrenza.pipeline.stream_persistence import (
                finalize_snapshot as _ss_finalize,
            )
            await _ss_finalize(
                session=db,
                stream_id=stream_id,
                final_content=assistant_text or "",
                final_tool_calls=tool_calls if tool_calls else None,
                final_thinking=thinking_content,
            )
        # rationale: snapshot persistence is best-effort; never block finalisation
        except Exception:
            pass
