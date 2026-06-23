"""Specialist reviewer wiring tests.

Post the Phase 1 CRE refocus (2026-06) the live vertical reviewer is the
commercial-real-estate specialist (with the generic ``system-reviewer`` as the
fallback). The breadth-era vertical reviewers (legal / finance / insurance /
consulting / marketing / business / residential) were shelved with their
verticals; ``INDUSTRY_REVIEWER_AGENT_IDS`` still maps them as a reversible
routing library, but their YAMLs are absent, so they fall through gracefully to
the generic reviewer. This file proves the LIVE CRE vertical reviewer is on
disk, well-formed, and wired; the CRE archetype specialists (underwriting /
debt / asset-management) are covered in ``test_reviewer_archetypes``.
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
    """The routing table retains all eight verticals as a reversible routing
    library; the LIVE reviewer YAMLs are CRE + generic. Shelved verticals map to
    an agent_id whose YAML is absent and fall through to the generic reviewer
    (the fall-through is covered in test_reviewer_archetypes)."""

    def test_routing_table_retains_all_verticals(self):
        from cyrenza.tools.artifact_synthesis.reviewer import (
            INDUSTRY_REVIEWER_AGENT_IDS,
        )
        for vertical in (
            "legal",
            "finance",
            "insurance",
            "commercial_real_estate",
            "residential_real_estate",
            "consulting",
            "marketing",
            "business",
        ):
            assert vertical in INDUSTRY_REVIEWER_AGENT_IDS, (
                f"INDUSTRY_REVIEWER_AGENT_IDS missing vertical: {vertical}"
            )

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
            "system-reviewer-commercial-re-asset_mgmt",
        }
        orphans = yaml_agent_ids - mapped - cre_archetypes
        assert not orphans, f"orphan reviewer YAMLs not wired: {orphans}"
