"""Property-based testing for the SSE wire contract.

The bugs we hit in 2026-05 — duplicate ``content_block_stop`` for tool
blocks, ``tool_progress`` events buffered until completion, scrambled
ordering between rounds — were all *invariant violations*. They were
"impossible" by design but slipped through because no test asserted
the invariants under arbitrary inputs.

This suite uses Hypothesis to generate random tool-execution scenarios
and asserts the wire-level lifecycle contract holds for every input
the property tester can produce. If any contract drifts in a future
refactor — extra event, missing event, out-of-order event — Hypothesis
will find a minimal counterexample and the test fails with the exact
sequence that broke it.

The contracts (locked under fuzz):

  1. Each USER-VISIBLE tool call yields exactly one ``tool_executing``.
  2. Each USER-VISIBLE tool call yields exactly one ``tool_result``.
  3. Each USER-VISIBLE tool call yields exactly one ``content_block_stop``.
  4. For any visible tool call: ``tool_executing`` precedes
     ``tool_progress`` (×N) precedes ``tool_result`` precedes
     ``content_block_stop``.
  5. ``content_block_stop`` carries metadata: ``tool_name``,
     ``success`` (bool), ``execution_time_ms`` (number).
  6. The ``success`` value matches the actual tool outcome.
  7. ``tool_use_id`` correlation: same id appears in every event for one
     tool, never crosses to another tool's events.
  8. Cross-tool isolation: events for tool A and tool B may interleave
     in the global stream, but the per-tool ordering invariant holds
     for both.
  9. (2026-05-11 chip-visibility gate) SILENT tools — registered with
     ``user_visible=False`` (firm_knowledge_check, calculator,
     delegate_to_agent, remember, dialogue tools, ...) — still execute
     but emit ZERO chip frames: no ``content_block_start(tool_use)``,
     no ``tool_executing``, no ``tool_result``, no
     ``content_block_stop``. Gated in ``pipeline/stream.py`` and
     ``pipeline/_tool_execution.py``; the tool's effect surfaces in
     response quality, not as a chip. Contracts 1-3 were narrowed from
     "each tool call" to "each user-visible tool call" when this gate
     landed; the silent side is asserted just as strictly (zero frames,
     not "ignored").

KNOWN REAL EMITTER GAP (pinned by
``test_progress_events_arrive_before_tool_result``, deliberately red):
``tool_progress`` is NOT gated by ``_is_visible`` in
``pipeline/_tool_execution.py`` — the progress race-loop and the
post-completion queue drain yield unconditionally. A silent tool that
pushes to its progress queue therefore produces an ORPHAN
``tool_progress`` frame: no preceding ``tool_executing``, no open block
for the FE to attach it to. Latent in production today (no
``user_visible=False`` tool emits progress), but the emitter
structurally allows it. Fix belongs in the emitter, not here.
"""
from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from cyrenza.pipeline._tool_execution import (
    ToolExecutionOutcome,
    execute_round_tool_calls,
)
from cyrenza.pipeline.events import StopReason
from cyrenza.pipeline.tool_circuit import ToolCircuitTracker
from cyrenza.tools.base import ToolResult
from cyrenza.tools.registry import get_tool_registry

# =============================================================================
# Fuzz strategies — generate random tool-execution scenarios
# =============================================================================


@dataclass(frozen=True)
class _ToolScenario:
    """One tool call's spec for the property test."""
    tool_use_id: str
    tool_name: str
    progress_events: tuple[dict[str, Any], ...]  # phase markers to put on queue
    succeeds: bool


_KNOWN_TOOL_NAMES = (
    "web_search", "vault_search", "vault_fetch_file",
    "firm_knowledge_check", "create_artifact",
    "calculator", "document_extract", "delegate_to_agent",
)

# 2026-05-11 chip-visibility gate — resolve which fuzzed tool names are
# "silent" (``user_visible=False``) from the LIVE registry, the same
# source of truth pipeline/stream.py + pipeline/_tool_execution.py
# consult at emit time. Resolving (rather than hardcoding
# firm_knowledge_check / calculator / delegate_to_agent) means a future
# visibility flip in the registry automatically re-scopes these
# invariants instead of letting them rot.
_SILENT_TOOL_NAMES = frozenset(
    name for name in _KNOWN_TOOL_NAMES
    if not get_tool_registry().is_user_visible(name)
)


def _split_silent(
    scenarios: list[_ToolScenario],
) -> tuple[set[str], set[str]]:
    """(silent tool_use_ids, silent tool names) for one scenario list."""
    silent_ids = {
        s.tool_use_id for s in scenarios
        if s.tool_name in _SILENT_TOOL_NAMES
    }
    silent_names = {
        s.tool_name for s in scenarios
        if s.tool_name in _SILENT_TOOL_NAMES
    }
    return silent_ids, silent_names


_progress_phase = st.sampled_from((
    "plan", "extract", "rerank", "synthesize", "search",
    "ranking", "done", "working",
))


_progress_event = st.fixed_dictionaries({
    "phase": _progress_phase,
    "percent": st.floats(min_value=0.0, max_value=100.0).map(round),
    "message": st.text(min_size=0, max_size=80),
})


@st.composite
def _tool_scenario(draw) -> _ToolScenario:
    """Generate one tool call with random progress + outcome."""
    return _ToolScenario(
        tool_use_id=f"tu-{draw(st.integers(min_value=1, max_value=99999))}",
        tool_name=draw(st.sampled_from(_KNOWN_TOOL_NAMES)),
        progress_events=tuple(draw(st.lists(_progress_event, max_size=4))),
        succeeds=draw(st.booleans()),
    )


@st.composite
def _round_scenario(draw) -> list[_ToolScenario]:
    """A round with 1-3 tool calls. Distinct tool_use_ids guaranteed."""
    n = draw(st.integers(min_value=1, max_value=3))
    seen_ids: set[str] = set()
    out: list[_ToolScenario] = []
    while len(out) < n:
        s = draw(_tool_scenario())
        if s.tool_use_id in seen_ids:
            continue
        seen_ids.add(s.tool_use_id)
        out.append(s)
    return out


# =============================================================================
# Fake registry that enacts a scenario on the queue
# =============================================================================


class _ScenarioRegistry:
    """Drives execute_round_tool_calls per the scenario list."""

    def __init__(self, scenarios: list[_ToolScenario]):
        self._by_id = {s.tool_use_id: s for s in scenarios}

    async def execute(
        self,
        *,
        tool_id: str,
        tool_use_id: str | None = None,
        progress_queue: asyncio.Queue[dict[str, Any]] | None = None,
        **_: Any,
    ) -> ToolResult:
        scenario = self._by_id.get(tool_use_id or "")
        if scenario is None:
            return ToolResult.error("scenario missing", code="test")

        if progress_queue is not None:
            for ev in scenario.progress_events:
                # Tiny await yields the loop so the live-flush path
                # has a real opportunity to drain in parallel.
                await asyncio.sleep(0)
                try:
                    progress_queue.put_nowait({
                        "tool_use_id": tool_use_id,
                        "tool_name": tool_id,
                        **ev,
                    })
                except asyncio.QueueFull:
                    pass
            await asyncio.sleep(0)

        if scenario.succeeds:
            return ToolResult.success(
                data={"ok": True}, execution_time_ms=10.0,
            )
        return ToolResult.error(
            "synthetic failure", code="upstream", execution_time_ms=4.0,
        )


# =============================================================================
# Wire validator — decode SSE frames and check invariants
# =============================================================================


def _decode(blob: bytes) -> tuple[str, dict[str, Any]]:
    """Pull (event_type, data_payload) out of an SSE frame."""
    event_type = ""
    data: dict[str, Any] = {}
    for line in blob.decode().splitlines():
        if line.startswith("event: "):
            event_type = line.removeprefix("event: ")
        elif line.startswith("data: "):
            data = json.loads(line.removeprefix("data: "))
    return event_type, data


@dataclass
class _PerToolState:
    saw_executing: bool = False
    saw_result: bool = False
    saw_close: bool = False
    progress_count: int = 0
    close_metadata_success: bool | None = None
    close_metadata_tool_name: str = ""
    close_metadata_ms: float | None = None


def _per_tool_states_from_frames(
    frames: list[bytes],
    *,
    silent_ids: set[str] | frozenset[str] = frozenset(),
    silent_names: set[str] | frozenset[str] = frozenset(),
    forbid_silent_progress: bool = False,
) -> dict[str, _PerToolState]:
    """Walk the frame list; build a per-tool-use-id state map. Asserts
    structural invariants as it goes (no event before its predecessor).

    2026-05-11 chip-visibility gate: callers pass the scenario's silent
    (``user_visible=False``) tool ids + names. Any ``tool_executing`` /
    ``tool_result`` / ``content_block_stop`` observed for a silent tool
    is a gate regression and fails hard — the silent contract is
    asserted, not skipped.

    ``forbid_silent_progress`` keeps the pre-gate strict ordering rule
    ("tool_progress requires a prior tool_executing") for silent tools
    too. Only ``test_progress_events_arrive_before_tool_result`` sets
    it — that test pins the KNOWN REAL emitter gap (orphan
    tool_progress for silent tools; see module docstring) and is
    deliberately red until the emitter gates progress by visibility.
    """
    state: dict[str, _PerToolState] = defaultdict(_PerToolState)
    # Simulate the FE block-id-by-tool-use-id mapping. The
    # content_block_stop fires with an *index*, not a tool_use_id —
    # but the metadata.tool_name lets us back-correlate to the most
    # recent tool with that name whose close hasn't fired.
    pending_close_by_name: dict[str, list[str]] = defaultdict(list)

    for frame in frames:
        ev_type, payload = _decode(frame)

        if ev_type == "tool_executing":
            tu_id = payload["tool_use_id"]
            assert tu_id not in silent_ids, (
                f"silent-tool gate regression: tool_executing leaked "
                f"onto the wire for silent tool {tu_id}"
            )
            s = state[tu_id]
            assert not s.saw_executing, (
                f"tool_executing for {tu_id} fired twice"
            )
            assert not s.saw_result, (
                f"tool_executing for {tu_id} fired AFTER tool_result"
            )
            assert not s.saw_close, (
                f"tool_executing for {tu_id} fired AFTER content_block_stop"
            )
            s.saw_executing = True
            pending_close_by_name[payload["tool_name"]].append(tu_id)

        elif ev_type == "tool_progress":
            tu_id = payload["tool_use_id"]
            s = state[tu_id]
            if tu_id in silent_ids:
                # Silent tools emit no tool_executing, so the
                # "progress only after executing" precondition cannot
                # hold for them. The orphan frame itself is the known
                # emitter gap (tool_progress not gated by _is_visible
                # in pipeline/_tool_execution.py — race loop + final
                # drain). Tolerated here (counted, so the count-bound
                # invariant still applies); treated as fatal only under
                # forbid_silent_progress, which
                # test_progress_events_arrive_before_tool_result uses
                # to pin the violation.
                assert not forbid_silent_progress, (
                    f"ORPHAN tool_progress for silent tool {tu_id}: no "
                    "preceding tool_executing exists because the "
                    "2026-05-11 chip-visibility gate suppresses every "
                    "other chip frame for user_visible=False tools, but "
                    "the progress race-loop and post-completion drain "
                    "in cyrenza/pipeline/_tool_execution.py yield "
                    "tool_progress WITHOUT checking _is_visible. The FE "
                    "has no chip/block to attach this frame to. Fix "
                    "belongs in the emitter, not this test."
                )
                s.progress_count += 1
                continue
            assert s.saw_executing, (
                f"tool_progress for {tu_id} fired BEFORE tool_executing"
            )
            assert not s.saw_result, (
                f"tool_progress for {tu_id} fired AFTER tool_result "
                "(buffer-then-emit regression)"
            )
            assert not s.saw_close, (
                f"tool_progress for {tu_id} fired AFTER content_block_stop"
            )
            s.progress_count += 1

        elif ev_type == "tool_result":
            tu_id = payload["tool_use_id"]
            assert tu_id not in silent_ids, (
                f"silent-tool gate regression: tool_result leaked "
                f"onto the wire for silent tool {tu_id}"
            )
            s = state[tu_id]
            assert s.saw_executing, (
                f"tool_result for {tu_id} fired BEFORE tool_executing"
            )
            assert not s.saw_result, (
                f"tool_result for {tu_id} fired twice"
            )
            assert not s.saw_close, (
                f"tool_result for {tu_id} fired AFTER content_block_stop"
            )
            s.saw_result = True

        elif ev_type == "content_block_stop":
            meta = payload.get("metadata") or {}
            tool_name = meta.get("tool_name")
            # Visibility is per-name in the registry, so a tool-close
            # naming a silent tool can only be a gate leak.
            assert not (tool_name and tool_name in silent_names), (
                f"silent-tool gate regression: content_block_stop "
                f"leaked onto the wire for silent tool {tool_name!r}"
            )
            if tool_name and tool_name in pending_close_by_name and \
                    pending_close_by_name[tool_name]:
                # Close the oldest pending tool of this name (FIFO).
                tu_id = pending_close_by_name[tool_name].pop(0)
                s = state[tu_id]
                assert s.saw_executing, (
                    f"content_block_stop for {tu_id} fired BEFORE "
                    "tool_executing"
                )
                assert not s.saw_close, (
                    f"content_block_stop for {tu_id} fired twice "
                    "(double-close regression)"
                )
                s.saw_close = True
                s.close_metadata_success = meta.get("success")
                s.close_metadata_tool_name = tool_name
                s.close_metadata_ms = meta.get("execution_time_ms")
            # If no tool-related metadata, this is a non-tool block close
            # (text/thinking) — ignore.
        # All other event types: ignore for this validator.

    return state


# =============================================================================
# Test harness
# =============================================================================


def _stub_args(scenarios: list[_ToolScenario]) -> dict[str, Any]:
    return {
        "round_thinking": "",
        "round_thinking_signature": None,
        "round_text": "",
        "messages": [],
        "all_tool_calls": [],
        "tool_timings": [],
        "turn_tool_results": {},
        "circuit_tracker": ToolCircuitTracker(),
        "block_index": 5,
        "last_heartbeat": 0.0,
        "consecutive_tool_errors": 0,
        "stream_id": "stream-x",
        "agent": SimpleNamespace(
            name="a", agent_id="a", industry="finance",
        ),
        "auth": SimpleNamespace(tenant_id="t1", user_id="u1"),
        "request": SimpleNamespace(workspace_id=None),
        "db": None,
        "redis": None,
        "conv": SimpleNamespace(id="c1"),
        "message_id": "m1",
        "accumulated_text": "",
        "system_prompt": "",
        "workflow_context": None,
        "settings": SimpleNamespace(sse_heartbeat_interval=5.0),
        "tracer": None,
        "truncate_max_chars": 4000,
        "compact_for_turn_log": lambda *_a, **_kw: None,
        "round_no": 1,
        "stop_reason": StopReason.TOOL_USE,
        "stop_reason_max_tokens": StopReason.MAX_TOKENS,
    }


async def _run_round(scenarios: list[_ToolScenario]) -> list[bytes]:
    """Drive execute_round_tool_calls with the scenario list and return
    every yielded SSE frame (excluding the final outcome sentinel)."""
    yielded: list[bytes] = []
    round_tool_calls = [
        {"id": s.tool_use_id, "name": s.tool_name, "input": {}}
        for s in scenarios
    ]
    async for ev in execute_round_tool_calls(
        round_tool_calls=round_tool_calls,
        tool_registry=_ScenarioRegistry(scenarios),
        **_stub_args(scenarios),
    ):
        if isinstance(ev, ToolExecutionOutcome):
            break
        yielded.append(ev)
    return yielded


# =============================================================================
# Property tests — every random scenario must satisfy every invariant
# =============================================================================


@given(scenarios=_round_scenario())
@settings(
    max_examples=100,
    deadline=2000,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
def test_every_tool_has_exactly_one_of_each_lifecycle_event(scenarios: list[_ToolScenario]) -> None:
    """The most basic invariant, two-sided since the 2026-05-11
    chip-visibility gate:

      * USER-VISIBLE tools: exactly one tool_executing + one
        tool_result + one content_block_stop (the original invariant —
        the 2026-05 duplicate-close bug produced TWO
        content_block_stop events per tool block; Hypothesis would
        have found it on the first iteration).
      * SILENT tools (user_visible=False in the registry —
        firm_knowledge_check / calculator / delegate_to_agent among
        the fuzzed names): exactly ZERO of each. The tool still
        executes; no chip frame may reach the wire. Asserting absence
        (rather than skipping silent tools) locks the gate itself
        under fuzz.
    """
    frames = asyncio.run(_run_round(scenarios))
    silent_ids, silent_names = _split_silent(scenarios)
    state = _per_tool_states_from_frames(
        frames, silent_ids=silent_ids, silent_names=silent_names,
    )

    for s in scenarios:
        st_ = state[s.tool_use_id]
        if s.tool_name in _SILENT_TOOL_NAMES:
            # Protocol change (2026-05-11): the pre-gate expectation of
            # one-of-each for EVERY tool is stale for silent tools —
            # the emitters (stream.py + _tool_execution.py) suppress
            # their chip frames by design. The validator already
            # hard-fails on any leak; these re-assertions document the
            # silent contract at the test surface.
            assert not st_.saw_executing, (
                f"{s.tool_use_id} ({s.tool_name}) is silent but emitted "
                "tool_executing"
            )
            assert not st_.saw_result, (
                f"{s.tool_use_id} ({s.tool_name}) is silent but emitted "
                "tool_result"
            )
            assert not st_.saw_close, (
                f"{s.tool_use_id} ({s.tool_name}) is silent but emitted "
                "content_block_stop"
            )
        else:
            assert st_.saw_executing, (
                f"{s.tool_use_id} ({s.tool_name}) missing tool_executing"
            )
            assert st_.saw_result, (
                f"{s.tool_use_id} ({s.tool_name}) missing tool_result"
            )
            assert st_.saw_close, (
                f"{s.tool_use_id} ({s.tool_name}) missing content_block_stop"
            )


# Minimal counterexample for the orphan-progress emitter gap, found by
# Hypothesis during the 2026-07-02 test-debt burn-down. Pinned via
# @example below so the failure is deterministic, not fuzz-roulette.
_ORPHAN_PROGRESS_MINIMAL = [
    _ToolScenario(
        tool_use_id="tu-1",
        tool_name="firm_knowledge_check",  # user_visible=False
        progress_events=({"phase": "plan", "percent": 0, "message": ""},),
        succeeds=False,
    ),
]


@given(scenarios=_round_scenario())
@example(scenarios=_ORPHAN_PROGRESS_MINIMAL)
@settings(
    max_examples=100,
    deadline=2000,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
def test_progress_events_arrive_before_tool_result(scenarios: list[_ToolScenario]) -> None:
    """The 2026-05 buffered-progress bug: progress events were emitted
    AFTER tool_result. Hypothesis would have caught this on any scenario
    with a non-empty progress list. Locked here under random fuzz.

    VERDICT (2026-07-02 test-debt burn-down): DELIBERATELY RED — this
    is a REAL emitter gap, not a stale expectation, so the invariant is
    NOT weakened. The 2026-05-11 chip-visibility gate suppresses
    tool_executing / tool_result / content_block_stop (and
    content_block_start / input_json_delta in stream.py) for
    user_visible=False tools, but ``tool_progress`` in
    ``cyrenza/pipeline/_tool_execution.py`` is yielded WITHOUT the
    ``_is_visible`` check — both in the exec-vs-queue race loop and in
    the post-completion queue drain. A silent tool that pushes to its
    progress queue therefore emits an ORPHAN tool_progress frame the FE
    cannot correlate to any block. Minimal counterexample: one
    firm_knowledge_check call with a single progress event → wire shows
    tool_progress for tu-1 and nothing else for that tool. Latent in
    production (no silent tool emits progress today). Goes green when
    the emitter gates progress by visibility — do not "fix" it here.
    """
    frames = asyncio.run(_run_round(scenarios))
    silent_ids, silent_names = _split_silent(scenarios)
    # _per_tool_states_from_frames asserts internally that
    # tool_progress for a tool_use_id never arrives after its
    # tool_result — and, with forbid_silent_progress=True, that it
    # never arrives without a preceding tool_executing either (the
    # original, still-intended ordering contract). Failure raises.
    _per_tool_states_from_frames(
        frames,
        silent_ids=silent_ids,
        silent_names=silent_names,
        forbid_silent_progress=True,
    )


@given(scenarios=_round_scenario())
@settings(
    max_examples=100,
    deadline=2000,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
def test_close_metadata_matches_tool_outcome(scenarios: list[_ToolScenario]) -> None:
    """The success flag in content_block_stop metadata must match the
    actual tool outcome — not a hardcoded True (which we caught earlier
    in the session).

    Since the 2026-05-11 chip-visibility gate this invariant applies to
    USER-VISIBLE tools only: silent (user_visible=False) tools emit no
    content_block_stop at all, so there is no close metadata to check —
    instead we assert the close is genuinely absent."""
    frames = asyncio.run(_run_round(scenarios))
    silent_ids, silent_names = _split_silent(scenarios)
    state = _per_tool_states_from_frames(
        frames, silent_ids=silent_ids, silent_names=silent_names,
    )
    for s in scenarios:
        st_ = state[s.tool_use_id]
        if s.tool_name in _SILENT_TOOL_NAMES:
            # Protocol change (2026-05-11): no close frame for silent
            # tools — the pre-gate expectation of close metadata for
            # EVERY tool is stale. Assert absence so a metadata value
            # showing up here means the gate regressed.
            assert st_.close_metadata_success is None and not st_.saw_close, (
                f"{s.tool_use_id} ({s.tool_name}) is silent but carries "
                f"close metadata success={st_.close_metadata_success}"
            )
            continue
        assert st_.close_metadata_success == s.succeeds, (
            f"{s.tool_use_id}: scenario.succeeds={s.succeeds} but "
            f"close metadata.success={st_.close_metadata_success}"
        )
        assert st_.close_metadata_tool_name == s.tool_name, (
            f"{s.tool_use_id}: tool_name mismatch — "
            f"scenario={s.tool_name} vs metadata="
            f"{st_.close_metadata_tool_name}"
        )
        assert isinstance(st_.close_metadata_ms, (int, float)), (
            f"{s.tool_use_id}: missing or non-numeric execution_time_ms"
        )


@given(scenarios=_round_scenario())
@settings(
    max_examples=100,
    deadline=2000,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
def test_no_unknown_tool_use_ids_appear(scenarios: list[_ToolScenario]) -> None:
    """Every tool_use_id in the wire must correspond to a scenario.
    A leak (event referring to an id we never spawned) would indicate
    cross-tool state bleed."""
    valid_ids = {s.tool_use_id for s in scenarios}
    frames = asyncio.run(_run_round(scenarios))
    for frame in frames:
        ev_type, payload = _decode(frame)
        if ev_type in ("tool_executing", "tool_progress", "tool_result"):
            assert payload["tool_use_id"] in valid_ids, (
                f"unknown tool_use_id {payload['tool_use_id']!r} in "
                f"event {ev_type}"
            )


@given(scenarios=_round_scenario())
@settings(
    max_examples=100,
    deadline=2000,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
def test_progress_count_is_bounded_by_scenario(scenarios: list[_ToolScenario]) -> None:
    """The number of tool_progress events for each tool cannot exceed
    what the scenario emitted. Catches phantom progress events.

    Applies to visible AND silent tools: the emitter's tool_progress
    path is not gated by visibility (the known gap pinned red by
    test_progress_events_arrive_before_tool_result), so silent tools'
    orphan progress frames still count toward this ceiling. The
    default (non-forbidding) validator mode tolerates the orphans'
    existence so THIS invariant — the count bound — stays checkable
    on its own."""
    frames = asyncio.run(_run_round(scenarios))
    silent_ids, silent_names = _split_silent(scenarios)
    state = _per_tool_states_from_frames(
        frames, silent_ids=silent_ids, silent_names=silent_names,
    )
    for s in scenarios:
        st_ = state[s.tool_use_id]
        # Queue can drop on overflow (maxsize=16) — that bounds the
        # observed count from below by 0 and from above by what the
        # scenario produced.
        assert st_.progress_count <= len(s.progress_events), (
            f"{s.tool_use_id}: scenario emitted "
            f"{len(s.progress_events)} progress events but wire "
            f"showed {st_.progress_count}"
        )
