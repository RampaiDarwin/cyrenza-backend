"""Phase 7 Stage 7 — `create_artifact` tool schema enum is auto-derived.

Pre-Stage-7 the tool's ``artifact_type`` enum was a hand-maintained list
of 17 entries that the LLM saw — types the registry knew about beyond
that were invisible to the model and would never be picked. Stage 7
swaps the hard-coded list for ``all_artifact_types()`` so adding a new
template_specs/*.yaml is the only step needed for the LLM to learn
about the new type.

Tests are CI-safe; no LLM calls.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.templates import (
    TEMPLATES,
    all_artifact_types,
)
from cyrenza.tools.create_artifact import (
    CreateArtifactTool,
    _artifact_type_enum,
)


def _enum() -> list[str]:
    return CreateArtifactTool().parameters["properties"]["artifact_type"]["enum"]


def test_enum_size_matches_template_registry():
    """Every registered template must appear in the tool schema enum."""
    assert len(_enum()) == len(TEMPLATES) == len(all_artifact_types()), (
        f"enum drift: schema={len(_enum())}, registry={len(TEMPLATES)}, "
        f"helper={len(all_artifact_types())}"
    )


def test_enum_contains_all_generic_fallbacks():
    enum = set(_enum())
    for t in ("report", "memo", "analysis", "brief", "plan", "proposal"):
        assert t in enum, f"generic fallback {t!r} missing from enum"


def test_enum_contains_a_sample_of_cre_domain_templates():
    """Spot-check that the CRE catalog made it into the LLM's vocabulary."""
    enum = set(_enum())
    expected_samples = {
        "cre_investment_memo", "lease_abstract", "credit_memo",
        "underwriting_memo", "rent_roll_analysis", "rfp_response",
        "estoppel_certificate_review", "zoning_and_entitlements_memo",
        "corpus_analysis", "cre_valuation",
    }
    missing = expected_samples - enum
    assert not missing, f"{len(missing)} CRE types missing from enum: {missing}"


def test_enum_is_sorted():
    """Sorted enum gives a deterministic, diff-friendly schema. The
    LLM doesn't care about order; humans reading the schema do."""
    enum = _enum()
    assert enum == sorted(enum), "enum should be sorted alphabetically"


def test_enum_has_no_duplicates():
    enum = _enum()
    assert len(enum) == len(set(enum)), (
        f"enum has duplicates: "
        f"{[x for x in enum if enum.count(x) > 1][:5]}"
    )


def test_helper_returns_list():
    """``_artifact_type_enum()`` is the helper used in the parameters
    property — it must always return a list (not iterator) so the
    JSON schema serialises cleanly."""
    out = _artifact_type_enum()
    assert isinstance(out, list)
    assert all(isinstance(t, str) for t in out)
    assert len(out) >= 47


def test_description_calls_out_auto_generation():
    """The schema description must mention the auto-generation path so
    future maintainers know not to hand-edit the enum."""
    desc = (
        CreateArtifactTool().parameters["properties"]
        ["artifact_type"]["description"]
    )
    assert "auto-generated" in desc.lower()
    assert "template_specs" in desc


def test_description_includes_audience_picking_heuristic():
    """The Stage 7 plan calls for inline guidance on typical-audience
    picks per type so the model can choose audience without explicit
    user direction."""
    desc = (
        CreateArtifactTool().parameters["properties"]
        ["artifact_type"]["description"]
    )
    # Heuristic-style mention of (type → audience) mappings.
    assert "audience picking" in desc.lower() or "audience" in desc.lower()
    # Spot-check: cre_investment_memo → board, due_diligence → executive
    assert "cre_investment_memo" in desc and "board" in desc
    assert "due_diligence" in desc and "executive" in desc
