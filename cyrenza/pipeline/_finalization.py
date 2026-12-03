"""PR-S3 — extracted forced-completion + citation finalization helpers.

Two natural blocks at the end of the agentic loop in
``run_pipeline``:

  1. **Forced-completion round** (~85 lines). When the
     ``MAX_TOOL_ROUNDS`` ``for...else`` exhausts without a normal
     break, force one final stream with ``tools=None`` so the model
     MUST produce text. PR4.E1 added the defensive
     ``_unexpected_tool_use_seen`` counter for the case where a
     provider returns tool_use blocks despite ``tools=None``.

  2. **Citation buffer flush + orphan detection** (~120 lines).
     After the loop, drain any text the buffer was holding back as a
     possibly-incomplete marker, emit final ``citation_delta``
     frames, then cross-check every emitted marker against the
     ids that actually appeared in tool results this turn (orphan
     detection — ticks ``cyrenza_stream_citation_orphan_total`` and
     flags the citation dict so the FE renders ``[?]``).

Each helper is an async generator that yields SSE strings AND a
final dataclass sentinel. Caller picks via ``isinstance`` and
updates loop-local scalars from the sentinel. Same contract as
PR-S1's ``execute_round_tool_calls``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import structlog

from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
from cyrenza.pipeline.events import (
    ContentBlockType,
    content_block_delta,
    content_block_start,
    content_block_stop,
    safety_warning,
)

logger = structlog.get_logger(__name__)


@dataclass
class ForcedCompletionOutcome:
    """Returned via the final sentinel-yield from
    :func:`run_forced_completion_round`. Caller updates scalars."""
    new_block_index: int
    new_accumulated_text: str
    new_output_tokens_delivered: int
    new_total_input_tokens: int
    new_total_output_tokens: int


async def run_forced_completion_round(
    *,
    active_model_info: Any,
    system_prompt: str,
    messages: list[dict[str, Any]],
    llm_temp: float,
    llm_max: int,
    thinking_budget: int | None,
    thinking_effort: str | None,
    citation_buffer: Any,  # StreamCitationBuffer
    accumulated_text: str,
    output_tokens_delivered: int,
    total_input_tokens: int,
    total_output_tokens: int,
    block_index: int,
    stream_id: str,
    agent: Any,
    estimate_tokens: Any,  # callable: (text) -> int
    metrics: Any,  # cyrenza.observability.metrics module
    stream_with_fallback: Any,  # callable
    tenant_id: str,
    turn_tool_results: dict[str, list[dict[str, Any]]] | None = None,
    prose_basis_fn: Any = None,
    prose_review_state: Any = None,
) -> AsyncIterator[Any]:
    """Force one final round with ``tools=None`` so the model MUST
    produce a text response. Yields SSE strings; ends with a
    :class:`ForcedCompletionOutcome` sentinel.

    PR4.E1 — counts unexpected ``tool_use`` blocks emitted on this
    final round (provider should NOT emit them when tools=None);
    on non-zero, logs + ticks
    ``cyrenza_max_rounds_unexpected_tool_use_total`` + emits a
    ``safety_warning`` SSE frame so the regression is visible
    instead of silently dropped.

    On any exception during the stream, logs ``forced_completion_failed``
    and returns the outcome with whatever state had accumulated
    before the failure. Mirrors the inline behaviour byte-for-byte.
    """
    logger.warning(
        "max_tool_rounds_reached",
        rounds=getattr(agent, "_max_tool_rounds_for_log", 25),
        agent_id=agent.agent_id,
    )
    try:
        event_iter, _new_model_info, _new_provider = await stream_with_fallback(
            model=active_model_info,
            system_prompt=system_prompt,
            messages=messages,
            tools=None,  # No tools — force text output
            temperature=llm_temp,
            max_tokens=llm_max,
            thinking_budget=thinking_budget,
            thinking_effort=thinking_effort,
        )
        if prose_basis_fn is not None:
            from cyrenza.pipeline._chat_reviewer import guard_prose

            event_iter = guard_prose(event_iter, state=prose_review_state, basis_fn=prose_basis_fn,
                                     allow_intent_progress=False)
        # PR4.E1 defensive counter — see module docstring.
        _unexpected_tool_use_seen = 0
        async for event in event_iter:
            if isinstance(event, BlockStart) and event.block_type == "text":
                yield content_block_start(stream_id, block_index, ContentBlockType.TEXT).to_sse()
            elif isinstance(event, BlockStart) and event.block_type == "tool_use":
                _unexpected_tool_use_seen += 1
            elif isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                # Phase 1 — same citation-buffer treatment as the
                # main streaming path. Forced completion is still
                # the model's visible output, so any markers it
                # emits need the same substitution + aggregation.
                clean_text, new_citations = citation_buffer.feed(event.text)
                if clean_text:
                    accumulated_text += clean_text
                    output_tokens_delivered += estimate_tokens(clean_text)
                    yield content_block_delta(
                        stream_id, block_index, "text_delta", text=clean_text,
                    ).to_sse()
                from cyrenza.security.citation_handle import (
                    to_wire_citation as _twc,
                )
                for _cit in new_citations:
                    _d = _cit.as_dict()
                    if turn_tool_results is not None:
                        enrich_citation_dict(_d, turn_tool_results)
                    yield content_block_delta(
                        stream_id, block_index, "citation_delta",
                        citation=_twc(_d, tenant_id=tenant_id),
                    ).to_sse()
                    try:
                        metrics.record_stream_citation_emitted(kind=_cit.kind)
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
                    "Additional work could not be carried out in this response. "
                    "It must not be treated as completed."
                ),
            ).to_sse()
    # rationale: agentic loop — optional feature failures must degrade, not crash the stream
    except Exception as e:
        logger.warning("forced_completion_failed", error=str(e))

    yield ForcedCompletionOutcome(
        new_block_index=block_index,
        new_accumulated_text=accumulated_text,
        new_output_tokens_delivered=output_tokens_delivered,
        new_total_input_tokens=total_input_tokens,
        new_total_output_tokens=total_output_tokens,
    )


@dataclass
class CitationFlushOutcome:
    """Returned via the final sentinel-yield from
    :func:`flush_citation_buffer_with_orphan_detection`."""
    new_accumulated_text: str
    new_output_tokens_delivered: int
    inline_citations: list[dict[str, Any]]


def enrich_citation_dict(
    citation_dict: dict[str, Any],
    turn_tool_results: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Mutate ``citation_dict`` in-place with FE-renderable metadata
    looked up from this turn's projected tool results.

    For PROV citations: adds ``filename`` / ``section_path`` /
    ``preview`` resolved from the Vault evidence projection.
    For WEB citations: adds ``title`` / ``snippet`` / ``published_at``
    resolved from the web projector entries.

    The lookup is identifier-keyed (PROV by ``chunk_id``, WEB by
    ``url_hash``) so the FE can render the citation drawer
    immediately on receipt of the ``citation_delta`` SSE frame —
    no extra REST call required.

    Returns the same dict (for chaining) so the caller can
    ``yield ... citation=enrich_citation_dict(...)``.
    """
    kind = citation_dict.get("kind", "prov")
    if kind == "prov":
        target_id = citation_dict.get("chunk_id") or ""
        if not target_id:
            return citation_dict
        for _results in turn_tool_results.values():
            for _r in _results:
                if not isinstance(_r, dict):
                    continue
                if _r.get("chunk_id") == target_id:
                    if _r.get("filename"):
                        citation_dict["filename"] = _r["filename"]
                    if _r.get("section_path"):
                        citation_dict["section_path"] = _r["section_path"]
                    if _r.get("preview"):
                        citation_dict["preview"] = _r["preview"]
                    return citation_dict
    elif kind == "web":
        target_id = citation_dict.get("url_hash") or ""
        if not target_id:
            return citation_dict
        for _results in turn_tool_results.values():
            for _r in _results:
                if not isinstance(_r, dict):
                    continue
                if _r.get("url_hash") == target_id:
                    if _r.get("title"):
                        citation_dict["title"] = _r["title"]
                    if _r.get("snippet"):
                        citation_dict["preview"] = _r["snippet"]
                    if _r.get("published_at"):
                        citation_dict["published_at"] = _r["published_at"]
                    if _r.get("url"):
                        citation_dict["url"] = _r["url"]
                    return citation_dict
    return citation_dict


async def flush_citation_buffer_with_orphan_detection(
    *,
    citation_buffer: Any,
    accumulated_text: str,
    output_tokens_delivered: int,
    block_index: int,
    stream_id: str,
    agent: Any,
    turn_tool_results: dict[str, list[dict[str, Any]]],
    estimate_tokens: Any,  # callable: (text) -> int
    metrics: Any,
    tenant_id: str,
) -> AsyncIterator[Any]:
    """Drain the citation buffer's held-back text + emit final
    citation frames, then cross-check every citation's identifier
    against the ids that appeared in tool results this turn. Marks
    orphans on the citation dict so the FE renders ``[?]``; ticks
    ``cyrenza_stream_citation_orphan_total`` per orphan.

    Yields SSE; ends with a :class:`CitationFlushOutcome` sentinel.
    """
    # Phase 1 — drain the citation buffer. Any text that was held
    # back as a possibly-incomplete marker gets one more chance to
    # close; genuinely truncated markers surface as raw text so the
    # user doesn't lose visible tokens.
    _tail_clean, _tail_citations = citation_buffer.flush()
    if _tail_clean:
        accumulated_text += _tail_clean
        output_tokens_delivered += estimate_tokens(_tail_clean)
        yield content_block_delta(
            stream_id, block_index, "text_delta", text=_tail_clean,
        ).to_sse()
    from cyrenza.security.citation_handle import to_wire_citation as _twc
    for _cit in _tail_citations:
        _enriched = enrich_citation_dict(_cit.as_dict(), turn_tool_results)
        yield content_block_delta(
            stream_id, block_index, "citation_delta",
            citation=_twc(_enriched, tenant_id=tenant_id),
        ).to_sse()
        try:
            metrics.record_stream_citation_emitted(kind=_cit.kind)
        # rationale: agentic loop — optional feature failures must degrade, not crash the stream
        except Exception:
            pass

    # Aggregate citation list for message_delta + persistence.
    _inline_citations: list[dict[str, Any]] = citation_buffer.citations_as_dicts()
    # 2026-05-19 — enrich each citation with FE-renderable metadata
    # (filename / section_path / preview for PROV;
    # title / snippet / published_at for WEB) so the FE drawer can
    # render the footnote list immediately without a follow-up REST
    # lookup. Looked up off the same turn_tool_results the orphan
    # detector uses, so enrichment is free.
    for _cit_dict in _inline_citations:
        enrich_citation_dict(_cit_dict, turn_tool_results)

    # Orphan detection — chunk_id (PROV) / url_hash (WEB) / fact_id
    # (FACT) cross-check against every tool result returned this turn.
    # A marker whose identifier didn't appear in any tool result means
    # the model invented the reference. Flagged on the citation dict
    # so the FE can render [?] and the metric lets ops chart the rate.
    if _inline_citations:
        _seen_ids: dict[str, set[str]] = {
            "prov": set(), "web": set(), "fact": set(),
        }
        for _results in turn_tool_results.values():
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
                    metrics.record_stream_citation_orphan(kind=_kind)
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

    yield CitationFlushOutcome(
        new_accumulated_text=accumulated_text,
        new_output_tokens_delivered=output_tokens_delivered,
        inline_citations=_inline_citations,
    )


__all__ = [
    "CitationFlushOutcome",
    "ForcedCompletionOutcome",
    "enrich_citation_dict",
    "flush_citation_buffer_with_orphan_detection",
    "run_forced_completion_round",
]
