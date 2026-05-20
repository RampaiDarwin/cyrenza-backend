"""Phase 0 — ``RoutingDecision`` dataclass contract.

Every key emitted by ``to_span_attrs`` must be part of the
``LLM_STREAM_SPAN_ATTR_KEYS`` contract. ``to_log_dict`` must drop
``None`` optionals so log lines stay tight. The dataclass must be
immutable + hashable so it can cross async boundaries safely.
"""

from __future__ import annotations

import dataclasses

import pytest

from cyrenza.llm.routing import RoutingDecision
from cyrenza.llm.routing.decision import RoutingDecision as _Direct
from cyrenza.observability.tracing import LLM_STREAM_SPAN_ATTR_KEYS


def _minimal() -> RoutingDecision:
    return RoutingDecision(
        primary_provider="anthropic",
        primary_model_id="claude-sonnet-4-6",
    )


class TestRoutingDecisionShape:
    def test_reexport_matches_direct(self):
        assert RoutingDecision is _Direct

    def test_is_frozen(self):
        d = _minimal()
        with pytest.raises(dataclasses.FrozenInstanceError):
            d.outcome = "fallback"  # type: ignore[misc]

    def test_is_hashable(self):
        assert hash(_minimal()) is not None

    def test_defaults_are_neutral(self):
        d = _minimal()
        assert d.outcome == "primary_hit"
        assert d.error_class == "none"
        assert d.attempt_count == 1
        assert d.latency_ms is None
        assert d.cost_usd is None
        assert d.notes == ()

    def test_notes_is_a_tuple_not_list(self):
        """Lists would make the dataclass unhashable. Regression guard."""
        d = RoutingDecision(
            primary_provider="openai",
            primary_model_id="gpt-4o",
            notes=("primary ok",),
        )
        assert isinstance(d.notes, tuple)


class TestToSpanAttrs:
    def test_all_keys_are_part_of_the_schema(self):
        """Every dotted key emitted must appear in the tracing contract,
        so dashboards and alerts never break from a typo."""
        d = _minimal()
        attrs = d.to_span_attrs()
        for key in attrs:
            assert key in LLM_STREAM_SPAN_ATTR_KEYS, (
                f"{key!r} emitted but missing from LLM_STREAM_SPAN_ATTR_KEYS"
            )

    def test_legacy_model_id_alias_populated(self):
        """Phase 0 keeps the legacy ``cyrenza.model_id`` key live so
        existing dashboards don't break. It should reflect the active
        model if known, else the primary."""
        primary_only = _minimal()
        assert primary_only.to_span_attrs()["cyrenza.model_id"] == "claude-sonnet-4-6"

        fallback = RoutingDecision(
            primary_provider="anthropic",
            primary_model_id="claude-sonnet-4-6",
            active_provider="openai",
            active_model_id="gpt-4o",
            outcome="fallback",
        )
        assert fallback.to_span_attrs()["cyrenza.model_id"] == "gpt-4o"

    def test_none_values_are_preserved(self):
        """``set_attrs`` does the ``None`` drop at emission time, not
        the dataclass. Keeping ``None`` in the dict lets callers tell
        ``unmeasured`` from ``0``."""
        attrs = _minimal().to_span_attrs()
        assert attrs["cyrenza.latency_ms"] is None
        assert attrs["cyrenza.cost_usd"] is None


class TestToLogDict:
    def test_none_values_are_dropped(self):
        d = _minimal()
        log = d.to_log_dict()
        assert "latency_ms" not in log
        assert "cost_usd" not in log

    def test_populated_values_appear(self):
        d = RoutingDecision(
            primary_provider="anthropic",
            primary_model_id="claude-opus-4-6",
            active_provider="anthropic",
            active_model_id="claude-opus-4-6",
            latency_ms=412.5,
            cost_usd=0.0087,
            tenant_id="tenant-123",
            agent_id="contract-review",
        )
        log = d.to_log_dict()
        assert log["latency_ms"] == 412.5
        assert log["cost_usd"] == 0.0087
        assert log["tenant_id"] == "tenant-123"
        assert log["agent_id"] == "contract-review"

    def test_notes_serialised_as_list(self):
        """structlog JSON processors handle list cleanly; tuple is
        also fine but we prefer the canonical type for consumers."""
        d = RoutingDecision(
            primary_provider="google",
            primary_model_id="gemini-2.5-pro",
            notes=("anthropic: quota_exhausted", "openai: ok"),
        )
        log = d.to_log_dict()
        assert log["notes"] == ["anthropic: quota_exhausted", "openai: ok"]

    def test_no_dotted_keys(self):
        """Log keys must be snake_case — structlog's contextvars merger
        mangles dotted keys in some configs."""
        d = _minimal()
        for key in d.to_log_dict():
            assert "." not in key, f"dotted key {key!r} leaked into log dict"


class TestOutcomeEnum:
    @pytest.mark.parametrize("outcome", ["primary_hit", "fallback", "all_failed", "rejected"])
    def test_all_outcomes_round_trip(self, outcome):
        d = RoutingDecision(
            primary_provider="anthropic",
            primary_model_id="claude-sonnet-4-6",
            outcome=outcome,  # type: ignore[arg-type]
        )
        assert d.to_span_attrs()["cyrenza.outcome"] == outcome
        assert d.to_log_dict()["outcome"] == outcome
