"""Production-gate detector — "agent owed a deliverable, didn't ship one".

Closes the structural gap where the never-fail-artifact recovery matrix
only fires when ``create_artifact`` is INVOKED. An agent that simply
never invokes the tool — narrates the deliverable as chat prose instead
of producing it — escapes the contract entirely. The 2026-05-11
pitchbook-production incident is the canonical example: the agent
declared ``produces: [pitchbook]``, the user asked for a sell-side
pitchbook, and the agent shipped 2,000 words of prose with no PPTX.

Wired into the agentic loop at the natural-exit point (when a round
ends with no tool calls). When the agent owes a deliverable and didn't
ship one, fire one remediation retry that names the deliverable
explicitly and tells the model to call create_artifact, not narrate.

Pattern mirrors :mod:`cyrenza.pipeline._announce_without_tool` — same
detector / remediation-message / build_remediation_messages shape so
the caller can ``messages.extend(...) + continue`` with no other
changes.

Why this is at the pipeline level rather than the prompt:
  * Every production-archetype agent's system_prompt already tells it
    to produce. The model still drops the call sometimes — usually
    when the vault search returns thin results and the model concludes
    "I can't produce without data" rather than "I'll produce a
    placeholder structure the user can swap data into."
  * A pipeline-level retry is deterministic. The prompt nudge is
    probabilistic.
  * Reviewer can't catch this — reviewer runs on the artifact, and if
    no artifact exists there's nothing to review.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DetectionResult:
    """Outcome of :func:`detect`.

    ``triggered`` is True when the agent declared deliverables, the
    user asked for one, and none was successfully produced this turn.

    ``primary_produces`` is the first entry in ``agent.produces`` —
    used by the remediation message to name the specific
    ``artifact_type`` the model should pass to ``create_artifact``.
    """

    triggered: bool
    primary_produces: str = ""


def _create_artifact_succeeded(turn_tool_results) -> bool:
    """A successful create_artifact call shipped a deliverable.

    Accepts every surface the pipeline actually produces (2026-06-10 —
    found live in the 6b walk, where iterating the dict shape yielded
    its string KEYS and crashed the gate with
    ``'str' object has no attribute 'get'``):

      * ``all_tool_calls`` — flat list of per-call dicts with ``name``
        + ``result_is_error`` (the authoritative full log; what
        stream.py now passes).
      * legacy flat lists with ``tool_name`` + ``success`` (tests,
        older callers).
      * the ``dict[tool_name, list[projection]]`` compact turn log —
        NOTE: only web tools are projected into it today, so it can
        never prove a create_artifact succeeded; treated as "no
        evidence" rather than crashing.
    """
    if isinstance(turn_tool_results, dict):
        rows = turn_tool_results.get("create_artifact") or ()
        return any(
            isinstance(tr, dict)
            and tr.get("success") is not False
            and tr.get("is_error") is not True
            for tr in rows
        )
    for tr in turn_tool_results or ():
        if not isinstance(tr, dict):
            continue
        name = tr.get("tool_name") or tr.get("name")
        if name != "create_artifact":
            continue
        if tr.get("success") is False:
            continue
        if tr.get("is_error") is True or tr.get("result_is_error") is True:
            continue
        return True
    return False


def detect(
    *,
    agent: Any,
    intent_artifact_expected: bool,
    turn_tool_results: Iterable[dict],
    round_had_tool_calls: bool,
) -> DetectionResult:
    """Fire when the agent owes a deliverable but didn't produce one.

    Pre-conditions for triggering:
      1. The current round has no tool calls (we're at the natural
         exit point — the model said end_turn).
      2. The agent declares ``produces`` (at least one artifact_type).
      3. The intent classifier flagged this turn as
         ``artifact_expected=True``.
      4. No successful ``create_artifact`` call appeared anywhere in
         this turn's tool results.

    All four must hold. If any is false, the gate does not fire.
    """
    if round_had_tool_calls:
        return DetectionResult(triggered=False)
    if not intent_artifact_expected:
        return DetectionResult(triggered=False)
    produces = getattr(agent, "produces", None) or ()
    if not produces:
        return DetectionResult(triggered=False)
    if _create_artifact_succeeded(turn_tool_results):
        return DetectionResult(triggered=False)
    return DetectionResult(
        triggered=True,
        primary_produces=str(produces[0]),
    )


def _build_remediation_text(primary_produces: str) -> str:
    """Render the user-turn nudge naming the specific artifact_type
    the model should produce.

    Pinning the artifact_type by name is what turns a generic "call
    create_artifact" instruction into a deterministic one — the model
    has a concrete value to thread into the tool call's
    ``artifact_type`` argument.
    """
    label = primary_produces or "deliverable"
    return (
        f"You declared that you produce {label!r} for this kind of "
        f"request, and the user asked for a deliverable. You ended "
        f"this turn without calling create_artifact, leaving the "
        f"user with no shippable artifact — only narration about "
        f"what one would contain.\n\n"
        f"That is the failure mode the production contract exists "
        f"to prevent. The user did not ask you to describe the "
        f"deliverable; they asked you to produce it.\n\n"
        f"Now do the following:\n"
        f" 1. Call create_artifact with artifact_type={label!r} "
        f"and the analysis you just provided as the findings + "
        f"narrative.\n"
        f" 2. If source data was thin, that is fine — the synthesis "
        f"engine will produce a structured placeholder/blueprint "
        f"the user can swap data into later. Do NOT refuse to "
        f"produce because the data is incomplete.\n"
        f" 3. Do not narrate or describe what the deliverable would "
        f"contain. Build it."
    )


def build_remediation_messages(
    *,
    round_thinking: str,
    round_thinking_signature: str | None,
    round_text: str,
    primary_produces: str,
) -> list[dict]:
    """Build the ``[assistant, user]`` message pair the agentic loop
    appends before its retry round.

    Mirrors the shape produced by
    :func:`cyrenza.pipeline._announce_without_tool.build_remediation_messages`
    so the caller can ``messages.extend(...)`` and ``continue`` with
    no other changes.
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
        {"role": "user", "content": _build_remediation_text(primary_produces)},
    ]


# Only one retry. A second miss = the model has decided not to ship
# and further retries waste tokens. The visible response keeps
# whatever the model produced; the discipline gate records the
# failure for downstream remediation (prompt refinement, reviewer
# escalation, agent maintenance-mode).
MAX_PRODUCTION_GATE_RETRIES = 1


__all__ = [
    "DetectionResult",
    "MAX_PRODUCTION_GATE_RETRIES",
    "build_remediation_messages",
    "detect",
]
