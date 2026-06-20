"""Phase 7 Stage 0 — catalog integrity checks.

The industry YAMLs in ``cyrenza/tools/artifact_synthesis/catalog/`` are the
authoritative source for template authoring. Post the Phase 1 CRE refocus
(2026-06) the breadth verticals are archived under ``catalog/_archived/``;
the kept set is CRE + finance + residential. These tests lock in the shape
the catalog is supposed to have so drift is caught immediately.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.catalog import (
    INDUSTRIES,
    catalog_summary,
    load_catalog,
)

# Per-industry document_type counts after the Phase 1 CRE refocus (2026-06):
# the breadth verticals (legal, insurance, marketing, consulting, business)
# were archived to catalog/_archived/. Kept: CRE (core) + finance (credit-memo
# adjacency) + residential (CMA bellwether). If these change intentionally,
# update the counts here AND INDUSTRIES in
# cyrenza/tools/artifact_synthesis/catalog/__init__.py — they travel together.
EXPECTED_COUNTS = {
    "commercial_real_estate": 29,
    "finance": 54,
    "residential_real_estate": 22,
}
EXPECTED_TOTAL = sum(EXPECTED_COUNTS.values())  # 105


def test_catalog_loads_without_error():
    reg = load_catalog()
    assert len(reg) > 0


def test_catalog_has_all_kept_industries():
    summary = catalog_summary()
    for industry in INDUSTRIES:
        assert summary[industry] > 0, f"industry {industry!r} empty"


def test_catalog_industry_counts_match_plan():
    summary = catalog_summary()
    for industry, expected in EXPECTED_COUNTS.items():
        assert summary[industry] == expected, (
            f"{industry}: expected {expected} types, got {summary[industry]}. "
            f"If this is intentional update EXPECTED_COUNTS AND the Phase 7 "
            f"plan together."
        )


def test_catalog_total_matches_plan():
    summary = catalog_summary()
    assert summary["_total"] == EXPECTED_TOTAL, (
        f"catalog total {summary['_total']} != plan total {EXPECTED_TOTAL}"
    )


def test_canonical_types_present_and_existing():
    """Load-bearing CRE / finance / residential types must stay in the catalog
    with status=existing. Post-CRE-refocus the catalog ships every kept type as
    'existing'; this guards the specific types the live agents, the CRE
    workflows, and the Sea Point CMA bellwether depend on."""
    reg = load_catalog()
    canonical_ids = {
        # finance — the credit-memo adjacency (one live agent)
        "credit_memo", "credit_analysis", "investment_memo", "valuation",
        # residential — the Sea Point CMA bellwether
        "cma",
        # CRE core
        "acquisition_pipeline_summary", "argus_cash_flow_summary",
    }
    for art_id in canonical_ids:
        assert art_id in reg, f"expected canonical type {art_id!r} missing"
        assert reg[art_id].status == "existing", (
            f"{art_id} should be status=existing, got {reg[art_id].status}"
        )
    # Every kept entry must carry a valid status.
    for entry in reg.values():
        assert entry.status in {"existing", "new"}, (
            f"{entry.id}: invalid status {entry.status!r}"
        )


def test_every_entry_has_non_empty_sections():
    reg = load_catalog()
    for entry in reg.values():
        assert entry.typical_sections, f"{entry.id}: empty typical_sections"
        assert all(s.strip() for s in entry.typical_sections), (
            f"{entry.id}: blank section heading in typical_sections"
        )


def test_audience_values_are_valid():
    reg = load_catalog()
    valid = {"executive", "board", "client", "internal_peer", "regulator"}
    for entry in reg.values():
        assert entry.default_audience in valid, (
            f"{entry.id}: invalid audience {entry.default_audience!r}"
        )


def test_ids_are_kebab_snake_case():
    """artifact_type ids must be lowercase alphanumeric + underscores."""
    import re

    reg = load_catalog()
    pattern = re.compile(r"^[a-z][a-z0-9_]*$")
    for entry in reg.values():
        assert pattern.match(entry.id), (
            f"invalid artifact_type id: {entry.id!r}"
        )


# Generic fallback templates live in TEMPLATES but are intentionally NOT in
# the catalog — they exist as last-resort containers, not domain types.
GENERIC_FALLBACKS = frozenset({
    "report", "memo", "analysis", "brief", "plan", "proposal",
})


def test_catalog_entries_are_synthesizable():
    """Every exposed catalog type must have a template in the registry so it
    can actually be synthesized.

    Direction matters post-CRE-refocus: the template-spec LIBRARY is
    intentionally broader than the exposed catalog. It retains blueprints for
    the shelved breadth verticals as reversible infrastructure — and the
    document engine uses some (e.g. ``form_10k``) as fixtures — so a template
    without a catalog entry is fine. What must NOT happen is the reverse: a
    catalog type the synthesizer cannot render.
    """
    from cyrenza.tools.artifact_synthesis.templates import TEMPLATES

    reg = load_catalog()
    template_keys = {str(k) for k in TEMPLATES.keys()}
    for art_id in reg:
        assert art_id in template_keys, (
            f"catalog exposes {art_id!r} but no template exists to synthesize it"
        )
