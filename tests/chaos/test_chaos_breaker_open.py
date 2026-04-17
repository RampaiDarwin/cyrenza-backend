"""Chaos test: circuit breaker forced open mid-request."""

from __future__ import annotations

import pytest

import cyrenza.models  # noqa: F401
from cyrenza.observability.circuit_breaker import (
    CircuitOpenError,
    CircuitState,
    get_breaker,
)

from .faults import circuit_breaker_open


@pytest.mark.chaos
def test_breaker_trips_to_open_state():
    """Inside the chaos context the breaker must actually be in OPEN."""
    with circuit_breaker_open(provider="anthropic") as breaker:
        assert breaker.state == CircuitState.OPEN, (
            f"Expected breaker OPEN, got {breaker.state!r}"
        )
        assert breaker.is_open is True


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_open_breaker_rejects_calls():
    """An open breaker must raise CircuitOpenError on the next call —
    that's the whole point of the breaker. Regression guard: this
    behaviour is the only thing standing between a degraded provider
    and a cascade of slow timeouts across the fleet."""
    async def _should_not_run():
        raise AssertionError("breaker let a call through while OPEN")

    with circuit_breaker_open(provider="anthropic") as breaker:
        with pytest.raises(CircuitOpenError):
            await breaker.call(_should_not_run)


@pytest.mark.chaos
def test_breaker_resets_after_context():
    """Leaving the chaos context must restore the breaker so other
    tests aren't contaminated by the fault injection."""
    with circuit_breaker_open(provider="anthropic"):
        pass

    breaker = get_breaker("anthropic")
    assert breaker.state == CircuitState.CLOSED, (
        f"Breaker not reset after chaos context: state={breaker.state!r}"
    )
