"""Gate 8 — LLM tape replay tests.

Iterates every YAML tape under ``tests/bar/tapes/`` and runs it
through the intercept layer. Each tape asserts a specific outcome
about discipline behaviour; this test surfaces a failure the moment
someone weakens the intercept layer.

Tapes are added per-agent over time. The current set is a smoke
suite proving the harness works; the long-tail goal (per the audit)
is one canonical tape per production agent (160 total). Adding a
tape is a YAML edit, not Python code.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.bar._llm_tape import (
    Tape,
    assert_tape_outcome,
    load_tape,
    play_tape,
)
from cyrenza.pipeline._production_gate import detect as detect_production_gate


TAPES_DIR = Path(__file__).parent / "tapes"


def _all_tapes() -> list[Path]:
    return sorted(TAPES_DIR.glob("*.yaml"))


@pytest.mark.parametrize(
    "tape_path",
    _all_tapes(),
    ids=lambda p: p.stem,
)
def test_tape_replay(tape_path: Path):
    """Replay one tape through the intercept layer and run its
    asserted outcomes. Tape failures point at a specific intercept
    that regressed; the failure message names the agent and the
    failing assertion."""
    tape = load_tape(tape_path)
    result = play_tape(tape)
    assert_tape_outcome(tape, result)


@dataclass
class _Agent:
    agent_id: str
    produces: list[str] | None = None


@pytest.mark.parametrize(
    "tape_path",
    _all_tapes(),
    ids=lambda p: p.stem,
)
def test_tape_production_gate_alignment(tape_path: Path):
    """If a tape's expected outcome says ``production_gate_fires:
    true``, verify the production-gate detector recognizes the
    playback state as a fire condition. Symmetrically, if a tape
    says the gate should NOT fire, verify it doesn't.

    This is the cross-check that the intercept-layer's production-
    gate stays aligned with what the tapes expect. A future change
    that weakens the gate would break tape assertions; a future
    change to a tape's outcome that's inconsistent with the gate's
    behaviour fails here.
    """
    tape = load_tape(tape_path)
    result = play_tape(tape)

    # The gate needs `agent` (with `produces`) + intent_artifact_expected
    # + turn_tool_results. We synthesize these from the tape: we
    # treat `agent_id` as having a non-empty produces list if the
    # tape declares an artifact_type (which signals the agent CAN
    # produce that type). intent_artifact_expected = True by
    # assumption — the tape user-message asked for a deliverable
    # whenever production_gate_fires is True.
    produces = (
        [tape.expected_outcome.artifact_type or "deliverable"]
        if tape.expected_outcome.production_gate_fires
           or tape.expected_outcome.artifact_emitted
        else []
    )
    agent = _Agent(agent_id=tape.agent_id, produces=produces)
    # Build the tool-result list shape the detector expects.
    tool_results: list[dict] = []
    for tname, n in result.tool_calls_succeeded.items():
        for _ in range(n):
            tool_results.append({"tool_name": tname, "success": True})

    detection = detect_production_gate(
        agent=agent,
        intent_artifact_expected=bool(
            tape.expected_outcome.production_gate_fires
            or tape.expected_outcome.artifact_emitted
        ),
        turn_tool_results=tool_results,
        round_had_tool_calls=False,
    )

    if tape.expected_outcome.production_gate_fires:
        assert detection.triggered, (
            f"{tape.agent_id}: tape says production_gate_fires=True "
            f"but the detector did not trigger. tools_called="
            f"{result.tools_called}, artifact_emitted="
            f"{result.artifact_emitted}"
        )
    else:
        # Only assert non-firing for tapes where artifact WAS shipped
        # (otherwise the gate could fire for other reasons unrelated
        # to the tape's intent).
        if tape.expected_outcome.artifact_emitted:
            assert not detection.triggered, (
                f"{tape.agent_id}: tape shipped an artifact "
                f"but the production-gate fired anyway"
            )


def test_tapes_directory_is_not_empty():
    """Trip-wire: if the tapes directory is empty, the parametrize
    above produces zero tests and CI silently passes. This test
    fails-loud if no tapes exist."""
    tapes = _all_tapes()
    assert len(tapes) >= 2, (
        f"Live-turn smoke harness requires at least 2 sample tapes "
        f"(one passing, one production-gate-regression). Found "
        f"{len(tapes)} in {TAPES_DIR}."
    )
