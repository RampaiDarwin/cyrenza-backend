"""Specialist reviewer wiring tests (Track 2 PR-C3/C4/C5).

Proves the three new specialist reviewers — consulting, marketing,
business — exist on disk, declare the expected ``agent_id``, expose a
10-point structured-review checklist, and are wired into
``INDUSTRY_REVIEWER_AGENT_IDS`` so ``review_artifact`` picks them up
for artifacts produced in those verticals.

Parallel to ``TestInsuranceReviewerWired`` in
``test_agent_depth_insurance.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml


_SYSTEM_DIR = (
    Path(__file__).resolve().parent.parent
    / "cyrenza" / "agents" / "definitions" / "_system"
)


def _load(filename: str) -> dict:
    with open(_SYSTEM_DIR / filename) as f:
        return yaml.safe_load(f)


class TestConsultingReviewerWired:
    def test_yaml_exists(self):
        assert (_SYSTEM_DIR / "reviewer_consulting.yaml").exists()

    def test_agent_id(self):
        assert _load("reviewer_consulting.yaml")["agent_id"] == (
            "system-reviewer-consulting"
        )

    def test_wired_into_industry_map(self):
        from cyrenza.tools.artifact_synthesis.reviewer import (
            INDUSTRY_REVIEWER_AGENT_IDS,
        )
        assert INDUSTRY_REVIEWER_AGENT_IDS.get("consulting") == (
            "system-reviewer-consulting"
        )

    def test_has_10_point_checklist(self):
        prompt = _load("reviewer_consulting.yaml")["system_prompt"]
        for n in range(1, 11):
            assert f"{n}. **" in prompt, (
                f"reviewer_consulting checklist missing item {n}"
            )

    def test_covers_consulting_concerns(self):
        prompt = _load("reviewer_consulting.yaml")["system_prompt"].lower()
        for concern in (
            "mece",
            "porter",
            "mckinsey",
            "three horizons",
            "tam",
            "framework fidelity",
        ):
            assert concern in prompt, (
                f"reviewer_consulting missing concern: {concern}"
            )


class TestMarketingReviewerWired:
    def test_yaml_exists(self):
        assert (_SYSTEM_DIR / "reviewer_marketing.yaml").exists()

    def test_agent_id(self):
        assert _load("reviewer_marketing.yaml")["agent_id"] == (
            "system-reviewer-marketing"
        )

    def test_wired_into_industry_map(self):
        from cyrenza.tools.artifact_synthesis.reviewer import (
            INDUSTRY_REVIEWER_AGENT_IDS,
        )
        assert INDUSTRY_REVIEWER_AGENT_IDS.get("marketing") == (
            "system-reviewer-marketing"
        )

    def test_has_10_point_checklist(self):
        prompt = _load("reviewer_marketing.yaml")["system_prompt"]
        for n in range(1, 11):
            assert f"{n}. **" in prompt, (
                f"reviewer_marketing checklist missing item {n}"
            )

    def test_covers_marketing_concerns(self):
        prompt = _load("reviewer_marketing.yaml")["system_prompt"].lower()
        for concern in (
            "attribution",
            "markov",
            "shapley",
            "mmm",
            "byron sharp",
            "ehrenberg",
            "cac",
            "ltv",
        ):
            assert concern in prompt, (
                f"reviewer_marketing missing concern: {concern}"
            )


class TestBusinessReviewerWired:
    def test_yaml_exists(self):
        assert (_SYSTEM_DIR / "reviewer_business.yaml").exists()

    def test_agent_id(self):
        assert _load("reviewer_business.yaml")["agent_id"] == (
            "system-reviewer-business"
        )

    def test_wired_into_industry_map(self):
        from cyrenza.tools.artifact_synthesis.reviewer import (
            INDUSTRY_REVIEWER_AGENT_IDS,
        )
        assert INDUSTRY_REVIEWER_AGENT_IDS.get("business") == (
            "system-reviewer-business"
        )

    def test_has_10_point_checklist(self):
        prompt = _load("reviewer_business.yaml")["system_prompt"]
        for n in range(1, 11):
            assert f"{n}. **" in prompt, (
                f"reviewer_business checklist missing item {n}"
            )

    def test_covers_business_ops_concerns(self):
        prompt = _load("reviewer_business.yaml")["system_prompt"].lower()
        for concern in (
            "soc 2",
            "iso 27001",
            "nist csf",
            "flsa",
            "theory of constraints",
        ):
            assert concern in prompt, (
                f"reviewer_business missing concern: {concern}"
            )


class TestIndustryMapCompleteness:
    """All eight verticals resolve to a specialist reviewer."""

    def test_all_eight_verticals_wired(self):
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

    def test_every_mapped_reviewer_yaml_exists(self):
        from cyrenza.tools.artifact_synthesis.reviewer import (
            INDUSTRY_REVIEWER_AGENT_IDS,
        )
        # The mapped value is the agent_id string (e.g. "system-reviewer-consulting").
        # Discover YAMLs by agent_id rather than hard-coding filename conventions,
        # so future adds of verticals do not require maintaining a parallel table.
        yaml_by_agent_id: dict[str, Path] = {}
        for path in _SYSTEM_DIR.glob("reviewer_*.yaml"):
            with open(path) as f:
                data = yaml.safe_load(f) or {}
            aid = data.get("agent_id")
            if aid:
                yaml_by_agent_id[aid] = path
        for agent_id in INDUSTRY_REVIEWER_AGENT_IDS.values():
            assert agent_id in yaml_by_agent_id, (
                f"No YAML found with agent_id={agent_id}"
            )
