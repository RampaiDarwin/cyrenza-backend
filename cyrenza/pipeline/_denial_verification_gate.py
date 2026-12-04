"""Verification-Before-Denial gate.

An agent must run ``firm_intelligence``
before stating that the firm has not previously produced / concluded /
committed to / worked on X. A categorical denial of prior firm work
WITHOUT that check is out of bounds.

This module enforces that boundary in the loop. A cheap regex detector fires
at the agentic loop's natural-exit point (a round that ends with no tool
calls). When the accumulated visible text contains a categorical denial of
prior firm work AND no firm-knowledge verification tool was called this
turn, we inject one remediation user-turn and loop once more. The model
either (1) calls ``firm_intelligence`` and grounds the finding, or
(2) softens the categorical denial into a clearly-unverified framing.

The editorial reviewer remains a nuanced post-finalization backstop, while
this deterministic gate catches clear cases before they ship.

False-positive control is deliberate: the patterns anchor on a
FIRM/WE subject + a denial of PRIOR WORK or EXISTENCE. A document
finding ("the contract does not contain an indemnity clause") or a
process statement ("we have not decided yet") is NOT a firm-history
denial and must not trigger.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Structured Firm Intelligence is the authoritative verification surface.
VERIFICATION_TOOL_NAMES: frozenset[str] = frozenset({"firm_intelligence"})


def turn_has_completed_verification(
    turn_tool_results: dict[str, list[dict]],
) -> bool:
    """Require a completed, query-scoped combined FI search—not just a call."""

    return any(
        item.get("verification_complete") is True
        and bool(item.get("verification_query"))
        for name in VERIFICATION_TOOL_NAMES
        for item in turn_tool_results.get(name, [])
    )


# Subject anchor — the denial must be about the FIRM / US, not a third
# party or a document. "we", "our firm", "the firm", "this firm".
_FIRM_SUBJECT = r"(?:we|our\s+firm|the\s+firm|this\s+firm)"

# Work verbs that describe firm work product / engagement history.
_WORK_VERBS = (
    r"(?:done|produced|created|drafted|prepared|written|authored|"
    r"worked\s+on|advised(?:\s+on)?|counseled|handled|represented|"
    r"analy[sz]ed|reviewed|opined(?:\s+on)?|concluded|committed(?:\s+to)?|"
    r"engaged(?:\s+on)?|filed|negotiated|structured|modeled|modelled|"
    r"underwrote|underwritten|valued|appraised|litigated)"
)

# 1. "we have not / the firm has never [previously] <worked on / advised> X"
#    The negated auxiliary + an optional short object span + a work verb.
_NEG_AUX = r"(?:have|has|had)\s+(?:not|never)(?:\s+(?:previously|ever|before|yet))?"
_DENIAL_PRIOR_WORK_RE = re.compile(
    rf"\b{_FIRM_SUBJECT}\s+{_NEG_AUX}\s+(?:[^.\n]{{0,40}}?\s+)?{_WORK_VERBS}\b",
    re.IGNORECASE,
)

# 2. "we have no prior work / no record / no previous deals on X"
_NO_PRIOR_OBJ = (
    r"no\s+(?:prior\s+|previous\s+|existing\s+|earlier\s+|past\s+)?"
    r"(?:work|record|history|experience|precedent|deals?|properties|"
    r"files?|memos?|analyses|opinions?)"
)
_DENIAL_NO_PRIOR_RE = re.compile(
    rf"\b{_FIRM_SUBJECT}\s+(?:have|has|had)\s+{_NO_PRIOR_OBJ}\b",
    re.IGNORECASE,
)

# 3. Existence denials — "no such deal exists", "there is no record of X
#    in our files", "there are no prior deals involving Y".
_DENIAL_EXISTENCE_RE = re.compile(
    r"\bno\s+such\s+(?:deal|property|record|file|"
    r"memo|analysis|opinion|precedent)\s+exists\b"
    r"|\bthere\s+(?:is|are)\s+no\s+(?:prior\s+|existing\s+|previous\s+)?"
    r"(?:record|deals?|properties|work|history)\s+"
    r"(?:of|for|on|involving|regarding|about)\b",
    re.IGNORECASE,
)

_DENIAL_PATTERNS = (
    _DENIAL_PRIOR_WORK_RE,
    _DENIAL_NO_PRIOR_RE,
    _DENIAL_EXISTENCE_RE,
)


@dataclass(frozen=True)
class DenialGateResult:
    """Outcome of :func:`detect`. ``matched_phrase`` is the literal
    excerpt that matched, used in the log line + metric context."""

    triggered: bool
    matched_phrase: str = ""


def detect(
    *,
    assistant_text: str,
    turn_called_verification_tool: bool,
) -> DenialGateResult:
    """Return ``triggered=True`` when the assistant text makes a
    categorical denial of prior firm work AND no firm-knowledge
    verification tool was called this turn.

    Args:
      assistant_text: the full visible text accumulated this turn
        (across every round of the agentic loop).
      turn_called_verification_tool: True if ``firm_intelligence`` fired this
        turn (success or
        failure — the point is the agent *attempted* verification).

    Returns:
      DenialGateResult. The caller logs + fires one remediation retry at
      the agentic loop's natural-exit point.
    """
    # If the agent verified, a denial is grounded — never trigger.
    if turn_called_verification_tool:
        return DenialGateResult(triggered=False)
    if not assistant_text:
        return DenialGateResult(triggered=False)
    for pattern in _DENIAL_PATTERNS:
        match = pattern.search(assistant_text)
        if match:
            return DenialGateResult(
                triggered=True,
                matched_phrase=match.group(0).strip(),
            )
    return DenialGateResult(triggered=False)


DENIAL_VERIFICATION_REMEDIATION_TEXT = (
    "You stated that the firm has not previously done / has no prior "
    "work on / has no record of something — a categorical denial of "
    "prior firm work — but you did not call firm_intelligence this "
    "turn. A categorical denial about the firm's own history without "
    "verifying it is out of bounds: the firm may well have prior work "
    "you didn't check for.\n\n"
    "Choose one and produce the corrected response:\n"
    " 1. CALL firm_intelligence with action=search "
    "now. If it returns prior work, cite it with a [FIRM:...] marker "
    "and correct the denial. If it genuinely returns nothing, you may "
    "then state the absence — grounded in the check you just ran.\n"
    " 2. SOFTEN the claim into a clearly-unverified framing — e.g. \"I "
    "haven't found prior firm work on this in what I've checked so "
    "far\" — so the user understands you have not verified the firm's "
    "full history.\n\n"
    "Pick one. Do not assert a categorical denial of prior firm work "
    "in a turn where you ran no Firm Intelligence search."
)


def build_remediation_messages(
    *,
    round_thinking: str,
    round_thinking_signature: str | None,
    round_text: str,
) -> list[dict]:
    """Build the ``[assistant, user]`` message pair the agentic loop
    appends before its retry round.

    Same shape as the sibling gates'
    :func:`cyrenza.pipeline._announce_without_tool.build_remediation_messages`
    so the caller can ``messages.extend(...)`` + ``continue`` with no
    other changes.
    """
    assistant_content: list[dict] = []
    if round_thinking:
        thinking_block: dict = {"type": "thinking", "thinking": round_thinking}
        if round_thinking_signature:
            thinking_block["signature"] = round_thinking_signature
        assistant_content.append(thinking_block)
    if round_text:
        assistant_content.append({"type": "text", "text": round_text})
    if not assistant_content:
        assistant_content.append({"type": "text", "text": " "})

    return [
        {"role": "assistant", "content": assistant_content},
        {"role": "user", "content": DENIAL_VERIFICATION_REMEDIATION_TEXT},
    ]


# How many denial-verification retries are allowed per turn. One — same
# reasoning as the sibling gates: a model that denies-without-verifying
# twice isn't going to self-correct, and the post-hoc chat reviewer +
# the user both see the (now-second) occurrence.
MAX_DENIAL_VERIFICATION_RETRIES = 1


__all__ = [
    "DENIAL_VERIFICATION_REMEDIATION_TEXT",
    "MAX_DENIAL_VERIFICATION_RETRIES",
    "VERIFICATION_TOOL_NAMES",
    "turn_has_completed_verification",
    "DenialGateResult",
    "build_remediation_messages",
    "detect",
]
