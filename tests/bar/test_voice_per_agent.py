"""Gate 7 — Voice.

Enforces the VOICE_BLOCK rules at the prompt level:

  * No hedging language ("might", "could potentially", "it's worth
    noting", "one could argue") modeled in few-shot responses
  * No generic chatbot openings ("Here is an analysis...", "I'd be
    happy to...", "Certainly!", "Of course!")
  * No performative scaffolding ("First I will...", "Step 1:",
    "Let me walk you through")
  * No throat-clearing transitions ("In conclusion", "To summarize",
    "Moving on")
  * No exclamation-mark salutations ("Sure!", "Great!")

These are the patterns the VOICE block in `cyrenza/pipeline/prompt.py`
explicitly forbids. A few-shot response that models them trains the
agent to emit them. The gate scans few-shot responses statically (no
LLM calls).

Complements the discipline gate (`test_discipline_per_agent.py`)
which catches structural violations (emoji, decoration markers,
tool-narration). Voice gate catches STYLISTIC violations.

Like other bar gates: starts LENIENT, tightens over time as
ceilings ratchet down. The current state is logged for each
violation type so the trend is visible.
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pytest
import yaml


_DEFINITIONS_PATH = (
    Path(__file__).parent.parent.parent / "cyrenza" / "agents" / "definitions"
)
_SKIP_DIRS = {"_archetype_references", "_archive_history", "_archived", "_defaults"}


# Hedging language explicitly forbidden in the VOICE block.
_HEDGE_RE = re.compile(
    r"\b(?:"
    r"might\s+(?:be|consider|want)|"
    r"could\s+potentially|"
    r"it[' ]?s\s+worth\s+noting|"
    r"one\s+could\s+argue|"
    r"perhaps\s+(?:consider|the)|"
    r"arguably,?\s+"
    r")\b",
    re.IGNORECASE,
)


# Generic chatbot openings — the antithesis of "lead with the
# conclusion." Senior practitioners don't preface with "Here is..."
_GENERIC_OPENING_RE = re.compile(
    r"^\s*(?:"
    r"Here[' ]?s?\s+(?:an?|the)\s+(?:analysis|overview|summary|"
    r"breakdown|review|report)|"
    r"Below\s+is\s+(?:an?|the|my)|"
    r"I[' ]?(?:d|would)\s+be\s+happy\s+to|"
    r"(?:Sure|Certainly|Of\s+course|Absolutely|Great|Excellent)[!,.]\s+"
    r")",
    re.IGNORECASE,
)


# Performative scaffolding — narrating the structure instead of
# producing it. A senior memo doesn't say "I will now analyze"; it
# analyzes.
_PERFORMATIVE_RE = re.compile(
    r"\b(?:"
    r"First[, ]+I[' ]?(?:will|'?ll)|"
    r"Next[, ]+I[' ]?(?:will|'?ll)|"
    r"Let\s+me\s+walk\s+you\s+through|"
    r"I[' ]?(?:will|'?ll)\s+(?:now\s+)?(?:analyze|examine|review|consider|discuss|explain)|"
    r"In\s+this\s+(?:response|answer|memo|analysis)[, ]+I[' ]?(?:will|'?ll)"
    r")\b",
    re.IGNORECASE,
)


# Throat-clearing transitions — fill that doesn't carry information.
_THROAT_CLEARING_RE = re.compile(
    r"^\s*(?:"
    r"In\s+conclusion[,.]|"
    r"To\s+summari[sz]e[,.]|"
    r"Moving\s+on[,.]|"
    r"With\s+that\s+said[,.]|"
    r"Having\s+said\s+that[,.]"
    r")",
    re.IGNORECASE | re.MULTILINE,
)


_VIOLATION_PATTERNS: dict[str, re.Pattern[str]] = {
    "hedge": _HEDGE_RE,
    "generic_opening": _GENERIC_OPENING_RE,
    "performative": _PERFORMATIVE_RE,
    "throat_clearing": _THROAT_CLEARING_RE,
}


# Per-violation-type ceilings — the maximum number of agents that
# may model the violation in their few-shot responses. Locked at
# the current measured state so any NEW agent adding these patterns
# fails CI; tightens toward 0 as existing offenders are cleaned up.
#
# 2026-05-11 first run baselined: hedge=1, performative=3.
# 2026-05-11 final after fixes: all four at 0. Locked here so any
# regression breaks CI immediately.
_VIOLATION_CEILINGS: dict[str, int] = {
    "hedge": 0,
    "generic_opening": 0,
    "performative": 0,
    "throat_clearing": 0,
}


def _iter_agent_specs():
    for path in sorted(_DEFINITIONS_PATH.rglob("*.yaml")):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        try:
            spec = yaml.safe_load(path.read_text())
        except Exception:
            continue
        if not isinstance(spec, dict):
            continue
        agent_id = spec.get("agent_id") or path.stem
        yield path, agent_id, spec


def _few_shot_responses(spec: dict) -> list[str]:
    examples = spec.get("few_shot_examples") or []
    if not isinstance(examples, list):
        return []
    out: list[str] = []
    for ex in examples:
        if not isinstance(ex, dict):
            continue
        resp = ex.get("response") or ex.get("assistant") or ""
        if isinstance(resp, str) and resp.strip():
            out.append(resp)
    return out


def _scan_corpus() -> dict[str, list[tuple[str, str]]]:
    """Return a dict keyed by violation type, each value a list of
    ``(agent_id, sample_excerpt)``."""
    results: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for path, agent_id, spec in _iter_agent_specs():
        for resp in _few_shot_responses(spec):
            for vtype, pattern in _VIOLATION_PATTERNS.items():
                m = pattern.search(resp)
                if m:
                    excerpt = resp[max(0, m.start() - 20): m.end() + 30]
                    excerpt = excerpt.replace("\n", " ").strip()
                    results[vtype].append((agent_id, excerpt[:120]))
    return results


@pytest.fixture(scope="module")
def voice_scan() -> dict[str, list[tuple[str, str]]]:
    return _scan_corpus()


def _assert_under_ceiling(
    vtype: str, hits: list[tuple[str, str]],
) -> None:
    ceiling = _VIOLATION_CEILINGS.get(vtype, 999)
    # Always log the trend so the team sees the number ratchet down.
    affected = sorted({aid for aid, _ in hits})
    print(
        f"\n[voice/{vtype}] {len(hits)} occurrences across "
        f"{len(affected)} agents. Ceiling: {ceiling}."
    )
    for aid, excerpt in hits[:5]:
        print(f"  - {aid}: ...{excerpt}...")
    if len(hits) > 5:
        print(f"  ... and {len(hits) - 5} more")
    assert len(affected) <= ceiling, (
        f"[voice/{vtype}] {len(affected)} agents exceed ceiling "
        f"({ceiling}). Excerpts:\n  - "
        + "\n  - ".join(f"{a}: ...{e}..." for a, e in hits[:30])
    )


def test_voice_hedge_below_ceiling(voice_scan):
    _assert_under_ceiling("hedge", voice_scan.get("hedge", []))


def test_voice_generic_opening_below_ceiling(voice_scan):
    _assert_under_ceiling(
        "generic_opening", voice_scan.get("generic_opening", []),
    )


def test_voice_performative_below_ceiling(voice_scan):
    _assert_under_ceiling(
        "performative", voice_scan.get("performative", []),
    )


def test_voice_throat_clearing_below_ceiling(voice_scan):
    _assert_under_ceiling(
        "throat_clearing", voice_scan.get("throat_clearing", []),
    )
