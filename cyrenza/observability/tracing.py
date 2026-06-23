"""
Centralized OpenTelemetry tracing. Replaces inline _get_tracer() in stream.py.
No-op when otel_enabled=False or opentelemetry not installed.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

_tracer: Any = None
_initialized = False


def init_tracing(otel_enabled: bool = False, endpoint: str = "") -> None:
    """Initialize OTel tracer. Called once at app startup."""
    global _tracer, _initialized

    if _initialized:
        return
    _initialized = True

    if not otel_enabled:
        _tracer = None
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider()
        if endpoint:
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        trace.set_tracer_provider(provider)
        _tracer = trace.get_tracer("cyrenza")
        logger.info("tracing_initialized", endpoint=endpoint or "in-memory")

    except ImportError:
        _tracer = None
        logger.debug("opentelemetry not installed — tracing disabled")
    # rationale: tracer init best-effort; degrade to no-op tracer on any error
    except Exception as e:
        _tracer = None
        logger.warning("tracing_init_failed", error=str(e))


def get_tracer() -> Any:
    """Return the global tracer (or None if tracing disabled)."""
    return _tracer


@contextmanager
def span(name: str, attributes: dict[str, Any] | None = None):
    """Context manager for creating a trace span. No-op when tracing disabled."""
    if _tracer is None:
        yield None
        return

    with _tracer.start_as_current_span(name) as s:
        if attributes:
            for k, v in attributes.items():
                s.set_attribute(k, v)
        yield s


def start_span(name: str, attributes: dict[str, Any] | None = None) -> Any:
    """Start a span manually (caller must call span.end()). Returns None if disabled."""
    if _tracer is None:
        return None
    s = _tracer.start_span(name)
    if attributes:
        for k, v in attributes.items():
            s.set_attribute(k, v)
    return s
