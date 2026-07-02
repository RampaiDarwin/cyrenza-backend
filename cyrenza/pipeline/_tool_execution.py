"""PR-S1 — extracted per-round tool-execution block.

Pre-PR-S1 this lived inline in ``run_pipeline`` between the LLM
streaming loop and the next round's stream. The block is dense:
parse-error short-circuit, loop-detection refusal + nudge,
circuit-breaker, OTel span lifecycle (PR3.D2), per-invocation
progress drain, artifact-block emission, and per-tool circuit
tracking. Pulling it out keeps ``run_pipeline`` readable without
changing a single SSE frame.

The contract is intentionally an async generator that yields
SSE strings, ending with one :class:`ToolExecutionOutcome` sentinel
the caller catches via ``isinstance``. Mirrors the original loop
verbatim — no reordering, no behaviour changes. Tests in
``tests/test_pipeline.py`` + ``tests/test_pipeline_beats.py`` +
the cma-bellwether suite are the regression net.

Mutating arguments (passed by reference, modified in-place):
  * ``messages``           — appended with assistant + tool_results
  * ``all_tool_calls``     — extended with ``round_tool_calls``
  * ``tool_timings``       — appended per-tool
  * ``turn_tool_results``  — compact projection per-tool
  * ``circuit_tracker``    — record_failure / record_success
  * each ``tc`` in ``round_tool_calls`` — result_content,
    result_is_error, result_full_size_bytes, etc.

Read-only outputs returned via the sentinel:
  * ``new_block_index``         — incremented for each artifact block
  * ``new_last_heartbeat``      — bumped on each ping yielded
  * ``new_consecutive_tool_errors`` — saturates the global break gate
  * ``pending_routing_nudge``   — populated when soft-warn fires
  * ``force_break``             — True when consecutive errors trip the gate
"""

from __future__ import annotations

import asyncio
import time as _time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import structlog

from cyrenza.pipeline.events import (
    content_block_stop,
    error_event,
    ping,
)

logger = structlog.get_logger(__name__)

# Mirror of the constant in stream.py — kept in sync (tested by the
# bellwether). If stream.py raises this, raise it here too.
MAX_CONSECUTIVE_TOOL_ERRORS = 3


@dataclass
class ToolExecutionOutcome:
    """Returned via the final sentinel-yield from
    :func:`execute_round_tool_calls`. Caller picks via ``isinstance``."""
    new_block_index: int
    new_last_heartbeat: float
    new_consecutive_tool_errors: int
    pending_routing_nudge: str | None
    force_break: bool


def _truncate_tool_result(content: str, max_chars: int) -> str:
    """Local copy of stream.py's helper — kept here so this module is
    self-contained. The caller passes its own truncation budget so
    the two paths can stay in lockstep without a circular import."""
    if len(content) <= max_chars:
        return content
    return content[:max_chars] + f"\n\n[... truncated, {len(content) - max_chars} more chars]"


async def execute_round_tool_calls(
    *,
    # Round inputs
    round_tool_calls: list[dict[str, Any]],
    round_thinking: str,
    round_thinking_signature: str | None,
    round_text: str,
    # Mutable state — modified in place
    messages: list[dict[str, Any]],
    all_tool_calls: list[dict[str, Any]],
    tool_timings: list[dict[str, Any]],
    turn_tool_results: dict[str, list[dict[str, Any]]],
    circuit_tracker: Any,  # ToolCircuitTracker
    # Scalar state — caller updates from the sentinel
    block_index: int,
    last_heartbeat: float,
    consecutive_tool_errors: int,
    # Stream context
    stream_id: str,
    agent: Any,
    auth: Any,
    request: Any,
    db: Any,
    redis: Any,
    conv: Any,
    message_id: str,
    accumulated_text: str,
    system_prompt: str,
    workflow_context: Any,
    settings: Any,
    tool_registry: Any,
    tracer: Any,
    truncate_max_chars: int,
    compact_for_turn_log: Any,  # callable: (tool_name, data) -> list | None
    # For diagnostic logging only
    round_no: int,
    stop_reason: Any,
    stop_reason_max_tokens: Any,  # StopReason.MAX_TOKENS sentinel
    # Phase H Week 3 — current turn's matter id (set when the
    # ChatRequest carried entity_type + entity_id and the resolver
    # succeeded). Threaded through to tool_registry.execute so the
    # update_matter_workplan tool can read it from ctx._phase_h_matter_id.
    phase_h_matter_id: str | None = None,
    # Phase H Week 3 — entity_type / entity_id alongside the matter id,
    # so post-action hooks (delegate_agent → delegation_complete) can
    # resolve the matter without an extra DB read.
    phase_h_entity_type: str | None = None,
    phase_h_entity_id: str | None = None,
) -> AsyncIterator[Any]:
    """Execute every tool call in this round. Yields SSE strings,
    then one final :class:`ToolExecutionOutcome` sentinel.

    See module docstring for the mutating-args contract.
    """
    # Phase H.8 — pull the agent's narration templates ONCE per round
    # so each tool_executing_event surfaces the agent's voice on the
    # progress chip (server-rendered) instead of the model emitting
    # narration in visible response text.
    narration_templates: dict[str, str] = {}
    try:
        spec = getattr(agent, "spec", None) or {}
        narration_templates = spec.get("narration_templates") or {}
    # rationale: narration is best-effort metadata; bad spec must
    # never break the tool-execution path
    except Exception:
        narration_templates = {}

    # Per-round chip-name-resolution cache. The same file_id can
    # appear in vault_fetch_chunks + vault_fetch_file in the same
    # round; this cache means one DB hit, not N. See
    # ``cyrenza.pipeline.tool_display_enrichment``.
    _chip_resolve_cache: dict[str, str | None] = {}

    # Tools were called — execute them regardless of stop_reason
    # (covers TOOL_USE, MAX_TOKENS mid-tool-call, and provider bugs
    #  where stop_reason is END_TURN despite tool calls)
    if stop_reason == stop_reason_max_tokens:
        logger.info("max_tokens_with_pending_tools", round=round_no,
                    tools=[tc["name"] for tc in round_tool_calls])

    # Execute tool calls and feed results back
    all_tool_calls.extend(round_tool_calls)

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
    pending_routing_nudge: str | None = None
    force_break_tool_loop = False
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
        # MessageEnd is tagged with `_parse_error`. Short-circuit here:
        # skip both the loop-detection guard and the registry invocation;
        # synth a tool_result with the guidance so the model can retry
        # with valid JSON instead of us silently running the tool on
        # empty args.
        if tc.get("_parse_error"):
            _pe = tc["_parse_error"]
            from cyrenza.pipeline.events import (
                tool_executing_event as _tool_executing_event_pe,
            )
            # Silent-tool gate also applies on the parse-error path.
            try:
                from cyrenza.tools.registry import get_tool_registry as _gtr_pe
                _pe_visible = _gtr_pe().is_user_visible(tc.get("name") or "")
            # rationale: tool execution wrapper — failure routed to ToolResult.error at the outer boundary; inner branches log + degrade
            except Exception:
                _pe_visible = True
            if _pe_visible:
                yield _tool_executing_event_pe(
                    stream_id=stream_id,
                    tool_use_id=tc["id"],
                    tool_name=tc["name"],
                    input_args=tc["input"],
                    narration_templates=narration_templates,
                ).to_sse()
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tc["id"],
                "content": f"Error (tool_input_parse_error): {_pe}",
                "is_error": True,
            })
            # Phase H.8 persistence — short-circuit paths must also
            # bake the agent-specific display_label so post-completion
            # render doesn't fall back to "Tool" for parse-error entries.
            try:
                from cyrenza.pipeline.tool_display import (
                    make_tool_display_label as _mk_label_pe,
                )
                tc["display_label"] = _mk_label_pe(
                    tc["name"], tc.get("input") or {}, narration_templates,
                )
            # rationale: display label is advisory; failure must not crash persistence
            except Exception:
                tc["display_label"] = tc.get("name", "")
            if _pe_visible:
                yield content_block_stop(stream_id, block_index - 1, metadata={
                    "tool_name": tc["name"],
                    "success": False,
                    "execution_time_ms": 0.0,
                    "error_code": "tool_input_parse_error",
                }).to_sse()
            continue

        # Tranche 6 Phase C: loop-detection guard.
        # `all_tool_calls` already carries every prior call this turn.
        # Combine with the in-progress round_tool_calls up to (but not
        # including) this one so we catch same-round loops too.
        from cyrenza.pipeline.tool_routing import (
            detect_loop_pattern,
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
                    OUTCOME_REDIRECTED,
                    record_invocation,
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
            # Silent-tool gate on the routing-ceiling-refusal path.
            try:
                from cyrenza.tools.registry import get_tool_registry as _gtr_rl
                _rl_visible = _gtr_rl().is_user_visible(tc.get("name") or "")
            # rationale: tool execution wrapper — failure routed to ToolResult.error at the outer boundary; inner branches log + degrade
            except Exception:
                _rl_visible = True
            if _rl_visible:
                yield _tool_executing_event(
                    stream_id=stream_id,
                    tool_use_id=tc["id"],
                    tool_name=tc["name"],
                    input_args=tc["input"],
                    narration_templates=narration_templates,
                ).to_sse()
            result_str = _routing.error_message
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tc["id"],
                "content": result_str,
                "is_error": True,
            })
            # Phase H.8 persistence — routing-loop-ceiling refusals also
            # need the agent-specific display_label so the post-completion
            # render path doesn't fall back to "Tool" for refused entries.
            try:
                from cyrenza.pipeline.tool_display import (
                    make_tool_display_label as _mk_label_rl,
                )
                tc["display_label"] = _mk_label_rl(
                    tc["name"], tc.get("input") or {}, narration_templates,
                )
            # rationale: display label is advisory; failure must not crash persistence
            except Exception:
                tc["display_label"] = tc.get("name", "")
            # Emit content_block_stop to close the tool block.
            if _rl_visible:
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
            # Messages is appended after this loop, so we stash on
            # a local and splice after.
            pending_routing_nudge = _routing.nudge_message

        # Emit tool_executing immediately before the actual tool call.
        # The earlier content_block_start(tool_use) fired when the LLM
        # first declared the block; that can precede real execution by
        # seconds while input_json_delta chunks accumulate. Frontends
        # use this event to show an accurate "running" spinner and to
        # attribute wall-clock time to the correct tool.
        #
        # 2026-05 — server-side name enrichment: vault tools (fetch_file,
        # fetch_chunks, fetch_folder, analyze_folder, document_extract)
        # receive args with file_id / folder_id UUIDs. Without
        # resolution, the chip reads "Reading folder
        # c9feacf7-8e80-4638-8fcd-df2a9bce7c3f" — unreadable. The
        # enrichment step looks up the human-readable name (filename,
        # folder name) scoped to (tenant, workspace) and substitutes it
        # before the event ships. See ``tool_display_enrichment.py``.
        from cyrenza.pipeline.events import tool_executing_event as _tool_executing_event
        from cyrenza.pipeline.tool_display_enrichment import (
            enrich_display_label as _enrich_label,
        )
        _exec_event = _tool_executing_event(
            stream_id=stream_id,
            tool_use_id=tc["id"],
            tool_name=tc["name"],
            input_args=tc["input"],
            narration_templates=narration_templates,
        )
        try:
            _exec_event.data["display_label"] = await _enrich_label(
                base_label=_exec_event.data.get("display_label", ""),
                tool_name=tc["name"],
                args=tc.get("input") or {},
                db=db,
                tenant_id=auth.tenant_id,
                workspace_id=getattr(request, "workspace_id", None),
                cache=_chip_resolve_cache,
            )
        # rationale: chip enrichment is advisory; never crash the stream
        except Exception:
            pass

        # Diagnostic telemetry (2026-05-10) — log every emit so we can
        # tell from server logs whether ``display_label`` was populated
        # on the wire or empty. The earlier "Tool" cards (post-stream)
        # turned out to be either a stale deploy or the OpenAI
        # empty-tool_name fallback path; this telemetry lets the next
        # session diagnose it from logs alone, no FE debugging needed.
        # Silent-tool gate (2026-05-11) — internal-mechanism tools
        # (firm_knowledge_check, remember, calculator,
        # delegate_agent, update_matter_workplan, declare_*) execute
        # the same way but DO NOT emit the user-facing chip frames.
        # The effect surfaces in the response quality, not as a chip.
        try:
            from cyrenza.tools.registry import get_tool_registry as _gtr
            _is_visible = _gtr().is_user_visible(tc.get("name") or "")
        # rationale: visibility lookup advisory; default visible on failure
        except Exception:
            _is_visible = True

        logger.info(
            "tool_executing_emit",
            agent_id=getattr(agent, "agent_id", None),
            tool_name=tc.get("name") or "<EMPTY>",
            tool_name_empty=not tc.get("name"),
            display_label=_exec_event.data.get("display_label", "")[:200],
            display_label_empty=not _exec_event.data.get("display_label"),
            has_narration_template=tc["name"] in (narration_templates or {}),
            user_visible=_is_visible,
        )

        if _is_visible:
            yield _exec_event.to_sse()

        # Phase 5 — per-tool rolling-window circuit. If this
        # tool has already failed ``window_size`` times within
        # ``window_seconds`` this turn, short-circuit to an
        # error ToolResult instead of executing again.
        if circuit_tracker.is_open(tc["name"]):
            try:
                from cyrenza.observability import metrics as _metrics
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
            # Phase H.8 persistence — circuit-open short-circuit also
            # needs the agent-specific display_label for post-completion
            # render. Without this, repeated-failure entries render as
            # "Tool" once the turn ends.
            try:
                from cyrenza.pipeline.tool_display import (
                    make_tool_display_label as _mk_label_co,
                )
                tc["display_label"] = _mk_label_co(
                    tc["name"], tc.get("input") or {}, narration_templates,
                )
            # rationale: display label is advisory; failure must not crash persistence
            except Exception:
                tc["display_label"] = tc.get("name", "")
            if _is_visible:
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
        _tool_span = tracer.start_span(f"tool:{tc['name']}", attributes={"tool.name": tc["name"]}) if tracer else None
        _tool_span_closed = False

        # Phase 7 — per-invocation progress channel. Bounded
        # maxsize=16 (drop-oldest on overflow in emit_progress)
        # keeps memory bounded even if the tool goes chatty and
        # the SSE drain falls behind.
        #
        # 2026-05 redesign: progress events are yielded LIVE
        # while the tool runs, not buffered until after. Tools
        # like batch_process and vault_analyze_corpus take 30-90s;
        # a frontend showing only a frozen spinner during that
        # window gave users zero confidence anything was
        # happening. We race the tool task against the progress
        # queue so a phase marker (e.g. "12 of 47 documents")
        # flushes through to the FE the moment it lands on the
        # queue, not after the tool returns.
        _progress_q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)

        # Run the tool as a task so we can race it against the
        # progress queue inside the yield loop below. Cancellation
        # of the parent generator propagates through the awaits in
        # the race loop; the BaseException branch cancels both the
        # exec task and the in-flight queue.get task to clean up.
        _exec_task = asyncio.create_task(tool_registry.execute(  # noqa: supervised — raced with the progress-queue get; both cancelled in the BaseException branch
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
            agent_industry=getattr(agent, "industry", "") or "",
            workflow_template_id=(
                workflow_context.output_template_id if workflow_context else None
            ),
            tool_results_this_turn=turn_tool_results,
            progress_queue=_progress_q,
            tool_use_id=tc["id"],
            phase_h_matter_id=phase_h_matter_id,
            phase_h_entity_type=phase_h_entity_type,
            phase_h_entity_id=phase_h_entity_id,
        ))

        from cyrenza.pipeline.events import (
            tool_progress_event as _tool_progress_event,
        )

        _get_task: asyncio.Task[dict[str, Any]] | None = None

        try:
            # Race the exec task against the progress queue.
            # FIRST_COMPLETED + heartbeat-interval timeout means
            # we wake on either (a) a queued progress event,
            # (b) tool completion, or (c) the heartbeat window
            # — whichever lands first.
            while not _exec_task.done():
                if _get_task is None or _get_task.done():
                    _get_task = asyncio.ensure_future(_progress_q.get())
                done_set, _pending = await asyncio.wait(
                    {_exec_task, _get_task},
                    return_when=asyncio.FIRST_COMPLETED,
                    timeout=settings.sse_heartbeat_interval,
                )
                if _get_task in done_set:
                    try:
                        _pev = _get_task.result()
                        # 2026-07-02 (wire-invariant fix): gate progress chips on
                        # tool visibility like every other chip frame — a silent
                        # tool must never leak an orphan tool_progress with no
                        # tool_executing before it. Found by the SSE property
                        # suite fuzzing the silent-tool gate.
                        if _is_visible:
                            yield _tool_progress_event(
                                stream_id=stream_id,
                                tool_use_id=_pev.get("tool_use_id", tc["id"]),
                                tool_name=_pev.get("tool_name", tc["name"]),
                                phase=_pev.get("phase", "working"),
                                percent=_pev.get("percent"),
                                message=_pev.get("message"),
                            ).to_sse()
                    # rationale: progress events are advisory; corrupt event must not crash the stream
                    except Exception:
                        pass
                    _get_task = None  # rearm on next iteration
                # Heartbeat tick — covers the case where the tool
                # is silent for longer than the heartbeat window.
                _now = _time.monotonic()
                if (_now - last_heartbeat) >= settings.sse_heartbeat_interval:
                    yield ping(stream_id).to_sse()
                    last_heartbeat = _now

            # Exec task done. Cancel any in-flight queue.get and
            # drain remaining queued events synchronously so the
            # FE sees the final phase markers before tool_result.
            if _get_task is not None and not _get_task.done():
                _get_task.cancel()
                try:
                    await _get_task
                # rationale: cancellation cleanup — task was awaited only to clean up
                except (asyncio.CancelledError, Exception):
                    pass
            while not _progress_q.empty():
                try:
                    _pev = _progress_q.get_nowait()
                    if not _is_visible:
                        continue  # silent tools emit no chip frames (2026-07-02 gate)
                    yield _tool_progress_event(
                        stream_id=stream_id,
                        tool_use_id=_pev.get("tool_use_id", tc["id"]),
                        tool_name=_pev.get("tool_name", tc["name"]),
                        phase=_pev.get("phase", "working"),
                        percent=_pev.get("percent"),
                        message=_pev.get("message"),
                    ).to_sse()
                except asyncio.QueueEmpty:
                    break

            # Retrieve the result. await re-raises any exception
            # the tool encountered (handled by the except below).
            result = await _exec_task
        except BaseException:
            # PR3.D2 — close the OTel span on the exception
            # path before propagating. The happy-path close
            # below also runs through the same _tool_span_closed
            # idempotency guard, so the span ends exactly once
            # regardless of which path we took.
            if not _exec_task.done():
                _exec_task.cancel()
                try:
                    await _exec_task
                # rationale: cancellation cleanup — exception still propagates
                except (asyncio.CancelledError, BaseException):
                    pass
            if _get_task is not None and not _get_task.done():
                _get_task.cancel()
                try:
                    await _get_task
                # rationale: cancellation cleanup — exception still propagates
                except (asyncio.CancelledError, BaseException):
                    pass
            if _tool_span and not _tool_span_closed:
                try:
                    _tool_span.set_attribute("tool.success", False)
                    _tool_span.set_attribute("tool.error", "exception_or_cancel")
                # rationale: agentic loop — tool execution failure must surface as ToolResult.error not stream crash
                except Exception:
                    pass
                try:
                    _tool_span.end()
                # rationale: span end best-effort; never escalate observability failures
                except Exception:
                    pass
                _tool_span_closed = True
            raise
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
        result_str = _truncate_tool_result(
            result.to_content_string(), truncate_max_chars,
        )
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
        # today; compact_for_turn_log is the registry for
        # future tools that want to feed the join surface.
        if not result.is_error:
            try:
                _compact = compact_for_turn_log(
                    tc["name"], result.data,
                )
                if _compact:
                    turn_tool_results.setdefault(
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
        # per-tool rolling window (circuit_tracker) handles the
        # per-tool flapping case; the two gates are additive.
        #
        # 2026-05 ordering fix: the close events (tool_result +
        # content_block_stop) MUST fire even when the consecutive-
        # errors gate trips, otherwise the failing tool block
        # opened by the LLM stream loop never closes on the wire
        # and the FE is left rendering a permanent spinner. Set
        # the break flag, emit the close events normally, fire the
        # error_event after the close, then break at the bottom of
        # the iteration. Property-based test caught the original
        # ordering — see tests/test_sse_wire_invariants_property.py.
        _gate_tripped_this_iteration = False
        if result.is_error:
            consecutive_tool_errors += 1
            circuit_tracker.record_failure(tc["name"])
            if consecutive_tool_errors >= MAX_CONSECUTIVE_TOOL_ERRORS:
                logger.warning(
                    "consecutive_tool_failures",
                    count=consecutive_tool_errors,
                    last_tool=tc["name"],
                )
                _gate_tripped_this_iteration = True
        else:
            consecutive_tool_errors = 0
            circuit_tracker.record_success(tc["name"])

        # Emit tool result. The FE renders display_label (input bullet) +
        # output_summary (one-line result) — both pre-built server-side so
        # the FE never has to inspect input/output dicts to produce a
        # working-log bullet. Full output string is available behind a
        # "show details" affordance for the rare case the user wants to
        # see the raw result.
        #
        # Phase H.8 wiring fix: thread narration_templates so the
        # completed-state bullet renders the SAME agent-specific text
        # as the running-state bullet (tool_executing_event). Without
        # this, the FE swap-replaces "Fanning out across f-123 —
        # portfolio artifacts." with the generic "Reading folder
        # f-123" the moment the tool returns.
        #
        # 2026-05 — also enrich vault UUIDs to readable names (same
        # as tool_executing_event); the cache makes this a no-op DB hit
        # since we already resolved on the executing-event path.
        from cyrenza.pipeline.events import tool_result_event
        _result_event = tool_result_event(
            stream_id=stream_id,
            tool_use_id=tc["id"],
            tool_name=tc["name"],
            input_args=tc["input"],
            output=result.to_content_string(),
            is_error=result.is_error,
            execution_time_ms=result.execution_time_ms,
            output_data=getattr(result, "data", None),
            error_message=getattr(result, "error_message", None),
            narration_templates=narration_templates,
            preview_text=getattr(result, "preview_text", None),
        )
        try:
            _result_event.data["display_label"] = await _enrich_label(
                base_label=_result_event.data.get("display_label", ""),
                tool_name=tc["name"],
                args=tc.get("input") or {},
                db=db,
                tenant_id=auth.tenant_id,
                workspace_id=getattr(request, "workspace_id", None),
                cache=_chip_resolve_cache,
            )
        # rationale: chip enrichment is advisory; never crash the stream
        except Exception:
            pass
        if _is_visible:
            yield _result_event.to_sse()

        # Phase D (2026-05-15) — dialogue-bridge hook. When a tool
        # returns a structured ``_dialogue_directive`` payload (one of
        # the five new dialogue-control tools — ask_user,
        # present_options, pause_at_checkpoint, propose_next_step,
        # request_vault_upload), translate it into a ``choice`` SSE
        # event so the FE renders the affordance the model asked for.
        # Failure here is non-fatal — the persisted tool_call carries
        # the same payload so the FE's post-completion render path
        # can show the affordance on conversation reload.
        try:
            from cyrenza.pipeline.events import choice_event
            from cyrenza.tools.dialogue_tools import DIRECTIVE_KEY
            _directive = (
                (getattr(result, "data", None) or {}).get(DIRECTIVE_KEY)
                if not result.is_error else None
            )
            if isinstance(_directive, dict):
                _choice_evt = choice_event(
                    stream_id=stream_id,
                    choice_id=str(_directive.get("choice_id") or ""),
                    prompt_text=str(_directive.get("prompt_text") or ""),
                    options=list(_directive.get("options") or []),
                    default_option_id=_directive.get("default_option_id"),
                    allow_freeform=bool(_directive.get("allow_freeform", False)),
                    timeout_seconds=_directive.get("timeout_seconds"),
                )
                # Annotate the directive ``kind`` so the FE can render
                # ask_user differently from pause_at_checkpoint without
                # parsing the choice_id prefix.
                _choice_evt.data["dialogue_kind"] = _directive.get("kind")
                yield _choice_evt.to_sse()
        # rationale: dialogue-bridge is advisory; persisted payload on
        # MessageRow.tool_calls is the durable record. Failure here
        # must not crash the stream.
        except Exception as _dialogue_err:
            try:
                import structlog as _sl
                _sl.get_logger(__name__).debug(
                    "dialogue_directive_emit_failed",
                    error=str(_dialogue_err)[:200],
                )
            # rationale: tool execution wrapper — failure routed to ToolResult.error at the outer boundary; inner branches log + degrade
            except Exception:
                pass

        # Phase D (2026-05-15) — agent-handoff bridge. When
        # delegate_to_agent completes, it stashes an ``_agent_handoff``
        # payload on result.data so the pipeline can emit a structured
        # ``agent_handoff`` SSE event. The FE renders this as a
        # nested sub-thread under the calling assistant message —
        # multi-agent collaboration as a first-class UX surface rather
        # than a plain "another tool ran" bullet. Failure to emit is
        # non-fatal; AgentConsultationRow remains the durable record.
        try:
            from cyrenza.pipeline.events import agent_handoff_event
            _handoff = (
                (getattr(result, "data", None) or {}).get("_agent_handoff")
                if not result.is_error else None
            )
            if isinstance(_handoff, dict):
                _handoff_evt = agent_handoff_event(
                    stream_id=stream_id,
                    consultation_id=str(_handoff.get("consultation_id") or ""),
                    from_agent_id=str(_handoff.get("from_agent_id") or ""),
                    to_agent_id=str(_handoff.get("to_agent_id") or ""),
                    from_agent_name=str(_handoff.get("from_agent_name") or ""),
                    to_agent_name=str(_handoff.get("to_agent_name") or ""),
                    sub_question=str(_handoff.get("sub_question") or ""),
                    answer_summary=str(_handoff.get("answer_summary") or ""),
                    confidence=_handoff.get("confidence"),
                    caveats=list(_handoff.get("caveats") or []),
                    evidence_marker_ids=list(
                        _handoff.get("evidence_marker_ids") or [],
                    ),
                    tokens_used=_handoff.get("tokens_used"),
                    status=str(_handoff.get("status") or "completed"),
                )
                yield _handoff_evt.to_sse()
        # rationale: handoff bridge is advisory; AgentConsultationRow is the durable record
        except Exception as _handoff_err:
            try:
                import structlog as _sl
                _sl.get_logger(__name__).debug(
                    "agent_handoff_emit_failed",
                    error=str(_handoff_err)[:200],
                )
            # rationale: tool execution wrapper — failure routed to ToolResult.error at the outer boundary; inner branches log + degrade
            except Exception:
                pass

        # Phase H.8 persistence fix: bake the rendered display_label
        # into the persisted tool-call entry so the FE's post-completion
        # render path (conversation detail / /tool-calls timeline)
        # serves the SAME agent-specific bullet as the live SSE.
        # Without this, MessageRow.tool_calls carries only `name` +
        # `input` and the FE falls back to "Tool" for every entry once
        # the turn finishes — exactly the bug report:
        # "USED 7 SOURCES … Tool Tool Tool Tool …" only after session
        # completion. The label is bytes-cheap and identical to the
        # value already on the SSE wire, so the two paths can never
        # drift.
        #
        # 2026-05 — enrich here too so the reload-conversation path
        # shows readable names, not stale UUIDs. Cache makes this a
        # zero-cost re-lookup.
        try:
            from cyrenza.pipeline.tool_display import (
                make_tool_display_label as _mk_label,
            )
            _base = _mk_label(
                tc["name"], tc["input"], narration_templates,
            )
            try:
                tc["display_label"] = await _enrich_label(
                    base_label=_base,
                    tool_name=tc["name"],
                    args=tc["input"],
                    db=db,
                    tenant_id=auth.tenant_id,
                    workspace_id=getattr(request, "workspace_id", None),
                    cache=_chip_resolve_cache,
                )
            # rationale: enrichment is advisory; persist the base label on failure
            except Exception:
                tc["display_label"] = _base
        # rationale: agentic loop — display label is advisory; failure must not crash persistence
        except Exception:
            tc["display_label"] = tc.get("name", "")

        # Emit tool result metadata in a content_block_stop
        if _is_visible:
            yield content_block_stop(stream_id, block_index - 1, metadata={
                "tool_name": tc["name"],
                "success": not result.is_error,
                "execution_time_ms": result.execution_time_ms,
            }).to_sse()

        # If the consecutive-errors gate tripped above, fire the
        # advisory error_event AFTER the close events so the FE has
        # a clean tool block lifecycle before the banner appears,
        # then break out of the per-tool loop.
        if _gate_tripped_this_iteration:
            yield error_event(
                stream_id,
                f"Tool '{tc['name']}' failed {consecutive_tool_errors} "
                "times consecutively. Stopping to prevent further errors.",
                "tool_loop_failure",
                recoverable=True,
            ).to_sse()
            force_break_tool_loop = True
            break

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
            # 2026-05-10 — DELETED artifact_block_start/stop emissions.
            # The full artifact metadata (artifact_id, title, format,
            # size_bytes, download_url, filename, synthesis, review,
            # format_suggestion) ships on the create_artifact
            # ``tool_result`` event already; the artifact_block path
            # was a redundant second SSE channel. FE consumers in
            # chatStore.ts deleted in the same commit.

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
    if pending_routing_nudge:
        messages.append({
            "role": "user",
            "content": [{"type": "text", "text": pending_routing_nudge}],
        })

    # Final outcome sentinel.
    yield ToolExecutionOutcome(
        new_block_index=block_index,
        new_last_heartbeat=last_heartbeat,
        new_consecutive_tool_errors=consecutive_tool_errors,
        pending_routing_nudge=pending_routing_nudge,
        force_break=force_break_tool_loop,
    )


__all__ = [
    "MAX_CONSECUTIVE_TOOL_ERRORS",
    "ToolExecutionOutcome",
    "execute_round_tool_calls",
]
