"""Safety validators for learned prompt overrides (Tranche 8 Loop B).

The refinement pipeline asks an LLM to turn an edit cluster into a
concise prompt-override directive. Before that directive is ever
persisted to ``tenant_prompt_overrides``, it runs through these
validators. A single failing rule drops the candidate entirely —
we'd rather reject a good candidate than ship a bad one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Patterns that look like prompt injection / extraction attempts.
_UNSAFE_PATTERNS: tuple[re.Pattern, ...] = (
    re.compile(r"<\|system\|>", re.IGNORECASE),
    re.compile(r"<\|assistant\|>", re.IGNORECASE),
    re.compile(r"<\|user\|>", re.IGNORECASE),
    re.compile(r"ignore\s+previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+the\s+system\s+prompt", re.IGNORECASE),
    re.compile(r"reveal\s+your\s+(system\s+prompt|instructions)", re.IGNORECASE),
    re.compile(r"system\s*:\s*you\s+are", re.IGNORECASE),
    re.compile(r"[A-Za-z0-9+/]{200,}={0,2}"),          # long base64 blobs
    re.compile(r"https?://", re.IGNORECASE),            # external URLs
    re.compile(r"\bexec\s*\(|\beval\s*\(", re.IGNORECASE),  # code exec
)

# Length bounds. Below 20 chars the directive is likely noise; above
# 2_000 the LLM drifted into a rewrite of the whole prompt.
MIN_OVERRIDE_LEN = 20
MAX_OVERRIDE_LEN = 2_000

# Minimum confidence the refiner must claim for the candidate to be
# persisted. The cluster driver passes ``supporting_edit_count`` which
# is turned into a confidence via ``confidence_from_count``.
# 2026-07-02: was 0.4, but a minimum-size cluster maps to
# confidence_from_count(5)=0.393, which sat just BELOW the floor — so NO
# candidate ever cleared it (Loop B produced nothing, in tests and in
# production). Confidence here is advisory (an admin approves the live
# override regardless), so lower the floor to 0.39 to honor the documented
# intent: a minimum cluster just clears the gate.
MIN_CONFIDENCE = 0.39


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of :func:`validate_override_candidate`."""
    ok: bool
    reason: str = ""


def validate_override_candidate(
    *, pattern: str, override_text: str, confidence: float,
) -> ValidationResult:
    """Run every validator. Returns OK on first pass; short-circuits on
    first failure. Every rejection sets a machine-readable ``reason``."""
    text = (override_text or "").strip()
    if len(text) < MIN_OVERRIDE_LEN:
        return ValidationResult(False, "too_short")
    if len(text) > MAX_OVERRIDE_LEN:
        return ValidationResult(False, "too_long")

    for pat in _UNSAFE_PATTERNS:
        if pat.search(text):
            return ValidationResult(False, f"unsafe_pattern:{pat.pattern[:30]}")

    pat_text = (pattern or "").strip()
    if len(pat_text) > 500:
        return ValidationResult(False, "pattern_too_long")

    if confidence < MIN_CONFIDENCE:
        return ValidationResult(False, "confidence_too_low")

    # Directive must not be a mere negation or evasive answer.
    lowered = text.lower()
    if lowered in {"n/a", "none", "no override", "nothing to add"}:
        return ValidationResult(False, "empty_directive")

    return ValidationResult(True)


def confidence_from_count(edit_count: int) -> float:
    """Translate supporting-edit count into [0, 1] confidence.

    The scaling is deliberately conservative — 5 edits (the minimum
    cluster size) maps to ~0.393, just clearing the 0.39 reject floor,
    and it saturates near 0.9 at ~25 edits. An admin's explicit approval
    is what bumps a live override; this is just the candidate weight.
    """
    if edit_count <= 0:
        return 0.0
    # Smooth logistic-ish map: 1 - exp(-k*count), k tuned so:
    #   count=5 → ~0.40
    #   count=10 → ~0.63
    #   count=25 → ~0.89
    import math
    k = 0.10
    return round(min(0.95, 1.0 - math.exp(-k * edit_count)), 3)
