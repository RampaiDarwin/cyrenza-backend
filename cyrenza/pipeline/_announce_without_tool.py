"""Announce-without-tool detector.

Catches the discipline failure where the agent writes "I'll search the
vault for X" or "Let me check firm history" and then ends the turn
without actually calling the tool. The user sees a confident-sounding
preamble that promised work, no tool card, no result — just empty
follow-through.

Wired into the agentic loop at the natural-exit point (when a round
ends with no tool calls). If the round's visible text contains a
forward-leaning tool-intent phrase AND no tool was actually called
this round, we fire one remediation retry. The retry tells the model
"you announced a tool call but did not make one — either remove the
announcement or call the tool."

Tight false-positive control:
  * Only matches FUTURE / IMMEDIATE PRESENT intent ("I'll search",
    "let me check", "I'm going to look").
  * Past-tense narration ("I searched", "after running the
    calculation") is NOT matched — that text references work the
    agent already did in an earlier round of this turn.
  * Generic discussion of the verb is NOT matched — e.g. "users can
    search the vault for closing conditions" is not a tool intent
    by the agent itself.

Assistant-authored progress is legitimate when accompanied by execution.
The same action-intent detector also protects the tools-disabled final
response; a refusal or clarification is not a promise to start production.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# The verbs the agent uses when announcing imminent tool work. Each
# one maps cleanly to one or more registered tools — search/check/
# look/pull/fetch/query/run/calculate.
_INTENT_VERBS = (
    r"search(?:ing)?"
    r"|check(?:ing)?"
    r"|look(?:ing)?(?:\s+at|\s+up|\s+into|\s+through)?"
    r"|run(?:ning)?"
    r"|pull(?:ing)?"
    r"|fetch(?:ing)?"
    r"|query(?:ing)?"
    r"|calculat(?:e|ing)"
    r"|comput(?:e|ing)"
    r"|review(?:ing)?"
    r"|examin(?:e|ing)"
    r"|analy[sz](?:e|ing)"
    r"|consult(?:ing)?"
    r"|verif(?:y|ying)"
    r"|read(?:ing)?|build(?:ing)?|prepar(?:e|ing)|produc(?:e|ing)"
    r"|draft(?:ing)?|updat(?:e|ing)|recomput(?:e|ing)|reconcil(?:e|ing)"
)

# Forward-leaning subject + auxiliary patterns. We require BOTH a
# future-leaning auxiliary ("I'll", "let me", "I'm going to") AND
# an intent verb. The combination is what distinguishes "I'll search
# the vault" (announcement) from "I searched the vault" (past).
_FORWARD_AUXILIARIES = (
    r"I['’ ]?ll\s+"
    r"|I\s+will\s+"
    r"|I['’ ]?m\s+(?:(?:going\s+to|about\s+to|now)\s+)?"
    r"|Let\s+me\s+"
    r"|Let's\s+"
    r"|We[' ]?ll\s+"
    r"|We\s+will\s+"
    r"|Going\s+to\s+"
)

INTENT_PHRASE_RE = re.compile(
    rf"\b(?:{_FORWARD_AUXILIARIES})(?:{_INTENT_VERBS})\b",
    re.IGNORECASE,
)

IMMEDIATE_INTENT_RE = re.compile(
    r"^(?:(?:Reading|Updating|Building|Preparing|Producing|Checking|Comparing|Recomputing|Reconciling|Drafting)"
    r"\s+[^.!?;\n]+\s+now|Now,?\s+(?:reading|updating|building|preparing|producing|checking|comparing|recomputing|reconciling|drafting)"
    r"\s+[^.!?;\n]+)[.!?]?$", re.IGNORECASE,
)


# 2026-05-11 — past-tense fabrication detector.
#
# Catches the OTHER discipline failure the forward-leaning regex
# misses: the agent claims to have ALREADY done tool work without
# having called any tool. "I found three items in the vault", "I
# searched our firm history", "I checked the prior agreements" —
# the user reads a confident past-tense claim and assumes the work
# happened. It didn't.
#
# Conservative gate to avoid false positives on legitimate
# recap-of-prior-round prose: the detector only fires if the FULL
# turn (across every round) had zero tool calls. An earlier round
# that called vault_evidence and a later text-only round can still
# legitimately say "I found three items" — that round is summarizing
# what the earlier round produced.
#
# Subject anchors (vault / firm / firm history / prior work / etc.)
# are reused from the narration-line regex so the two surgery
# layers agree on what constitutes "tool-domain work."
_PAST_TENSE_VERBS = (
    r"searched|found|located|checked|queried|pulled|retrieved|fetched|"
    r"looked\s+(?:at|up|into|through)|reviewed|examined|analyzed|"
    r"analysed|consulted|verified|read|scanned|inspected"
)
_PAST_TENSE_SUBJECTS = (
    r"(?:the\s+)?"
    r"(?:vault|folder|files?|firm(?:'s)?|firm\s+history|prior\s+work|"
    r"prior\s+deals?|history|knowledge\s+base|"
    r"corpus|deal|property|deal\s+files?|"
    r"transcripts?|documents?|materials?|comps?|comparables?)"
)
PAST_TENSE_FABRICATION_RE = re.compile(
    rf"\b(?:I|We)\s+(?:{_PAST_TENSE_VERBS})\s+(?:[^.\n]{{0,40}}\s+)?"
    rf"{_PAST_TENSE_SUBJECTS}\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DetectionResult:
    """Outcome of :func:`detect`. ``matched_phrase`` is the literal
    excerpt the regex hit, useful for the remediation message + logs."""

    triggered: bool
    matched_phrase: str = ""


def detect(*, round_text: str, round_had_tool_calls: bool) -> DetectionResult:
    """Return ``triggered=True`` when the round's visible text
    contains a forward-leaning tool-intent phrase AND no tool was
    actually called this round.

    Pass the per-ROUND tool-call flag, not the per-turn one — an
    earlier round in the same turn can have called tools and that's
    fine; the discipline failure is "I'll do X" → end of round → no X
    in this round.
    """
    if round_had_tool_calls:
        return DetectionResult(triggered=False)
    if not round_text:
        return DetectionResult(triggered=False)
    match = INTENT_PHRASE_RE.search(round_text)
    if not match:
        match = next((matched for sentence in re.split(r"(?<=[.!?])\s+|\n", round_text)
                      if (matched := IMMEDIATE_INTENT_RE.fullmatch(sentence.strip()))), None)
    if not match:
        return DetectionResult(triggered=False)
    return DetectionResult(
        triggered=True,
        matched_phrase=match.group(0),
    )


# Remediation message — sent to the model as a user-turn nudge
# alongside the prior assistant turn. Short and direct: name the
# specific failure, give two valid resolutions, ask for one.
ANNOUNCE_REMEDIATION_TEXT = (
    "You wrote a sentence that announced a tool call (something like "
    "\"I'll search…\" / \"let me check…\" / \"I'm going to run…\") "
    "but you ended the turn without actually calling the tool. That "
    "leaves the user reading a promise that wasn't kept.\n\n"
    "Choose one and produce the corrected response:\n"
    " 1. ACTUALLY CALL the tool you announced. The user is expecting "
    "the result.\n"
    " 2. REMOVE the announcement and write a direct answer that "
    "doesn't promise a tool call you aren't making.\n\n"
    "Pick one. Do not announce a tool call again unless you are "
    "going to call it in this same turn."
)


def build_remediation_messages(
    *,
    round_thinking: str,
    round_thinking_signature: str | None,
    round_text: str,
) -> list[dict]:
    """Build the ``[assistant, user]`` message pair the agentic loop
    appends before its retry round.

    Produces a valid assistant/user pair so the caller can append it and retry.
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
        # Defensive: an empty assistant turn would be rejected by the
        # provider. Fall back to a minimal text block so the retry
        # message has somewhere to attach.
        assistant_content.append({"type": "text", "text": " "})

    return [
        {"role": "assistant", "content": assistant_content},
        {"role": "user", "content": ANNOUNCE_REMEDIATION_TEXT},
    ]


# How many announce-without-tool retries are allowed per turn. One.
# A model that violates twice has demonstrated it isn't going to
# self-correct; further retries waste tokens. The user sees the
# (now-second) violation in the visible response.
MAX_ANNOUNCE_REMEDIATION_RETRIES = 1


# ---------------------------------------------------------------------------
# Past-tense fabrication detector — 2026-05-11
# ---------------------------------------------------------------------------


def detect_past_tense_fabrication(
    *,
    assistant_text: str,
    turn_had_any_tool_calls: bool,
) -> DetectionResult:
    """Return ``triggered=True`` when the assistant claims to have
    already done tool-domain work AND the FULL turn had zero tool
    calls.

    The conservative ``turn_had_any_tool_calls`` gate prevents false
    positives on legitimate recap prose. If an earlier round called
    ``vault_evidence`` and a later round summarizes ("I found three
    items"), the recap is honest — the work happened. Only when the
    entire turn produced no tool results is the past-tense claim
    necessarily fabricated.

    Args:
      assistant_text: full visible text accumulated this turn (across
        every round of the agentic loop).
      turn_had_any_tool_calls: True if at least one tool fired
        successfully or unsuccessfully this turn.

    Returns:
      DetectionResult with the matched phrase. The caller logs +
      fires a remediation retry at the natural-exit point of the
      agentic loop.
    """
    if turn_had_any_tool_calls:
        return DetectionResult(triggered=False)
    if not assistant_text:
        return DetectionResult(triggered=False)
    match = PAST_TENSE_FABRICATION_RE.search(assistant_text)
    if not match:
        return DetectionResult(triggered=False)
    return DetectionResult(
        triggered=True,
        matched_phrase=match.group(0),
    )


PAST_TENSE_REMEDIATION_TEXT = (
    "You wrote a sentence that claimed to have already done tool work "
    "— something like \"I searched the vault…\", \"I found three "
    "items…\", \"I checked the firm history\" — but you ended the "
    "turn without actually calling any tool. The user reads the "
    "past-tense claim and assumes the work happened.\n\n"
    "Choose one and produce the corrected response:\n"
    " 1. ACTUALLY CALL the tool you claimed to have used. The user "
    "is expecting the result you described.\n"
    " 2. REMOVE the claim. Write a response that doesn't reference "
    "work you didn't do, or explicitly say \"I haven't checked yet, "
    "but here is what I'd expect…\" so the user understands the "
    "framing.\n\n"
    "Pick one. Do not claim past tool work in a turn where you call "
    "no tool."
)


def build_past_tense_remediation_messages(
    *,
    round_thinking: str,
    round_thinking_signature: str | None,
    round_text: str,
) -> list[dict]:
    """Build the ``[assistant, user]`` message pair the agentic loop
    appends before its retry round.

    Same shape as :func:`build_remediation_messages` so the caller
    can ``messages.extend(...) + continue`` without other changes.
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
        {"role": "user", "content": PAST_TENSE_REMEDIATION_TEXT},
    ]


# How many past-tense fabrication retries are allowed per turn. One.
# Same reasoning as MAX_ANNOUNCE_REMEDIATION_RETRIES.
MAX_PAST_TENSE_REMEDIATION_RETRIES = 1


__all__ = [
    "ANNOUNCE_REMEDIATION_TEXT",
    "DetectionResult",
    "INTENT_PHRASE_RE",
    "MAX_ANNOUNCE_REMEDIATION_RETRIES",
    "MAX_PAST_TENSE_REMEDIATION_RETRIES",
    "PAST_TENSE_FABRICATION_RE",
    "PAST_TENSE_REMEDIATION_TEXT",
    "build_past_tense_remediation_messages",
    "build_remediation_messages",
    "detect",
    "detect_past_tense_fabrication",
]
