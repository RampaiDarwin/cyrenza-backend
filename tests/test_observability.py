"""Tests for observability: metrics, tracing, and circuit breaker."""

from __future__ import annotations

import asyncio
import time

import pytest

from cyrenza.observability.metrics import (
    _METRICS_AVAILABLE,
    record_request,
    record_pipeline_duration,
    record_tool_call,
    record_tokens,
    record_provider_fallback,
    record_provider_error,
    stream_started,
    stream_ended,
)
from cyrenza.observability.circuit_breaker import (
    AsyncCircuitBreaker,
    CircuitOpenError,
    CircuitState,
    get_breaker,
    reset_all_breakers,
)


# =============================================================================
# Metrics
# =============================================================================

class TestMetrics:

    def test_prometheus_client_available(self):
        assert _METRICS_AVAILABLE is True

    def test_record_request_no_error(self):
        record_request("GET", "/health", 200)  # Should not raise

    def test_record_pipeline_duration_no_error(self):
        record_pipeline_duration("test-agent", 1.5)

    def test_record_tool_call_no_error(self):
        record_tool_call("calculator", True, 0.05)
        record_tool_call("web_search", False, 2.0)

    def test_record_tokens_no_error(self):
        record_tokens("claude-sonnet-4-6", 1000, 500)

    def test_record_provider_fallback_no_error(self):
        record_provider_fallback("anthropic", "openai")

    def test_record_provider_error_no_error(self):
        record_provider_error("anthropic")

    def test_stream_started_ended_no_error(self):
        stream_started()
        stream_ended()

    def test_metrics_endpoint(self):
        """Prometheus generate_latest produces text output."""
        from prometheus_client import generate_latest
        output = generate_latest()
        assert isinstance(output, bytes)
        assert b"cyrenza_requests_total" in output


# =============================================================================
# Circuit Breaker
# =============================================================================

class TestCircuitBreaker:

    @pytest.fixture(autouse=True)
    def cleanup(self):
        yield
        reset_all_breakers()

    @pytest.mark.asyncio
    async def test_closed_state_allows_calls(self):
        breaker = AsyncCircuitBreaker("test", failure_threshold=3)

        async def success():
            return "ok"

        result = await breaker.call(success)
        assert result == "ok"
        assert breaker.state == CircuitState.CLOSED

    @pytest.mark.asyncio
    async def test_opens_after_threshold_failures(self):
        breaker = AsyncCircuitBreaker("test", failure_threshold=3)

        async def fail():
            raise ConnectionError("down")

        for _ in range(3):
            with pytest.raises(ConnectionError):
                await breaker.call(fail)

        assert breaker.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_open_rejects_immediately(self):
        breaker = AsyncCircuitBreaker("test", failure_threshold=2)

        async def fail():
            raise ConnectionError("down")

        # Trip the breaker
        for _ in range(2):
            with pytest.raises(ConnectionError):
                await breaker.call(fail)

        # Next call should fail fast
        with pytest.raises(CircuitOpenError) as exc_info:
            async def should_not_run():
                raise AssertionError("Should not be called")
            await breaker.call(should_not_run)

        assert "OPEN" in str(exc_info.value)
        assert exc_info.value.name == "test"

    @pytest.mark.asyncio
    async def test_transitions_to_half_open_after_timeout(self):
        breaker = AsyncCircuitBreaker(
            "test", failure_threshold=2, reset_timeout_seconds=0.1,
        )

        async def fail():
            raise ConnectionError("down")

        # Trip
        for _ in range(2):
            with pytest.raises(ConnectionError):
                await breaker.call(fail)

        assert breaker.state == CircuitState.OPEN

        # Wait for reset timeout
        await asyncio.sleep(0.15)

        # Next call should probe (half-open)
        async def success():
            return "recovered"

        result = await breaker.call(success)
        assert result == "recovered"
        assert breaker.state == CircuitState.CLOSED

    @pytest.mark.asyncio
    async def test_half_open_failure_reopens(self):
        breaker = AsyncCircuitBreaker(
            "test", failure_threshold=2, reset_timeout_seconds=0.1,
        )

        async def fail():
            raise ConnectionError("still down")

        # Trip
        for _ in range(2):
            with pytest.raises(ConnectionError):
                await breaker.call(fail)

        # Wait for half-open
        await asyncio.sleep(0.15)

        # Probe fails → reopens
        with pytest.raises(ConnectionError):
            await breaker.call(fail)

        assert breaker.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_success_resets_failure_count(self):
        breaker = AsyncCircuitBreaker("test", failure_threshold=3)

        async def fail():
            raise ConnectionError("down")

        async def success():
            return "ok"

        # 2 failures (below threshold)
        for _ in range(2):
            with pytest.raises(ConnectionError):
                await breaker.call(fail)

        # 1 success resets count
        await breaker.call(success)
        assert breaker.state == CircuitState.CLOSED

        # 2 more failures still below threshold
        for _ in range(2):
            with pytest.raises(ConnectionError):
                await breaker.call(fail)

        assert breaker.state == CircuitState.CLOSED  # Still closed (2 < 3)

    @pytest.mark.asyncio
    async def test_manual_reset(self):
        breaker = AsyncCircuitBreaker("test", failure_threshold=1)

        async def fail():
            raise ConnectionError()

        with pytest.raises(ConnectionError):
            await breaker.call(fail)

        assert breaker.state == CircuitState.OPEN

        breaker.reset()
        assert breaker.state == CircuitState.CLOSED

    def test_get_breaker_returns_same_instance(self):
        b1 = get_breaker("provider-a")
        b2 = get_breaker("provider-a")
        assert b1 is b2

    def test_get_breaker_different_names(self):
        b1 = get_breaker("provider-a")
        b2 = get_breaker("provider-b")
        assert b1 is not b2


# =============================================================================
# Tracing (no-op mode)
# =============================================================================

class TestTracing:

    def test_get_tracer_returns_none_when_disabled(self):
        from cyrenza.observability.tracing import get_tracer
        # In test env, otel is disabled
        tracer = get_tracer()
        assert tracer is None

    def test_span_context_manager_noop(self):
        from cyrenza.observability.tracing import span
        with span("test-span", {"key": "value"}) as s:
            assert s is None  # No-op

    def test_start_span_returns_none(self):
        from cyrenza.observability.tracing import start_span
        s = start_span("test-span")
        assert s is None
