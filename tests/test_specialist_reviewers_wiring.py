"""Specialist reviewer wiring tests.

The live vertical reviewer is the commercial-real-estate specialist, with the
generic ``system-reviewer`` as the fallback. This file proves the CRE reviewer
and its archetype specialists are on disk and wired.
"""

from __future__ import annotations

from pathlib import Path

import yaml

_SYSTEM_DIR = (
    Path(__file__).resolve().parent.parent
    / "cyrenza" / "agents" / "definitions" / "_system"
)


def _load(filename: str) -> dict:
    with open(_SYSTEM_DIR / filename) as f:
        return yaml.safe_load(f)


class TestCommercialRealEstateReviewerWired:
    """The live CRE vertical reviewer — the fallback for CRE artifact types not
    routed to a CRE archetype specialist."""

    def test_yaml_exists(self):
        assert (_SYSTEM_DIR / "reviewer_commercial_real_estate.yaml").exists()

    def test_agent_id(self):
        assert _load("reviewer_commercial_real_estate.yaml")["agent_id"] == (
            "system-reviewer-commercial-re"
        )

    def test_wired_into_industry_map(self):
        from cyrenza.tools.artifact_synthesis.reviewer import (
            INDUSTRY_REVIEWER_AGENT_IDS,
        )
        assert INDUSTRY_REVIEWER_AGENT_IDS.get("commercial_real_estate") == (
            "system-reviewer-commercial-re"
        )

    def test_has_10_point_checklist(self):
        prompt = _load("reviewer_commercial_real_estate.yaml")["system_prompt"]
        for n in range(1, 11):
            assert f"{n}. **" in prompt, (
                f"reviewer_commercial_real_estate checklist missing item {n}"
            )

    def test_covers_cre_concerns(self):
        prompt = _load(
            "reviewer_commercial_real_estate.yaml"
        )["system_prompt"].lower()
        for concern in (
            "cap rate",
            "noi",
            "dscr",
            "ltv",
            "walt",
            "tenant credit",
        ):
            assert concern in prompt, (
                f"reviewer_commercial_real_estate missing concern: {concern}"
            )


class TestIndustryMapCompleteness:
    def test_routing_table_is_cre_only(self):
        from cyrenza.tools.artifact_synthesis.reviewer import (
            INDUSTRY_REVIEWER_AGENT_IDS,
        )
        assert set(INDUSTRY_REVIEWER_AGENT_IDS) == {"commercial_real_estate"}

    def test_live_verticals_have_reviewer_yamls_no_orphans(self):
        """The live verticals must have reviewer YAMLs on disk; shelved verticals
        intentionally do not. Conversely, every reviewer YAML on disk must be a
        recognised mapped vertical, the generic, or a known CRE archetype — no
        orphan reviewer YAMLs."""
        from cyrenza.tools.artifact_synthesis.reviewer import (
            INDUSTRY_REVIEWER_AGENT_IDS,
        )
        yaml_agent_ids: set[str] = set()
        for path in _SYSTEM_DIR.glob("reviewer*.yaml"):
            data = yaml.safe_load(path.read_text()) or {}
            if data.get("agent_id"):
                yaml_agent_ids.add(data["agent_id"])

        # Live set: the CRE vertical reviewer + the generic reviewer must exist.
        assert "system-reviewer-commercial-re" in yaml_agent_ids
        assert "system-reviewer" in yaml_agent_ids

        # No orphan reviewer YAMLs.
        mapped = set(INDUSTRY_REVIEWER_AGENT_IDS.values()) | {"system-reviewer"}
        cre_archetypes = {
            "system-reviewer-commercial-re-underwriting",
            "system-reviewer-commercial-re-debt",
            "system-reviewer-commercial-re-asset-mgmt",
        }
        orphans = yaml_agent_ids - mapped - cre_archetypes
        assert not orphans, f"orphan reviewer YAMLs not wired: {orphans}"
