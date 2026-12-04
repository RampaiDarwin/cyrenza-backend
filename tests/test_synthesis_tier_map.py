"""R3 — per-type synthesis tier resolver tests.

Mirrors the R2 reviewer tests. The resolver is the predictable layer
behind R3 that decides which tier synthesizes each artifact type.
High-stakes types keep ``expert``, everything else defaults to
``advanced``, unknown types are safe (``advanced``), and ops can
retune via JSON override without a deploy.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from cyrenza.tools.artifact_synthesis.synthesis_tier_map import (
    DEFAULT_SYNTHESIS_TIER,
    SYNTHESIS_TIER_BY_TYPE,
    resolve_synthesis_tier,
)


def test_default_tier_is_advanced():
    """The unpinned default must be ``advanced``. If this flips to
    ``expert`` R3 has been defeated silently."""
    assert DEFAULT_SYNTHESIS_TIER == "advanced"


def test_pinned_high_stakes_types_stay_expert():
    """Same pin list as R2 — high-stakes types keep Opus for
    synthesis too. Drift between the two maps is a warning sign."""
    for t in (
        "cre_valuation",
        "due_diligence",
        "credit_memo",
        "cre_investment_memo",
        "credit_analysis",
        "underwriting_memo",
        "valuation",
        "lease_abstract",
    ):
        assert SYNTHESIS_TIER_BY_TYPE.get(t) == "expert"
        assert resolve_synthesis_tier(t) == "expert"


def test_low_stakes_types_default_to_advanced():
    """Memos, summaries, and anything not pinned get Sonnet."""
    for t in ("memo", "summary", "report", "note", "brief"):
        assert resolve_synthesis_tier(t) == "advanced"


def test_unknown_type_defaults_to_advanced():
    """Unknown type → safe floor (``advanced``), NOT ``expert``."""
    assert resolve_synthesis_tier("weird-new-type") == "advanced"


def test_empty_and_none_fallback_to_default():
    """Empty and None must return the default without raising."""
    assert resolve_synthesis_tier("") == "advanced"
    assert resolve_synthesis_tier(None) == "advanced"


def test_json_override_wins_over_compiled_map():
    """Ops retuning via JSON override replaces compiled defaults."""
    fake = MagicMock()
    fake.synthesis_tier_map = '{"cre_valuation": "advanced", "memo": "expert"}'
    with patch("cyrenza.config.get_settings", return_value=fake):
        assert resolve_synthesis_tier("cre_valuation") == "advanced"
        assert resolve_synthesis_tier("memo") == "expert"


def test_malformed_override_falls_back_to_compiled_map():
    """Typos in the JSON override must not break resolution."""
    fake = MagicMock()
    fake.synthesis_tier_map = "{broken json"
    with patch("cyrenza.config.get_settings", return_value=fake):
        assert resolve_synthesis_tier("cre_valuation") == "expert"
        assert resolve_synthesis_tier("memo") == "advanced"


def test_empty_override_uses_compiled_map():
    """Empty-string setting = 'no override'."""
    fake = MagicMock()
    fake.synthesis_tier_map = ""
    with patch("cyrenza.config.get_settings", return_value=fake):
        assert resolve_synthesis_tier("cre_valuation") == "expert"
        assert resolve_synthesis_tier("memo") == "advanced"


def test_pin_list_matches_reviewer_map_for_symmetry():
    """R2 and R3 pin lists should match exactly. Drift is a warning
    that somebody cost-tuned one side without thinking about the
    other. If there's a real reason for them to differ, delete this
    test explicitly."""
    from cyrenza.tools.artifact_synthesis.reviewer_tier_map import (
        REVIEWER_TIER_BY_TYPE,
    )
    assert SYNTHESIS_TIER_BY_TYPE == REVIEWER_TIER_BY_TYPE, (
        "R2 reviewer and R3 synthesis tier maps have drifted. "
        "High-stakes types that need expert REVIEW typically also "
        "need expert SYNTHESIS."
    )
