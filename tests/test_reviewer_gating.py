"""Unit tests for the reviewer gating decision (Product Rethink).

The decision is SHADOW-ONLY today — the engine emits a metric but does not
branch on it. These tests lock the pure decision logic + the allowlist so the
later flip-the-default change has a verified foundation.
"""
from __future__ import annotations

import pytest

from cyrenza.tools.artifact_synthesis.reviewer_gating import (
    HIGH_STAKES_ARTIFACT_TYPES,
    ReviewerDecision,
    reviewer_decision,
)


@pytest.mark.parametrize(
    "artifact_type",
    ["form_10k", "motion", "cma", "credit_memo", "fairness_opinion", "opinion_letter"],
)
def test_high_stakes_types_always_invoke(artifact_type):
    d = reviewer_decision(artifact_type, gate_failed=False)
    assert d.invoke is True
    assert d.reason == "high_stakes"


@pytest.mark.parametrize(
    "alias,canonical",
    [
        ("redline memo", "contract_review"),
        ("leveraged buyout analysis", "lbo_analysis"),
        ("comparative market analysis", "cma"),
        ("discounted cash flow analysis", "dcf_valuation_memo"),
    ],
)
def test_high_stakes_resolved_through_aliases(alias, canonical):
    # The allowlist holds canonical ids; resolution must normalise the alias
    # before the membership check, or high-stakes docs would slip the net.
    assert canonical in HIGH_STAKES_ARTIFACT_TYPES
    d = reviewer_decision(alias, gate_failed=False)
    assert d.invoke is True
    assert d.reason == "high_stakes"


@pytest.mark.parametrize(
    "artifact_type",
    ["report", "flash_report", "content_calendar", "open_house_plan", "press_release"],
)
def test_low_stakes_clean_gate_would_skip(artifact_type):
    d = reviewer_decision(artifact_type, gate_failed=False)
    assert d.invoke is False
    assert d.reason == "gate_clean_low_stakes"


@pytest.mark.parametrize(
    "artifact_type",
    ["report", "flash_report", "content_calendar"],
)
def test_low_stakes_but_gate_flagged_invokes(artifact_type):
    d = reviewer_decision(artifact_type, gate_failed=True)
    assert d.invoke is True
    assert d.reason == "gate_flagged"


def test_high_stakes_precedence_over_gate_flag():
    # high_stakes is checked first; reason stays high_stakes even when the
    # gate also flagged it.
    d = reviewer_decision("form_10k", gate_failed=True)
    assert d.invoke is True
    assert d.reason == "high_stakes"


def test_unknown_type_clean_gate_would_skip():
    d = reviewer_decision("totally_made_up_doc_xyz", gate_failed=False)
    assert d.invoke is False
    assert d.reason == "gate_clean_low_stakes"


def test_none_and_empty_type_default_to_skip_when_clean():
    for t in (None, "", "   "):
        d = reviewer_decision(t, gate_failed=False)
        assert d.invoke is False


def test_decision_is_frozen():
    d = reviewer_decision("report", gate_failed=False)
    assert isinstance(d, ReviewerDecision)
    with pytest.raises(Exception):
        d.invoke = True  # type: ignore[misc]


def test_shadow_metric_helper_never_raises():
    from cyrenza.observability.metrics import record_reviewer_gating_shadow

    # Must be safe whether or not prometheus_client is installed, and for
    # every label combination the engine can emit.
    for ws in (True, False):
        for rf in (True, False):
            for reason in ("high_stakes", "gate_flagged", "gate_clean_low_stakes"):
                record_reviewer_gating_shadow(
                    would_skip=ws, reviewer_flagged=rf, reason=reason
                )
