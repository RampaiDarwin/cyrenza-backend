"""Commercial Real Estate vertical depth pass (PR-C2).

Literal-string assertions on the three marquee CRE agents'
``system_prompt`` — proves the depth additions (named frameworks,
quantitative thresholds, failure-mode catalogue) are actually present
in the YAML rather than a plan-level intention.

Parallel to ``test_agent_depth_insurance.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml


_CRE_DIR = (
    Path(__file__).resolve().parent.parent
    / "cyrenza" / "agents" / "definitions" / "commercial_real_estate"
)


def _load_prompt(filename: str) -> str:
    with open(_CRE_DIR / filename) as f:
        data = yaml.safe_load(f)
    return data["system_prompt"]


class TestLeaseReviewDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("lease_review_v3.yaml")

    def test_accounting_standards_present(self, prompt):
        for ref in ("ASC 842", "IFRS 16", "ANSI/BOMA Z65.1-2017", "USPAP"):
            assert ref in prompt, f"lease_review missing accounting ref: {ref}"

    def test_environmental_and_title_present(self, prompt):
        for ref in ("ASTM E1527-21", "SNDA", "estoppel"):
            assert ref in prompt.lower() if ref == "estoppel" else ref in prompt, (
                f"lease_review missing env/title ref: {ref}"
            )

    def test_quantitative_thresholds_present(self, prompt):
        for tok in (
            "Rent-to-market gap",
            "Co-tenancy trigger",
            "CAM cap",
            "Personal guarantee burn-off",
            "Tenant Improvement allowance",
        ):
            assert tok in prompt, f"lease_review missing threshold: {tok}"

    def test_failure_mode_catalogue_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt
        for term in ("SNDA", "Exclusive-use", "Relocation", "Recapture"):
            assert term.lower() in prompt.lower(), (
                f"lease_review missing failure mode: {term}"
            )


class TestCREValuationDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("cre_valuation_v3.yaml")

    def test_professional_standards_present(self, prompt):
        for ref in ("USPAP", "Appraisal Institute", "NAREIT", "FFO", "ASC 820"):
            assert ref in prompt, f"cre_valuation missing standard: {ref}"

    def test_three_approaches_present(self, prompt):
        for term in (
            "Income Approach",
            "Sales Comparison Approach",
            "Cost Approach",
            "Direct Cap",
            "DCF",
        ):
            assert term in prompt, f"cre_valuation missing approach: {term}"

    def test_financing_metrics_present(self, prompt):
        for metric in ("DSCR", "LTV", "Debt Yield"):
            assert metric in prompt, f"cre_valuation missing financing metric: {metric}"

    def test_cap_rate_tiers_present(self, prompt):
        for tier in ("Going-in cap", "Exit cap", "Gateway", "secondary", "tertiary"):
            assert tier in prompt, f"cre_valuation missing cap-rate tier: {tier}"


class TestCREUnderwritingDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("cre_underwriting_v3.yaml")

    def test_return_benchmarks_present(self, prompt):
        for tier in ("Core", "Core-plus", "Value-add", "Opportunistic"):
            assert tier in prompt, f"cre_underwriting missing return tier: {tier}"

    def test_capital_stack_present(self, prompt):
        for layer in ("Senior debt", "Mezzanine", "Preferred equity", "Common equity"):
            assert layer in prompt, f"cre_underwriting missing cap-stack layer: {layer}"

    def test_waterfall_structure_present(self, prompt):
        for term in (
            "8% preferred return",
            "promote",
            "GP co-invest",
        ):
            assert term.lower() in prompt.lower(), (
                f"cre_underwriting missing waterfall element: {term}"
            )

    def test_debt_sizing_constraints_present(self, prompt):
        for constraint in ("DSCR constraint", "Debt-yield constraint", "LTV constraint"):
            assert constraint in prompt, (
                f"cre_underwriting missing debt-sizing: {constraint}"
            )

    def test_sensitivity_grid_present(self, prompt):
        for sens in ("Exit cap", "Rent growth", "Vacancy", "Hold period"):
            assert sens in prompt, f"cre_underwriting missing sensitivity: {sens}"

    def test_failure_mode_catalogue_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt
        for fm in ("exit cap", "rent growth", "capex", "tenant-concentration"):
            assert fm.lower() in prompt.lower(), (
                f"cre_underwriting missing failure mode: {fm}"
            )
