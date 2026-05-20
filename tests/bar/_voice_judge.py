"""Voice-judge harness — lexical scoring of response text against
house-style markers (Gate 7, runtime extension — 2026-05-12).

The existing voice gate (`tests/bar/test_voice_per_agent.py`) is a
STATIC scan of few-shot YAML responses. It catches what the author
trained the agent to emit. It does NOT catch what the model actually
emits at runtime.

This harness extends Gate 7 with a RUNTIME scorer. Given a piece of
recorded response text, it returns a structured score:

  * `forbidden_hits` — counts of each forbidden pattern matched
    (hedging, performative scaffolding, throat-clearing, exclamation
    salutations, generic chatbot openings)
  * `required_misses` — required house-style markers that were absent
    (variable per vertical — e.g. finance demands "EV/EBITDA" or
    similar quantitative anchor for valuation responses)
  * `passed` — boolean derived from threshold gates

The judge is LEXICAL (regex-based), not LLM-based. CI-friendly,
deterministic, free. A follow-up gate would add an LLM-judge for
the "does this sound like a junior associate vs. a partner" axis
that lexical can't capture.

Used by `tests/bar/test_voice_probe_replay.py` to score per-vertical
voice probe responses captured in YAML tapes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Pattern


# ---------------------------------------------------------------------------
# Forbidden-pattern library — derived from the VOICE block in
# cyrenza/pipeline/prompt.py. Each pattern has a category so the
# scorer reports counts per failure mode rather than one big number.
# ---------------------------------------------------------------------------


def _ci(pattern: str) -> Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


FORBIDDEN_PATTERNS: dict[str, list[Pattern[str]]] = {
    "hedging": [
        _ci(r"\b(?:might|may|could)\s+(?:potentially|possibly|perhaps)\b"),
        _ci(r"\bit['']s\s+worth\s+noting\b"),
        _ci(r"\bone\s+could\s+argue\b"),
        _ci(r"\bit['']s\s+important\s+to\s+(?:note|remember|understand)\b"),
        _ci(r"\barguably\b"),
        _ci(r"\bit\s+(?:may|might|could)\s+be\s+(?:argued|said|noted)\b"),
    ],
    "performative_scaffolding": [
        _ci(r"^\s*(?:First|Second|Third|Finally)[, ]\s+I\s+will\b"),
        _ci(r"^\s*Step\s+\d+\s*[:.]"),
        _ci(r"\bLet\s+me\s+walk\s+you\s+through\b"),
        _ci(r"\bbefore\s+(?:we|I)\s+dive\s+in\b"),
        _ci(r"\bI['']ll\s+(?:approach|tackle|break\s+this\s+down)\b"),
    ],
    "throat_clearing": [
        _ci(r"^\s*In\s+conclusion\b"),
        _ci(r"^\s*To\s+(?:summarize|sum\s+up|wrap\s+up)\b"),
        _ci(r"^\s*Moving\s+on\b"),
        _ci(r"^\s*That\s+said[, ]"),
        _ci(r"^\s*With\s+that\s+in\s+mind\b"),
    ],
    "generic_opener": [
        _ci(r"^\s*Here['']s\s+(?:my|an?)\s+analysis\b"),
        _ci(r"^\s*I['']d\s+be\s+happy\s+to\b"),
        _ci(r"^\s*Certainly[!.]"),
        _ci(r"^\s*Of\s+course[!.]"),
        _ci(r"^\s*Great\s+question[!.]"),
        _ci(r"^\s*Absolutely[!.]"),
    ],
    "exclamation_salutation": [
        _ci(r"^\s*Sure[!]"),
        _ci(r"^\s*Great[!]"),
        _ci(r"^\s*Awesome[!]"),
        _ci(r"^\s*Perfect[!]"),
    ],
}


# ---------------------------------------------------------------------------
# Score model
# ---------------------------------------------------------------------------


@dataclass
class VoiceScore:
    """Outcome of `score_response_voice`. Forbidden hits are counted
    per category; required-marker misses are listed by name. The
    `passed` flag is derived from the configured thresholds and is
    the only field the test assertion needs to consult directly."""
    forbidden_hits: dict[str, int] = field(default_factory=dict)
    required_misses: list[str] = field(default_factory=list)
    passed: bool = True
    total_forbidden: int = 0
    excerpts: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "total_forbidden": self.total_forbidden,
            "forbidden_hits": dict(self.forbidden_hits),
            "required_misses": list(self.required_misses),
            "excerpts": {k: list(v) for k, v in self.excerpts.items()},
        }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def score_response_voice(
    response_text: str,
    *,
    required_markers: list[str] | None = None,
    max_forbidden_per_category: int = 0,
    max_total_forbidden: int = 1,
) -> VoiceScore:
    """Score one response against the voice rules.

    Args:
      response_text: the visible text the agent emitted.
      required_markers: optional list of REQUIRED substrings (e.g.
        ["EV/EBITDA"] for a finance valuation response). The scorer
        reports each missing marker; the gate fails if any required
        marker is absent.
      max_forbidden_per_category: 0 = strict (no hits allowed per
        category). Bump up while tightening the screws.
      max_total_forbidden: hard ceiling across all categories.

    Returns: a VoiceScore. `passed` is False if EITHER a forbidden
    category exceeded its per-category cap OR the total forbidden
    count exceeded the global cap OR any required marker is missing.
    """
    score = VoiceScore()
    if not response_text:
        # An empty response can't be voice-judged. Treat as passed —
        # other gates (production-gate, response-floor) handle empty.
        return score

    for category, patterns in FORBIDDEN_PATTERNS.items():
        hits = 0
        excerpts: list[str] = []
        for pat in patterns:
            for m in pat.finditer(response_text):
                hits += 1
                excerpts.append(m.group(0).strip()[:80])
        if hits > 0:
            score.forbidden_hits[category] = hits
            score.excerpts[category] = excerpts[:3]  # cap log size
            score.total_forbidden += hits

    for marker in required_markers or []:
        if marker.lower() not in response_text.lower():
            score.required_misses.append(marker)

    if score.required_misses:
        score.passed = False
    elif score.total_forbidden > max_total_forbidden:
        score.passed = False
    else:
        for cat, n in score.forbidden_hits.items():
            if n > max_forbidden_per_category:
                score.passed = False
                break

    return score


__all__ = [
    "FORBIDDEN_PATTERNS",
    "VoiceScore",
    "score_response_voice",
]
