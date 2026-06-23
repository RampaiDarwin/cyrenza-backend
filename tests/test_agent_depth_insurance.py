"""Insurance vertical depth pass (PR-C1).

Literal-string assertions on the three marquee insurance agents'
``system_prompt`` — proves the depth additions (regulatory citations,
quantitative thresholds, failure-mode catalogue) are actually present
in the YAML rather than a plan-level intention.

Also proves the specialist reviewer ``system-reviewer-insurance`` is
wired into ``INDUSTRY_REVIEWER_AGENT_IDS`` so synthesis actually picks
it up for insurance artifacts.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

_INSURANCE_DIR = (
    Path(__file__).resolve().parent.parent
    / "cyrenza" / "agents" / "definitions" / "insurance"
)
_SYSTEM_DIR = (
    Path(__file__).resolve().parent.parent
    / "cyrenza" / "agents" / "definitions" / "_system"
)

pytestmark = pytest.mark.skipif(
    not _INSURANCE_DIR.exists(),
    reason="insurance vertical shelved in the CRE refocus (definitions/insurance removed); auto-unskips when the vertical is earned back — see docs/CYRENZA_NORTH_STAR.md",
)


def _load_prompt(filename: str) -> str:
    path = _INSURANCE_DIR / filename
    with open(path) as f:
        data = yaml.safe_load(f)
    return data["system_prompt"]


class TestClaimsReviewDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("claims_review_v3.yaml")

    def test_statutory_citations_present(self, prompt):
        for citation in (
            "NAIC Model Unfair Claims Settlement Practices Act § 4",
            "NY DFS Regulation 64",
            "CA Insurance Code § 790.03",
            "TX Insurance Code Chapter 542A",
            "FL Statutes § 627.70131",
            "MA General Laws c. 176D",
        ):
            assert citation in prompt, f"claims_review missing citation: {citation}"

    def test_bad_faith_case_law_present(self, prompt):
        for case in (
            "Gruenberg v. Aetna",
            "Comunale v. Traders",
            "Pavia v. State Farm",
            "Arnold v. National County Mutual",
        ):
            assert case in prompt, f"claims_review missing case: {case}"

    def test_reserve_methodology_components(self, prompt):
        for term in (
            "Case reserve",
            "IBNR",
            "ULAE",
            "chain-ladder",
            "Bornhuetter-Ferguson",
            "RESERVE ADEQUACY REVIEW",
        ):
            assert term in prompt, f"claims_review missing reserve term: {term}"

    def test_comparative_fault_jurisdictions_present(self, prompt):
        for scheme in (
            "Pure comparative",
            "Modified comparative",
            "Contributory",
        ):
            assert scheme in prompt, (
                f"claims_review missing comparative-fault scheme: {scheme}"
            )

    def test_iso_form_taxonomy_present(self, prompt):
        for form in ("CG 00 01", "CG 21 06", "CG 24 64"):
            assert form in prompt, f"claims_review missing ISO form: {form}"

    def test_quantitative_thresholds_present(self, prompt):
        for threshold in (
            "30-day acknowledgement",
            "40-day coverage-decision",
            "Combined Ratio",
            "catastrophic",  # severity tier
            "2x",  # reserve trigger multiplier (text may use either)
        ):
            assert threshold in prompt, (
                f"claims_review missing quantitative threshold: {threshold}"
            )


class TestUnderwritingResearchDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("underwriting_research_v3.yaml")

    def test_bühlmann_credibility_present(self, prompt):
        for term in (
            "Bühlmann",
            "credibility constant",
            "full credibility",
        ):
            assert term in prompt, f"underwriting_research missing: {term}"

    def test_reinsurance_treaty_taxonomy_present(self, prompt):
        for treaty in (
            "Quota share",
            "Excess of loss",
            "Surplus share",
            "Stop loss",
        ):
            assert treaty in prompt, f"underwriting_research missing treaty: {treaty}"

    def test_ifrs17_ldti_present(self, prompt):
        for citation in ("IFRS 17", "FASB ASU 2018-12", "LDTI", "CSM"):
            assert citation in prompt, (
                f"underwriting_research missing accounting ref: {citation}"
            )

    def test_catastrophe_vendor_neutrality(self, prompt):
        for vendor in ("RMS", "AIR"):
            assert vendor in prompt, f"underwriting_research missing cat vendor: {vendor}"
        assert "1-in-100-year" in prompt or "Expected Annual Loss" in prompt, (
            "underwriting_research missing return-period language"
        )

    def test_raroc_and_loss_ratio_benchmarks(self, prompt):
        assert "RAROC" in prompt
        for benchmark in (
            "Commercial GL",
            "Workers'",
            "Commercial Property",
            "Commercial Auto",
        ):
            assert benchmark in prompt, (
                f"underwriting_research missing loss-ratio benchmark: {benchmark}"
            )


class TestPolicyReviewDepth:
    @pytest.fixture(scope="class")
    def prompt(self) -> str:
        return _load_prompt("policy_review_v3.yaml")

    def test_iso_form_taxonomy_present(self, prompt):
        for form in ("HO-3", "CG 00 01", "CG 20 10", "CG 20 37", "CG 21 06"):
            assert form in prompt, f"policy_review missing ISO form: {form}"

    def test_post_2020_exclusions_present(self, prompt):
        for exclusion in (
            "Cyber",
            "Communicable disease",
            "War",
            "Pollution",
        ):
            assert exclusion in prompt, (
                f"policy_review missing post-2020 exclusion: {exclusion}"
            )

    def test_coverage_adequacy_benchmarks(self, prompt):
        for benchmark in (
            "Per-occurrence",
            "Aggregate limit",
            "Deductible",
            "Sublimit",
            "Coinsurance",
        ):
            assert benchmark in prompt, (
                f"policy_review missing coverage benchmark: {benchmark}"
            )

    def test_declarations_cross_check_present(self, prompt):
        assert "declarations" in prompt.lower()
        assert "Named insured" in prompt


class TestInsuranceReviewerWired:
    def test_reviewer_yaml_exists(self):
        path = _SYSTEM_DIR / "reviewer_insurance.yaml"
        assert path.exists(), "system-reviewer-insurance YAML not found"
        with open(path) as f:
            data = yaml.safe_load(f)
        assert data["agent_id"] == "system-reviewer-insurance"

    def test_reviewer_wired_into_industry_map(self):
        from cyrenza.tools.artifact_synthesis.reviewer import (
            INDUSTRY_REVIEWER_AGENT_IDS,
        )
        assert INDUSTRY_REVIEWER_AGENT_IDS.get("insurance") == (
            "system-reviewer-insurance"
        )

    def test_reviewer_has_10_point_checklist(self):
        path = _SYSTEM_DIR / "reviewer_insurance.yaml"
        with open(path) as f:
            data = yaml.safe_load(f)
        prompt = data["system_prompt"]
        # Prove the checklist goes to 10 (sanity on the structured review surface).
        for n in range(1, 11):
            assert f"{n}. **" in prompt or f"{n}. " in prompt, (
                f"reviewer_insurance checklist missing item {n}"
            )

    def test_reviewer_covers_key_insurance_concerns(self):
        path = _SYSTEM_DIR / "reviewer_insurance.yaml"
        with open(path) as f:
            data = yaml.safe_load(f)
        prompt = data["system_prompt"]
        for concern in (
            "NAIC Model",
            "bad-faith",  # case-insensitive check
            "Reserve methodology",
            "ISO form",
            "Subrogation",
        ):
            assert concern.lower() in prompt.lower(), (
                f"reviewer_insurance missing concern: {concern}"
            )
