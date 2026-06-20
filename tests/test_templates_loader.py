"""Phase 7 Stage 1 — YAML-driven template registry invariants.

Stage 1 moves templates from inline Python tuples to per-type YAML files
under ``cyrenza/tools/artifact_synthesis/template_specs/``. These tests
lock the registry shape, backward-compat surface, and prompt wiring.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cyrenza.tools.artifact_synthesis.spec import ArtifactType
from cyrenza.tools.artifact_synthesis.templates import (
    TEMPLATES,
    SectionSpec,
    all_artifact_types,
    required_headings,
    resolve_template,
    template_min_words,
    type_guidance,
)

_SPECS_DIR = (
    Path(__file__).parent.parent
    / "cyrenza" / "tools" / "artifact_synthesis" / "template_specs"
)


# ---------------------------------------------------------------------------
# Registry invariants
# ---------------------------------------------------------------------------


def test_registry_retains_all_seventeen_original_types():
    """Stage 2 added 98 new templates on top of the 17 Stage 1 baseline.
    The original 17 must still be present as a subset."""
    original = {
        # Generic fallbacks
        "report", "memo", "analysis", "brief", "plan", "proposal",
        # Domain-specific (pre-Stage-2)
        "investment_memo", "due_diligence", "credit_analysis",
        "contract_review", "case_memo", "cma", "strategic_recommendation",
        "positioning_doc", "policy_analysis", "valuation", "operational_review",
    }
    missing = original - set(TEMPLATES.keys())
    assert not missing, f"original templates dropped: {missing}"


def test_library_covers_catalog_and_fallbacks():
    """The template library must contain every exposed catalog type plus the 6
    generic fallbacks. Post-CRE-refocus (2026-06) the library is intentionally
    a SUPERSET — it retains blueprints for shelved verticals as reversible
    infrastructure and document-engine fixtures (e.g. form_10k) — so coverage,
    not equality, is the invariant."""
    from cyrenza.tools.artifact_synthesis.catalog import load_catalog

    catalog = load_catalog()
    fallbacks = {"report", "memo", "analysis", "brief", "plan", "proposal"}
    required = set(catalog) | fallbacks
    missing = required - set(TEMPLATES.keys())
    assert not missing, f"library missing required templates: {sorted(missing)}"
    assert len(TEMPLATES) >= len(required), (
        f"library ({len(TEMPLATES)}) must cover catalog+fallbacks ({len(required)})"
    )


def test_every_catalog_entry_has_a_template():
    """Stage 2 invariant: every catalog id must resolve to a template."""
    from cyrenza.tools.artifact_synthesis.catalog import load_catalog

    catalog = load_catalog()
    missing = [cat_id for cat_id in catalog if cat_id not in TEMPLATES]
    assert not missing, (
        f"{len(missing)} catalog entries have no template YAML: "
        f"{missing[:10]}"
    )


def test_library_may_exceed_catalog_by_design():
    """Inverse of the renderability check: the library is ALLOWED to hold
    templates with no catalog entry. Post-CRE-refocus (2026-06) those are the
    shelved breadth-vertical blueprints + document-engine fixtures (form_10k
    etc.), retained as reversible infrastructure. The renderability guarantee —
    every EXPOSED catalog type has a template — is enforced by
    test_every_catalog_entry_has_a_template above; this test documents and locks
    the complementary fact that the library is a deliberate superset."""
    from cyrenza.tools.artifact_synthesis.catalog import load_catalog

    GENERIC_FALLBACKS = {"report", "memo", "analysis", "brief", "plan", "proposal"}
    catalog = load_catalog()
    library_only = [
        t for t in TEMPLATES
        if t not in GENERIC_FALLBACKS and t not in catalog
    ]
    assert library_only, (
        "expected shelved-vertical blueprints to remain in the library as "
        "reversible infrastructure, but found none — if the library was "
        "intentionally pared to the catalog, remove this test + the model note"
    )


def test_every_yaml_loads_as_a_template():
    yaml_ids = {p.stem for p in _SPECS_DIR.glob("*.yaml")}
    assert yaml_ids == set(TEMPLATES.keys()), (
        "YAML filenames must match registry keys one-to-one"
    )


def test_all_artifact_types_helper_returns_sorted_ids():
    ids = all_artifact_types()
    assert ids == sorted(ids)
    assert set(ids) == set(TEMPLATES.keys())


# ---------------------------------------------------------------------------
# Backward-compat surface (pre-Stage-1 callers must keep working)
# ---------------------------------------------------------------------------


def test_section_spec_dataclass_is_frozen():
    s = SectionSpec(heading="H", min_words=100)
    with pytest.raises(Exception):
        s.heading = "changed"  # type: ignore[misc]


def test_resolve_template_returns_tuple_of_section_specs():
    tpl = resolve_template("investment_memo")
    assert isinstance(tpl, tuple)
    assert all(isinstance(s, SectionSpec) for s in tpl)
    assert len(tpl) == 9  # matches the migrated _INVESTMENT_MEMO shape


def test_resolve_template_unknown_falls_back_to_report():
    assert resolve_template("nonexistent_xyz") == TEMPLATES["report"]


def test_required_headings_excludes_optional_sections():
    # memo has Open Questions (False) and References (False) as optional.
    req = set(required_headings("memo"))
    assert "Summary" in req
    assert "Open Questions" not in req
    assert "References" not in req


def test_template_min_words_sums_required_only():
    # memo required: Summary 120 + Background 180 + Analysis 600 + Recommendation 200 = 1100
    assert template_min_words("memo") == 1100


def test_artifact_type_constants_resolve():
    for t in ArtifactType.all():
        assert t in TEMPLATES, f"ArtifactType constant {t!r} missing from registry"


# ---------------------------------------------------------------------------
# Per-type guidance round-trips from YAML
# ---------------------------------------------------------------------------


def test_type_guidance_populated_for_every_domain_template():
    """11 domain-specific templates all carry non-empty guidance."""
    domain_types = {
        "investment_memo", "due_diligence", "credit_analysis",
        "contract_review", "case_memo", "cma", "strategic_recommendation",
        "positioning_doc", "policy_analysis", "valuation", "operational_review",
    }
    for t in domain_types:
        g = type_guidance(t)
        assert g, f"{t!r} should carry per-type guidance"
        assert len(g) > 40, f"{t!r} guidance suspiciously short: {g!r}"


def test_type_guidance_empty_for_generic_fallbacks():
    for t in ("report", "memo", "analysis", "brief", "plan", "proposal"):
        assert type_guidance(t) == "", (
            f"generic fallback {t!r} should have empty guidance"
        )


def test_type_guidance_unknown_returns_empty_string():
    assert type_guidance("nonexistent_xyz") == ""


def test_prompts_type_guidance_backcompat_shim():
    """The old TYPE_GUIDANCE dict surface still works for any external
    caller that imported it pre-Stage-1."""
    from cyrenza.tools.artifact_synthesis.prompts import TYPE_GUIDANCE

    assert "investment_memo" in TYPE_GUIDANCE
    assert TYPE_GUIDANCE["investment_memo"]  # non-empty
    assert TYPE_GUIDANCE.get("investment_memo") == type_guidance("investment_memo")
    assert TYPE_GUIDANCE.get("nonexistent_xyz") == ""


# ---------------------------------------------------------------------------
# No section regressions vs pre-Stage-1
# ---------------------------------------------------------------------------


# These counts are locked against the original hand-written tuples. If the
# counts change, the corresponding YAML was edited — update intentionally.
EXPECTED_SECTION_COUNTS = {
    "report": 8,
    "memo": 6,
    "analysis": 7,
    "brief": 5,
    "plan": 8,
    "proposal": 8,
    "investment_memo": 9,
    "due_diligence": 10,
    "credit_analysis": 9,
    "contract_review": 9,
    "case_memo": 7,
    "cma": 8,
    "strategic_recommendation": 9,
    "positioning_doc": 9,
    "policy_analysis": 7,
    "valuation": 9,
    "operational_review": 8,
}


@pytest.mark.parametrize("art_type,expected", list(EXPECTED_SECTION_COUNTS.items()))
def test_section_count_locked(art_type: str, expected: int):
    assert len(TEMPLATES[art_type]) == expected, (
        f"{art_type}: section count drift vs pre-Stage-1 baseline"
    )
