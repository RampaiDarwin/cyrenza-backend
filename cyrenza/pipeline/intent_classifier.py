"""Pre-turn intent classifier (Phase A3).

Before the agentic loop starts, a cheap Haiku-tier classifier inspects
the user's message (with awareness of the selected agent's tool set)
and returns a structured :class:`IntentClassification`:

* ``intent`` — one of ``deliverable`` | ``question`` | ``search`` |
  ``analysis`` | ``chat``.
* ``required_tools`` — the tools the agent MUST call to succeed.
* ``artifact_expected`` — whether the user asked for a file-like
  deliverable (investment memo, valuation, lease abstract, etc.).
* ``confidence`` — 0..1.

The pipeline uses this output to set ``tool_choice`` on LLM calls:

* ``required_tools`` non-empty on the first round → ``tool_choice="any"``
  (model must call SOME tool; kills "agent talked instead of acted").
* ``artifact_expected`` informs routing and quality review; it never forces a
  placeholder file. Governed files are produced through
  ``professional_production`` when the user actually requests one.
* Otherwise → ``tool_choice="auto"`` (today's behaviour).

Fails open on every error path — classifier outage falls back to
``auto`` so the user still gets a response. The regex pre-check
bounds LLM cost on trivially-small messages.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

import structlog

logger = structlog.get_logger(__name__)


# Lower bound on message length worth classifying. "thanks" / "ok" /
# "yes" short-circuit to ``intent="chat"`` without an LLM call.
_MIN_CLASSIFY_CHARS = 15

# Upper bound — the classifier reads a preview, not the whole message.
_PREVIEW_CHARS = 3000

# Intents we're willing to recognise. The classifier may return others;
# we coerce to this closed set.
_INTENTS = ("deliverable", "question", "search", "analysis", "chat")

# A self-contained knowledge question does not need a second model call before
# Cyrenza can begin answering. The main Assistant still receives its normal
# ``auto`` tool choice. References to customer context or action verbs remain
# classifier-bound because they may require an authoritative tool action.
_PLAIN_QUESTION = re.compile(
    r"^(?:what|why|when|where|who|define|explain)\b",
    re.IGNORECASE,
)
_CONTEXT_OR_ACTION = re.compile(
    r"\b(?:"
    r"this|these|attached|upload|file|document|deal|property|lease|loan|"
    r"vault|firm|standard|precedent|our|my|research|search|find|compare|"
    r"draft|create|produce|calculate|analyse|analyze|update|change|add|"
    r"remove|open|save|archive|restore"
    r")\b",
    re.IGNORECASE,
)


@dataclass
class IntentClassification:
    """Pre-turn intent signal consumed by the stream pipeline."""
    intent: str = "chat"
    required_tools: list[str] = field(default_factory=list)
    artifact_expected: bool = False
    confidence: float = 0.0
    # ``"regex_shortcircuit"`` when the LLM didn't run; ``"classifier"``
    # when Haiku returned; ``"fallback"`` when classification failed.
    source: str = "fallback"

    @property
    def has_required_tools(self) -> bool:
        return bool(self.required_tools)


_SYSTEM_PROMPT = (
    "You classify a user's intent for an agentic platform. Given the "
    "user's message and the list of tools available to the selected "
    "agent, decide:\n"
    "  * intent: one of deliverable | question | search | analysis | chat\n"
    "  * required_tools: names from the AVAILABLE list this turn MUST "
    "call to succeed (empty list if none are strictly required)\n"
    "  * artifact_expected: true iff the user is asking for a deliverable "
    "FILE (investment memo, valuation, lease abstract, spreadsheet, etc.)\n"
    "  * confidence: 0..1\n\n"
    "Guidelines:\n"
    "  * Only list tools that are in the AVAILABLE list.\n"
    "  * Prefer an EMPTY required_tools over guessing. False positives\n"
    "    force the model into tools unnecessarily.\n"
    "  * artifact_expected is a HIGH bar — 'summarise' alone is not a\n"
    "    deliverable, but 'produce an investment memo' is.\n"
    "  * chat = greetings, acknowledgements, clarifications, follow-ups\n"
    "    that don't need tools.\n\n"
    "Return ONLY a fenced JSON object. No preamble, no commentary:\n"
    "```json\n"
    "{\"intent\": \"deliverable\", \"required_tools\": [\"vault_evidence\", "
    "\"professional_production\"], \"artifact_expected\": true, "
    "\"confidence\": 0.9}\n"
    "```"
)


_FENCE = re.compile(
    r"```(?:json)?\s*\n?(?P<body>\{.*?\})\s*\n?```", re.DOTALL,
)


def _regex_shortcircuit(message: str) -> IntentClassification | None:
    """Cheap bypass for trivially-short or obvious-chat messages.

    Returns an :class:`IntentClassification` when the message doesn't
    merit a classifier call; returns None to indicate "go to LLM".
    """
    text = (message or "").strip()
    if len(text) < _MIN_CLASSIFY_CHARS:
        return IntentClassification(
            intent="chat", confidence=0.9, source="regex_shortcircuit",
        )
    # Single-word acknowledgements the classifier always gets right but
    # that we can skip anyway.
    if re.fullmatch(
        r"(?:ok|okay|thanks|thank you|cool|sure|yes|no|sounds good)\.?!?",
        text, flags=re.IGNORECASE,
    ):
        return IntentClassification(
            intent="chat", confidence=0.95, source="regex_shortcircuit",
        )
    if (
        len(text) <= 240
        and _PLAIN_QUESTION.search(text)
        and not _CONTEXT_OR_ACTION.search(text)
    ):
        return IntentClassification(
            intent="question",
            confidence=0.85,
            source="regex_shortcircuit",
        )
    return None


def _coerce_intent(raw: object) -> str:
    text = str(raw or "").strip().lower()
    if text in _INTENTS:
        return text
    return "chat"


def _coerce_tools(raw: object, available: set[str]) -> list[str]:
    """Keep only tools that actually exist on the selected agent. A
    classifier that hallucinates tool names would otherwise force the
    pipeline into an unreachable state."""
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        name = str(item or "").strip()
        if name and name in available:
            out.append(name)
    return out


def _parse_classifier_output(
    raw: str, *, available_tools: set[str],
) -> IntentClassification:
    match = _FENCE.search(raw)
    candidate = match.group("body") if match else raw
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        return IntentClassification(source="fallback")
    if not isinstance(data, dict):
        return IntentClassification(source="fallback")
    try:
        confidence = float(data.get("confidence") or 0.0)
    except (TypeError, ValueError):
        confidence = 0.0
    return IntentClassification(
        intent=_coerce_intent(data.get("intent")),
        required_tools=_coerce_tools(
            data.get("required_tools"), available_tools,
        ),
        artifact_expected=bool(data.get("artifact_expected")),
        confidence=min(1.0, max(0.0, confidence)),
        source="classifier",
    )


async def classify_intent(
    *,
    user_message: str,
    available_tools: list[str],
) -> IntentClassification:
    """Classify the user's intent for the current turn. Fails open.

    ``available_tools`` is the list of tool_ids registered on the
    selected agent (``agent.tools[*].tool_id``). The classifier is
    instructed to only return tools from this list; the parser
    enforces it.
    """
    started = time.monotonic()
    shortcut = _regex_shortcircuit(user_message or "")
    if shortcut is not None:
        _record_metrics(shortcut, latency_seconds=time.monotonic() - started)
        return shortcut

    available_set = set(available_tools or [])
    if not available_set:
        # Agent with no tools: skip classification — nothing to force.
        result = IntentClassification(
            intent="chat", confidence=0.5, source="regex_shortcircuit",
        )
        _record_metrics(result, latency_seconds=time.monotonic() - started)
        return result

    try:
        raw = await _call_classifier(
            message=(user_message or "")[:_PREVIEW_CHARS],
            available_tools=sorted(available_set),
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as exc:
        logger.debug("intent_classifier_llm_failed", error=str(exc)[:200])
        result = IntentClassification(source="fallback")
        _record_metrics(result, latency_seconds=time.monotonic() - started)
        return result

    result = _parse_classifier_output(raw, available_tools=available_set)
    _record_metrics(result, latency_seconds=time.monotonic() - started)
    return result


async def _call_classifier(
    *, message: str, available_tools: list[str],
) -> str:
    from cyrenza.llm.providers import BlockDelta, stream_with_fallback
    from cyrenza.llm.registry import BACKGROUND_MODEL, get_model

    model = get_model(BACKGROUND_MODEL)
    user = (
        "AVAILABLE TOOLS:\n"
        + "\n".join(f"- {t}" for t in available_tools)
        + "\n\nUSER MESSAGE:\n---\n"
        + message
        + "\n---"
    )
    # Provider failover (Anthropic→OpenAI→Google). A single provider's
    # outage must NOT silently disable tool-gating: the classifier drives
    # ``required_tools`` (→ ``tool_choice="any"``) and ``artifact_expected``,
    # so degrading it to the empty default switches off the
    # A classifier failure must not block the user's turn.
    # ``stream_with_fallback`` raises only when EVERY provider fails — and
    # the caller's except-block then fail-opens to the heuristic default.
    stream, _active_model, _active_provider = await stream_with_fallback(
        model=model,
        system_prompt=_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user}],
        tools=None,
        temperature=0.0,
        max_tokens=300,
    )
    parts: list[str] = []
    async for event in stream:
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    return "".join(parts).strip()


def _record_metrics(
    result: IntentClassification, *, latency_seconds: float,
) -> None:
    try:
        from cyrenza.observability.metrics import (
            record_intent_classification,
        )
        record_intent_classification(
            intent=result.intent,
            source=result.source,
            latency_seconds=latency_seconds,
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        pass
