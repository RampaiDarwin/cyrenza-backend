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
from dataclasses import dataclass
from typing import Any, AsyncIterator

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
) -> AsyncIterator[Any]:
    """Execute every tool call in this round. Yields SSE strings,
    then one final :class:`ToolExecutionOutcome` sentinel.

    See module docstring for the mutating-args contract.
    """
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
            # Messages is appended after this loop, so we stash on
            # a local and splice after.
            pending_routing_nudge = _routing.nudge_message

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
                agent_industry=getattr(agent, "industry", "") or "",
                workflow_template_id=(
                    workflow_context.output_template_id if workflow_context else None
                ),
                tool_results_this_turn=turn_tool_results,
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
        if result.is_error:
            consecutive_tool_errors += 1
            circuit_tracker.record_failure(tc["name"])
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
                force_break_tool_loop = True
                break
        else:
            consecutive_tool_errors = 0
            circuit_tracker.record_success(tc["name"])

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
