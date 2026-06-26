"""Correction detector (Tranche 8 Loop C).

After each user turn, a Haiku-tier classifier inspects the message
for correction intent ("no, the fiscal year ends March 31", "actually
it's $8.2M not $8.4M"). When found, it structured-extracts the
correction and returns a :class:`CorrectionDetection` the caller
persists via ``store_correction``.

Design:

* Runs unconditionally — corrections are high-signal.
* Fast path: a cheap regex pre-check (`_CORRECTION_MARKERS`) short-
  circuits obvious non-corrections so we don't pay for an LLM call
  on "yes ship it".
* LLM path: Haiku-tier structured extraction. On parse failure,
  returns ``None`` — the pipeline treats corrections as best-effort.

The detector never raises. A classifier outage means corrections
don't get captured today; tomorrow they will.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import structlog

logger = structlog.get_logger(__name__)


# Regex pre-check. When NONE of these patterns match we skip the LLM
# entirely — corrections have strong surface markers that are cheap to
# recognise ("no, actually", "that's wrong", "it's X not Y", etc.).
_CORRECTION_MARKERS: tuple[re.Pattern, ...] = (
    re.compile(r"\bno[,.\s]", re.IGNORECASE),
    re.compile(r"\bthat's not right\b", re.IGNORECASE),
    re.compile(r"\bactually[,\s]", re.IGNORECASE),
    re.compile(r"\bnot\s+[\w\d]", re.IGNORECASE),
    re.compile(r"\bwrong\b", re.IGNORECASE),
    re.compile(r"\bincorrect\b", re.IGNORECASE),
    re.compile(r"\bcorrection[:\s]", re.IGNORECASE),
    re.compile(r"\bit's\s+(?:actually\s+)?", re.IGNORECASE),
    re.compile(r"\bshould be\b", re.IGNORECASE),
    re.compile(r"\brather than\b", re.IGNORECASE),
    re.compile(r"\bthe correct\b", re.IGNORECASE),
)


@dataclass
class CorrectionDetection:
    """Outcome of the correction classifier."""
    is_correction: bool
    wrong_statement: str = ""        # what the agent said (if parseable)
    correct_fact: str = ""           # the user's correction
    scope: str = "workspace"         # conversation | workspace | tenant
    confidence: float = 0.0          # 0..1

    def summarised(self) -> str:
        """Human-readable one-liner for storing as memory content."""
        if self.correct_fact:
            return f"User correction: {self.correct_fact}".strip()
        return ""


def _has_correction_markers(text: str) -> bool:
    return any(pat.search(text or "") for pat in _CORRECTION_MARKERS)


async def detect_correction(
    *, user_message: str, assistant_previous: str,
) -> CorrectionDetection:
    """Return a :class:`CorrectionDetection`. Short-circuits when:

    * no correction-like markers appear in the user message, or
    * the LLM classifier errors or returns junk.

    All short-circuits return ``is_correction=False``. The regex
    pre-check bounds the LLM cost — only messages with correction
    surface markers ever reach the Haiku call.
    """
    text = (user_message or "").strip()
    if len(text) < 5 or len(text) > 4000:
        return CorrectionDetection(is_correction=False)
    if not _has_correction_markers(text):
        return CorrectionDetection(is_correction=False)

    try:
        raw = await _call_classifier(
            user_message=text, assistant_previous=assistant_previous or "",
        )
    # rationale: correction detector best-effort; absence of corrections falls back silently
    except Exception as e:
        logger.debug("correction_detector_llm_failed", error=str(e)[:200])
        return CorrectionDetection(is_correction=False)

    return _parse_classifier_output(raw)


# ---------------------------------------------------------------------------
# Classifier LLM
# ---------------------------------------------------------------------------


_SYSTEM = (
    "You are a correction classifier. Given an agent's previous statement "
    "and the user's reply, decide if the user is correcting the agent. "
    "If so, extract:\n"
    "  * wrong_statement: what the agent said that's wrong.\n"
    "  * correct_fact: the correct information as the user stated it.\n"
    "  * scope: 'conversation' (only this conversation), 'workspace' "
    "(this firm's practice), or 'tenant' (firm-wide).\n"
    "  * confidence: 0..1 based on how explicit the correction is.\n\n"
    "Return ONLY a fenced JSON object:\n"
    "```json\n"
    '{"is_correction": true, "wrong_statement": "...", '
    '"correct_fact": "...", "scope": "workspace", "confidence": 0.9}\n'
    "```\n"
    "If the user is NOT correcting the agent, return:\n"
    "```json\n"
    '{"is_correction": false}\n'
    "```\n"
    "No preamble. No commentary. Just the JSON."
)


async def _call_classifier(
    *, user_message: str, assistant_previous: str,
) -> str:
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import (
        BACKGROUND_MODEL,
        get_model,
        live_equivalent_model,
    )

    # Redirect the billing-dead model id to the live equivalent (e.g. the
    # all-Bedrock config maps the OpenAI BACKGROUND_MODEL to Claude on
    # Bedrock). stream_with_fallback does this for the main loop; direct
    # provider.stream() call sites must do it themselves or they hit a
    # dead provider and fail open on every call.
    model = live_equivalent_model(get_model(BACKGROUND_MODEL))
    provider = get_provider(model.provider)
    user = (
        f"Agent previously said:\n---\n{assistant_previous[:2000]}\n---\n"
        f"User replied:\n---\n{user_message[:2000]}\n---"
    )
    parts: list[str] = []
    async for event in provider.stream(
        model=model, system_prompt=_SYSTEM,
        messages=[{"role": "user", "content": user}],
        tools=None, temperature=0.0, max_tokens=500,
    ):
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    return "".join(parts).strip()


_FENCE = re.compile(r"```(?:json)?\s*\n?(?P<body>\{.*?\})\s*\n?```", re.DOTALL)


def _parse_classifier_output(raw: str) -> CorrectionDetection:
    m = _FENCE.search(raw)
    candidate = m.group("body") if m else raw
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        return CorrectionDetection(is_correction=False)
    if not isinstance(data, dict):
        return CorrectionDetection(is_correction=False)
    if not bool(data.get("is_correction")):
        return CorrectionDetection(is_correction=False)
    scope = str(data.get("scope") or "workspace").strip().lower()
    if scope not in ("conversation", "workspace", "tenant"):
        scope = "workspace"
    try:
        confidence = float(data.get("confidence") or 0.0)
    except (TypeError, ValueError):
        confidence = 0.0
    return CorrectionDetection(
        is_correction=True,
        wrong_statement=str(data.get("wrong_statement") or "").strip()[:500],
        correct_fact=str(data.get("correct_fact") or "").strip()[:1000],
        scope=scope,
        confidence=min(1.0, max(0.0, confidence)),
    )
