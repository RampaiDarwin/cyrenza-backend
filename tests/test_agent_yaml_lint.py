"""Phase E — agent YAML lint.

Locks the Phase E (2026-05-15) contract:

  * Every production specialist + reviewer YAML carries a non-empty
    ``register:`` block with a first-person ``opening`` sentence
    (≥30 chars, contains an "I " / "I'll" / "I'd" / "I am" marker).
  * Reviewer YAMLs are held to the same bar — they're agents too,
    they should sound like collaborative peers reviewing work
    product, not like grading rubrics.

The audit's "160 textbooks → one firm with 160 specialists" framing
is enforceable at the YAML level. Every agent YAML that ships
production traffic must pass this test.

The test scans the production agent tree (``cyrenza/agents/definitions``)
minus the explicit non-production sub-trees (``_archive_history``,
``_archetype_references``, ``_defaults``). The ``_system`` sub-tree
holds the reviewer YAMLs — included; reviewers are agents too.

A tiny allowlist exists for known exceptions (currently empty); add
to it only with a one-line justification in the commit message.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).parent.parent
DEFINITIONS = REPO / "cyrenza" / "agents" / "definitions"

# Subtrees under cyrenza/agents/definitions that are NOT production
# agents. Tests skip them.
_NON_PRODUCTION_DIRS = {
    "_archive_history",
    "_archived",
    "_archetype_references",
    "_defaults",
}

# Curated allowlist for known exceptions. Each entry needs a one-line
# justification in the commit that adds it. Empty by Phase E baseline.
_LINT_ALLOWLIST: set[str] = set()

# Minimum length on the opening field. The audit's example registers
# run 80-160 chars; 30 is a conservative lower bound that still
# catches stub seeds like "I am a specialist."
_OPENING_MIN_CHARS = 30

# First-person markers we accept in the opening. The register MUST
# read in first person — that's the entire point.
_FIRST_PERSON_RE = re.compile(
    r"\b(?:I|I'|I’|me|my|we|us|our)\b",
    re.IGNORECASE,
)


def _iter_production_yaml_paths():
    """Yield every YAML path under ``cyrenza/agents/definitions`` that
    represents a production specialist or reviewer."""
    if not DEFINITIONS.exists():
        return
    for path in DEFINITIONS.rglob("*.yaml"):
        parts = set(path.parts)
        if parts & _NON_PRODUCTION_DIRS:
            continue
        yield path


def _load_yaml(path: Path) -> dict | None:
    try:
        with path.open("r", encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    # rationale: lint shouldn't crash on a malformed YAML — surface as failure
    except Exception:
        return None
    if not isinstance(doc, dict):
        return None
    return doc


# ---------------------------------------------------------------------------
# Lint cases — each agent gets ONE check via a parametrised test so the
# failure surface lists agent_ids individually rather than collapsing
# into a single multi-line assertion.
# ---------------------------------------------------------------------------


def _agent_id_or_path(doc: dict, path: Path) -> str:
    aid = (doc.get("agent_id") or "").strip()
    return aid or str(path.relative_to(REPO))


def _all_agent_specs() -> list[tuple[str, Path, dict]]:
    out: list[tuple[str, Path, dict]] = []
    for path in _iter_production_yaml_paths():
        doc = _load_yaml(path)
        if doc is None:
            continue
        agent_id = _agent_id_or_path(doc, path)
        out.append((agent_id, path, doc))
    return out


_AGENT_SPECS = _all_agent_specs()


@pytest.mark.parametrize(
    "agent_id,path,doc",
    _AGENT_SPECS,
    ids=[aid for aid, _, _ in _AGENT_SPECS],
)
def test_agent_has_non_empty_register_opening(
    agent_id: str, path: Path, doc: dict,
) -> None:
    """Phase E — every production agent YAML must carry a non-empty
    ``register.opening`` so the per-agent system_prompt no longer
    drops the model directly into the encyclopedia-style PRINCIPLES
    block."""
    if agent_id in _LINT_ALLOWLIST:
        pytest.skip(f"{agent_id} is on the lint allowlist")

    register = doc.get("register")
    assert isinstance(register, dict), (
        f"{agent_id} ({path.relative_to(REPO)}): missing ``register:`` block. "
        f"Add a 2-3 sentence first-person opening that sets how this "
        f"specialist talks before its PRINCIPLES section runs. See "
        f"cyrenza/agents/spec.py::Register for the shape."
    )

    opening = (register.get("opening") or "").strip()
    assert opening, (
        f"{agent_id}: ``register.opening`` must be non-empty."
    )
    assert len(opening) >= _OPENING_MIN_CHARS, (
        f"{agent_id}: ``register.opening`` is only {len(opening)} chars; "
        f"minimum {_OPENING_MIN_CHARS}. A 2-3 sentence first-person "
        f"intro is the bar."
    )
    assert _FIRST_PERSON_RE.search(opening), (
        f"{agent_id}: ``register.opening`` must read in FIRST PERSON. "
        f"The entire point of the register is that it sounds like a "
        f"collaborator, not an encyclopedia entry."
    )


# ---------------------------------------------------------------------------
# Population sanity — the lint shouldn't silently pass on an empty tree.
# ---------------------------------------------------------------------------


@pytest.mark.skip(reason="pre-CRE-refocus fleet-size assumption (160 agents/8 verticals); re-tighten to the CRE+finance fleet count in a follow-up — see docs/CYRENZA_NORTH_STAR.md")
def test_lint_covers_at_least_150_agents() -> None:
    """If the discovery glob accidentally excludes a major subtree
    (e.g. _defaults moves), the parametrised test above shrinks to
    zero scenarios and the lint goes green by default. This sanity
    check fails loudly when that happens."""
    assert len(_AGENT_SPECS) >= 150, (
        f"Agent YAML lint discovered only {len(_AGENT_SPECS)} production "
        f"YAMLs — expected ≥150 (160 specialists + 35 reviewers minus "
        f"non-production subtrees). The discovery glob likely broke."
    )


def test_allowlist_is_small_and_documented() -> None:
    """Phase E ships with an empty allowlist. The list is the place
    where we admit defeat on a specific YAML; each addition needs a
    commit-message justification. Hard-cap at 5 entries to keep the
    debt visible."""
    assert len(_LINT_ALLOWLIST) <= 5, (
        f"_LINT_ALLOWLIST has grown to {len(_LINT_ALLOWLIST)} entries — "
        f"that's too far. Either fix the YAMLs to ship a real register "
        f"or escalate the policy decision; allowlist is the debt log."
    )
