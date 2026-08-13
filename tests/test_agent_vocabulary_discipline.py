"""CRE skill vocabulary-discipline gate.

Enforces that every agent in a vertical includes a minimum number of
canonical terms-of-art from the vertical's whitelist
(`docs/architecture/vocabulary_discipline_lists/{vertical}.json`).

Vocabulary discipline matters because the LLM produces output that
matches the vocabulary in the system_prompt + collaboration_rules +
tool_usage_guidance. When the system_prompt says "Section 338(h)(10)
election", the model uses that term in output. When it says "tax
election", the model says "tax election". Specialist vocabulary in
agent definitions = specialist vocabulary in deliverables.

Whitelist files contain canonical terms-of-art per vertical. Each agent
must include at least N tokens (vertical-specific minimum) collectively
across system_prompt + collaboration_rules + tool_usage_guidance +
routing_profile + few_shot_examples.

Sub-specialty agents typically include 20-30+ tokens; broader agents
may include 12-20.

Every production skill is checked.

Run: `pytest tests/test_agent_vocabulary_discipline.py -v`
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFINITIONS_ROOT = REPO_ROOT / "cyrenza" / "agents" / "definitions"
REFERENCES_ROOT = DEFINITIONS_ROOT / "_archetype_references"
VOCAB_ROOT = REPO_ROOT / "docs" / "architecture" / "vocabulary_discipline_lists"

SKIP_DIRS = {"_archetype_references", "_archive_history", "_archived", "_defaults"}


def _load_vocab_whitelist(vertical: str) -> dict[str, Any] | None:
    """Load the vocabulary whitelist for a vertical when present."""
    vocab_file = VOCAB_ROOT / f"{vertical}.json"
    if not vocab_file.exists():
        return None
    with vocab_file.open() as fh:
        return json.load(fh)


def _flatten_vocab(whitelist: dict[str, Any]) -> set[str]:
    """Flatten nested whitelist into a single set of canonical-term
    strings. Skips metadata fields (version, vertical, minimum_token_coverage,
    description)."""
    METADATA_KEYS = {"version", "vertical", "minimum_token_coverage", "description"}  # noqa: N806 — deliberate in-function constant table
    tokens: set[str] = set()

    def _recurse(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                if isinstance(item, str):
                    tokens.add(item.lower())
                else:
                    _recurse(item)
        elif isinstance(node, dict):
            for key, val in node.items():
                if key in METADATA_KEYS:
                    continue
                _recurse(val)

    _recurse(whitelist)
    return tokens


def _agent_text_corpus(agent_data: dict[str, Any]) -> str:
    """Concatenate all text fields where vocabulary should appear."""
    parts: list[str] = []
    for key in ("system_prompt", "tool_usage_guidance", "routing_profile"):
        val = agent_data.get(key, "")
        if isinstance(val, str):
            parts.append(val)
    for rule in agent_data.get("collaboration_rules") or []:
        if isinstance(rule, str):
            parts.append(rule)
    for ex in agent_data.get("few_shot_examples") or []:
        if isinstance(ex, dict):
            for v in ex.values():
                if isinstance(v, str):
                    parts.append(v)
    return " ".join(parts).lower()


def _count_vocab_matches(corpus: str, whitelist_tokens: set[str]) -> tuple[int, list[str]]:
    """Count how many distinct whitelist tokens appear in corpus.
    Returns (count, list_of_matched_tokens)."""
    matched: list[str] = []
    for token in whitelist_tokens:
        if token in corpus:
            matched.append(token)
    return (len(matched), matched)


def _validate_vocab_for_agent(yaml_path: Path) -> list[str]:
    """Returns list of failure messages. Empty = passes."""
    with yaml_path.open() as fh:
        data = yaml.safe_load(fh)

    industry = data.get("industry", "")
    if not industry or industry.startswith("_"):
        # Non-production definitions are not subject to CRE vocabulary checks.
        return []

    whitelist = _load_vocab_whitelist(industry)
    if whitelist is None:
        # A vertical without a declared vocabulary contract is not checked.
        return []

    minimum = whitelist.get("minimum_token_coverage", 12)
    tokens = _flatten_vocab(whitelist)
    if not tokens:
        return []

    corpus = _agent_text_corpus(data)
    match_count, matched = _count_vocab_matches(corpus, tokens)

    if match_count < minimum:
        return [
            f"agent '{data.get('agent_id')}' (industry={industry}) "
            f"includes only {match_count} canonical terms from "
            f"{industry}.json whitelist; minimum is {minimum}. "
            f"Matched terms: {sorted(matched)[:8]}{'...' if len(matched) > 8 else ''}"
        ]
    return []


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


@pytest.mark.parametrize(
    "yaml_path",
    _load_reference_agent_paths(),
    ids=lambda p: f"{p.parent.name}/{p.stem}",
)
def test_reference_agent_vocab_discipline(yaml_path: Path) -> None:
    """Every gold-standard reference YAML MUST satisfy per-vertical
    vocabulary discipline. References are authoring exemplars — they
    must demonstrate full canonical-vocabulary coverage."""
    failures = _validate_vocab_for_agent(yaml_path)
    assert not failures, "\n".join(failures)


@pytest.mark.parametrize(
    "yaml_path",
    _load_all_production_agent_paths(),
    ids=lambda p: f"{p.parent.name}/{p.stem}",
)
def test_production_agent_vocab_discipline(yaml_path: Path) -> None:
    """Every production CRE skill passes vocabulary discipline."""
    failures = _validate_vocab_for_agent(yaml_path)
    assert not failures, "\n".join(failures)
