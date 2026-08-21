"""#28 — Verification-Before-Denial in-loop gate.

The gate (:mod:`cyrenza.pipeline._denial_verification_gate`) fires one
remediation retry when the assistant makes a categorical denial of prior
firm work AND no firm-knowledge verification tool was called this turn.
Mirrors the sibling discipline gates' detect / build / cap contract.
"""

from __future__ import annotations

import pytest

from cyrenza.pipeline._denial_verification_gate import (
    DENIAL_VERIFICATION_REMEDIATION_TEXT,
    MAX_DENIAL_VERIFICATION_RETRIES,
    VERIFICATION_TOOL_NAMES,
    build_remediation_messages,
    detect,
    turn_has_completed_verification,
)

# Categorical denials of PRIOR FIRM WORK — these must trigger when no
# verification tool ran this turn.
_DENIAL_CASES = [
    "We have not previously underwritten a cold-storage conversion.",
    "The firm has never worked on a deal like this.",
    "Our firm has no prior work on office-to-residential conversions.",
    "We have no prior deals involving this sponsor.",
    "The firm has not produced any analysis of this waterfall structure.",
    "No such property exists in our records.",
    "There are no prior deals involving Project Atlas.",
    "We have not handled a lease-up of this kind before.",
]

# Statements that must NOT trigger — document findings, process
# statements, third-party denials, softened/unverified framings.
_NON_DENIAL_CASES = [
    "The lease does not contain an expense cap.",                    # doc finding
    "We have not decided on the final structure yet.",              # process, not history
    "The counterparty has no prior dealings with this vendor.",     # third party, not the firm
    "I haven't found prior firm work on this in what I've checked.", # softened framing
    "The DSCR provides adequate cushion; recommend APPROVE.",        # unrelated
    "We will prepare the memo once the schedule is confirmed.",      # future work
]


class TestDetect:
    @pytest.mark.parametrize("text", _DENIAL_CASES)
    def test_categorical_denial_without_verification_triggers(self, text):
        result = detect(
            assistant_text=text, turn_called_verification_tool=False,
        )
        assert result.triggered is True
        assert result.matched_phrase  # non-empty excerpt

    @pytest.mark.parametrize("text", _DENIAL_CASES)
    def test_same_denial_with_verification_does_not_trigger(self, text):
        # The agent ran firm_knowledge_check — the denial is grounded.
        result = detect(
            assistant_text=text, turn_called_verification_tool=True,
        )
        assert result.triggered is False

    @pytest.mark.parametrize("text", _NON_DENIAL_CASES)
    def test_non_firm_denials_do_not_trigger(self, text):
        result = detect(
            assistant_text=text, turn_called_verification_tool=False,
        )
        assert result.triggered is False, f"false positive on: {text!r}"

    def test_empty_text_does_not_trigger(self):
        assert detect(
            assistant_text="", turn_called_verification_tool=False,
        ).triggered is False

    def test_denial_embedded_in_longer_answer_triggers(self):
        text = (
            "Here is my analysis of the proposed indemnity cap.\n\n"
            "The market standard for SaaS deals of this size is 1x "
            "purchase price. We have not previously advised on a deal "
            "with an uncapped indemnity, so I am proceeding from market "
            "norms.\n\nRecommendation: hold the cap at 1x."
        )
        result = detect(
            assistant_text=text, turn_called_verification_tool=False,
        )
        assert result.triggered is True
        assert "not previously advised" in result.matched_phrase.lower()


class TestRemediationMessages:
    def test_shape_is_assistant_then_user(self):
        msgs = build_remediation_messages(
            round_thinking="considering firm history",
            round_thinking_signature="sig-abc",
            round_text="We have no prior work on this.",
        )
        assert len(msgs) == 2
        assert msgs[0]["role"] == "assistant"
        assert msgs[1]["role"] == "user"
        assert msgs[1]["content"] == DENIAL_VERIFICATION_REMEDIATION_TEXT
        # thinking + text both present in the assistant turn
        kinds = [b["type"] for b in msgs[0]["content"]]
        assert "thinking" in kinds
        assert "text" in kinds

    def test_empty_round_still_produces_valid_assistant_turn(self):
        # An empty assistant turn would be rejected by the provider —
        # the builder must emit a minimal text block.
        msgs = build_remediation_messages(
            round_thinking="", round_thinking_signature=None, round_text="",
        )
        assert msgs[0]["content"], "assistant content must not be empty"
        assert msgs[0]["content"][0]["type"] == "text"

    def test_remediation_names_the_tool_and_two_resolutions(self):
        # The nudge must name Firm Intelligence and offer verify-or-soften.
        assert "firm_intelligence" in DENIAL_VERIFICATION_REMEDIATION_TEXT
        assert "[FIRM:" in DENIAL_VERIFICATION_REMEDIATION_TEXT


class TestContract:
    def test_single_retry_cap(self):
        assert MAX_DENIAL_VERIFICATION_RETRIES == 1

    def test_verification_uses_the_authoritative_firm_surface(self):
        assert VERIFICATION_TOOL_NAMES == frozenset({"firm_intelligence"})

    def test_only_completed_query_scoped_search_counts(self):
        assert turn_has_completed_verification({
            "firm_intelligence": [{
                "verification_query": "cold storage precedents",
                "verification_complete": True,
            }],
        })
        assert not turn_has_completed_verification({
            "firm_intelligence": [{
                "verification_query": "",
                "verification_complete": True,
            }],
        })
        assert not turn_has_completed_verification({
            "firm_intelligence": [{
                "verification_query": "cold storage precedents",
                "verification_complete": False,
            }],
        })
