"""Discipline gate — announce-without-tool detector.

Catches the failure mode where the agent writes a forward-leaning
tool-intent phrase ("I'll search the vault…") and then ends the
turn without actually calling the tool. The detector fires one
remediation retry; the model gets a chance to either call the tool
or remove the announcement.

These tests pin:
  * Forward-leaning intent triggers the detector
  * Past-tense narration does NOT trigger
  * Generic discussion of the verb does NOT trigger
  * The detector skips when tools WERE called this round
  * The remediation message pair has the correct shape
"""

from __future__ import annotations

import pytest

from cyrenza.pipeline._announce_without_tool import (
    ANNOUNCE_REMEDIATION_TEXT,
    MAX_ANNOUNCE_REMEDIATION_RETRIES,
    build_remediation_messages,
    detect,
)


class TestForwardLeaningIntent:
    """Forward / immediate-present phrases should trigger."""

    @pytest.mark.parametrize("text", [
        "I'll search the vault for closing conditions.",
        "I will search the firm's prior work on this matter.",
        "Let me check the firm's history on Apex Realty.",
        "Let me look at the deal documents.",
        "I'm going to run the calculation now.",
        "I'm about to pull the most recent 10-K.",
        "Going to query CoStar for the comps.",
        "We'll review the contract next.",
        "Let me verify the assumptions before I write this.",
        "I'll fetch the relevant chunks of the term sheet.",
        "Let me compute the breakeven.",
        "I'll consult the legal specialist on this.",
        'Producing the revised recommendation document now.',
        "Now I'll build the sourced comparison.",
        "I'll prepare the revised memo.",
        "I'm updating the comparison now.",
        "Now preparing the revised document.",
    ])
    def test_intent_triggers(self, text):
        result = detect(round_text=text, round_had_tool_calls=False)
        assert result.triggered is True, (
            f"Should have detected intent in: {text!r}"
        )
        assert result.matched_phrase, "Matched phrase should be populated"

    def test_match_includes_verb(self):
        """The matched_phrase must include both auxiliary + verb so
        the log line is actionable."""
        result = detect(
            round_text="I'll search the vault for X.",
            round_had_tool_calls=False,
        )
        assert "search" in result.matched_phrase.lower()


class TestPastTenseDoesNotTrigger:
    """Narration referencing completed work should NOT trigger."""

    @pytest.mark.parametrize("text", [
        "I searched the vault and found three relevant files.",
        "I checked the firm's history and we have not advised on this.",
        "After running the calculation, the result is 12%.",
        "I looked at the term sheet — here are the key clauses.",
        "I pulled the 10-K; the relevant section is on page 42.",
        "I reviewed the contract earlier this turn.",
        "I queried CoStar and the comps are in the table below.",
        "I consulted the M&A specialist on the convertible note.",
        "I verified the assumption against the firm's prior work.",
    ])
    def test_past_tense_does_not_trigger(self, text):
        result = detect(round_text=text, round_had_tool_calls=False)
        assert result.triggered is False, (
            f"Past-tense should NOT have triggered: {text!r}"
        )


class TestGenericDiscussionDoesNotTrigger:
    """Talking about a verb generically (not as a tool announcement)
    should NOT trigger."""

    @pytest.mark.parametrize("text", [
        "Users can search the vault for closing conditions.",
        "The system will run the calculation automatically.",
        "Searching the corpus across multiple folders is supported.",
        "Anyone reviewing this contract should examine clause 4.2.",
        "The team needs to look at the 10-K before approving.",
        "Vault search is the right tool when you don't know the file id.",
        "I will not assume the missing inputs.",
        "I will need the missing fee before comparing total costs.",
    ])
    def test_generic_discussion_does_not_trigger(self, text):
        result = detect(round_text=text, round_had_tool_calls=False)
        assert result.triggered is False, (
            f"Generic discussion should NOT have triggered: {text!r}"
        )


class TestRoundHadToolCalls:
    """When tools WERE called this round, the detector should skip."""

    def test_intent_with_tool_call_skips(self):
        """Even if the text reads as an announcement, if tools were
        called this round we don't fire a retry — the announcement
        was followed through."""
        result = detect(
            round_text="I'll search the vault for closing conditions.",
            round_had_tool_calls=True,
        )
        assert result.triggered is False
        assert result.matched_phrase == ""


class TestEdgeCases:
    def test_empty_text_does_not_trigger(self):
        result = detect(round_text="", round_had_tool_calls=False)
        assert result.triggered is False

    def test_none_safe(self):
        # Defensive: empty string is the contract; shouldn't crash.
        result = detect(round_text="", round_had_tool_calls=False)
        assert result.triggered is False

    def test_capitalization_does_not_break_detection(self):
        result = detect(
            round_text="LET ME SEARCH THE VAULT.",
            round_had_tool_calls=False,
        )
        assert result.triggered is True


class TestRemediationMessages:
    def test_remediation_message_pair_shape(self):
        msgs = build_remediation_messages(
            round_thinking="planning to search...",
            round_thinking_signature=None,
            round_text="I'll search the vault for X.",
        )
        assert len(msgs) == 2
        # First message is the assistant's prior turn replayed.
        assert msgs[0]["role"] == "assistant"
        assert isinstance(msgs[0]["content"], list)
        # Second message is the user-turn remediation.
        assert msgs[1]["role"] == "user"
        assert "announced a tool call" in msgs[1]["content"]
        assert ANNOUNCE_REMEDIATION_TEXT == msgs[1]["content"]

    def test_remediation_handles_empty_round(self):
        """Defensive — never produce an assistant turn with empty
        content (provider would reject it)."""
        msgs = build_remediation_messages(
            round_thinking="",
            round_thinking_signature=None,
            round_text="",
        )
        assert len(msgs) == 2
        assert msgs[0]["content"]  # non-empty
        # Fallback minimal text block keeps the provider happy.
        assert any(
            isinstance(c, dict) and c.get("type") == "text"
            for c in msgs[0]["content"]
        )

    def test_remediation_includes_thinking_block_when_signed(self):
        """When thinking + signature are present, the assistant turn
        must replay the thinking block with its signature so the
        provider's extended-thinking contract is preserved on retry."""
        msgs = build_remediation_messages(
            round_thinking="step by step plan",
            round_thinking_signature="sig-abc",
            round_text="Let me check.",
        )
        thinking_blocks = [
            c for c in msgs[0]["content"]
            if isinstance(c, dict) and c.get("type") == "thinking"
        ]
        assert len(thinking_blocks) == 1
        assert thinking_blocks[0]["signature"] == "sig-abc"


class TestRetryLimit:
    def test_max_retries_is_one(self):
        """A model that violates twice has demonstrated it isn't
        going to self-correct — pinning the cap at 1 protects token
        budget."""
        assert MAX_ANNOUNCE_REMEDIATION_RETRIES == 1


class TestStreamWiring:
    """Pin that stream.py wires the detector at the natural exit
    point — the import + counter increment must be present in source."""

    def test_stream_imports_detector(self):
        from pathlib import Path
        src = Path("cyrenza/pipeline/stream.py").read_text()
        assert "_announce_without_tool" in src
        assert "_announce_remediation_retries_used" in src
        assert "announce_without_tool_retry" in src
