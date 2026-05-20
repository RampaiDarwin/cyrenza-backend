"""Gate 5 — Per-agent routing coverage.

The existing `tests/test_routing_quality.py` validates that ground-
truth queries route to one of their acceptable agents — strong
accuracy regression test against the corpus that exists.

The gap (from the exploration audit): the ground-truth corpus is
ONE corpus, not partitioned per-agent. Some agents may have ten
canonical pairs; others may have zero. An agent with zero coverage
has no routing test — silent gap in the safety net.

This gate enforces the coverage side:

  * Every production agent (excludes ``_system`` reviewers and
    archetype-references) must have at least 1 ground-truth pair
    where its agent_id appears in ``acceptable_agents``.

Without this, "all 160 agents perfect" is unverifiable for the
routing dimension — adding an agent without a paired ground-truth
test means the routing-quality suite has no opinion on it.

This is a SCHEMA-LEVEL test — no embeddings, no LLM calls. Runs in
under a second.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tests.routing_ground_truth import ALL_GROUND_TRUTH


_DEFINITIONS_PATH = (
    Path(__file__).parent.parent.parent / "cyrenza" / "agents" / "definitions"
)
_SKIP_DIRS = {"_archetype_references", "_archive_history", "_archived", "_defaults"}


# Agents that are exempt from routing coverage because they are
# never routed-to from a free-text user message. Reviewers run
# server-side after artifact synthesis, not via user routing.
_NEVER_ROUTED_PREFIXES: tuple[str, ...] = (
    "system-reviewer",
    "_system",
)


def _iter_production_agents() -> list[str]:
    """List agent_ids the routing layer can dispatch to. Excludes
    reviewers and archetype reference YAMLs.
    """
    out: list[str] = []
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
        if any(agent_id.startswith(p) for p in _NEVER_ROUTED_PREFIXES):
            continue
        # _system directory containment too
        if "_system" in path.parts:
            continue
        out.append(agent_id)
    return out


def _agents_with_ground_truth_coverage() -> set[str]:
    """Set of agent_ids that appear in any ground-truth pair's
    ``acceptable_agents``.
    """
    covered: set[str] = set()
    for pair in ALL_GROUND_TRUTH:
        for aid in pair.acceptable_agents:
            covered.add(aid)
    return covered


# Coverage threshold — % of production agents that must have at
# least one ground-truth pair. Reached 100% on 2026-05-11 after
# auto-generating pairs from each agent's primary produces +
# archetype (see ``EXTENDED_GROUND_TRUTH`` block in
# routing_ground_truth.py). Locked at 1.0 — any new agent without
# a paired routing test fails CI immediately.
ROUTING_COVERAGE_FLOOR: float = 1.0


def test_routing_ground_truth_coverage_meets_floor():
    """A floor on the % of production agents that have at least one
    ground-truth routing pair. Raised over time toward 1.0.

    The gap surfaces here so it's tracked, not silent. The full
    coverage list is logged so the team knows which agents need
    pairs added. Coverage gaps don't BLOCK CI yet — they will once
    the floor is at 1.0.
    """
    production = _iter_production_agents()
    covered = _agents_with_ground_truth_coverage()
    covered_count = sum(1 for aid in production if aid in covered)
    ratio = covered_count / max(1, len(production))
    missing = sorted(aid for aid in production if aid not in covered)

    # Always print the gap so it surfaces in CI logs / PR comments
    print(
        f"\n[routing-coverage] {covered_count}/{len(production)} "
        f"production agents covered ({ratio:.0%}). Floor: "
        f"{ROUTING_COVERAGE_FLOOR:.0%}.",
    )
    if missing:
        print(f"[routing-coverage] {len(missing)} agents have NO pair:")
        for aid in missing[:20]:
            print(f"  - {aid}")
        if len(missing) > 20:
            print(f"  ... and {len(missing) - 20} more")

    assert ratio >= ROUTING_COVERAGE_FLOOR, (
        f"Routing coverage {ratio:.0%} below floor "
        f"{ROUTING_COVERAGE_FLOOR:.0%}. Add ground-truth pairs to "
        f"tests/routing_ground_truth.py for these agents:\n  - "
        + "\n  - ".join(missing[:50])
    )


def test_ground_truth_does_not_reference_unknown_agents():
    """Every agent_id in any ground-truth pair must exist in the
    production agent catalog. Catches: agent renames that broke the
    ground truth, deleted agents that left stale pairs behind.
    """
    production = set(_iter_production_agents())
    referenced: set[str] = set()
    for pair in ALL_GROUND_TRUTH:
        for aid in pair.acceptable_agents:
            referenced.add(aid)
    stale = sorted(referenced - production)
    assert not stale, (
        f"Ground-truth references {len(stale)} agent_id(s) that don't "
        f"exist in the production catalog:\n  - "
        + "\n  - ".join(stale[:50])
    )
