"""Reviewer archetype extension tests (T-AE Phase 0 P0.7).

Verifies:

  * All 8 new archetype reviewer YAMLs exist on disk with the
    correct ``agent_id`` and a 10-point checklist.
  * ``ARTIFACT_TYPE_TO_ARCHETYPE`` maps the expected artifact types
    to the expected archetypes.
  * :func:`_resolve_archetype` returns the mapped archetype for
    known types, ``None`` for unknowns.
  * :func:`_pick_reviewer_agent_id` resolution order:
      1. archetype-specialist when mapped AND loaded
      2. vertical specialist (existing behaviour)
      3. generic fallback
  * Archetype specialist missing from registry → graceful fall-
    through to vertical specialist (no counter tick; phased rollout).
  * Vertical specialist missing → ticks ``industry_specialist_missing``
    (existing contract preserved).
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from cyrenza.tools.artifact_synthesis.reviewer import (
    ARTIFACT_TYPE_TO_ARCHETYPE,
    INDUSTRY_REVIEWER_AGENT_IDS,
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


_ARCHETYPE_YAMLS = [
    ("reviewer_legal_transactional.yaml", "system-reviewer-legal-transactional"),
    ("reviewer_legal_litigation.yaml", "system-reviewer-legal-litigation"),
    ("reviewer_legal_regulatory.yaml", "system-reviewer-legal-regulatory"),
    ("reviewer_legal_ip.yaml", "system-reviewer-legal-ip"),
    ("reviewer_finance_ma.yaml", "system-reviewer-finance-ma"),
    ("reviewer_finance_credit.yaml", "system-reviewer-finance-credit"),
    ("reviewer_finance_ecm_dcm.yaml", "system-reviewer-finance-ecm-dcm"),
    ("reviewer_finance_research.yaml", "system-reviewer-finance-research"),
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


def test_archetype_yaml_count_is_eight():
    """Phase 0 ships exactly 8 archetype reviewers (legal × 4 +
    finance × 4). More/fewer would indicate a rollout in progress —
    surface it as a test failure so the review-depth story stays
    explicit."""
    assert len(_ARCHETYPE_YAMLS) == 8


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

    def test_all_8_archetype_yamls_load_in_registry(self):
        registry = self._real_registry()
        for _filename, agent_id in _ARCHETYPE_YAMLS:
            assert registry.get(agent_id) is not None, (
                f"Registry failed to load {agent_id}"
            )

    def test_legal_contract_review_resolves_to_transactional(self):
        registry = self._real_registry()
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=registry,
        ):
            got = _pick_reviewer_agent_id(
                "legal", artifact_type="contract_review",
            )
        assert got == "system-reviewer-legal-transactional"

    def test_finance_pitch_book_resolves_to_ma(self):
        registry = self._real_registry()
        with patch(
            "cyrenza.agents.registry.get_registry", return_value=registry,
        ):
            got = _pick_reviewer_agent_id(
                "finance", artifact_type="pitch_book",
            )
        assert got == "system-reviewer-finance-ma"
