"""Phase 7 Stage 5 — workload expansion structural tests.

The nightly benchmark (``tests/test_artifact_e2e_workload.py``) is gated
behind ``CYRENZA_RUN_WORKLOAD_TESTS`` and requires live LLM keys to
execute. These are the CI-safe companions: structural invariants on the
WORKLOAD fixture that hold without making any LLM calls.
"""

from __future__ import annotations

from tests.fixtures.workload_prompts import WORKLOAD, workload_by_industry


def test_workload_has_48_cells():
    assert len(WORKLOAD) == 48, (
        f"Phase 7 Stage 5 target is 48 cells; got {len(WORKLOAD)}"
    )


def test_every_industry_has_at_least_five_cells():
    """Each industry must appear in the benchmark. Minimum 5 (the original
    9-cell layout left some industries at 1-2; Stage 5 rebalances)."""
    groups = workload_by_industry()
    # All 8 industries represented plus we expect no zero-cell industries.
    required_industries = {
        "legal", "finance", "insurance", "commercial_real_estate",
        "residential_real_estate", "consulting", "marketing", "business",
    }
    missing = required_industries - set(groups.keys())
    assert not missing, f"missing industries in workload: {missing}"
    under = {ind: len(cs) for ind, cs in groups.items() if len(cs) < 5}
    assert not under, f"industries under 5 cells: {under}"


def test_total_count_matches_sum_of_industries():
    groups = workload_by_industry()
    assert sum(len(cs) for cs in groups.values()) == len(WORKLOAD)


def test_every_cell_declares_required_fields():
    required = {"title", "format", "artifact_type", "audience", "domain",
                "narrative", "findings"}
    for i, cell in enumerate(WORKLOAD):
        missing = required - set(cell.keys())
        assert not missing, (
            f"cell[{i}] ({cell.get('artifact_type', '?')}) missing: {missing}"
        )


def test_every_artifact_type_resolves_to_a_template():
    """Can't benchmark a type that doesn't exist in the registry."""
    from cyrenza.tools.artifact_synthesis.templates import TEMPLATES
    missing = [
        c["artifact_type"] for c in WORKLOAD
        if c["artifact_type"] not in TEMPLATES
    ]
    assert not missing, (
        f"{len(missing)} workload cells reference unregistered templates: "
        f"{sorted(set(missing))}"
    )


def test_no_duplicate_artifact_audience_pairs():
    """Stratification: each (artifact_type, audience) pair appears at
    most once so we're actually measuring breadth, not repeating the
    same cell."""
    from collections import Counter
    pairs = Counter(
        (c["artifact_type"], c["audience"]) for c in WORKLOAD
    )
    dups = {k: v for k, v in pairs.items() if v > 1}
    assert not dups, f"duplicate (type, audience) pairs: {dups}"


def test_every_cell_has_audience_in_valid_set():
    from cyrenza.tools.artifact_synthesis.spec import Audience
    valid = set(Audience.all())
    for cell in WORKLOAD:
        assert cell["audience"] in valid, (
            f"{cell['artifact_type']} has invalid audience {cell['audience']!r}"
        )


def test_findings_are_non_empty_dicts():
    for cell in WORKLOAD:
        f = cell.get("findings")
        assert isinstance(f, dict) and f, (
            f"{cell['artifact_type']} has empty or invalid findings"
        )
