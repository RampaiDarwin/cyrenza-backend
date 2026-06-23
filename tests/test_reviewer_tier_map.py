"""R2 — per-type reviewer tier resolver tests.

The resolver is the small predictable layer behind R2 that decides
which tier runs against each artifact type. These tests lock the
contract: high-stakes types keep ``expert``, everything else
defaults to ``advanced``, unknown types are safe (``advanced``), and
ops can retune via JSON override without a deploy.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from cyrenza.tools.artifact_synthesis.reviewer_tier_map import (
    DEFAULT_REVIEWER_TIER,
    REVIEWER_TIER_BY_TYPE,
    resolve_reviewer_tier,
)


def test_default_tier_is_advanced():
    """The unpinned default must be ``advanced`` — the safe floor that
    gives R2 its savings. If this flips to ``expert`` R2 has been
    defeated silently."""
    assert DEFAULT_REVIEWER_TIER == "advanced"


def test_pinned_high_stakes_types_stay_expert():
    """These seven types MUST remain at ``expert``. A CMA, a contract,
    and a legal memo carry real downside risk; the reviewer subtlety
    cost is worth it."""
    for t in (
        "cma",
        "contract",
        "contract_review",
        "investment_memo",
        "due_diligence",
        "financial_analysis",
        "legal_memo",
    ):
        assert REVIEWER_TIER_BY_TYPE.get(t) == "expert", (
            f"artifact type {t!r} must be pinned to expert"
        )
        assert resolve_reviewer_tier(t) == "expert"


def test_low_stakes_types_default_to_advanced():
    """Memos, summaries, and anything not in the pin list get the
    cheaper tier."""
    for t in ("memo", "summary", "report", "note", "brief"):
        assert resolve_reviewer_tier(t) == "advanced"


def test_unknown_type_defaults_to_advanced():
    """A type that nobody pinned — and which has no override — falls
    to the default floor, NOT to ``expert``. Defaulting to expert
    would re-introduce the pre-R2 bill silently."""
    assert resolve_reviewer_tier("some-unknown-artifact-type") == "advanced"


def test_empty_and_none_artifact_type_fallback_to_default():
    """Empty string and None must return the default without
    raising."""
    assert resolve_reviewer_tier("") == "advanced"
    assert resolve_reviewer_tier(None) == "advanced"


def test_json_override_wins_over_compiled_map():
    """Ops can retune a regressing type without a deploy by setting
    ``reviewer_tier_map`` to JSON. The override beats the pinned
    default."""
    fake = MagicMock()
    fake.reviewer_tier_map = '{"cma": "advanced", "memo": "expert"}'
    with patch("cyrenza.config.get_settings", return_value=fake):
        # Override demotes the pinned type.
        assert resolve_reviewer_tier("cma") == "advanced"
        # Override promotes a previously-default type.
        assert resolve_reviewer_tier("memo") == "expert"


def test_malformed_override_falls_back_to_compiled_map():
    """Ops typos in the override JSON must NOT break resolution — we
    must still return the compiled default. A crashing resolver
    would take the whole reviewer pipeline down."""
    fake = MagicMock()
    fake.reviewer_tier_map = "this is not json"
    with patch("cyrenza.config.get_settings", return_value=fake):
        assert resolve_reviewer_tier("cma") == "expert"
        assert resolve_reviewer_tier("memo") == "advanced"


def test_non_dict_override_is_ignored():
    """A JSON array (not a dict) is well-formed JSON but doesn't
    carry tier data — must be ignored silently, not crash."""
    fake = MagicMock()
    fake.reviewer_tier_map = '["memo", "cma"]'
    with patch("cyrenza.config.get_settings", return_value=fake):
        assert resolve_reviewer_tier("cma") == "expert"
        assert resolve_reviewer_tier("memo") == "advanced"


def test_empty_override_uses_compiled_map():
    """Empty-string setting = 'no override' = compiled default."""
    fake = MagicMock()
    fake.reviewer_tier_map = ""
    with patch("cyrenza.config.get_settings", return_value=fake):
        assert resolve_reviewer_tier("cma") == "expert"
        assert resolve_reviewer_tier("memo") == "advanced"
