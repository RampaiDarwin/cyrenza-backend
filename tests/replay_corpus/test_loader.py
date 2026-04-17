"""Smoke tests for the replay-corpus loader itself.

These run in the default unit suite (unmarked) so broken fixtures
are caught before any replay-specific CI job even starts.
"""

from __future__ import annotations

import pytest

# Force full model registration before any fixture runs — same
# rationale as the other Phase B test files.
import cyrenza.models  # noqa: F401

from .assertions import TOOL_CATEGORIES
from .loader import load_all_fixtures, load_smoke_fixtures


def test_all_fixtures_load():
    fixtures = load_all_fixtures()
    assert len(fixtures) >= 15, (
        f"Expected at least 15 fixtures, got {len(fixtures)}. "
        "See tests/replay_corpus/FIXTURES.md for how to add more."
    )


def test_fixture_ids_are_unique():
    ids = [f.id for f in load_all_fixtures()]
    assert len(ids) == len(set(ids)), "Duplicate fixture ids"


def test_every_industry_represented():
    """At least one fixture per industry so the corpus exercises all
    eight Cyrenza verticals."""
    fixtures = load_all_fixtures()
    industries = {f.industry for f in fixtures}
    expected = {
        "legal", "finance", "insurance", "commercial_real_estate",
        "residential_real_estate", "consulting", "marketing", "business",
    }
    missing = expected - industries
    assert not missing, f"No fixture covers: {sorted(missing)}"


def test_smoke_subset_is_reasonable():
    """Smoke subset should be small (under 10) and diverse (multiple
    industries). Too many smoke fixtures slow down every PR."""
    smoke = load_smoke_fixtures()
    assert 3 <= len(smoke) <= 10, (
        f"Smoke subset has {len(smoke)} fixtures — keep it between 3-10 "
        "so PR CI stays fast. See FIXTURES.md for criteria."
    )
    smoke_industries = {f.industry for f in smoke}
    assert len(smoke_industries) >= 3, (
        "Smoke fixtures should cover at least 3 distinct industries"
    )


def test_fixtures_use_valid_tool_categories():
    """Every ``required_tool_categories`` entry in every fixture must
    be a known category — catches typos at collection time."""
    valid = set(TOOL_CATEGORIES.keys())
    for f in load_all_fixtures():
        for cat in f.expected.required_tool_categories:
            assert cat in valid, (
                f"[{f.id}] unknown tool category '{cat}' — "
                f"valid: {sorted(valid)}"
            )


def test_fixture_input_is_substantive():
    """Every fixture has enough input text to exercise the router
    meaningfully. Catches accidental truncation."""
    for f in load_all_fixtures():
        assert len(f.input_text) >= 50, (
            f"[{f.id}] input shorter than 50 chars — see FIXTURES.md"
        )


def test_fixture_industry_matches_expected():
    """If a fixture declares ``expected.routed_industry``, it should
    match the fixture's own ``industry`` field. Otherwise the fixture
    is self-contradicting."""
    for f in load_all_fixtures():
        if f.expected.routed_industry is not None:
            assert f.expected.routed_industry == f.industry, (
                f"[{f.id}] industry={f.industry} but "
                f"expected.routed_industry={f.expected.routed_industry}"
            )


@pytest.mark.parametrize("fixture", load_all_fixtures(), ids=lambda f: f.id)
def test_all_fixtures_well_formed(fixture):
    """Sanity: every fixture has id, industry, input_text, and a valid
    expected block. Parameterized so a specific fixture failure is
    obvious in the PR check output."""
    assert fixture.id
    assert fixture.industry
    assert fixture.input_text
    assert fixture.expected is not None
