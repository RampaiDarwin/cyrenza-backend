"""Reviewer archetype extension tests.

Post the Phase 1 CRE refocus (2026-06) the LIVE archetype reviewer YAMLs are
CRE-only (underwriting / debt / asset-management). The
``ARTIFACT_TYPE_TO_ARCHETYPE`` routing table in reviewer.py intentionally
retains the breadth-era mappings (legal / finance / insurance) as a reversible
routing library — those types still map to an archetype but, with no YAML on
disk, fall through gracefully to the generic reviewer. So the mapping-table
tests below exercise the broad routing logic, while the YAML-presence and
real-registry integration tests exercise the live CRE set.

Verifies:

  * The live CRE archetype reviewer YAMLs exist on disk with the correct
    ``agent_id``, the opus tier, and a 10-point checklist.
  * ``ARTIFACT_TYPE_TO_ARCHETYPE`` maps the expected artifact types to the
    expected archetypes (routing library; breadth retained, CRE live).
  * :func:`_resolve_archetype` returns the mapped archetype for known types,
    ``None`` for unknowns.
  * :func:`_pick_reviewer_agent_id` resolution order:
      1. archetype-specialist when mapped AND loaded
      2. vertical specialist (existing behaviour)
      3. generic fallback
  * Archetype/vertical specialist missing from registry → graceful fall-
    through (no tick for a missing archetype; ``industry_specialist_missing``
    tick only when the vertical specialist is also absent).
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from cyrenza.tools.artifact_synthesis.reviewer import (
    ARTIFACT_TYPE_TO_ARCHETYPE,
    REVIEWER_AGENT_ID,
    _pick_reviewer_agent_id,
    _resolve_archetype,
)

_SYSTEM_DIR = (
    Path(__file__).resolve().parent.parent
    / "cyrenza" / "agents" / "definitions" / "_system"
)


def _load(filename: str) -> dict:
    with open(_SYSTEM_DIR / filename) as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------------------
# YAML presence + shape (parallel to test_specialist_reviewers_wiring pattern).
# ---------------------------------------------------------------------------


# Live archetype reviewer YAMLs (CRE refocus, 2026-06): the breadth-era
# legal/finance/insurance archetype reviewers were shelved with their verticals;
# the CRE archetypes (underwriting / debt / asset-management) are what ship.
_ARCHETYPE_YAMLS = [
    ("reviewer_commercial_real_estate_underwriting.yaml",
     "system-reviewer-commercial-re-underwriting"),
    ("reviewer_commercial_real_estate_debt.yaml",
     "system-reviewer-commercial-re-debt"),
    ("reviewer_commercial_real_estate_asset_mgmt.yaml",
     "system-reviewer-commercial-re-asset-mgmt"),
]


@pytest.mark.parametrize(("filename", "expected_agent_id"), _ARCHETYPE_YAMLS)
def test_archetype_yaml_exists(filename: str, expected_agent_id: str):
    assert (_SYSTEM_DIR / filename).exists(), (
        f"Archetype reviewer YAML missing: {filename}"
    )


@pytest.mark.parametrize(("filename", "expected_agent_id"), _ARCHETYPE_YAMLS)
def test_archetype_yaml_agent_id(filename: str, expected_agent_id: str):
    assert _load(filename)["agent_id"] == expected_agent_id


@pytest.mark.parametrize(("filename", "expected_agent_id"), _ARCHETYPE_YAMLS)
def test_archetype_yaml_has_10_point_checklist(
    filename: str, expected_agent_id: str,
):
    """Every archetype reviewer must carry a numbered 10-point
    checklist so the specialist review depth is visible on read."""
    prompt = _load(filename)["system_prompt"]
    for n in range(1, 11):
        assert f"{n}. **" in prompt, (
            f"{filename} checklist missing item {n}"
        )


@pytest.mark.parametrize(("filename", "expected_agent_id"), _ARCHETYPE_YAMLS)
def test_archetype_yaml_uses_opus_tier(filename: str, expected_agent_id: str):
    """Reviewers pin the expert tier for quality; drift to a cheaper
    model would silently degrade review depth."""
    model = _load(filename)["model"]
    assert model["model_id"] == "claude-opus-4-6"
    assert model["temperature"] == 0.0


def test_archetype_yaml_count_is_three():
    """Post-CRE-refocus exactly 3 archetype reviewers ship — the CRE
    underwriting / debt / asset-management specialists. A change here means a
    vertical was earned back or shelved; surface it so the review-depth story
    stays explicit."""
    assert len(_ARCHETYPE_YAMLS) == 3


# ---------------------------------------------------------------------------
# ARTIFACT_TYPE_TO_ARCHETYPE mapping.
# ---------------------------------------------------------------------------


class TestArchetypeMapping:

    def test_legal_has_four_archetypes(self):
        legal_map = ARTIFACT_TYPE_TO_ARCHETYPE["legal"]
        assert set(legal_map.values()) == {
            "transactional", "litigation", "regulatory", "ip",
        }

    def test_finance_has_four_archetypes(self):
        finance_map = ARTIFACT_TYPE_TO_ARCHETYPE["finance"]
        assert set(finance_map.values()) == {
            "ma", "credit", "ecm-dcm", "research",
        }

    def test_cre_has_three_live_archetypes(self):
        """The live (CRE) archetypes must be present in the routing table —
        these are the ones backed by shipped reviewer YAMLs."""
        cre_map = ARTIFACT_TYPE_TO_ARCHETYPE["commercial_real_estate"]
        assert {"underwriting", "debt", "asset_mgmt"} <= set(cre_map.values())

    def test_contract_review_maps_to_transactional(self):
        assert ARTIFACT_TYPE_TO_ARCHETYPE["legal"]["contract_review"] == (
            "transactional"
        )

    def test_case_memo_maps_to_litigation(self):
        assert ARTIFACT_TYPE_TO_ARCHETYPE["legal"]["case_memo"] == (
            "litigation"
        )

    def test_dpia_maps_to_regulatory(self):
        assert ARTIFACT_TYPE_TO_ARCHETYPE["legal"]["dpia"] == "regulatory"

    def test_patent_memo_maps_to_ip(self):
        assert ARTIFACT_TYPE_TO_ARCHETYPE["legal"]["patent_memo"] == "ip"

    def test_pitch_book_maps_to_ma(self):
        assert ARTIFACT_TYPE_TO_ARCHETYPE["finance"]["pitch_book"] == "ma"

    def test_credit_memo_maps_to_credit(self):
        assert ARTIFACT_TYPE_TO_ARCHETYPE["finance"]["credit_memo"] == (
            "credit"
        )

    def test_s1_section_maps_to_ecm_dcm(self):
        assert ARTIFACT_TYPE_TO_ARCHETYPE["finance"]["s1_section"] == (
            "ecm-dcm"
        )

    def test_equity_research_maps_to_research(self):
        assert ARTIFACT_TYPE_TO_ARCHETYPE["finance"]["equity_research"] == (
            "research"
        )


class TestResolveArchetype:

    def test_none_industry_returns_none(self):
        assert _resolve_archetype(None, "contract_review") is None

    def test_none_artifact_type_returns_none(self):
        assert _resolve_archetype("legal", None) is None

    def test_truly_unknown_industry_returns_none(self):
        """An industry not present in the archetype table at all falls
        through to None (caller then falls back to vertical reviewer →
        generic reviewer per the 3-step lookup)."""
        assert _resolve_archetype("nonexistent-vertical", "coverage_opinion") is None

    def test_insurance_coverage_opinion_maps_to_p_c(self):
        """Phase 11 M11 fix: insurance archetype table now ships and
        coverage_opinion deliberately routes to the p_c (Property &
        Casualty) reviewer."""
        assert _resolve_archetype("insurance", "coverage_opinion") == "p_c"

    def test_unknown_artifact_type_for_known_industry_returns_none(self):
        assert _resolve_archetype("legal", "totally-new-type") is None

    def test_legal_transactional(self):
        assert _resolve_archetype("legal", "contract_review") == (
            "transactional"
        )

    def test_finance_research(self):
        assert _resolve_archetype("finance", "equity_research") == "research"

    def test_case_insensitive(self):
        """Industry + type lookups are case-insensitive — upstream
        inputs can be mixed case without breaking the lookup."""
        assert _resolve_archetype("LEGAL", "CONTRACT_REVIEW") == (
            "transactional"
        )


# ---------------------------------------------------------------------------
# _pick_reviewer_agent_id resolution order.
# ---------------------------------------------------------------------------


class _FakeRegistry:
    """Minimal registry double — maps agent_id → truthy marker so
    ``registry.get()`` reflects what we want for each test."""

    def __init__(self, loaded_ids: set[str]):
        self._loaded = loaded_ids

    def get(self, agent_id: str):
        return "loaded" if agent_id in self._loaded else None


class TestPickReviewerAgentId:

    def test_no_industry_returns_generic(self):
        assert _pick_reviewer_agent_id(None) == REVIEWER_AGENT_ID

    def test_empty_industry_returns_generic(self):
        assert _pick_reviewer_agent_id("") == REVIEWER_AGENT_ID

    def test_archetype_specialist_selected_when_loaded(self):
        """When the archetype specialist is loaded, it wins."""
        fake = _FakeRegistry({
            "system-reviewer-legal-transactional",
            "system-reviewer-legal",
            "system-reviewer",
        })
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=fake,
        ):
            got = _pick_reviewer_agent_id(
                "legal", artifact_type="contract_review",
            )
        assert got == "system-reviewer-legal-transactional"

    def test_vertical_fallback_when_archetype_missing(self):
        """Archetype layer is additive — a missing archetype YAML
        (during phased rollout) falls through to the vertical
        specialist without ticking the counter."""
        fake = _FakeRegistry({
            "system-reviewer-legal",  # only the vertical is loaded
            "system-reviewer",
        })
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=fake,
        ):
            got = _pick_reviewer_agent_id(
                "legal", artifact_type="contract_review",
            )
        assert got == "system-reviewer-legal"

    def test_unmapped_artifact_type_uses_vertical(self):
        """An artifact_type that doesn't map to an archetype goes
        straight to the vertical specialist."""
        fake = _FakeRegistry({
            "system-reviewer-legal",
            "system-reviewer",
        })
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=fake,
        ):
            got = _pick_reviewer_agent_id(
                "legal", artifact_type="some_unmapped_type",
            )
        assert got == "system-reviewer-legal"

    def test_no_artifact_type_uses_vertical(self):
        """Default path (existing callers without artifact_type) keeps
        the current vertical-reviewer resolution behaviour."""
        fake = _FakeRegistry({
            "system-reviewer-legal",
            "system-reviewer",
        })
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=fake,
        ):
            got = _pick_reviewer_agent_id("legal")
        assert got == "system-reviewer-legal"

    def test_vertical_missing_falls_to_generic_with_tick(self):
        """Vertical specialist missing is an existing deploy-bug
        signal — ticks the counter and returns generic."""
        fake = _FakeRegistry({"system-reviewer"})  # no vertical, no archetype
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=fake,
        ):
            with patch(
                "cyrenza.tools.artifact_synthesis.reviewer."
                "_record_reviewer_failure_class",
            ) as mock_tick:
                got = _pick_reviewer_agent_id(
                    "legal", artifact_type="contract_review",
                )
        assert got == REVIEWER_AGENT_ID
        mock_tick.assert_called_with("industry_specialist_missing")

    def test_finance_ma_archetype_selected(self):
        fake = _FakeRegistry({
            "system-reviewer-finance-ma",
            "system-reviewer-finance",
            "system-reviewer",
        })
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=fake,
        ):
            got = _pick_reviewer_agent_id(
                "finance", artifact_type="pitch_book",
            )
        assert got == "system-reviewer-finance-ma"

    def test_finance_ecm_dcm_archetype_selected(self):
        """Hyphenated archetype slug (ecm-dcm) round-trips correctly."""
        fake = _FakeRegistry({
            "system-reviewer-finance-ecm-dcm",
            "system-reviewer-finance",
        })
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=fake,
        ):
            got = _pick_reviewer_agent_id(
                "finance", artifact_type="s1_section",
            )
        assert got == "system-reviewer-finance-ecm-dcm"


# ---------------------------------------------------------------------------
# End-to-end: the real registry + real YAMLs resolve correctly.
# ---------------------------------------------------------------------------


class TestArchetypeRegistryIntegration:
    """Load the real agent registry and verify archetype resolution
    works end-to-end with the 8 shipped YAMLs."""

    def _real_registry(self):
        from pathlib import Path

        from cyrenza.agents.registry import AgentRegistry

        repo_root = Path(__file__).resolve().parent.parent
        definitions_dir = repo_root / "cyrenza" / "agents" / "definitions"
        registry = AgentRegistry(str(definitions_dir))
        registry.load()
        return registry

    def test_kept_archetype_yamls_load_in_registry(self):
        registry = self._real_registry()
        for _filename, agent_id in _ARCHETYPE_YAMLS:
            assert registry.get(agent_id) is not None, (
                f"Registry failed to load {agent_id}"
            )

    def test_cre_investment_memo_resolves_to_underwriting(self):
        registry = self._real_registry()
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=registry,
        ):
            got = _pick_reviewer_agent_id(
                "commercial_real_estate", artifact_type="cre_investment_memo",
            )
        assert got == "system-reviewer-commercial-re-underwriting"

    def test_cre_debt_placement_resolves_to_debt(self):
        registry = self._real_registry()
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=registry,
        ):
            got = _pick_reviewer_agent_id(
                "commercial_real_estate", artifact_type="cre_debt_placement",
            )
        assert got == "system-reviewer-commercial-re-debt"

    def test_cre_asset_business_plan_resolves_to_asset_mgmt(self):
        registry = self._real_registry()
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=registry,
        ):
            got = _pick_reviewer_agent_id(
                "commercial_real_estate", artifact_type="asset_business_plan",
            )
        assert got == "system-reviewer-commercial-re-asset-mgmt"
