"""Phase 8 — Per-vertical vocabulary discipline CI gate.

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

Reference agents must pass strictly. Production agents on Phase-8
rewrite allowlist are skipped (same allowlist as test_agent_yaml_quality.py).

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
    """Load vocabulary whitelist for a vertical. Returns None if not yet
    authored (Phase 8 ships whitelists per vertical incrementally;
    until a vertical's whitelist exists, vocabulary discipline is not
    enforced for that vertical)."""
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
        # _system reviewer YAMLs not subject to vertical-vocab discipline;
        # they have their own review-vocabulary requirements.
        return []

    whitelist = _load_vocab_whitelist(industry)
    if whitelist is None:
        # Vocab whitelist not yet authored for this vertical; skip
        # discipline enforcement until whitelist ships (Phase 8 staged
        # rollout).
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
    """Production-agent vocabulary discipline. Agents on the Phase-8
    rewrite allowlist are exempted; rewritten agents must pass strictly."""
    with yaml_path.open() as fh:
        data = yaml.safe_load(fh)
    agent_id = (data or {}).get("agent_id", yaml_path.stem)
    if agent_id in PHASE_8_REWRITE_ALLOWLIST:
        pytest.skip(
            f"agent_id={agent_id} on Phase-8 rewrite allowlist; will be "
            f"removed upon Wave promotion."
        )
    failures = _validate_vocab_for_agent(yaml_path)
    assert not failures, "\n".join(failures)
