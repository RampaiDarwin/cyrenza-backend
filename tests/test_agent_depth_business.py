"""Business operations vertical depth pass (PR-C5)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

_DIR = (
    Path(__file__).resolve().parent.parent
    / "cyrenza" / "agents" / "definitions" / "business"
)

pytestmark = pytest.mark.skipif(
    not _DIR.exists(),
    reason="business operations vertical shelved in the CRE refocus (definitions/business removed); auto-unskips when the vertical is earned back — see docs/CYRENZA_NORTH_STAR.md",
)


def _load_prompt(filename: str) -> str:
    with open(_DIR / filename) as f:
        return yaml.safe_load(f)["system_prompt"]


class TestVendorRiskDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("vendor_risk_v3.yaml")

    def test_attestation_frameworks_present(self, prompt):
        for fw in (
            "SOC 2 Type II",
            "ISO/IEC 27001:2022",
            "ISO/IEC 27701",
            "NIST CSF 2.0",
            "PCI DSS",
            "HIPAA",
            "GDPR Art. 28",
            "CCPA",
            "CPRA",
            "DORA",
            "NYDFS Part 500",
        ):
            assert fw in prompt, f"vendor_risk missing framework: {fw}"

    def test_soc2_type1_vs_type2_distinction(self, prompt):
        assert "SOC 2 Type I" in prompt
        assert "NOT equivalent" in prompt

    def test_financial_stability_present(self, prompt):
        for ref in ("Dun & Bradstreet", "Altman Z-Score", "going-concern"):
            assert ref in prompt, f"vendor_risk missing financial ref: {ref}"

    def test_fourth_party_and_concentration_present(self, prompt):
        for term in ("Fourth-party", "Concentration risk", "OFAC", "SDN"):
            assert term in prompt, f"vendor_risk missing: {term}"

    def test_tiering_thresholds_present(self, prompt):
        for tier in ("Tier 1 (Critical)", "Tier 2 (High)", "Tier 3", "Tier 4"):
            assert tier in prompt, f"vendor_risk missing tier: {tier}"

    def test_contractual_controls_present(self, prompt):
        for term in (
            "Right to audit",
            "Breach notification SLA",
            "Data deletion",
            "Liability cap",
            "Subcontracting",
        ):
            assert term in prompt, f"vendor_risk missing contract term: {term}"

    def test_failure_modes_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt


class TestHRTalentManagementDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("hr_talent_management_v3.yaml")

    def test_federal_statutes_present(self, prompt):
        for statute in (
            "FLSA",
            "Title VII",
            "ADEA",
            "ADA",
            "FMLA",
            "PWFA",
            "NLRA",
            "EEO-1",
            "OFCCP",
        ):
            assert statute in prompt, f"hr_talent missing statute: {statute}"

    def test_flsa_specifics_present(self, prompt):
        for term in ("$844/week", "duties test", "Highly-compensated"):
            assert term in prompt, f"hr_talent missing FLSA detail: {term}"

    def test_pay_transparency_present(self, prompt):
        for state in ("California SB 1162", "Colorado", "New York State", "Washington State"):
            assert state in prompt, f"hr_talent missing pay-transparency ref: {state}"

    def test_compensation_sources_present(self, prompt):
        for src in ("Mercer", "Radford", "Willis Towers Watson", "Payscale", "Levels.fyi"):
            assert src in prompt, f"hr_talent missing comp source: {src}"

    def test_workforce_analytics_present(self, prompt):
        for metric in (
            "Voluntary attrition",
            "Regrettable attrition",
            "Time-to-fill",
            "Offer-acceptance",
            "Engagement",
        ):
            assert metric in prompt, f"hr_talent missing metric: {metric}"

    def test_performance_frameworks_present(self, prompt):
        for fw in ("9-box grid", "OKRs", "SMART goals", "Succession planning"):
            assert fw in prompt, f"hr_talent missing framework: {fw}"

    def test_failure_modes_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt
        for fm in ("WARN Act", "progressive-discipline", "I-9", "Misclassification"):
            assert fm in prompt, f"hr_talent missing failure mode: {fm}"


class TestProcessImprovementDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("process_improvement_v3.yaml")

    def test_methodologies_present(self, prompt):
        for m in (
            "Lean",
            "TIMWOODS",
            "Six Sigma",
            "DMAIC",
            "DMADV",
            "Theory of Constraints",
            "Kaizen",
            "Kaikaku",
            "Value Stream Mapping",
            "SIPOC",
            "Ishikawa",
            "Pareto Analysis",
            "Control charts",
        ):
            assert m in prompt, f"process_improvement missing methodology: {m}"

    def test_capability_thresholds_present(self, prompt):
        for tok in ("Cpk", "OEE", "First-Pass Yield", "Rolled Throughput"):
            assert tok in prompt, f"process_improvement missing threshold: {tok}"

    def test_cpk_levels_present(self, prompt):
        for level in ("Cpk ≥ 1.33", "Cpk ≥ 1.67", "DPMO"):
            assert level in prompt, f"process_improvement missing Cpk level: {level}"

    def test_automation_readiness_present(self, prompt):
        for term in ("RPA", "IDP", "Workflow orchestration", "Automation ROI"):
            assert term in prompt, f"process_improvement missing automation: {term}"

    def test_change_management_present(self, prompt):
        for term in ("Kotter", "ADKAR", "Gemba walks", "Standard work"):
            assert term in prompt, (
                f"process_improvement missing change mgmt: {term}"
            )

    def test_failure_modes_present(self, prompt):
        assert "Failure-Mode Catalogue" in prompt
        for fm in ("non-bottleneck", "paving cowpaths", "Standard-work"):
            assert fm.lower() in prompt.lower(), (
                f"process_improvement missing failure mode: {fm}"
            )
