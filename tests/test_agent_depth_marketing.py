"""Marketing vertical depth pass (PR-C4)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

_DIR = (
    Path(__file__).resolve().parent.parent
    / "cyrenza" / "agents" / "definitions" / "marketing"
)

pytestmark = pytest.mark.skipif(
    not _DIR.exists(),
    reason="marketing vertical shelved in the CRE refocus (definitions/marketing removed); auto-unskips when the vertical is earned back — see docs/CYRENZA_NORTH_STAR.md",
)


def _load_prompt(filename: str) -> str:
    with open(_DIR / filename) as f:
        return yaml.safe_load(f)["system_prompt"]


class TestCampaignPlanningDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("campaign_planning_v3.yaml")

    def test_attribution_models_named(self, prompt):
        for m in (
            "Last-click",
            "First-click",
            "Markov",
            "Shapley",
            "MMM",
            "Incrementality",
        ):
            assert m in prompt, f"campaign_planning missing attribution: {m}"

    def test_privacy_constraints_present(self, prompt):
        for term in ("IDFA", "Cookie deprecation", "GDPR", "CCPA", "CPRA"):
            assert term in prompt, f"campaign_planning missing privacy: {term}"

    def test_demand_frameworks_present(self, prompt):
        for fw in ("Byron Sharp", "Ehrenberg", "Double Jeopardy", "Binet", "Hill curve"):
            assert fw in prompt, f"campaign_planning missing framework: {fw}"

    def test_unit_economics_benchmarks_present(self, prompt):
        for tok in ("CAC payback", "LTV:CAC", "Churn", "NRR"):
            assert tok in prompt, f"campaign_planning missing benchmark: {tok}"

    def test_experiment_design_present(self, prompt):
        for term in ("Sample size", "MDE", "Pre-registration"):
            assert term in prompt, (
                f"campaign_planning missing experiment discipline: {term}"
            )

    def test_failure_modes_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt


class TestBrandStrategyDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("brand_strategy_v3.yaml")

    def test_named_frameworks_present(self, prompt):
        for fw in (
            "Byron Sharp",
            "Ehrenberg-Bass",
            "Double Jeopardy Law",
            "Category Entry Points",
            "Distinctive Brand Assets",
            "Brand Archetypes",
            "Kapferer",
            "Brand Resonance Pyramid",
            "Brand Architecture",
            "Jobs-to-be-Done",
        ):
            assert fw in prompt, f"brand_strategy missing framework: {fw}"

    def test_brand_health_metrics_present(self, prompt):
        for m in (
            "Aided awareness",
            "Unaided",
            "Consideration",
            "Preference",
            "Net Promoter",
        ):
            assert m in prompt, f"brand_strategy missing metric: {m}"

    def test_research_methodology_present(self, prompt):
        for term in ("Sample size", "BrandZ", "Ipsos", "YouGov", "Kantar"):
            assert term in prompt, f"brand_strategy missing methodology ref: {term}"

    def test_failure_modes_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt
        for fm in ("Loyalty-first", "Rebrand", "sub-brands"):
            assert fm.lower() in prompt.lower(), (
                f"brand_strategy missing failure mode: {fm}"
            )


class TestGrowthIntelligenceDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("growth_intelligence_v3.yaml")

    def test_growth_models_present(self, prompt):
        for fw in (
            "AARRR",
            "North Star",
            "Growth loops",
            "ICE",
            "RICE",
            "PLG",
            "SLG",
            "Bowling Pin",
        ):
            assert fw in prompt, f"growth_intelligence missing model: {fw}"

    def test_cohort_concepts_present(self, prompt):
        for term in ("Retention curve", "Smile curve", "Day-30", "Month-3", "Year-1"):
            assert term in prompt, (
                f"growth_intelligence missing cohort concept: {term}"
            )

    def test_unit_economics_present(self, prompt):
        for metric in (
            "CAC payback",
            "LTV:CAC",
            "Gross Revenue Retention",
            "Net Revenue Retention",
            "Magic Number",
            "Burn Multiple",
            "Rule of 40",
        ):
            assert metric in prompt, (
                f"growth_intelligence missing metric: {metric}"
            )

    def test_experimentation_rigor_present(self, prompt):
        for tok in ("Hypothesis", "Primary metric", "Sample size", "Novelty"):
            assert tok in prompt, (
                f"growth_intelligence missing experimentation: {tok}"
            )

    def test_viral_math_present(self, prompt):
        for term in ("k-factor", "Viral coefficient", "cycle time"):
            assert term.lower() in prompt.lower(), (
                f"growth_intelligence missing viral math: {term}"
            )

    def test_failure_modes_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt
