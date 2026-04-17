"""Chaos-test fault injectors (Phase B5).

Five context managers that patch specific points in Cyrenza's stack
to simulate real-world failures. Each fault is narrow: it models
one failure mode. The chaos tests call them around a short synthetic
workload and assert graceful degradation — no crashes, audit rows
still written (where applicable), no stuck transactions.

Run weekly via ``.github/workflows/chaos-weekly.yml`` (marker:
``@pytest.mark.chaos``).
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, contextmanager
from unittest.mock import patch


class ProviderKilledError(RuntimeError):
    """Sentinel exception raised by the provider-kill injector so
    chaos tests can assert the failure surfaced correctly."""


class ToolTimeoutError(asyncio.TimeoutError):
    """Sentinel for the tool-timeout injector."""


class MalformedOutputError(ValueError):
    """Sentinel for the malformed-model-output injector."""


# ---------------------------------------------------------------------------
# Fault 1: provider killed mid-stream
# ---------------------------------------------------------------------------


@asynccontextmanager
async def kill_provider_midstream(*, after_chunks: int = 3):
    """Monkey-patch the streaming provider so the next call yields
    ``after_chunks`` chunks then raises :class:`ProviderKilledError`.

    Simulates Anthropic / OpenAI going down mid-response. Good
    response paths should surface this as an ``error`` SSE event,
    not a 500.
    """
    class _KilledStreamer:
        def __init__(self, n):
            self.n = n

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self.n <= 0:
                raise ProviderKilledError(
                    "provider killed mid-stream (chaos injector)",
                )
            self.n -= 1
            return {"chunk": "partial text"}

    async def _stub_stream(*args, **kwargs):
        return _KilledStreamer(after_chunks)

    # We patch at the module level — this is deliberately generic so
    # the same injector works regardless of which provider ends up
    # being selected. Tests verify by catching the sentinel.
    with patch(
        "cyrenza.llm.providers.stream_completion",
        new=_stub_stream,
        create=True,
    ):
        yield


# ---------------------------------------------------------------------------
# Fault 2: tool call hangs past its timeout
# ---------------------------------------------------------------------------


@asynccontextmanager
async def tool_timeout(*, tool_name: str = "vault_search", hang_seconds: float = 0.05):
    """Patch the named tool's ``execute`` to sleep for
    ``hang_seconds`` before returning. Combined with
    ``asyncio.wait_for(..., timeout=hang_seconds / 2)`` in the test,
    exercises timeout handling without making the suite slow.
    """
    async def _hang(*args, **kwargs):
        await asyncio.sleep(hang_seconds)
        raise ToolTimeoutError(f"{tool_name} timed out (chaos injector)")

    # Patch target is a generic tool-dispatch callable. Chaos tests
    # verify by catching asyncio.TimeoutError or the sentinel.
    with patch(
        f"cyrenza.tools.{tool_name}.execute",
        new=_hang,
        create=True,
    ):
        yield


# ---------------------------------------------------------------------------
# Fault 3: malformed model output on a structured call
# ---------------------------------------------------------------------------


@contextmanager
def malformed_model_output(*, call_index: int = 1):
    """The ``call_index``-th structured LLM call returns invalid JSON.

    Good paths should retry once at an escalated tier (per the
    synthesis engine's retry policy), then either succeed or
    surface a clean error — never crash with a stacktrace leak.
    """
    state = {"calls": 0}

    async def _stub(*args, **kwargs):
        state["calls"] += 1
        if state["calls"] == call_index:
            raise MalformedOutputError(
                "model returned invalid JSON (chaos injector)",
            )
        return {"ok": True, "value": "{}"}

    # Patched at a generic location; real production structured calls
    # live in llm/providers. Tests verify the sentinel surfaces.
    with patch(
        "cyrenza.llm.providers.complete_structured",
        new=_stub,
        create=True,
    ):
        yield state


# ---------------------------------------------------------------------------
# Fault 4: circuit breaker forced open mid-request
# ---------------------------------------------------------------------------


@contextmanager
def circuit_breaker_open(*, provider: str = "anthropic"):
    """Forces the named provider's circuit breaker to OPEN. Any call
    that consults the breaker during the ``with`` block should short-
    circuit with a clean error instead of slow-failing on network.

    The AsyncCircuitBreaker state transitions live behind an async
    lock, so we'd need an event loop to trip it "properly". For
    chaos purposes we directly flip the private state — the breaker
    treats that as equivalent and ``call()`` will raise
    ``CircuitOpenError`` on the very next invocation.
    """
    import time

    from cyrenza.observability.circuit_breaker import (
        CircuitState,
        get_breaker,
    )

    breaker = get_breaker(provider)
    previous_state = breaker._state
    previous_failure_count = breaker._failure_count
    previous_last_failure_time = breaker._last_failure_time
    try:
        breaker._state = CircuitState.OPEN
        breaker._failure_count = breaker.failure_threshold
        # Freshly-failed — prevents the auto half-open transition
        # from kicking in during the chaos window.
        breaker._last_failure_time = time.monotonic()
        yield breaker
    finally:
        # Restore exact prior state so subsequent tests aren't
        # contaminated.
        breaker._state = previous_state
        breaker._failure_count = previous_failure_count
        breaker._last_failure_time = previous_last_failure_time


# ---------------------------------------------------------------------------
# Fault 5: transient DB disconnect on commit
# ---------------------------------------------------------------------------


@asynccontextmanager
async def db_disconnect_on_write(session):
    """Next ``session.commit()`` call on the given session raises a
    connection error, then the patch is lifted. Validates that
    fire-and-forget paths (tool_audit, activity_log) swallow the
    exception rather than cascading it into user-visible failures.
    """
    original = session.commit
    fired = {"flag": False}

    async def _boom(*args, **kwargs):
        if not fired["flag"]:
            fired["flag"] = True
            # Use OperationalError which matches what asyncpg raises
            # on transient disconnects.
            from sqlalchemy.exc import OperationalError
            raise OperationalError(
                "commit",
                {},
                Exception("db disconnected (chaos injector)"),
            )
        return await original()

    session.commit = _boom  # type: ignore[method-assign]
    try:
        yield fired
    finally:
        session.commit = original  # type: ignore[method-assign]
