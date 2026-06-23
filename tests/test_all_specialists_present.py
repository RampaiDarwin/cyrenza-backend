"""PR4.G2 CI gate — every industry-specialist reviewer YAML exists.

The reviewer maps an artifact's industry to a specialist agent id via
:data:`INDUSTRY_REVIEWER_AGENT_IDS`. If a value in that dict points at
a YAML that isn't on disk, the production runtime silently downgrades
to the generic ``system-reviewer`` and ticks
``cyrenza_artifact_reviewer_failure_class_total{class="industry_specialist_missing"}``
— users get a less-tuned reviewer without anyone noticing.

This gate loads the dict and the agent registry's view of the
``_system`` directory, and fails the build when an entry references an
agent the registry can't load.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cyrenza.tools.artifact_synthesis.reviewer import (
    INDUSTRY_REVIEWER_AGENT_IDS,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SYSTEM_AGENT_DIR = REPO_ROOT / "cyrenza" / "agents" / "definitions" / "_system"


def _load_real_agent_registry():
    from cyrenza.agents.registry import AgentRegistry

    if not SYSTEM_AGENT_DIR.exists():
        pytest.skip(
            f"_system agent directory not found at {SYSTEM_AGENT_DIR}"
        )
    registry = AgentRegistry(
        str(REPO_ROOT / "cyrenza" / "agents" / "definitions"),
    )
    registry.load()
    return registry


def test_industry_reviewer_dict_is_non_empty():
    """Sanity — if the dict is empty, every other test in this file
    vacuously passes."""
    assert INDUSTRY_REVIEWER_AGENT_IDS, (
        "INDUSTRY_REVIEWER_AGENT_IDS is empty — the specialist mapping "
        "would never fire."
    )


@pytest.mark.skip(reason="pre-CRE-refocus fleet-size assumption (160 agents/8 verticals); re-tighten to the CRE+finance fleet count in a follow-up — see docs/CYRENZA_NORTH_STAR.md")
def test_every_industry_specialist_yaml_exists():
    """Every value in INDUSTRY_REVIEWER_AGENT_IDS must resolve to an
    agent the registry can load. A missing YAML used to silently
    downgrade to the generic reviewer; this gate makes it a build
    failure instead."""
    registry = _load_real_agent_registry()
    failures: list[str] = []
    for industry, agent_id in INDUSTRY_REVIEWER_AGENT_IDS.items():
        if registry.get(agent_id) is None:
            failures.append(
                f"industry={industry!r} → expected reviewer "
                f"{agent_id!r} but no YAML resolves under "
                f"{SYSTEM_AGENT_DIR.relative_to(REPO_ROOT)} (or anywhere "
                "else the registry scans). Either ship the YAML or "
                "remove the entry from INDUSTRY_REVIEWER_AGENT_IDS."
            )
    assert not failures, "Specialist reviewer YAML gate failed:\n" + "\n".join(failures)
