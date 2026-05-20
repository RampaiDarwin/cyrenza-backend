"""R4 — make ``escalate_tier()`` ceiling hits observable.

The "unconditional escalation" contract (CLAUDE.md principle #8)
states that a synthesis retry or routing-confidence drop
escalates to a more capable tier. At the top of the ladder there
*is* no more capable tier — the function returns the same tier
silently. Pre-R4 that silent no-op was invisible; R4 wires two
observability surfaces around it:

1. ``cyrenza_escalate_tier_ceiling_hits_total{tier}`` — counter
   tick so dashboards can track how often we reach ceiling. A
   rising trend is the signal that ``frontier`` needs to become
   a real distinct tier.
2. A ``escalate_tier_ceiling_hit`` structlog warning so
   post-incident greps surface the ceiling event.

The escalation contract itself is unchanged — the same tier
still returns, consistent with CLAUDE.md principle #8. Only the
observability layer gains signal.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from cyrenza.llm.registry import escalate_tier


def test_escalate_below_ceiling_does_not_tick_counter():
    """A normal escalation (``advanced → expert``) must NOT tick
    the ceiling counter — only the no-op path at the top does."""
    counter_spy = MagicMock()
    with patch(
        "cyrenza.observability.metrics.record_escalate_tier_ceiling_hit",
        new=counter_spy,
    ):
        result = escalate_tier("advanced")

    assert result == "expert"
    counter_spy.assert_not_called()


def test_escalate_from_frontier_returns_same_and_ticks_counter():
    """At ceiling, ``escalate_tier("frontier")`` still returns
    ``"frontier"`` (the escalation contract is preserved) AND the
    ceiling counter fires with ``tier="frontier"``."""
    counter_spy = MagicMock()
    with patch(
        "cyrenza.observability.metrics.record_escalate_tier_ceiling_hit",
        new=counter_spy,
    ):
        result = escalate_tier("frontier")

    assert result == "frontier", (
        "ceiling no-op must return the same tier — CLAUDE.md "
        "principle #8 forbids downgrading"
    )
    counter_spy.assert_called_once_with(tier="frontier")


def test_unknown_tier_escalates_to_frontier_and_does_not_tick():
    """An unknown tier escalates to ``frontier`` (conservative
    default: more capability, not less). That's a real escalation,
    not a ceiling no-op, so the counter must NOT tick."""
    counter_spy = MagicMock()
    with patch(
        "cyrenza.observability.metrics.record_escalate_tier_ceiling_hit",
        new=counter_spy,
    ):
        result = escalate_tier("some-garbage-tier")

    assert result == "frontier"
    counter_spy.assert_not_called()


def test_ceiling_hit_failure_to_emit_does_not_break_escalate():
    """The metric emission is wrapped with a best-effort guard —
    if prometheus_client blows up we must still return the same
    tier so the synthesis hot path keeps working."""
    with patch(
        "cyrenza.observability.metrics.record_escalate_tier_ceiling_hit",
        side_effect=RuntimeError("prometheus down"),
    ):
        # Must not raise.
        result = escalate_tier("frontier")
    assert result == "frontier"
