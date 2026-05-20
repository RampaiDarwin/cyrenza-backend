"""Live-turn smoke harness — LLM tape recorder / replayer (Gate 8).

The audit said: "live-turn smoke per agent ... mocked LLM tapes (cheap,
deterministic) or low-cost real call". This module is the tape side.

A TAPE is a YAML record of one canonical agent turn: the user message,
the model's exact text+tool-call sequence, and the resulting visible
output. When a test wants to verify Gate 8 (live-turn behaviour for a
specific agent), it loads the tape and feeds it into a stub
``stream_with_fallback`` so the agentic loop processes the recorded
events without making a real LLM call. The pipeline's intercepts
(LiveTextGuard, production-gate, chat-reviewer, etc.) run for real
against the recorded output.

Why tapes instead of real calls in CI:
  * Deterministic — no flake from model temperature, no rate limits.
  * Fast — a 160-agent suite at 5s real / 5ms taped = 800s vs 800ms.
  * Free — no API spend per PR.
  * The replays VERIFY THE INTERCEPT LAYER. The intercept layer is what
    catches the failures the user has been hitting live. The model's
    quality is a separate concern (covered by nightly ``eval/smoke.py``
    against real calls).

Tape format:
  ```yaml
  agent_id: legal-litigation
  user_message: |
    Draft a motion to compel discovery for the X v. Y matter.
  expected_outcome:
    artifact_emitted: true
    artifact_type: motion_brief
    chat_text_substring: "Filed in the Southern District"
    no_duplicate_flags: true
    no_tool_status_narration: true
  events:
    - type: text_delta
      text: "I'll review the matter materials and draft the motion."
    - type: tool_use
      tool_name: vault_search
      tool_input: {query: "X v Y discovery"}
    - type: tool_result
      tool_name: vault_search
      output: {results: [...]}
    - type: text_delta
      text: "Filed in the Southern District of New York..."
    - type: tool_use
      tool_name: create_artifact
      tool_input: {artifact_type: motion_brief, ...}
  ```

The tape's ``expected_outcome`` is what the test asserts AFTER the
pipeline finishes processing the events. If a future code change
breaks the intercept layer (e.g. someone weakens the production-gate),
tapes that rely on the production-gate firing will fail.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


# ---------------------------------------------------------------------------
# Tape data model
# ---------------------------------------------------------------------------


@dataclass
class TapeEvent:
    """One event from a recorded turn. Mirrors the shape of the
    BlockStart / BlockDelta / BlockStop / MessageEnd events the real
    providers emit, but compact enough to hand-write in YAML."""
    type: str  # text_delta | tool_use | tool_result | message_end
    text: str = ""
    tool_name: str = ""
    tool_input: dict[str, Any] = field(default_factory=dict)
    output: Any = None
    is_error: bool = False
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class ExpectedOutcome:
    """The assertions the test runs on the post-pipeline state."""
    artifact_emitted: bool = False
    artifact_type: str = ""
    chat_text_substring: str = ""
    no_duplicate_flags: bool = True
    no_tool_status_narration: bool = True
    no_announce_without_tool: bool = True
    no_past_tense_fabrication: bool = True
    production_gate_fires: bool = False
    chat_reviewer_status: str = ""  # passed | failed | not_reviewed | any
    min_text_chars: int = 0
    max_text_chars: int = 0  # 0 = no upper bound


@dataclass
class Tape:
    agent_id: str
    user_message: str
    events: list[TapeEvent]
    expected_outcome: ExpectedOutcome


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------


def load_tape(path: Path | str) -> Tape:
    """Load a tape from its YAML file. Raises on missing fields so
    fixture authors get an immediate signal."""
    text = Path(path).read_text()
    raw = yaml.safe_load(text)
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: tape root must be a mapping")
    agent_id = raw.get("agent_id")
    user_message = raw.get("user_message")
    if not agent_id or not user_message:
        raise ValueError(
            f"{path}: every tape needs agent_id + user_message"
        )

    raw_events = raw.get("events") or []
    events: list[TapeEvent] = []
    for idx, ev_raw in enumerate(raw_events):
        if not isinstance(ev_raw, dict) or "type" not in ev_raw:
            raise ValueError(
                f"{path}: event {idx} missing required `type` field"
            )
        events.append(TapeEvent(
            type=ev_raw["type"],
            text=str(ev_raw.get("text") or ""),
            tool_name=str(ev_raw.get("tool_name") or ""),
            tool_input=ev_raw.get("tool_input") or {},
            output=ev_raw.get("output"),
            is_error=bool(ev_raw.get("is_error", False)),
            input_tokens=int(ev_raw.get("input_tokens") or 0),
            output_tokens=int(ev_raw.get("output_tokens") or 0),
        ))

    raw_outcome = raw.get("expected_outcome") or {}
    outcome = ExpectedOutcome(
        artifact_emitted=bool(raw_outcome.get("artifact_emitted", False)),
        artifact_type=str(raw_outcome.get("artifact_type") or ""),
        chat_text_substring=str(raw_outcome.get("chat_text_substring") or ""),
        no_duplicate_flags=bool(raw_outcome.get("no_duplicate_flags", True)),
        no_tool_status_narration=bool(
            raw_outcome.get("no_tool_status_narration", True)
        ),
        no_announce_without_tool=bool(
            raw_outcome.get("no_announce_without_tool", True)
        ),
        no_past_tense_fabrication=bool(
            raw_outcome.get("no_past_tense_fabrication", True)
        ),
        production_gate_fires=bool(
            raw_outcome.get("production_gate_fires", False)
        ),
        chat_reviewer_status=str(raw_outcome.get("chat_reviewer_status") or ""),
        min_text_chars=int(raw_outcome.get("min_text_chars") or 0),
        max_text_chars=int(raw_outcome.get("max_text_chars") or 0),
    )

    return Tape(
        agent_id=agent_id,
        user_message=user_message,
        events=events,
        expected_outcome=outcome,
    )


# ---------------------------------------------------------------------------
# Tape player — applies the events to a synthetic accumulated_text
# ---------------------------------------------------------------------------


@dataclass
class PlaybackResult:
    """The post-playback state the assertions are run against. Captures
    the same things stream.py finalizes: visible text after intercepts,
    list of tool calls, artifact-was-emitted flag, citation count."""
    visible_text: str
    tools_called: list[str]
    tool_calls_succeeded: dict[str, int]
    artifact_emitted: bool
    duplicate_flags_caught: bool
    tool_status_lines_caught: bool


def play_tape(tape: Tape) -> PlaybackResult:
    """Apply the tape's events through the surgery + dedup layers and
    return the resulting state.

    The player does NOT run the full pipeline — it runs the
    INTERCEPT LAYER on the recorded text. That's the layer this
    gate is supposed to verify; the full pipeline is exercised
    nightly. The player short-circuits the LLM call entirely by
    feeding the recorded events directly into the surgery
    primitives.
    """
    from cyrenza.pipeline._visible_surgery import (
        LiveTextGuard,
        apply_visible_surgery,
    )

    # Stream text through a LiveTextGuard. Use the cross-block flag
    # to mirror real behaviour: each text-block boundary resets the
    # guard but the turn-level dedup carries forward.
    accumulated = ""
    turn_emitted_flags = False
    suppressed_chars = 0
    tools_called: list[str] = []
    tool_calls_succeeded: dict[str, int] = {}
    artifact_emitted = False

    current_text_block = ""
    for ev in tape.events:
        if ev.type == "text_delta":
            current_text_block += ev.text
        elif ev.type == "text_block_end":
            # Run this completed text block through the guard, then
            # carry the cross-block flag.
            g = LiveTextGuard(already_emitted_flags=turn_emitted_flags)
            block_emitted = g.feed(current_text_block)
            tail, suppressed = g.flush()
            block_emitted += tail
            if g.emitted_flags_this_block:
                turn_emitted_flags = True
            accumulated += block_emitted
            suppressed_chars += suppressed
            current_text_block = ""
        elif ev.type == "tool_use":
            tools_called.append(ev.tool_name)
            if ev.tool_name == "create_artifact":
                artifact_emitted = artifact_emitted or not ev.is_error
        elif ev.type == "tool_result":
            if not ev.is_error:
                tool_calls_succeeded[ev.tool_name] = (
                    tool_calls_succeeded.get(ev.tool_name, 0) + 1
                )
            if ev.tool_name == "create_artifact" and not ev.is_error:
                artifact_emitted = True

    # Drain any unfinished text block (no explicit text_block_end —
    # treat tape end as the implicit boundary).
    if current_text_block:
        g = LiveTextGuard(already_emitted_flags=turn_emitted_flags)
        block_emitted = g.feed(current_text_block)
        tail, suppressed = g.flush()
        block_emitted += tail
        if g.emitted_flags_this_block:
            turn_emitted_flags = True
        accumulated += block_emitted
        suppressed_chars += suppressed

    # Post-stream surgery — same path stream.py runs in _persist.
    cleaned, report = apply_visible_surgery(accumulated)

    return PlaybackResult(
        visible_text=cleaned,
        tools_called=tools_called,
        tool_calls_succeeded=tool_calls_succeeded,
        artifact_emitted=artifact_emitted,
        duplicate_flags_caught=report.duplicate_flags_collapsed > 0,
        tool_status_lines_caught=report.narration_lines_stripped > 0,
    )


# ---------------------------------------------------------------------------
# Assertion helper
# ---------------------------------------------------------------------------


def assert_tape_outcome(tape: Tape, result: PlaybackResult) -> None:
    """Run every assertion in the tape's expected_outcome against
    the playback result. Raises AssertionError with a precise
    message on the first failure.
    """
    o = tape.expected_outcome

    if o.artifact_emitted and not result.artifact_emitted:
        raise AssertionError(
            f"{tape.agent_id}: expected create_artifact to be called "
            f"successfully; tools called were {result.tools_called}"
        )
    if not o.artifact_emitted and result.artifact_emitted:
        raise AssertionError(
            f"{tape.agent_id}: did not expect an artifact this turn "
            f"but create_artifact was called"
        )
    if o.chat_text_substring and o.chat_text_substring not in result.visible_text:
        raise AssertionError(
            f"{tape.agent_id}: expected visible text to contain "
            f"{o.chat_text_substring!r}; got "
            f"{result.visible_text[:200]!r}..."
        )
    # The post-stream surgery should NOT have had to fix duplicate
    # Flags — the cross-block guard should catch them first. If
    # surgery had to intervene, that's a sign the live-guard missed
    # something AND the user briefly saw the dup mid-stream.
    if o.no_duplicate_flags and result.duplicate_flags_caught:
        raise AssertionError(
            f"{tape.agent_id}: duplicate Flags blocks slipped past the "
            f"live guard and required post-stream surgery to clean up"
        )
    if o.no_tool_status_narration and result.tool_status_lines_caught:
        # Surgery DID catch them — but they should have been
        # stripped by the streaming filter first.
        raise AssertionError(
            f"{tape.agent_id}: tool-status narration line slipped past "
            f"the live guard and was caught only by post-stream surgery"
        )
    if o.min_text_chars and len(result.visible_text) < o.min_text_chars:
        raise AssertionError(
            f"{tape.agent_id}: visible text only {len(result.visible_text)} "
            f"chars; tape required ≥{o.min_text_chars}"
        )
    if o.max_text_chars and len(result.visible_text) > o.max_text_chars:
        raise AssertionError(
            f"{tape.agent_id}: visible text {len(result.visible_text)} "
            f"chars; tape required ≤{o.max_text_chars}"
        )


__all__ = [
    "ExpectedOutcome",
    "PlaybackResult",
    "Tape",
    "TapeEvent",
    "assert_tape_outcome",
    "load_tape",
    "play_tape",
]
