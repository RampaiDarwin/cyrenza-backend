"""Consulting vertical depth pass (PR-C3).

Literal-string assertions on the three marquee consulting agents'
``system_prompt``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

_DIR = (
    Path(__file__).resolve().parent.parent
    / "cyrenza" / "agents" / "definitions" / "consulting"
)

pytestmark = pytest.mark.skipif(
    not _DIR.exists(),
    reason="consulting vertical shelved in the CRE refocus (definitions/consulting removed); auto-unskips when the vertical is earned back — see docs/CYRENZA_NORTH_STAR.md",
)


def _load_prompt(filename: str) -> str:
    with open(_DIR / filename) as f:
        return yaml.safe_load(f)["system_prompt"]


class TestStrategyDevelopmentDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("strategy_development_v3.yaml")

    def test_named_frameworks_present(self, prompt):
        for fw in (
            "Porter's Five Forces",
            "MECE",
            "McKinsey 7S",
            "Three Horizons",
            "Ansoff Matrix",
            "Blue Ocean",
            "Playing to Win",
        ):
            assert fw in prompt, f"strategy_development missing framework: {fw}"

    def test_platform_modifier_acknowledged(self, prompt):
        # Porter's Five Forces applied to platforms requires explicit modifier.
        assert "platform" in prompt.lower()
        assert "Porter" in prompt

    def test_quantitative_thresholds_present(self, prompt):
        for tok in (
            "TAM",
            "SAM",
            "SOM",
            "CAGR",
            "Synergy estimates",
            "Payback period",
        ):
            assert tok in prompt, f"strategy_development missing: {tok}"

    def test_stage_gate_discipline_present(self, prompt):
        for term in ("Gate criteria", "Kill criteria", "Risk register"):
            assert term in prompt, f"strategy_development missing stage-gate: {term}"

    def test_failure_modes_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt
        for fm in ("CAGE Distance", "scenario analysis", "integration-cost"):
            assert fm.lower() in prompt.lower(), (
                f"strategy_development missing failure mode: {fm}"
            )


class TestTransformationResearchDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("transformation_research_v3.yaml")

    def test_change_management_models_present(self, prompt):
        for m in ("Kotter", "ADKAR", "Prosci", "Lewin", "McKinsey 7S", "Bridges"):
            assert m in prompt, f"transformation_research missing model: {m}"

    def test_maturity_and_agile_benchmarks_present(self, prompt):
        for b in ("CMMI", "DORA", "MTTR", "deployment frequency"):
            assert b.lower() in prompt.lower(), (
                f"transformation_research missing benchmark: {b}"
            )

    def test_benefits_realization_benchmarks_present(self, prompt):
        for tok in ("Cost synergy", "Revenue synergy", "Benefits cascade"):
            assert tok in prompt, f"transformation_research missing: {tok}"

    def test_pmo_thresholds_present(self, prompt):
        for term in ("Initiative count cap", "Steering Committee", "Sponsor coverage"):
            assert term in prompt, f"transformation_research missing PMO: {term}"

    def test_failure_modes_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt
        for fm in ("middle-management", "change-capacity", "SI"):
            assert fm.lower() in prompt.lower(), (
                f"transformation_research missing failure mode: {fm}"
            )


class TestCompetitorIntelligenceDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("competitor_intelligence_v3.yaml")

    def test_analytical_frameworks_present(self, prompt):
        for fw in (
            "Porter's Five Forces",
            "Strategic Group Mapping",
            "Value Chain Analysis",
            "VRIO",
            "Disruption Theory",
            "Jobs-to-be-Done",
        ):
            assert fw in prompt, f"competitor_intelligence missing framework: {fw}"

    def test_competitor_profile_rigor_present(self, prompt):
        for section in (
            "Ownership + capital structure",
            "Financial trajectory",
            "Go-to-market footprint",
            "Product portfolio",
            "Regulatory + legal exposure",
        ):
            assert section in prompt, (
                f"competitor_intelligence missing profile section: {section}"
            )

    def test_data_sources_cited(self, prompt):
        for src in (
            "PitchBook",
            "S&P Capital IQ",
            "G2",
            "LinkedIn",
            "Gartner",
            "Crunchbase",
        ):
            assert src in prompt, f"competitor_intelligence missing source: {src}"

    def test_quantitative_thresholds_present(self, prompt):
        for tok in ("CAGR window", "Market share citation", "Customer-concentration"):
            assert tok in prompt, f"competitor_intelligence missing: {tok}"

    def test_failure_modes_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt
        for fm in ("substitute", "competitive gap", "switching cost"):
            assert fm.lower() in prompt.lower(), (
                f"competitor_intelligence missing failure mode: {fm}"
            )
