"""Tests for observability: metrics, tracing, and circuit breaker."""

from __future__ import annotations

import asyncio

import pytest

from cyrenza.observability.circuit_breaker import (
    AsyncCircuitBreaker,
    CircuitOpenError,
    CircuitState,
    get_breaker,
    reset_all_breakers,
)
from cyrenza.observability.metrics import (
    _METRICS_AVAILABLE,
    record_artifact_fact_marker_resolved,
    record_artifact_firm_knowledge_ingest_outcome,
    # Remediation Phase 0 recorders
    record_artifact_prov_marker_orphan,
    record_artifact_provenance_gate_exception,
    record_artifact_reviewer_failure_class,
    record_artifact_reviewer_verdict_contradiction,
    record_pipeline_duration,
    record_provider_error,
    record_provider_fallback,
    record_request,
    record_tokens,
    record_tool_call,
    record_web_fetch_outcome,
    # T11.P0 — Research Agent observability floor
    record_web_search_cache,
    record_web_search_citation_survival,
    record_web_search_dedup_collapsed,
    record_web_search_provider_call,
    record_web_search_provider_error,
    record_web_search_rate_limit_block,
    record_web_search_trust_tier,
    stream_ended,
    stream_started,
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
        record_tool_call("deal_analysis", True, 0.05)
        record_tool_call("market_data", False, 2.0)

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

    @pytest.mark.asyncio
    async def test_metrics_http_endpoint_requires_operational_bearer_token(
        self,
        test_client,
        monkeypatch,
    ):
        from cyrenza import app as app_module

        monkeypatch.setattr(app_module.settings, "metrics_bearer_token", "metrics-test-token")
        monkeypatch.setattr(app_module.settings, "metrics_allow_unauthenticated", False)
        hidden = await test_client.get("/metrics")
        assert hidden.status_code == 404

        exposed = await test_client.get(
            "/metrics",
            headers={"Authorization": "Bearer metrics-test-token"},
        )
        assert exposed.status_code == 200
        assert "cyrenza_requests_total" in exposed.text

    def test_tranche11_p0_counters_registered(self):
        """Every T11.P0 counter is visible in /metrics output after
        at least one tick. The Research Agent observability floor
        must exist before any T11 behaviour lands."""
        record_web_search_cache(result="hit")
        record_web_search_cache(result="miss")
        record_web_search_cache(result="bypass")
        record_web_search_dedup_collapsed(count=5)
        record_web_search_provider_call(provider="parallel_ai", intent="general")
        record_web_search_provider_call(provider="sec_edgar", intent="regulatory")
        record_web_fetch_outcome(outcome="success")
        record_web_fetch_outcome(outcome="blocked_proxy")
        record_web_fetch_outcome(outcome="timeout")
        record_web_search_trust_tier(tier="tier_1")
        record_web_search_trust_tier(tier="untrusted")
        record_web_search_citation_survival(
            provider="parallel_ai", reviewer_verdict="passed",
        )
        record_artifact_fact_marker_resolved(kind="knowledge_graph")
        record_artifact_fact_marker_resolved(kind="answer_box")

        from prometheus_client import generate_latest
        output = generate_latest()
        expected_names = [
            b"cyrenza_web_search_cache_total",
            b"cyrenza_web_search_dedup_collapsed_total",
            b"cyrenza_web_search_provider_call_total",
            b"cyrenza_web_fetch_outcome_total",
            b"cyrenza_web_search_trust_tier_distribution",
            b"cyrenza_web_search_citation_survival_total",
            b"cyrenza_artifact_fact_marker_resolved_total",
        ]
        for name in expected_names:
            assert name in output, f"Counter not visible in /metrics: {name!r}"

    def test_remediation_phase0_counters_registered(self):
        """Every Phase 0 counter is visible in /metrics output after
        at least one tick. Guards against a counter being defined but
        never wired — the metric name only appears in the scrape after
        its first observation."""
        # Tick each recorder exactly once.
        record_artifact_prov_marker_orphan(format="docx", marker_type="prov")
        record_artifact_prov_marker_orphan(format="html", marker_type="web")
        record_artifact_reviewer_verdict_contradiction()
        record_artifact_provenance_gate_exception(stage="coverage")
        record_artifact_reviewer_failure_class(failure_class="outage")
        record_web_search_provider_error(provider="parallel_ai", error_class="timeout")
        record_web_search_rate_limit_block(reason="tenant_rpm")
        record_artifact_firm_knowledge_ingest_outcome(outcome="enqueued")

        from prometheus_client import generate_latest
        output = generate_latest()
        expected_names = [
            b"cyrenza_artifact_prov_marker_orphan_total",
            b"cyrenza_artifact_reviewer_verdict_contradiction_total",
            b"cyrenza_artifact_provenance_gate_exception_total",
            b"cyrenza_artifact_reviewer_failure_class_total",
            b"cyrenza_web_search_provider_error_total",
            b"cyrenza_web_search_rate_limit_block_total",
            b"cyrenza_artifact_firm_knowledge_ingest_outcome_total",
        ]
        for name in expected_names:
            assert name in output, f"Counter not visible in /metrics: {name!r}"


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
