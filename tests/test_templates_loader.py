"""Phase 7 Stage 1 — YAML-driven template registry invariants.

Stage 1 moves templates from inline Python tuples to per-type YAML files
under ``cyrenza/tools/artifact_synthesis/template_specs/``. These tests
lock the registry shape, backward-compat surface, and prompt wiring.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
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


def test_registry_retains_cre_baseline_types():
    """The template registry keeps CRE-facing named types plus fallbacks."""
    original = {
        # Generic fallbacks
        "report", "memo", "analysis", "brief", "plan", "proposal",
        # CRE-specific named types
        "cre_investment_memo", "due_diligence", "credit_analysis",
        "credit_memo", "cre_valuation", "valuation", "lease_abstract",
        "underwriting_memo", "rfp_response", "estoppel_certificate_review",
        "corpus_analysis",
    }
    missing = original - set(TEMPLATES.keys())
    assert not missing, f"original templates dropped: {missing}"


def test_library_covers_catalog_and_fallbacks():
    """The template library must contain every exposed catalog type plus the 6
    generic fallbacks."""
    from cyrenza.tools.artifact_synthesis.catalog import load_catalog

    catalog = load_catalog()
    fallbacks = {"report", "memo", "analysis", "brief", "plan", "proposal"}
    required = set(catalog) | fallbacks
    missing = required - set(TEMPLATES.keys())
    assert not missing, f"library missing required templates: {sorted(missing)}"
    assert set(TEMPLATES) >= required


def test_every_catalog_entry_has_a_template():
    """Stage 2 invariant: every catalog id must resolve to a template."""
    from cyrenza.tools.artifact_synthesis.catalog import load_catalog

    catalog = load_catalog()
    missing = [cat_id for cat_id in catalog if cat_id not in TEMPLATES]
    assert not missing, (
        f"{len(missing)} catalog entries have no template YAML: "
        f"{missing[:10]}"
    )


def test_library_has_no_non_cre_vertical_templates():
    """Pure CRE reset removed shelved vertical blueprints."""
    from cyrenza.tools.artifact_synthesis.templates import doc_meta

    generic_fallbacks = {"report", "memo", "analysis", "brief", "plan", "proposal"}
    offenders = []
    for artifact_type in TEMPLATES:
        if artifact_type in generic_fallbacks:
            continue
        meta = doc_meta(artifact_type)
        if meta is None or meta.vertical != "commercial_real_estate":
            offenders.append((artifact_type, None if meta is None else meta.vertical))
    assert not offenders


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
    with pytest.raises(FrozenInstanceError):
        s.heading = "changed"  # type: ignore[misc]


def test_resolve_template_returns_tuple_of_section_specs():
    tpl = resolve_template("cre_investment_memo")
    assert isinstance(tpl, tuple)
    assert all(isinstance(s, SectionSpec) for s in tpl)
    assert len(tpl) == 10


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
    """CRE domain-specific templates all carry non-empty guidance."""
    domain_types = {
        "cre_investment_memo", "due_diligence", "credit_analysis",
        "credit_memo", "cre_valuation", "lease_abstract", "underwriting_memo",
        "rfp_response", "estoppel_certificate_review", "corpus_analysis",
        "valuation",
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

    assert "cre_investment_memo" in TYPE_GUIDANCE
    assert TYPE_GUIDANCE["cre_investment_memo"]  # non-empty
    assert TYPE_GUIDANCE.get("cre_investment_memo") == type_guidance("cre_investment_memo")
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
    "cre_investment_memo": 10,
    "due_diligence": 10,
    "credit_analysis": 9,
    "credit_memo": 10,
    "cre_valuation": 9,
    "valuation": 9,
    "lease_abstract": 8,
    "underwriting_memo": 9,
    "rfp_response": 7,
    "estoppel_certificate_review": 7,
    "corpus_analysis": 7,
}


@pytest.mark.parametrize("art_type,expected", list(EXPECTED_SECTION_COUNTS.items()))
def test_section_count_locked(art_type: str, expected: int):
    assert len(TEMPLATES[art_type]) == expected, (
        f"{art_type}: section count drift vs pre-Stage-1 baseline"
    )
