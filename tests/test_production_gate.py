"""Tests for :mod:`cyrenza.pipeline._production_gate`.

Closes the gap the 2026-05-11 pitchbook-production incident exposed:
an agent that declares ``produces: [pitchbook]`` ends the turn with
2,000 words of prose narration and no PPTX. The detector here fires
in that scenario so the agentic loop can run one remediation retry.

The unit tests below pin every branch of the truth table:

  | round_has_tools | artifact_expected | produces | created_artifact | triggered |
  | --------------- | ----------------- | -------- | ---------------- | --------- |
  | True            | *                 | *        | *                | False     |
  | False           | False             | *        | *                | False     |
  | False           | True              | empty    | *                | False     |
  | False           | True              | [...]    | True             | False     |
  | False           | True              | [...]    | False            | True      |

The "create_artifact succeeded" detector treats a tool result with
``success=False`` as a failure — the agent did call the tool, but it
failed. The gate still fires in that case because the synthesis
engine's own recovery matrix has already had its chance; falling
through to a forced retry gives the model one more shot.
"""
from __future__ import annotations

from dataclasses import dataclass

from cyrenza.pipeline._production_gate import (
    MAX_PRODUCTION_GATE_RETRIES,
    build_remediation_messages,
    detect,
)


@dataclass
class _FakeAgent:
    agent_id: str = "fake-agent"
    produces: list[str] | None = None


# ---------------------------------------------------------------------------
# REGRESSION (2026-06-05): the gate reads ``agent.produces`` but the real
# runtime object is a ``LoadedAgent`` — which promoted ``industry`` but NOT
# ``produces``, so ``getattr(agent, "produces", None)`` was always None and
# the gate NEVER fired for any real agent (fleet-wide "no deliverable").
# The unit tests above all used the ``_FakeAgent`` stub (which HAS
# ``produces``), so they passed while production was broken. This test
# pins the integration against the REAL loader so the bug can't return.
# ---------------------------------------------------------------------------


def test_real_loaded_agent_exposes_produces_and_gate_fires():
    from cyrenza.agents.registry import _load_agent_file

    agent = _load_agent_file(
        "cyrenza/agents/definitions/commercial_real_estate/cre_credit_memo_v3.yaml"
    )
    assert agent is not None
    # The bug: this was [] / missing. The fix promotes it from the spec.
    assert agent.produces, "LoadedAgent.produces must reflect the YAML"
    assert "credit_memo" in agent.produces

    # The exact live scenario: deliverable expected, model narrated, no
    # create_artifact this turn → the gate MUST force a retry.
    result = detect(
        agent=agent,
        intent_artifact_expected=True,
        turn_tool_results=[],
        round_had_tool_calls=False,
    )
    assert result.triggered is True
    assert result.primary_produces == "credit_memo"


def test_real_loaded_agent_gate_silent_when_artifact_shipped():
    from cyrenza.agents.registry import _load_agent_file

    agent = _load_agent_file(
        "cyrenza/agents/definitions/commercial_real_estate/cre_credit_memo_v3.yaml"
    )
    result = detect(
        agent=agent,
        intent_artifact_expected=True,
        turn_tool_results=[{"tool_name": "create_artifact", "success": True}],
        round_had_tool_calls=False,
    )
    assert result.triggered is False


# ---------------------------------------------------------------------------
# detect() truth table
# ---------------------------------------------------------------------------


def test_does_not_fire_when_round_had_tool_calls():
    """Mid-loop rounds always have tool calls — the gate only fires
    at the natural-exit point. If we fire mid-loop we'd interrupt
    real forward progress."""
    result = detect(
        agent=_FakeAgent(produces=["pitchbook"]),
        intent_artifact_expected=True,
        turn_tool_results=[],
        round_had_tool_calls=True,
    )
    assert not result.triggered


def test_does_not_fire_when_intent_was_not_artifact_expected():
    """The user asked a question, not for a deliverable. The agent
    correctly answered without create_artifact — no remediation."""
    result = detect(
        agent=_FakeAgent(produces=["pitchbook"]),
        intent_artifact_expected=False,
        turn_tool_results=[],
        round_had_tool_calls=False,
    )
    assert not result.triggered


def test_does_not_fire_when_agent_has_no_produces():
    """A research / Q&A archetype agent that doesn't declare any
    deliverables has nothing to produce. Skipping create_artifact
    is the correct behaviour for those agents."""
    result = detect(
        agent=_FakeAgent(produces=[]),
        intent_artifact_expected=True,
        turn_tool_results=[],
        round_had_tool_calls=False,
    )
    assert not result.triggered


def test_does_not_fire_when_create_artifact_succeeded():
    """The agent did its job — the artifact shipped. No retry needed."""
    result = detect(
        agent=_FakeAgent(produces=["pitchbook"]),
        intent_artifact_expected=True,
        turn_tool_results=[
            {"tool_name": "create_artifact", "success": True},
        ],
        round_had_tool_calls=False,
    )
    assert not result.triggered


def test_fires_when_create_artifact_succeeded_is_one_of_multiple_tool_results():
    """The agent called several tools; one of them was a successful
    create_artifact. The gate still recognises that as success."""
    result = detect(
        agent=_FakeAgent(produces=["pitchbook"]),
        intent_artifact_expected=True,
        turn_tool_results=[
            {"tool_name": "vault_search", "success": True},
            {"tool_name": "create_artifact", "success": True},
            {"tool_name": "web_search", "success": True},
        ],
        round_had_tool_calls=False,
    )
    assert not result.triggered


def test_fires_when_create_artifact_failed_outright():
    """The agent did call create_artifact but it failed. The
    synthesis-engine recovery matrix has already had its turn; we
    fire the gate so the model gets one more shot."""
    result = detect(
        agent=_FakeAgent(produces=["pitchbook"]),
        intent_artifact_expected=True,
        turn_tool_results=[
            {"tool_name": "create_artifact", "success": False},
        ],
        round_had_tool_calls=False,
    )
    assert result.triggered
    assert result.primary_produces == "pitchbook"


def test_fires_when_agent_skipped_create_artifact_entirely():
    """The canonical pitchbook-production incident. The agent owed a
    pitchbook, the user asked for one, and the model shipped prose
    instead. Gate fires."""
    result = detect(
        agent=_FakeAgent(produces=["pitchbook", "investment_memo"]),
        intent_artifact_expected=True,
        turn_tool_results=[
            {"tool_name": "vault_search", "success": True},
        ],
        round_had_tool_calls=False,
    )
    assert result.triggered
    assert result.primary_produces == "pitchbook"


def test_fires_when_no_tools_called_at_all():
    """The most extreme case — model emitted only text, no tools, no
    artifact. Gate fires."""
    result = detect(
        agent=_FakeAgent(produces=["credit_memo"]),
        intent_artifact_expected=True,
        turn_tool_results=[],
        round_had_tool_calls=False,
    )
    assert result.triggered
    assert result.primary_produces == "credit_memo"


# ---------------------------------------------------------------------------
# build_remediation_messages — output shape + content
# ---------------------------------------------------------------------------


def test_remediation_messages_have_assistant_then_user_shape():
    """Mirrors the announce-without-tool helper so the caller can
    ``messages.extend(...) + continue`` without other changes."""
    msgs = build_remediation_messages(
        round_thinking="planning the deck...",
        round_thinking_signature="sig123",
        round_text="Here is what a pitchbook would contain.",
        primary_produces="pitchbook",
    )
    assert len(msgs) == 2
    assert msgs[0]["role"] == "assistant"
    assert msgs[1]["role"] == "user"


def test_remediation_user_message_names_the_artifact_type():
    """The user-turn nudge must thread the specific artifact_type so
    the model has a concrete value for the tool call. Generic 'call
    create_artifact' doesn't reliably trigger the call."""
    msgs = build_remediation_messages(
        round_thinking="",
        round_thinking_signature=None,
        round_text="The deliverable would have these sections...",
        primary_produces="cre_valuation",
    )
    user_text = msgs[1]["content"]
    assert "cre_valuation" in user_text
    assert "create_artifact" in user_text


def test_remediation_user_message_tells_model_not_to_narrate():
    """The failure mode is "narrate instead of build" — the
    remediation must explicitly forbid that path."""
    msgs = build_remediation_messages(
        round_thinking="",
        round_thinking_signature=None,
        round_text="What a pitchbook would say...",
        primary_produces="pitchbook",
    )
    user_text = msgs[1]["content"]
    assert "Build it" in user_text or "build it" in user_text.lower()


def test_remediation_handles_missing_thinking():
    """No thinking block on this round? Fine — assistant turn still
    needs SOMETHING (providers reject empty content)."""
    msgs = build_remediation_messages(
        round_thinking="",
        round_thinking_signature=None,
        round_text="",
        primary_produces="memo",
    )
    assert len(msgs) == 2
    # Assistant content has at least one block, even if empty text.
    assert len(msgs[0]["content"]) >= 1


def test_remediation_includes_thinking_block_when_signature_present():
    """Provider contract — thinking blocks need their signature for
    re-submission."""
    msgs = build_remediation_messages(
        round_thinking="some plan",
        round_thinking_signature="sig",
        round_text="some output",
        primary_produces="memo",
    )
    assistant = msgs[0]["content"]
    thinking_blocks = [b for b in assistant if b.get("type") == "thinking"]
    assert len(thinking_blocks) == 1
    assert thinking_blocks[0]["signature"] == "sig"


# ---------------------------------------------------------------------------
# Retry budget
# ---------------------------------------------------------------------------


def test_retry_budget_is_one():
    """One retry is the right cap — a model that ignores an
    explicit "you owe a deliverable" instruction has decided not to
    ship. Further retries waste tokens."""
    assert MAX_PRODUCTION_GATE_RETRIES == 1
