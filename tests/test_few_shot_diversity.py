"""Phase 8 — Few-shot scenario diversity CI gate.

Enforces that an agent's few-shot examples cover topically-distinct
workflow scenarios. Catches the failure mode where an agent's examples
are ostensibly different but cover the same underlying scenario (e.g.,
all "Plan: 1) X 2) Y 3) Z" responses on slight prompt variations).

Diversity is measured by Jaccard distance between example bag-of-words
representations. Each pair of examples must score above a threshold
distance (= less topical overlap = more diverse coverage).

Note: byte-similarity is enforced separately by test_agent_yaml_quality
(catches verbatim-template filler). This test catches semantic-template
filler — different vocabulary but same workflow framework.

Reference agents must pass strictly. Production agents on Phase-8
rewrite allowlist are skipped.

Run: `pytest tests/test_few_shot_diversity.py -v`
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFINITIONS_ROOT = REPO_ROOT / "cyrenza" / "agents" / "definitions"
REFERENCES_ROOT = DEFINITIONS_ROOT / "_archetype_references"

# ---------------------------------------------------------------------------
# Spec parameters
# ---------------------------------------------------------------------------

# Minimum Jaccard distance between any two examples (1 - similarity).
# Distance 0.4 = max 60% bag-of-words overlap. Examples sharing 60%+
# vocabulary are likely covering same workflow scenario with different
# wording — the semantic-template-filler pattern.
MIN_JACCARD_DISTANCE = 0.4

# Stop-words removed before comparing (high-frequency English words add
# noise without informing scenario diversity).
STOP_WORDS: frozenset[str] = frozenset({
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "is", "are", "was", "were", "be", "been",
    "being", "have", "has", "had", "do", "does", "did", "will", "would",
    "could", "should", "may", "might", "must", "can", "shall", "this",
    "that", "these", "those", "i", "you", "he", "she", "it", "we", "they",
    "what", "which", "who", "when", "where", "why", "how", "as", "if",
    "then", "than", "so", "no", "not", "only", "also", "more", "less",
    "very", "just", "such", "any", "all", "some", "each", "every", "into",
    "out", "up", "down", "over", "under", "again", "between", "among",
    "through", "during", "before", "after", "above", "below", "here",
    "there", "now", "well", "etc", "vs", "via", "per",
    # Common Cyrenza output-template words (don't differentiate scenarios)
    "plan", "recommend", "producing", "framework", "analysis", "review",
    "structure", "approach", "strategy", "discipline",
})

WORD_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]+")


def _bag_of_words(text: str) -> set[str]:
    """Lowercase + tokenize + filter stop-words. Returns a set (bag) for
    Jaccard comparison."""
    return {
        w.lower() for w in WORD_RE.findall(text)
        if len(w) > 2 and w.lower() not in STOP_WORDS
    }


def _jaccard_distance(a: set[str], b: set[str]) -> float:
    """1 - Jaccard similarity. Returns 1.0 (max distance) for empty input."""
    if not a or not b:
        return 1.0
    intersection = len(a & b)
    union = len(a | b)
    if union == 0:
        return 1.0
    return 1.0 - (intersection / union)


def _validate_few_shot_diversity(yaml_path: Path) -> list[str]:
    """Returns list of pairs that fail diversity threshold."""
    with yaml_path.open() as fh:
        data = yaml.safe_load(fh)

    examples = data.get("few_shot_examples") or []
    if len(examples) < 2:
        return []  # nothing to compare

    # Build bag-of-words for each example's user + response combined
    bags: list[tuple[int, set[str]]] = []
    for i, ex in enumerate(examples):
        if not isinstance(ex, dict):
            continue
        user = ex.get("user") or ex.get("input", "")
        resp = ex.get("response") or ex.get("output", "")
        text = f"{user} {resp}"
        bags.append((i, _bag_of_words(text)))

    failures: list[str] = []
    for i in range(len(bags)):
        for j in range(i + 1, len(bags)):
            idx_a, bag_a = bags[i]
            idx_b, bag_b = bags[j]
            distance = _jaccard_distance(bag_a, bag_b)
            if distance < MIN_JACCARD_DISTANCE:
                failures.append(
                    f"few_shot_examples[{idx_a}] and [{idx_b}] Jaccard "
                    f"distance {distance:.2f} < {MIN_JACCARD_DISTANCE} "
                    f"(too topically similar — author distinct workflow "
                    f"scenarios; examples should not share >{(1-MIN_JACCARD_DISTANCE)*100:.0f}% "
                    f"vocabulary)"
                )
    return failures


def _load_reference_agent_paths() -> list[Path]:
    if not REFERENCES_ROOT.exists():
        return []
    paths: list[Path] = []
    for vertical_dir in REFERENCES_ROOT.iterdir():
        if not vertical_dir.is_dir():
            continue
        for yaml_path in vertical_dir.glob("*.yaml"):
            paths.append(yaml_path)
    return sorted(paths)


def _load_all_production_agent_paths() -> list[Path]:
    paths: list[Path] = []
    for vertical_dir in DEFINITIONS_ROOT.iterdir():
        if not vertical_dir.is_dir():
            continue
        if vertical_dir.name.startswith("_"):
            continue
        for yaml_path in vertical_dir.glob("*.yaml"):
            paths.append(yaml_path)
    return sorted(paths)


PROMOTED_AGENTS_FILE = (
    REPO_ROOT / "docs" / "architecture" / "phase_8_promoted_agents.json"
)


def _load_promoted_agents() -> set[str]:
    if not PROMOTED_AGENTS_FILE.exists():
        return set()
    try:
        import json as _json
        with PROMOTED_AGENTS_FILE.open() as fh:
            data = _json.load(fh)
        return {
            entry.get("agent_id")
            for entry in (data.get("promoted_agents") or [])
            if entry.get("agent_id")
        }
    # rationale: tolerate file-format issues; promotion list is metadata
    except Exception:  # noqa: BLE001
        return set()


_PHASE_8_REWRITE_ALLOWLIST_CACHE: set[str] | None = None


def _get_phase_8_allowlist() -> set[str]:
    """Lazy-loaded Phase-8 rewrite allowlist. First call walks all 177 agent
    YAMLs (~24s); subsequent calls return cached set. Avoiding module-import
    bootstrap lets tools/validate_agent.py import validators fast."""
    global _PHASE_8_REWRITE_ALLOWLIST_CACHE
    if _PHASE_8_REWRITE_ALLOWLIST_CACHE is not None:
        return _PHASE_8_REWRITE_ALLOWLIST_CACHE
    promoted = _load_promoted_agents()
    allowlist: set[str] = set()
    for path in _load_all_production_agent_paths():
        try:
            with path.open() as fh:
                data = yaml.safe_load(fh)
            aid = (data or {}).get("agent_id")
            if aid and aid not in promoted:
                allowlist.add(aid)
        # rationale: bootstrap-time tolerance; per-agent test will catch parse failures
        except Exception:  # noqa: S110, BLE001
            continue
    _PHASE_8_REWRITE_ALLOWLIST_CACHE = allowlist
    return allowlist


class _AllowlistProxy:
    def __contains__(self, item: str) -> bool:
        return item in _get_phase_8_allowlist()

    def __len__(self) -> int:
        return len(_get_phase_8_allowlist())

    def __iter__(self):
        return iter(_get_phase_8_allowlist())


PHASE_8_REWRITE_ALLOWLIST = _AllowlistProxy()


@pytest.mark.parametrize(
    "yaml_path",
    _load_reference_agent_paths(),
    ids=lambda p: f"{p.parent.name}/{p.stem}",
)
def test_reference_agent_few_shot_diversity(yaml_path: Path) -> None:
    """Reference agents MUST have topically-diverse few-shot examples."""
    failures = _validate_few_shot_diversity(yaml_path)
    assert not failures, "\n".join(failures)


@pytest.mark.parametrize(
    "yaml_path",
    _load_all_production_agent_paths(),
    ids=lambda p: f"{p.parent.name}/{p.stem}",
)
def test_production_agent_few_shot_diversity(yaml_path: Path) -> None:
    """Rewritten production agents must have diverse few-shot examples."""
    with yaml_path.open() as fh:
        data = yaml.safe_load(fh)
    agent_id = (data or {}).get("agent_id", yaml_path.stem)
    if agent_id in PHASE_8_REWRITE_ALLOWLIST:
        pytest.skip(
            f"agent_id={agent_id} on Phase-8 rewrite allowlist; will be "
            f"removed upon Wave promotion."
        )
    failures = _validate_few_shot_diversity(yaml_path)
    assert not failures, "\n".join(failures)
