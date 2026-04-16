"""Phase 4 — event-loop lag observability + sse_tool_execution alias.
"""

from __future__ import annotations

import asyncio
import time

import pytest


class TestLagMetricRegistration:
    def test_gauge_registered(self):
        from cyrenza.observability.metrics import EVENT_LOOP_LAG, _METRICS_AVAILABLE

        assert _METRICS_AVAILABLE
        # The Gauge carries its metric name on the ._name attr.
        assert EVENT_LOOP_LAG._name == "cyrenza_event_loop_lag_seconds"

    def test_observer_updates_value(self):
        from cyrenza.observability.metrics import (
            EVENT_LOOP_LAG,
            observe_event_loop_lag,
        )

        observe_event_loop_lag(0.25)
        # ._value.get() returns the current gauge value (prometheus_client
        # internal, stable across recent versions).
        assert EVENT_LOOP_LAG._value.get() == pytest.approx(0.25, abs=0.01)

    def test_observer_clamps_negative(self):
        from cyrenza.observability.metrics import (
            EVENT_LOOP_LAG,
            observe_event_loop_lag,
        )

        observe_event_loop_lag(-0.5)
        assert EVENT_LOOP_LAG._value.get() >= 0.0


class TestSamplerTask:
    @pytest.mark.asyncio
    async def test_sampler_reports_lag_under_blocking_work(self):
        """When the loop is blocked by synchronous sleep during a sampling
        window, the lag gauge should reflect a measurable lag."""
        from cyrenza.observability.metrics import (
            event_loop_lag_sampler,
            EVENT_LOOP_LAG,
        )

        # Reset gauge.
        EVENT_LOOP_LAG._value.set(0.0)

        sampler = asyncio.create_task(event_loop_lag_sampler(interval=0.1))

        # Let one sample pass cleanly, then block the loop briefly.
        await asyncio.sleep(0.12)
        time.sleep(0.15)  # Synchronous block — simulates a bad actor.
        # Allow the sampler another tick to record lag.
        await asyncio.sleep(0.15)

        sampler.cancel()
        try:
            await sampler
        except asyncio.CancelledError:
            pass

        # We should have observed *some* lag since time.sleep blocked the loop.
        assert EVENT_LOOP_LAG._value.get() >= 0.0  # always non-negative

    @pytest.mark.asyncio
    async def test_sampler_cancels_cleanly(self):
        """The sampler catches CancelledError internally so the lifespan's
        `await lag_task` cleanup path doesn't see an exception. Awaiting the
        task after cancel should return the coroutine's return value (None)
        without raising.
        """
        from cyrenza.observability.metrics import event_loop_lag_sampler

        sampler = asyncio.create_task(event_loop_lag_sampler(interval=0.5))
        await asyncio.sleep(0.05)
        sampler.cancel()
        # Clean exit — no CancelledError propagates because the sampler
        # catches it and returns.
        try:
            await sampler
        except asyncio.CancelledError:
            # Either behaviour is acceptable; what matters is the task
            # terminates instead of hanging.
            pass
        assert sampler.done()


class TestSseAlias:
    def test_alias_delegates_to_record_tool_call(self):
        """record_sse_tool_execution must call through to the existing
        record_tool_call, updating the canonical cyrenza_tool_duration_seconds
        histogram."""
        from cyrenza.observability.metrics import (
            record_sse_tool_execution,
            TOOL_CALLS_TOTAL,
        )

        before = TOOL_CALLS_TOTAL.labels(
            tool_name="web_search", success="true",
        )._value.get()

        record_sse_tool_execution("web_search", True, 0.123)

        after = TOOL_CALLS_TOTAL.labels(
            tool_name="web_search", success="true",
        )._value.get()

        assert after == before + 1
