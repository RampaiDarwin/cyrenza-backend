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
from typing import TYPE_CHECKING, Any

import structlog
from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.agents.registry import (
    AgentRegistry,
    LoadedAgent,
    is_cre_skill,
    public_agent_id,
    public_agent_name,
)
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
from cyrenza.pipeline.prompt import build_system_prompt
from cyrenza.pipeline.prov_streaming import StreamCitationBuffer
from cyrenza.tools.registry import get_tool_registry

if TYPE_CHECKING:
    from cyrenza.agents.router import RouteDecision, TenantContext

logger = structlog.get_logger(__name__)

MAX_TOOL_ROUNDS = 25
TITLE_MAX_LEN = 60
MAX_CONTINUATIONS = 6          # Max retries when stop_reason=max_tokens mid-text
MAX_CONSECUTIVE_TOOL_ERRORS = 3  # Break loop after N consecutive tool failures
TOOL_RESULT_MAX_CHARS = 16_000  # ~4K tokens — cap individual tool results for LLM context
COMPACTION_THRESHOLD = 0.75     # Compact messages when input > 75% of context window
OLD_RESULT_TRUNCATE = 500       # Aggressive truncation for tool results from old rounds
PROVIDER_THROTTLE_MAX_WAIT_SECONDS = 60  # cap one provider backoff at ~1 Azure 429 window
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
# dictionaries keyed by a stable join identifier. Professional production
# uses them to retain evidence metadata across Assistant rounds. The projection
# is thin — ~5-7 fields
# per row with title / snippet capped at 200 chars — so the turn's
# ctx stays under the 80KB budget during large evidence reviews.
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
    snippet_cap = 200

    if tool_name == "market_data" and data.get("items"):
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            marker = str(item.get("citation_marker") or "")
            if not marker.startswith("[COSTAR:") or not marker.endswith("]"):
                continue
            marker_body = marker[len("[COSTAR:"):-1]
            resource_id, separator, qualifier = marker_body.rpartition(":")
            if not separator or not resource_id or not qualifier:
                continue
            out.append({
                "provider": "costar",
                "resource_id": resource_id,
                "qualifier": qualifier,
                "display_name": (item.get("title") or "")[:200],
                "citation": marker,
                "url": item.get("url") or "",
                "snippet": (item.get("snippet") or "")[:snippet_cap],
                "fallback_reason": data.get("fallback_reason"),
            })
    elif tool_name == "market_data" and data.get("results"):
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
            projected = {
                "url_hash": compute_url_hash(url),
                "url": url,
                "title": (row.get("title") or "")[:200],
                "snippet": (row.get("snippet") or "")[:snippet_cap],
                "published_at": row.get("date") or row.get("published_at"),
                "domain": row.get("domain") or "",
                "trust_tier": row.get("trust_tier"),
            }
            fact_marker = str(row.get("fact_marker") or "")
            if fact_marker.startswith("[FACT:") and fact_marker.endswith("]"):
                fact_parts = fact_marker[len("[FACT:"):-1].split(":", 2)
                if len(fact_parts) == 3 and all(fact_parts):
                    projected.update({
                        "fact_id": fact_parts[0],
                        "source_id": fact_parts[1],
                        "kind": fact_parts[2],
                        "fact_text": (
                            row.get("snippet") or row.get("title") or ""
                        )[:snippet_cap],
                        "source_url": url,
                        "retrieved_at": (
                            row.get("date") or row.get("published_at")
                        ),
                    })
            out.append(projected)
    elif tool_name == "professional_work" and data.get("professional_work_id"):
        # Supports idempotent assistant execution inside one streamed turn.
        # Models may repeat a successful create call while synthesising the
        # final response; the tool can resolve the already-created assignment
        # from this compact, bounded record instead of creating a duplicate.
        out.append({
            "professional_work_id": data.get("professional_work_id"),
            "deal_id": data.get("deal_id"),
            "assignment_type": data.get("assignment_type"),
            "subject_type": data.get("subject_type"),
            "title": str(data.get("title") or "")[:200],
            "status": data.get("status"),
        })
    elif tool_name == "market_data" and data.get("url"):
        url = data.get("url") or ""
        if url:
            from cyrenza.tools.artifact_synthesis.provenance import (
                compute_url_hash,
            )
            out.append({
                "url_hash": compute_url_hash(url),
                "url": url,
                "title": (data.get("title") or "")[:200],
                "snippet": (data.get("text") or "")[:snippet_cap],
                "published_at": data.get("published_at"),
                "domain": data.get("domain") or "",
            })
    # Vault projections give provenance validation real chunk identifiers and
    # carry the filename, page, section path and preview needed for citations.
    elif tool_name == "vault_evidence" and data.get("results"):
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
                "preview": (hit.get("snippet") or "")[:snippet_cap],
            })
    elif tool_name == "vault_evidence" and data.get("chunks"):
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
                "preview": (ch.get("content") or ch.get("text") or "")[:snippet_cap],
            })
    elif tool_name == "vault_evidence":
        # Two modes: ``single_file`` (no per-chunk granularity — synthetic
        # whole-file entry; chunk_id == source_file_id, page 0) and
        # ``indexed_chunks`` (per-chunk entries already embedded as
        # [SRC:chunk_id:file_id:page] tags in the assembled content;
        # we don't enumerate them here because Vault evidence search and
        # chunk reads are the canonical claim-level surfaces).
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
                "preview": content_preview[:snippet_cap],
            })
    elif tool_name == "firm_intelligence":
        for row in data.get("records") or []:
            if not isinstance(row, dict) or not row.get("record_id"):
                continue
            out.append({
                "record_id": str(row["record_id"]),
                "record_type": str(row.get("record_type") or ""),
                "title": str(row.get("title") or "")[:200],
                "summary": str(row.get("summary") or "")[:snippet_cap],
                "citation_marker": str(row.get("citation_marker") or ""),
                "deal_id": str(row.get("deal_id") or ""),
            })
        if data.get("verification_query"):
            out.append({
                "verification_query": str(data.get("verification_query"))[:500],
                "verification_complete": bool(data.get("verification_complete")),
                "record_count": int(data.get("count") or 0),
                "prior_artifact_count": int(data.get("prior_artifact_count") or 0),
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
# The remaining entries cover filler that can appear after an internal
# max-token continuation.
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
    agent: LoadedAgent | None = None
    compiled: Any | None = None
    active_model_info: Any | None = None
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

        # Routing selects the primary capability for model configuration and
        # audit. The actual assignment may require several bounded capabilities;
        # compose their tools and operating instructions without exposing them
        # as separate assistants.
        from cyrenza.assistant.capability_composition import compose_capabilities

        _composition_tenant_ctx = await _build_tenant_context(
            request, auth, db, stream_id=stream_id, request_id=request_id,
        )
        _active_assignment_type = None
        if request.professional_context is not None:
            from sqlalchemy import select as _select

            from cyrenza.models import DealProfessionalWorkRow

            _active_work = await db.scalar(_select(DealProfessionalWorkRow).where(
                DealProfessionalWorkRow.id
                == request.professional_context.professional_work_id,
                DealProfessionalWorkRow.tenant_id == auth.tenant_id,
                DealProfessionalWorkRow.workspace_id == request.workspace_id,
                DealProfessionalWorkRow.deal_id == request.deal_id,
                DealProfessionalWorkRow.status != "cancelled",
            ))
            if _active_work is not None:
                _active_assignment_type = _active_work.assignment_type
        capability_composition = compose_capabilities(
            primary=agent,
            registry=registry,
            message=request.message or "",
            assignment_type=_active_assignment_type,
            disabled_agents=_composition_tenant_ctx.disabled_agents,
        )
        active_agent_spec = capability_composition.agent_spec
        active_tool_ids = list(capability_composition.tool_ids)
        logger.info(
            "capabilities_composed",
            primary=capability_composition.primary_id,
            capabilities=list(capability_composition.capability_ids),
            tools=active_tool_ids,
        )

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

        # Pre-turn intent classification runs once and may select a required
        # domain capability on round one. It never creates a separate
        # planning workflow or locks later conversation turns.
        # Fails open: on classifier outage the pipeline behaves
        # exactly as before (tool_choice=None => provider auto).
        try:
            from cyrenza.pipeline.intent_classifier import classify_intent
            _intent = await classify_intent(
                user_message=request.message or "",
                available_tools=active_tool_ids,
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
                    _corr_ent_type = "deal" if request.deal_id else None
                    _corr_ent_id = request.deal_id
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

        # Resolve firm context once and pass it to both prompt builds.
        # All resolved once and passed to both build_system_prompt calls.
        _t8_firm_knowledge_enabled = False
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
                entity_type="deal" if request.deal_id else None,
                entity_id=request.deal_id,
            )
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _mem_err:
            logger.debug(
                "memory_recall_for_prompt_failed",
                error=str(_mem_err)[:120],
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


        # 2c. Compile context — parallel fetch, PII redaction, budget packing, deterministic ordering
        compiled = await compile_context(
            tenant_id=auth.tenant_id,
            workspace_id=request.workspace_id,
            user_id=auth.user_id,
            conversation_id=request.conversation_id,
            vault_file_ids=all_vault_file_ids,
            query=request.message,
            system_prompt=build_system_prompt(
                active_agent_spec, [], request.context,
                firm_knowledge_enabled=_t8_firm_knowledge_enabled,
                memory_context=_t8_memory_context,
                firm_house_style=_t2_firm_house_style,
                firm_povs=_t8_firm_positions,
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

        # Load conversation for persistence reference and message history.
        conv, history, last_incomplete = await load_conversation_history(
            request.conversation_id, auth.tenant_id, db
        )

        # Vault workspace overview — give the agent a discoverable roadmap of
        # what's in the user's vault. Without this the agent often reports
        # "I don't see any files" because the prompt only surfaces ATTACHED
        # files (and a typical chat prompt has none). Top-level folders +
        # file counts is enough to let the Assistant target vault_evidence.
        _vault_overview: list[dict[str, Any]] = []
        try:
            from sqlalchemy import func as _vfunc
            from sqlalchemy import select as _vsel

            from cyrenza.models import (
                VaultFileRow as _VFile,
            )
            from cyrenza.models import (
                VaultFolderRow,
            )
            _folders_stmt = (
                _vsel(VaultFolderRow)
                .where(
                    VaultFolderRow.workspace_id == request.workspace_id,
                    VaultFolderRow.tenant_id == auth.tenant_id,
                    VaultFolderRow.parent_id.is_(None),
                    VaultFolderRow.deleted_at.is_(None),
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
        # rationale: Vault overview is best-effort; vault_evidence remains authoritative
        except Exception as _vo_err:
            logger.debug(
                "vault_overview_fetch_failed",
                error=str(_vo_err)[:200],
            )

        # 3. Build the current capability prompt and authoritative context.
        system_prompt = build_system_prompt(
            active_agent_spec, [], request.context,
            firm_knowledge_enabled=_t8_firm_knowledge_enabled,
            memory_context=_t8_memory_context,
            vault_overview=_vault_overview,
            firm_house_style=_t2_firm_house_style,
            firm_povs=_t8_firm_positions,
        )
        if compiled.system_context:
            # Delimiter shared with cache_control.cacheable_system_blocks
            # so the Anthropic provider splits the cacheable agent prefix
            # from this volatile per-turn context at exactly this boundary
            # (north-star pillar 5 — prompt caching). CONTEXT_CACHE_DELIMITER
            # is "\n\n## CONTEXT\n", preserving the prior wire format.
            from cyrenza.llm.cache_control import CONTEXT_CACHE_DELIMITER
            system_prompt += CONTEXT_CACHE_DELIMITER + compiled.system_context
        if request.deal_id:
            from cyrenza.cre.context import build_deal_context

            system_prompt += "\n\n" + await build_deal_context(
                db,
                tenant_id=auth.tenant_id,
                workspace_id=request.workspace_id,
                deal_id=request.deal_id,
                user_id=auth.user_id,
                tenant_role=getattr(auth, "role", "user") or "user",
                professional_context=request.professional_context,
            )

        # Ensure conversation exists before agentic loop (artifacts need the FK)
        if not conv:
            conv = ConversationRow(
                id=request.conversation_id or str(uuid.uuid4()),
                tenant_id=auth.tenant_id,
                workspace_id=request.workspace_id,
                user_id=auth.user_id,
                deal_id=request.deal_id,
                metadata_={
                    "active_professional_context": (
                        request.professional_context.model_dump(mode="json")
                        if request.professional_context is not None
                        else None
                    ),
                } if request.professional_context is not None else {},
                agent_id=public_agent_id(agent),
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

        # Keep the authoritative identifier as a scalar for the rest of the
        # stream. Tools legitimately commit their domain mutations using this
        # session; an ORM row may therefore be expired between model rounds.
        # The pipeline must not trigger implicit async database IO by reading
        # ``conv.id`` after such a boundary.
        conversation_row_id = conv.id

        # If the last assistant message was interrupted and the user is asking
        # to continue, replace their bare message with an explicit continuation
        # prompt so the LLM knows exactly where to resume.
        effective_message = request.message

        # Structured choices become model-visible only after the authenticated
        # user response resolves a durable, scoped action request. This records
        # the user's answer; it does not execute any reserved approval.
        _choice = getattr(request, "choice_response", None)
        if _choice is not None:
            try:
                from cyrenza.assistant.user_actions import (
                    UserActionResolutionError,
                    resolve_user_action,
                    resolved_action_model_context,
                )

                _resolved_action = await resolve_user_action(
                    db,
                    response=_choice,
                    tenant_id=auth.tenant_id,
                    workspace_id=request.workspace_id,
                    conversation_id=conv.id,
                    user_id=auth.user_id,
                )
                effective_message = (
                    (request.message or "")
                    + "\n\n"
                    + resolved_action_model_context(_resolved_action)
                )
                logger.info(
                    "user_action_response_resolved",
                    choice_id=_resolved_action.id,
                    option_id=_resolved_action.selected_option_id,
                    stream_id=stream_id,
                )
            except UserActionResolutionError as _ce:
                logger.warning(
                    "user_action_response_rejected",
                    choice_id=getattr(_choice, "choice_id", None),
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
            history, effective_message, active_agent_spec,
        )

        # 4. Build tool definitions
        tool_registry = get_tool_registry()
        tool_defs = tool_registry.get_anthropic_tools(active_tool_ids)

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
        # Skips: agentic loop multi-round overhead,
        # tool-chip noise, narration_template work. The result IS the
        # response — fastest viable path for "what is X?" style turns.
        _is_fast_path = bool(
            getattr(_intent, "intent", "") == "chat"
            and not getattr(_intent, "artifact_expected", False)
            and not getattr(_intent, "has_required_tools", False)
            and float(getattr(_intent, "confidence", 0.0) or 0.0) >= 0.7
        )
        _fast_path_max_rounds = 1 if _is_fast_path else MAX_TOOL_ROUNDS
        if _is_fast_path:
            tool_defs = []
            logger.info(
                "fast_path_enabled",
                intent=_intent.intent,
                confidence=_intent.confidence,
                stream_id=stream_id,
            )

        # 5. Resolve model + thinking before emitting events
        # Resolve model: request override > agent capability tier > default
        capability_tier = active_agent_spec.get("model", {}).get("capability_tier", "advanced")
        if request.model:
            active_model_info = get_model(request.model)
        else:
            active_model_info = resolve_model(capability_tier)

        # Resolve thinking: enabled per agent archetype, automatic depth via adaptive thinking
        agent_model_cfg = active_agent_spec.get("model", {})
        _thinking_enabled = request.thinking if request.thinking is not None else agent_model_cfg.get("thinking", False)
        _thinking_budget: int | None = None
        _thinking_effort: str | None = None

        if _thinking_enabled and active_model_info.supports_thinking:
            if active_model_info.supports_adaptive_thinking:
                # Adaptive thinking (Opus 4.6, Sonnet 4.6): Claude self-allocates
                # reasoning depth per round. We signal effort level, not token count.
                # The model skips thinking on trivial rounds and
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

        # Capability selection is internal. Routing detail belongs in metrics
        # and audit records, not in the user-facing stream.

        # Durability boundary: the conversation, the user's instruction, and
        # the recovery snapshot must exist before model execution becomes
        # visible to the client.  Previously all three lived in the streaming
        # request transaction until finalisation.  A reload during thinking
        # could therefore leave a named conversation with zero messages and no
        # recoverable snapshot.
        _conversation_was_empty = conv.message_count == 0
        _user_message_sequence = await _persist_turn_start(
            db=db,
            auth=auth,
            request=request,
            agent=agent,
            conv=conv,
            message_id=message_id,
            stream_id=stream_id,
            model_id=active_model_info.model_id,
            vault_file_ids=all_vault_file_ids or None,
            vault_folder_ids=(
                list(request.vault_folder_ids)
                if request.vault_folder_ids else None
            ),
            inline_files=inline_files or None,
        )

        # Emit message_start only after the instruction and recovery record
        # are committed.  If that commit fails, the turn fails closed instead
        # of performing work whose initiating instruction can be lost.
        _thinking_active = _thinking_budget is not None or _thinking_effort is not None
        yield message_start(
            stream_id, message_id, public_agent_id(agent),
            active_model_info.model_id,
            conversation_id=conversation_row_id,
            thinking_enabled=_thinking_active,
            request_id=request_id,
            agent_name=public_agent_name(agent),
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
        # Phase G FE-recovery: the snapshot is created by
        # ``_persist_turn_start`` before MESSAGE_START. Incremental updates are
        # still throttled, but recovery no longer depends on a first text
        # delta (which can arrive long after thinking begins).
        _snapshot_started = True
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
        # Discipline (2026-05): number of announce-without-tool retries
        # already issued this turn. See ``_announce_without_tool.py``.
        # Capped at MAX_ANNOUNCE_REMEDIATION_RETRIES (1) — a model
        # that violates twice has demonstrated it isn't going to self-
        # correct.
        _announce_remediation_retries_used = 0
        # 2026-05-11 — past-tense fabrication retries used this turn.
        # Catches "I searched the vault" / "I found three items" claims
        # made in turns with zero tool calls. Mirror of the announce-
        # without-tool gate but past-tense; gated whole-turn (not per
        # round) so legitimate recap prose doesn't false-positive.
        _past_tense_remediation_retries_used = 0
        # #28 (2026-06-05) — Verification-Before-Denial retries used this
        # turn. Catches a categorical denial of prior firm work made
        # without a Firm Intelligence search this turn. See
        # cyrenza/pipeline/_denial_verification_gate.py.
        _denial_verification_retries_used = 0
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
                _conversation_was_empty
                or _existing_is_truncation_fallback
            )
        )
        if _needs_title:
            _title_task_start = _time.monotonic()
            # supervised: awaited below; failures surface via task.exception()
            _title_task = asyncio.create_task(
                _generate_title_inline(request.message, settings.anthropic_api_key)
            )

        # Timing for disconnect checks and heartbeats
        last_disconnect_check = _time.monotonic()
        last_heartbeat = _time.monotonic()
        disconnect_check_interval = 0.1  # 100ms

        # T12.P1 — turn-level tool-result log. Populated after every
        # tool execution with a COMPACT projection (url_hash, title,
        # snippet, published_at, domain, trust_tier — ~400 bytes per
        # row). Downstream tools in later rounds read this dict to
        # enrich professional work products with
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
            _llm_temp = active_agent_spec.get("model", {}).get("temperature", 0.2)
            _llm_max = active_agent_spec.get("model", {}).get("max_tokens", settings.anthropic_max_tokens)

            # Per-round thinking strategy:
            #
            # ADAPTIVE (4.6 models): effort is consistent across rounds. The model
            # itself decides to skip thinking on trivial rounds and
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
            _round_tool_choice: str | dict[str, str] | None = None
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

                    # Periodic disconnect check for the active Home request.
                    if http_request and (now - last_disconnect_check) >= disconnect_check_interval:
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
                                        user_message_sequence=_user_message_sequence,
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
                            # Give the frontend a stable domain label as soon as
                            # the tool block opens; the executing event later
                            # refines it with the completed input.
                            try:
                                from cyrenza.pipeline.tool_display import (
                                    make_tool_display_label as _mk_label_cb,
                                )
                                _initial_label = _mk_label_cb(event.tool_name, {})
                            # rationale: display label is advisory; failure must not break the stream
                            except Exception:
                                _initial_label = ""
                            # Silent-tool gate (2026-05-11) — suppress
                            # the user-facing chip SSE for internal
                            # internal mechanisms. The model-facing registry
                            # contains only authoritative domain actions.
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
                                    record_tool_json_parse_failed(tool_name=current_tool_name or "unknown")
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
                                    record_tool_json_parse_failed(tool_name=current_tool_name or "unknown")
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
                if continuation_count > 0:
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

            # Continuation rounds after max_tokens sometimes re-emit the last sentence of the prior
            # round, or open with "Sure, continuing where I left off…".
            # Strip both before persisting. Tool-call multi-rounds use
            # plain concat — the model's NEW analysis after a tool
            # result is genuinely new text.
            if continuation_count > 0:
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
                        used_tokens=int(_llm_max),
                        budget=int(_llm_max),
                        usage_pct=100,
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
                # retry forces the model to search Firm Intelligence (and
                # ground/correct) or soften the categorical denial. The
                # post-finalize chat reviewer remains the nuanced backstop.
                from cyrenza.pipeline._denial_verification_gate import (
                    MAX_DENIAL_VERIFICATION_RETRIES,
                )
                from cyrenza.pipeline._denial_verification_gate import (
                    build_remediation_messages as _build_denial_retry,
                )
                from cyrenza.pipeline._denial_verification_gate import (
                    detect as _detect_denial,
                )
                from cyrenza.pipeline._denial_verification_gate import (
                    turn_has_completed_verification as _has_fi_verification,
                )
                _denial_check = _detect_denial(
                    assistant_text=accumulated_text,
                    turn_called_verification_tool=_has_fi_verification(
                        _turn_tool_results,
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
                conversation_id=conversation_row_id,
                message_id=message_id,
                accumulated_text=accumulated_text,
                system_prompt=system_prompt,
                settings=settings,
                tool_registry=tool_registry,
                tracer=_tracer,
                truncate_max_chars=TOOL_RESULT_MAX_CHARS,
                compact_for_turn_log=_compact_tool_result_for_turn_log,
                round_no=_round,
                stop_reason=stop_reason,
                stop_reason_max_tokens=StopReason.MAX_TOKENS,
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
                ForcedCompletionOutcome,
            )
            from cyrenza.pipeline._finalization import (
                run_forced_completion_round as _run_fc,
            )
            # Stash MAX_TOOL_ROUNDS on the agent object so the helper's
            # log line stays informative without inventing a parameter.
            agent._max_tool_rounds_for_log = MAX_TOOL_ROUNDS  # type: ignore[attr-defined]  # noqa: B010
            _fc_outcome: ForcedCompletionOutcome | None = None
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
            ):
                if isinstance(_fc_ev, ForcedCompletionOutcome):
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
            CitationFlushOutcome,
        )
        from cyrenza.pipeline._finalization import (
            flush_citation_buffer_with_orphan_detection as _flush_cit,
        )
        _cit_outcome: CitationFlushOutcome | None = None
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
            if isinstance(_cit_ev, CitationFlushOutcome):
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

        # The auxiliary-context manifest records workspace context, evidence,
        # controlled personal preferences and conversation context used for
        # this turn. Persisted to MessageRow.metadata so the transparency view
        # reads the true record rather than recomputing it.
        _ctx_manifest: dict | None = None
        try:
            if compiled:
                from cyrenza.pipeline.context import build_context_manifest
                _ctx_manifest = build_context_manifest(compiled)
            if request.deal_id:
                from cyrenza.cre.context import build_active_context_manifest

                _ctx_manifest = _ctx_manifest or {
                    "items": [],
                    "by_layer": {},
                    "total_tokens": 0,
                    "token_budget": 0,
                    "degraded_reason": None,
                }
                _ctx_manifest["active_context"] = (
                    await build_active_context_manifest(
                        db,
                        tenant_id=auth.tenant_id,
                        workspace_id=request.workspace_id,
                        deal_id=request.deal_id,
                        professional_context=request.professional_context,
                    )
                )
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
            # Domain tools may have committed the shared session and expired
            # ConversationRow. Refresh explicitly in async context before the
            # persistence helper reads or updates conversation attributes.
            await db.refresh(conv)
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
                user_message_sequence=_user_message_sequence,
            )
            await db.commit()
            _persist_ok = True
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _persist_err:
            await db.rollback()
            _persist_ok = False
            logger.error(
                "conversation_persist_failed", error=str(_persist_err),
                conversation_id=conversation_row_id,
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
        # omission, categorical denials without Firm Intelligence verification,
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
                        call.get("name") == "professional_production"
                        and not call.get("result_is_error")
                        and (call.get("input") or {}).get("action") == "produce"
                        for call in all_tool_calls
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
            # Preserve auxiliary-context provenance on live and restored turns.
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
        assert len(round_token_counts) <= MAX_TOOL_ROUNDS
        logger.info(
            "pipeline_metrics",
            time_to_first_token_ms=round(ttft, 1) if ttft else None,
            total_stream_duration_ms=round(pipeline_duration, 1),
            total_rounds=len(round_token_counts),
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
                conversation_id=request.conversation_id or conversation_row_id,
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
                         conversation_id=conversation_row_id)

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
        if _partial and agent is not None:
            try:
                await _persist(
                    db=db, auth=auth, request=request,
                    agent=agent, conv=conv,
                    message_id=message_id, user_message=request.message,
                    assistant_text=_partial,
                    tool_calls=locals().get("all_tool_calls", []),
                    input_tokens=_in, output_tokens=_out,
                    model_id=active_model_info.model_id if active_model_info is not None else None,
                    thinking_content=locals().get("accumulated_thinking") or None,
                    thinking_tokens=locals().get("total_thinking_tokens", 0),
                    provenance_records=locals().get("_prov"),
                    context_manifest=locals().get("_ctx_manifest"),
                    inline_citations=_t_citations or None,
                    stop_reason="timeout",
                    redactions=(
                        compiled.redaction_report
                        if compiled is not None
                        else None
                    ) or None,
                    stream_id=stream_id,
                    user_message_sequence=locals().get("_user_message_sequence"),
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
        if _partial and agent is not None:
            try:
                await _persist(
                    db=db, auth=auth, request=request,
                    agent=agent, conv=conv,
                    message_id=message_id, user_message=request.message,
                    assistant_text=_partial,
                    tool_calls=locals().get("all_tool_calls", []),
                    input_tokens=_in, output_tokens=_out,
                    model_id=active_model_info.model_id if active_model_info is not None else None,
                    thinking_content=locals().get("accumulated_thinking") or None,
                    thinking_tokens=locals().get("total_thinking_tokens", 0),
                    provenance_records=locals().get("_prov"),
                    context_manifest=locals().get("_ctx_manifest"),
                    inline_citations=_e_citations or None,
                    stop_reason="error",
                    redactions=(
                        compiled.redaction_report
                        if compiled is not None
                        else None
                    ) or None,
                    stream_id=stream_id,
                    user_message_sequence=locals().get("_user_message_sequence"),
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
                        model_id=active_model_info.model_id if active_model_info else None,
                        thinking_content=locals().get("accumulated_thinking") or None,
                        thinking_tokens=locals().get("total_thinking_tokens", 0),
                        inline_citations=_sn_citations or None,
                        stop_reason="disconnect",
                        redactions=(
                            compiled.redaction_report
                            if compiled is not None
                            else None
                        ) or None,
                        stream_id=stream_id,
                        user_message_sequence=locals().get("_user_message_sequence"),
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
    # non-streaming chat previously got back ids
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
    # non-streaming Home chat never hides a total provider outage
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
    "  Atlantic Quarter Underwriting\n"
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

    # Do not present the original instruction as a fresh instruction to the
    # title model.  Short question turns such as "explain debt yield" were
    # occasionally answered instead of named.  The explicit data boundary
    # makes the message the subject of the naming task, not the task itself.
    msgs = [{
        "role": "user",
        "content": (
            "Name the conversation represented by the text below. Return only "
            "a concise title.\n\n<conversation_text>\n"
            f"{user_message[:500]}\n"
            "</conversation_text>"
        ),
    }]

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
            # The provider must return a title, not begin answering the user's
            # original question.  Eight words accommodates CRE names while
            # rejecting the prose fragments that created broken sidebar names.
            if title and 2 <= len(title.split()) <= 8:
                logger.debug("title_generated", title=title, model=model.model_id)
                return title
            if title:
                logger.debug(
                    "title_generation_rejected_non_title",
                    model=model.model_id,
                    word_count=len(title.split()),
                )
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
      - TenantRow.settings.disabled_agents
      - WorkspaceRow.settings.default_agent_id

    The result is a frozen dataclass that the router never mutates. It's the
    single source of tenant-scoped truth for one routing call.
    """
    from cyrenza.agents.router import TenantContext
    from cyrenza.models import TenantRow, WorkspaceRow

    disabled_agents: list[str] = []
    workspace_default_agent: str | None = None

    # Tenant-level entitlements
    if db and auth.tenant_id:
        try:
            tenant = await db.get(TenantRow, auth.tenant_id)
            if tenant:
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
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception as _e:
            logger.debug("workspace_context_load_failed", error=str(_e)[:200])

    return TenantContext(
        tenant_id=auth.tenant_id,
        disabled_agents=disabled_agents,
        workspace_id=request.workspace_id,
        workspace_default_agent=workspace_default_agent,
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
      2. Auto-route the current request — tenant filtering enforced in the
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

    # Route every non-explicit turn from its current professional purpose.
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
) -> list[dict[str, Any]]:
    """Assemble the current conversation and new input."""
    messages: list[dict[str, Any]] = list(history)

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


def _build_user_message_attachments(
    *,
    vault_file_ids: list[str] | None,
    vault_folder_ids: list[str] | None,
    inline_files: list[dict] | None,
) -> dict[str, Any] | None:
    """Return the durable, content-free attachment manifest for a turn."""
    if not (vault_file_ids or vault_folder_ids or inline_files):
        return None
    attachments: dict[str, Any] = {}
    if vault_file_ids:
        attachments["vault_file_ids"] = vault_file_ids
    if vault_folder_ids:
        attachments["vault_folder_ids"] = vault_folder_ids
    if inline_files:
        # Inline bytes belong to the request boundary, not MessageRow.  The
        # durable instruction records only the user-visible file identity.
        attachments["inline_files"] = [
            {
                "filename": item.get("filename", ""),
                "content_type": item.get("content_type", ""),
                "size_bytes": item.get("size_bytes", 0),
            }
            for item in inline_files
        ]
    return attachments


async def _persist_turn_start(
    *,
    db: AsyncSession,
    auth: AuthContext,
    request: ChatRequest,
    agent: LoadedAgent,
    conv: ConversationRow,
    message_id: str,
    stream_id: str,
    model_id: str | None,
    vault_file_ids: list[str] | None,
    vault_folder_ids: list[str] | None,
    inline_files: list[dict] | None,
) -> int:
    """Commit the instruction and recovery record before model execution.

    The accepted user instruction is the start of a professional-production
    turn.  It must survive navigation, client disconnect, provider latency,
    and process interruption independently of the eventual assistant output.
    """
    from sqlalchemy import select

    next_sequence = int(conv.message_count or 0) + 1
    idempotency_key = _compute_message_idempotency_key(
        conversation_id=conv.id,
        role="user",
        sequence=next_sequence,
        tenant_id=auth.tenant_id,
        content=request.message or "",
    )
    existing = await db.scalar(
        select(MessageRow).where(
            MessageRow.tenant_id == auth.tenant_id,
            MessageRow.conversation_id == conv.id,
            MessageRow.idempotency_key == idempotency_key,
        )
    )
    if existing is None:
        db.add(MessageRow(
            conversation_id=conv.id,
            tenant_id=auth.tenant_id,
            role="user",
            content=request.message or "",
            sequence=next_sequence,
            token_count=_estimate_tokens(request.message or ""),
            attachments=_build_user_message_attachments(
                vault_file_ids=vault_file_ids,
                vault_folder_ids=vault_folder_ids,
                inline_files=inline_files,
            ),
            metadata_={
                "stream_id": stream_id,
                "turn_state": "accepted",
            },
            idempotency_key=idempotency_key,
        ))
    else:
        next_sequence = existing.sequence

    conv.message_count = max(int(conv.message_count or 0), next_sequence)
    if is_cre_skill(agent):
        conv.agent_id = public_agent_id(agent)

    from cyrenza.pipeline.stream_persistence import (
        fetch_snapshot,
        start_snapshot,
    )

    await start_snapshot(
        session=db,
        stream_id=stream_id,
        tenant_id=auth.tenant_id,
        conversation_id=conv.id,
        message_id=message_id,
        user_id=auth.user_id,
        agent_id=agent.agent_id,
        model=model_id,
    )
    await db.flush()
    snapshot = await fetch_snapshot(
        session=db,
        stream_id=stream_id,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    if snapshot is None:
        raise RuntimeError("Unable to establish durable stream recovery state")
    await db.commit()
    return next_sequence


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
    turn_tool_results: dict[str, list[dict[str, Any]]] | None = None,
    user_message_sequence: int | None = None,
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
            deal_id=request.deal_id,
            metadata_={
                "active_professional_context": (
                    request.professional_context.model_dump(mode="json")
                    if request.professional_context is not None
                    else None
                ),
            } if request.professional_context is not None else {},
            agent_id=public_agent_id(agent),
            # Sanitised so the safety-net title also never carries
            # markdown / quotes / "Title:" prefixes through to the FE.
            title=_generate_title_fallback(
                user_message or "", max_len=TITLE_MAX_LEN,
            ),
        )
        db.add(conv)

    if is_cre_skill(agent):
        conv.agent_id = public_agent_id(agent)

    # New turns persist the user instruction before model execution.  Legacy
    # and direct helper callers may still ask _persist to write both sides of
    # the turn atomically, so retain that path when no sequence is supplied.
    if user_message_sequence is None:
        next_seq = int(conv.message_count or 0) + 1
        _user_key = _compute_message_idempotency_key(
            conversation_id=conv.id,
            role="user",
            sequence=next_seq,
            tenant_id=auth.tenant_id,
            content=user_message or "",
        )
        db.add(MessageRow(
            conversation_id=conv.id,
            tenant_id=auth.tenant_id,
            role="user",
            content=user_message,
            sequence=next_seq,
            token_count=input_tokens,
            attachments=_build_user_message_attachments(
                vault_file_ids=vault_file_ids,
                vault_folder_ids=vault_folder_ids,
                inline_files=inline_files,
            ),
            idempotency_key=_user_key,
        ))
    else:
        from sqlalchemy import select

        next_seq = user_message_sequence
        user_msg = await db.scalar(
            select(MessageRow).where(
                MessageRow.tenant_id == auth.tenant_id,
                MessageRow.conversation_id == conv.id,
                MessageRow.role == "user",
                MessageRow.sequence == next_seq,
            )
        )
        if user_msg is None:
            raise RuntimeError("Durable user instruction is missing")
        user_msg.token_count = input_tokens
        user_msg.attachments = _build_user_message_attachments(
            vault_file_ids=vault_file_ids,
            vault_folder_ids=vault_folder_ids,
            inline_files=inline_files,
        )
        user_metadata = dict(user_msg.metadata_ or {})
        user_metadata["turn_state"] = "completed"
        user_msg.metadata_ = user_metadata

    # Save assistant message
    asst_metadata: dict[str, Any] = {
        # Agent identity — used by frontend for avatar gradients, agent name
        # display, and industry-based styling after page reload.
        "agent_id": public_agent_id(agent),
        "agent_name": public_agent_name(agent),
        "industry": agent.industry,
    }
    if is_cre_skill(agent):
        asst_metadata["skill_id"] = agent.agent_id
        asst_metadata["skill_name"] = agent.name
    if provenance_records:
        asst_metadata["citations"] = provenance_records
    # The auxiliary-context manifest for this turn. Distinct from
    # ``citations``: citations is the provenance of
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
        if turn_tool_results:
            from cyrenza.pipeline._finalization import enrich_citation_dict

            inline_citations = [
                enrich_citation_dict(dict(citation), turn_tool_results)
                for citation in inline_citations
            ]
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

    from cyrenza.pipeline._visible_surgery import apply_visible_surgery
    assistant_text, surgery_report = apply_visible_surgery(assistant_text or "")
    if surgery_report.any_surgery_applied:
        logger.info("visible_text_surgery_applied", agent_id=getattr(agent, "agent_id", None), model=model_id)

    _asst_key = _compute_message_idempotency_key(
        conversation_id=conv.id,
        role="assistant",
        sequence=next_seq + 1,
        tenant_id=auth.tenant_id,
        content=assistant_text or "",
    )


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
        agent_id=public_agent_id(agent),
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
