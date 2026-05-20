"""Phase 2b + Phase 3 — contract for
:func:`cyrenza.llm.routing.selection.pick_model_for_turn`, the wrapper
that the chat-turn call site in ``pipeline/stream.py`` calls to get its
model.

The wrapper sits on the hot path — it runs on every chat turn — so the
invariants we pin here are the ones that matter in production:

* An explicit ``request.model`` pin bypasses the router entirely (no
  parity comparison, no flag consultation).
* Agreement between legacy and router → no noise.
* Disagreement → a single ``router_parity_check`` log line carries
  both model_ids plus the router's selection reason.
* Router exceptions are logged (``router_parity_check_router_failed``)
  and the wrapper degrades to the legacy pick — a bad TaskSpec must
  never 500 a chat turn.
* The kill-switch flag chooses who wins: router (default) vs legacy.

Phase 3 lifts the signature to ``async`` because the wrapper now
builds a Redis-backed health map before calling ``select``. Tests
patch ``_try_get_redis`` to return ``None`` (or omit the patch —
absence of initialised Redis is the unit-test default) so the
wrapper runs with an empty health map and the pre-existing
assertions hold byte-compatibly.

These tests exercise the wrapper against the real ``MODELS`` registry
so a tier → TaskSpec change in ``tier_mapping.py`` gets caught here
instead of on production traffic.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.llm.routing.selection import pick_model_for_turn


# ---------------------------------------------------------------------------
# Explicit request.model short-circuits the router entirely
# ---------------------------------------------------------------------------


class TestRequestModelOverride:
    @pytest.mark.asyncio
    async def test_request_model_bypasses_router(self, caplog):
        """An operator-pinned model wins regardless of tier or flag.
        No parity log — there's no tier to compare against."""
        with caplog.at_level(logging.INFO, logger="cyrenza.llm.routing.selection"):
            pick = await pick_model_for_turn(
                capability_tier="advanced",
                request_model="claude-haiku-4-5-20251001",
            )
        assert pick.model_id == "claude-haiku-4-5-20251001"
        assert not [r for r in caplog.records if r.msg == "router_parity_check"]

    @pytest.mark.asyncio
    async def test_request_model_ignores_flag(self, caplog):
        """Even with the router kill-switch flipped off, an explicit
        request.model pin still wins — the flag only gates the
        tier → TaskSpec path."""
        with patch("cyrenza.llm.routing.selection.get_settings") as mock_settings:
            mock_settings.return_value.routing_v2_router_enabled = False
            pick = await pick_model_for_turn(
                capability_tier="advanced",
                request_model="gpt-4o",
            )
        assert pick.model_id == "gpt-4o"


# ---------------------------------------------------------------------------
# Agreement path — quiet
# ---------------------------------------------------------------------------


class TestAgreement:
    @pytest.mark.asyncio
    async def test_no_parity_log_when_picks_match(self, caplog):
        """If the router and legacy resolver pick the same model,
        no router_parity_check line is emitted."""
        with patch(
            "cyrenza.llm.routing.selection.resolve_model"
        ) as mock_legacy, patch(
            "cyrenza.llm.routing.selection.select"
        ) as mock_select, patch(
            "cyrenza.llm.routing.selection._build_health_map",
            new=AsyncMock(return_value={}),
        ):
            from cyrenza.llm.registry import MODELS

            same_model = MODELS["claude-sonnet-4-6"]
            mock_legacy.return_value = same_model

            class FakeCandidate:
                model = same_model
                selection_reason = "capability_match"

            mock_select.return_value = FakeCandidate()

            with caplog.at_level(
                logging.INFO, logger="cyrenza.llm.routing.selection"
            ):
                pick = await pick_model_for_turn(
                    capability_tier="advanced", request_model=None
                )

        assert pick.model_id == "claude-sonnet-4-6"
        assert not [
            r for r in caplog.records if r.msg == "router_parity_check"
        ]


# ---------------------------------------------------------------------------
# Disagreement path — INFO log, router pick returned by default
# ---------------------------------------------------------------------------


class TestDisagreement:
    @pytest.mark.asyncio
    async def test_disagreement_logs_parity_check(self, caplog):
        """When the picks differ, exactly one router_parity_check log
        line carries both model_ids + the router's selection reason."""
        from cyrenza.llm.registry import MODELS

        with patch(
            "cyrenza.llm.routing.selection.resolve_model"
        ) as mock_legacy, patch(
            "cyrenza.llm.routing.selection.select"
        ) as mock_select, patch(
            "cyrenza.llm.routing.selection._build_health_map",
            new=AsyncMock(return_value={}),
        ):
            mock_legacy.return_value = MODELS["claude-sonnet-4-6"]

            class FakeCandidate:
                model = MODELS["gpt-4o"]
                selection_reason = "capability_match"

            mock_select.return_value = FakeCandidate()

            with caplog.at_level(
                logging.INFO, logger="cyrenza.llm.routing.selection"
            ):
                await pick_model_for_turn(
                    capability_tier="advanced",
                    request_model=None,
                    tenant_id="acme",
                    agent_id="contract-review",
                )

        parity_logs = [
            r for r in caplog.records if r.msg == "router_parity_check"
        ]
        assert len(parity_logs) == 1
        extra = parity_logs[0].__dict__
        assert extra["legacy_model_id"] == "claude-sonnet-4-6"
        assert extra["router_model_id"] == "gpt-4o"
        assert extra["selection_reason"] == "capability_match"
        assert extra["tenant_id"] == "acme"
        assert extra["agent_id"] == "contract-review"

    @pytest.mark.asyncio
    async def test_router_wins_when_flag_on(self):
        """Default-ON: the router's pick is returned."""
        from cyrenza.llm.registry import MODELS

        with patch(
            "cyrenza.llm.routing.selection.resolve_model"
        ) as mock_legacy, patch(
            "cyrenza.llm.routing.selection.select"
        ) as mock_select, patch(
            "cyrenza.llm.routing.selection.get_settings"
        ) as mock_settings, patch(
            "cyrenza.llm.routing.selection._build_health_map",
            new=AsyncMock(return_value={}),
        ):
            mock_settings.return_value.routing_v2_router_enabled = True
            mock_legacy.return_value = MODELS["claude-sonnet-4-6"]

            class FakeCandidate:
                model = MODELS["gpt-4o"]
                selection_reason = "capability_match"

            mock_select.return_value = FakeCandidate()

            pick = await pick_model_for_turn(
                capability_tier="advanced", request_model=None
            )
            assert pick.model_id == "gpt-4o"

    @pytest.mark.asyncio
    async def test_legacy_wins_when_flag_off(self):
        """Kill-switch flipped: the legacy pick returns; the router
        ran and its disagreement was still logged, but the flag says
        legacy-wins."""
        from cyrenza.llm.registry import MODELS

        with patch(
            "cyrenza.llm.routing.selection.resolve_model"
        ) as mock_legacy, patch(
            "cyrenza.llm.routing.selection.select"
        ) as mock_select, patch(
            "cyrenza.llm.routing.selection.get_settings"
        ) as mock_settings, patch(
            "cyrenza.llm.routing.selection._build_health_map",
            new=AsyncMock(return_value={}),
        ):
            mock_settings.return_value.routing_v2_router_enabled = False
            mock_legacy.return_value = MODELS["claude-sonnet-4-6"]

            class FakeCandidate:
                model = MODELS["gpt-4o"]
                selection_reason = "capability_match"

            mock_select.return_value = FakeCandidate()

            pick = await pick_model_for_turn(
                capability_tier="advanced", request_model=None
            )
            assert pick.model_id == "claude-sonnet-4-6"


# ---------------------------------------------------------------------------
# Router errors must never fail the turn
# ---------------------------------------------------------------------------


class TestRouterFailureDegrades:
    @pytest.mark.asyncio
    async def test_router_exception_falls_back_to_legacy(self, caplog):
        """A TaskSpec bug / registry drift / arithmetic error inside
        the router must not take down a chat turn. The wrapper logs
        router_parity_check_router_failed and returns the legacy pick."""
        from cyrenza.llm.registry import MODELS

        with patch(
            "cyrenza.llm.routing.selection.resolve_model"
        ) as mock_legacy, patch(
            "cyrenza.llm.routing.selection.select"
        ) as mock_select, patch(
            "cyrenza.llm.routing.selection._build_health_map",
            new=AsyncMock(return_value={}),
        ):
            mock_legacy.return_value = MODELS["claude-sonnet-4-6"]
            mock_select.side_effect = RuntimeError("simulated router bug")

            with caplog.at_level(
                logging.WARNING, logger="cyrenza.llm.routing.selection"
            ):
                pick = await pick_model_for_turn(
                    capability_tier="advanced", request_model=None
                )

        assert pick.model_id == "claude-sonnet-4-6"
        failures = [
            r for r in caplog.records
            if r.msg == "router_parity_check_router_failed"
        ]
        assert len(failures) == 1
        assert failures[0].__dict__["error_type"] == "RuntimeError"


# ---------------------------------------------------------------------------
# Phase 3 — health-map plumbing
# ---------------------------------------------------------------------------


class TestHealthMapIntegration:
    """Phase 3 invariants: the wrapper passes whatever the aggregator
    returns into ``select(health=...)``, and Redis/aggregator
    failures degrade transparently to Phase 2 behaviour."""

    @pytest.mark.asyncio
    async def test_health_map_plumbed_into_select(self):
        """When the aggregator reports a model rate-limited, the
        router receives that state in its ``health`` kwarg. We don't
        assert on the final pick — just that the plumbing is intact."""
        from cyrenza.llm.registry import MODELS

        with patch(
            "cyrenza.llm.routing.selection.resolve_model"
        ) as mock_legacy, patch(
            "cyrenza.llm.routing.selection.select"
        ) as mock_select, patch(
            "cyrenza.llm.routing.selection._build_health_map",
            new=AsyncMock(return_value={"claude-sonnet-4-6": "billing_blocked"}),
        ):
            mock_legacy.return_value = MODELS["gpt-4o"]

            class FakeCandidate:
                model = MODELS["gpt-4o"]
                selection_reason = "capability_match"

            mock_select.return_value = FakeCandidate()
            await pick_model_for_turn(
                capability_tier="advanced", request_model=None
            )

        # ``select`` was called with a health map containing our pin.
        _, kwargs = mock_select.call_args
        assert kwargs["health"] == {"claude-sonnet-4-6": "billing_blocked"}

    @pytest.mark.asyncio
    async def test_empty_health_map_becomes_none(self):
        """When the aggregator returns an empty map (Redis outage,
        disabled flag, or truly no bad state) we pass ``None`` to
        the router so its ``_is_healthy`` short-circuits to "all
        healthy" rather than iterating an empty dict per candidate."""
        from cyrenza.llm.registry import MODELS

        with patch(
            "cyrenza.llm.routing.selection.resolve_model"
        ) as mock_legacy, patch(
            "cyrenza.llm.routing.selection.select"
        ) as mock_select, patch(
            "cyrenza.llm.routing.selection._build_health_map",
            new=AsyncMock(return_value={}),
        ):
            mock_legacy.return_value = MODELS["claude-sonnet-4-6"]

            class FakeCandidate:
                model = MODELS["claude-sonnet-4-6"]
                selection_reason = "capability_match"

            mock_select.return_value = FakeCandidate()
            await pick_model_for_turn(
                capability_tier="advanced", request_model=None
            )

        _, kwargs = mock_select.call_args
        assert kwargs["health"] is None

    @pytest.mark.asyncio
    async def test_redis_outage_falls_back_to_empty_map(self):
        """``_build_health_map`` itself fails open on a Redis error —
        an aggregator outage must not take down the chat turn. We
        simulate this by having the helper raise; the wrapper still
        returns a valid pick (the legacy one via the exception path)."""
        from cyrenza.llm.registry import MODELS

        with patch(
            "cyrenza.llm.routing.selection.resolve_model"
        ) as mock_legacy, patch(
            "cyrenza.llm.routing.selection.select"
        ) as mock_select, patch(
            "cyrenza.llm.routing.selection._build_health_map",
            new=AsyncMock(side_effect=RuntimeError("redis down")),
        ):
            mock_legacy.return_value = MODELS["claude-sonnet-4-6"]
            mock_select.return_value = None  # should never be reached

            pick = await pick_model_for_turn(
                capability_tier="advanced", request_model=None
            )
        # Wrapper caught the raise, logged, and returned legacy.
        assert pick.model_id == "claude-sonnet-4-6"


# ---------------------------------------------------------------------------
# Real-registry smoke (no mocks) — the wrapper returns *something* for
# every production tier. This is the tripwire that catches a tier
# whose TaskSpec over-constrains and surfaces a `fallback_chain` pick.
# ---------------------------------------------------------------------------


class TestEndToEndSmoke:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "tier",
        ["basic", "standard", "advanced", "expert", "frontier"],
    )
    async def test_every_tier_returns_runnable_model(self, tier):
        pick = await pick_model_for_turn(
            capability_tier=tier, request_model=None
        )
        assert pick is not None
        assert pick.model_id != ""
        assert pick.input_price_per_m >= 0
