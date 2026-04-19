"""Phase 7 Stage 0 — catalog integrity checks.

The 8 industry YAMLs in ``cyrenza/tools/artifact_synthesis/catalog/`` are
the authoritative source for Stage 2 template authoring. These tests
lock in the shape the catalog is supposed to have so drift is caught
immediately.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.catalog import (
    INDUSTRIES,
    catalog_summary,
    load_catalog,
)


# Target counts per industry from the Phase 7 plan. Any change to these
# numbers also requires a plan update — the plan and catalog travel
# together.
EXPECTED_COUNTS = {
    "legal": 16,
    "finance": 17,
    "insurance": 12,
    "commercial_real_estate": 13,
    "residential_real_estate": 9,
    "consulting": 14,
    "marketing": 13,
    "business": 15,
}
EXPECTED_TOTAL = sum(EXPECTED_COUNTS.values())  # 109


def test_catalog_loads_without_error():
    reg = load_catalog()
    assert len(reg) > 0


def test_catalog_has_all_eight_industries():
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


def test_existing_templates_marked_correctly():
    """The 11 types flagged '(★)' in the plan must have status=existing."""
    reg = load_catalog()
    existing_ids = {
        "contract_review", "case_memo",         # legal
        "investment_memo", "due_diligence", "credit_analysis", "valuation",
        "policy_analysis",                       # insurance
        "cma",                                   # residential_real_estate
        "strategic_recommendation",              # consulting
        "positioning_doc",                       # marketing (legacy id)
        "operational_review",                    # business
    }
    for art_id in existing_ids:
        assert art_id in reg, f"expected existing type {art_id!r} missing"
        assert reg[art_id].status == "existing", (
            f"{art_id} should be status=existing, got {reg[art_id].status}"
        )
    # All other entries should be status=new.
    for entry in reg.values():
        if entry.id in existing_ids:
            continue
        assert entry.status == "new", (
            f"{entry.id}: should be status=new, got {entry.status}"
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
# the catalog — they exist as last-resort containers, not domain types. Per
# the Phase 7 plan: "Plus the 6 generic types stay as last-resort fallbacks."
GENERIC_FALLBACKS = frozenset({
    "report", "memo", "analysis", "brief", "plan", "proposal",
})


def test_existing_domain_templates_have_catalog_entry():
    """Every domain-specific TEMPLATES key must appear in the catalog.
    Generic fallbacks are exempt."""
    from cyrenza.tools.artifact_synthesis.templates import TEMPLATES

    reg = load_catalog()
    for art_type in TEMPLATES.keys():
        key = str(art_type)
        if key in GENERIC_FALLBACKS:
            continue
        assert key in reg, (
            f"template registry contains domain type {key!r} but catalog "
            f"does not. Every non-generic template must have a catalog entry."
        )
