"""OpenTelemetry span instrumentation at tool + LLM boundaries.

PR-I4 adds spans at the two high-value boundaries:
  * ``tool.execute`` — one span per ToolRegistry.execute call
  * ``llm.stream``   — one span per stream_with_fallback call

These tests install an in-memory span exporter, exercise each code
path, and assert the expected span names and key attributes appear.
"""

from __future__ import annotations

import pytest


def _install_in_memory_exporter():
    """Return ``(provider, exporter)`` so tests can collect finished spans.

    Replaces the module-level tracer in :mod:`cyrenza.observability.tracing`
    so ``span()`` / ``start_span()`` write into the in-memory exporter
    instead of the real OTLP pipeline.
    """
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
            InMemorySpanExporter,
        )
    except ImportError:
        pytest.skip("opentelemetry SDK not installed")

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    # Swap the module-level tracer in cyrenza.observability.tracing so both
    # span() and start_span() write to the in-memory exporter.
    from cyrenza.observability import tracing as _tracing_mod
    _tracing_mod._tracer = provider.get_tracer("cyrenza-test")
    _tracing_mod._initialized = True

    return provider, exporter


@pytest.fixture
def in_memory_tracer():
    provider, exporter = _install_in_memory_exporter()
    yield exporter
    # Drop the tracer so other tests get a fresh initializer state
    from cyrenza.observability import tracing as _tracing_mod
    _tracing_mod._tracer = None
    _tracing_mod._initialized = False
    exporter.clear()


@pytest.mark.asyncio
async def test_tool_execute_emits_span_with_expected_attributes(in_memory_tracer):
    from unittest.mock import AsyncMock, MagicMock

    from cyrenza.tools.base import ToolResult
    from cyrenza.tools.registry import ToolRegistry

    registry = ToolRegistry()

    fake_tool = MagicMock()
    fake_tool.name = "calculator"
    fake_tool.safe_execute = AsyncMock(return_value=ToolResult.success({"out": "42"}))
    # MOCK ROT (2026-07): ToolRegistry.register now runs
    # _validate_anthropic_tool_schema, which calls tool.to_anthropic_tool()
    # and rejects a non-dict. A bare MagicMock returns a MagicMock and trips
    # ToolSchemaError, so give the fake tool a valid Anthropic tool schema.
    fake_tool.to_anthropic_tool = MagicMock(return_value={
        "name": "calculator",
        "description": "Evaluate an arithmetic expression.",
        "input_schema": {
            "type": "object",
            "properties": {"expr": {"type": "string"}},
            "required": ["expr"],
        },
    })
    registry.register(fake_tool)

    await registry.execute(
        tool_id="calculator",
        args={"expr": "1+1"},
        tenant_id="tenant-otel",
        user_id="user-otel",
        workspace_id="ws-otel",
        db=MagicMock(),
        redis=MagicMock(),
    )

    finished = in_memory_tracer.get_finished_spans()
    tool_spans = [s for s in finished if s.name == "tool.execute"]
    assert tool_spans, f"Expected tool.execute span; got {[s.name for s in finished]}"
    span = tool_spans[0]
    assert span.attributes.get("cyrenza.tool_name") == "calculator"
    assert span.attributes.get("cyrenza.tenant_id") == "tenant-otel"
    assert span.attributes.get("cyrenza.workspace_id") == "ws-otel"


@pytest.mark.asyncio
async def test_llm_stream_emits_span_on_success(in_memory_tracer, monkeypatch):
    """stream_with_fallback must emit an llm.stream span and end it
    cleanly when the primary provider succeeds."""
    from cyrenza.llm import providers as _p
    from cyrenza.llm.registry import ModelInfo

    # stream_with_fallback imports get_breaker from the circuit_breaker
    # module inside the function body; monkeypatch the source to
    # intercept the lookup.
    from cyrenza.observability import circuit_breaker as _cb

    async def _empty_gen():
        if False:
            yield  # empty async generator
        return

    class _FakeBreaker:
        async def call(self, fn, *args, **kwargs):
            return _empty_gen()

    monkeypatch.setattr(_cb, "get_breaker", lambda name: _FakeBreaker())
    monkeypatch.setattr(_p, "get_provider", lambda provider: object())
    # STALE (2026-07): stream_with_fallback runs the requested model through
    # live_equivalent_model() first, and the dead-provider redirect map
    # (Anthropic credits dead this session) rewrites claude-opus-4-6 -> gpt-5.4,
    # so cyrenza.model_id on the span reflects the *served* id, not the
    # requested one. This test pins the span-emission contract, not the routing
    # layer (which churns per-session as credits/quota flip), so neutralise the
    # redirect to identity here. The redirect itself is covered elsewhere.
    from cyrenza.llm import registry as _reg
    monkeypatch.setattr(_reg, "live_equivalent_model", lambda m: m)

    model = ModelInfo(
        model_id="claude-opus-4-6",
        provider="anthropic",
        display_name="Claude Opus 4.6",
        context_window=200_000,
        max_output_tokens=16000,
        input_price_per_m=15.0,
        output_price_per_m=75.0,
        supports_thinking=False,
        supports_adaptive_thinking=False,
    )

    events, active_model, active_provider = await _p.stream_with_fallback(
        model=model,
        system_prompt="sys",
        messages=[{"role": "user", "content": "hi"}],
        tools=None,
        temperature=0.2,
        max_tokens=1024,
    )

    # Drain the generator (empty) so the span scope is fully released.
    async for _ in events:
        pass

    finished = in_memory_tracer.get_finished_spans()
    llm_spans = [s for s in finished if s.name == "llm.stream"]
    assert llm_spans, f"Expected llm.stream span; got {[s.name for s in finished]}"
    span = llm_spans[0]
    assert span.attributes.get("cyrenza.model_id") == "claude-opus-4-6"
    assert span.attributes.get("cyrenza.primary_provider") == "anthropic"
    assert span.attributes.get("cyrenza.outcome") == "primary"


@pytest.mark.asyncio
async def test_llm_stream_span_marks_all_providers_failed(in_memory_tracer, monkeypatch):
    from cyrenza.exceptions import AllProvidersFailedError
    from cyrenza.llm import providers as _p
    from cyrenza.llm.registry import ModelInfo
    from cyrenza.observability import circuit_breaker as _cb

    class _FailingBreaker:
        async def call(self, fn, *args, **kwargs):
            raise RuntimeError("provider down")

    monkeypatch.setattr(_cb, "get_breaker", lambda name: _FailingBreaker())
    monkeypatch.setattr(_p, "get_provider", lambda provider: object())
    monkeypatch.setattr(_p, "get_fallback_models", lambda primary: [])

    model = ModelInfo(
        model_id="claude-opus-4-6",
        provider="anthropic",
        display_name="Claude Opus 4.6",
        context_window=200_000,
        max_output_tokens=16000,
        input_price_per_m=15.0,
        output_price_per_m=75.0,
        supports_thinking=False,
        supports_adaptive_thinking=False,
    )

    with pytest.raises(AllProvidersFailedError):
        await _p.stream_with_fallback(
            model=model,
            system_prompt="sys",
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            temperature=0.2,
            max_tokens=1024,
        )

    finished = in_memory_tracer.get_finished_spans()
    llm_spans = [s for s in finished if s.name == "llm.stream"]
    assert llm_spans, "Expected llm.stream span even on all-providers-failed"
    assert llm_spans[0].attributes.get("cyrenza.outcome") == "all_providers_failed"
