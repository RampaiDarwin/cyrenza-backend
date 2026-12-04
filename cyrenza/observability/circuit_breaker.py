"""
Async circuit breaker for external provider calls.
Prevents cascading timeouts when a provider is down.

States:
  CLOSED  (0) — Normal operation. Failures tracked.
  OPEN    (1) — Provider considered down. Calls fail-fast.
  HALF_OPEN (2) — Probe mode. Limited calls allowed to test recovery.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from enum import IntEnum
from typing import Any

import structlog

from cyrenza.observability.metrics import set_circuit_breaker_state

logger = structlog.get_logger(__name__)


class CircuitState(IntEnum):
    CLOSED = 0
    OPEN = 1
    HALF_OPEN = 2


class CircuitOpenError(Exception):
    """Raised when the circuit breaker is open and calls are rejected."""

    def __init__(self, name: str, retry_after: float):
        self.name = name
        self.retry_after = retry_after
        super().__init__(f"Circuit breaker '{name}' is OPEN. Retry after {retry_after:.0f}s.")


class AsyncCircuitBreaker:
    """
    In-memory async circuit breaker. One instance per external dependency.

    Usage:
        breaker = AsyncCircuitBreaker("anthropic", failure_threshold=5, reset_timeout=60)
        result = await breaker.call(some_async_function, arg1, arg2)
    """

    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        reset_timeout_seconds: float = 60,
        half_open_max_calls: int = 2,
    ):
        self.name = name
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout_seconds
        self.half_open_max_calls = half_open_max_calls

        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._last_failure_time: float = 0
        self._half_open_calls = 0
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        return self._state

    @property
    def is_closed(self) -> bool:
        return self._state == CircuitState.CLOSED

    @property
    def is_open(self) -> bool:
        return self._state == CircuitState.OPEN

    async def call(self, coro_func: Callable[..., Awaitable[Any]], *args, **kwargs) -> Any:
        """
        Execute an async call through the circuit breaker.
        Raises CircuitOpenError if the circuit is open and hasn't reset.
        """
        async with self._lock:
            self._maybe_transition_to_half_open()

            if self._state == CircuitState.OPEN:
                retry_after = self.reset_timeout - (time.monotonic() - self._last_failure_time)
                raise CircuitOpenError(self.name, max(0, retry_after))

            if self._state == CircuitState.HALF_OPEN:
                if self._half_open_calls >= self.half_open_max_calls:
                    raise CircuitOpenError(self.name, self.reset_timeout / 2)
                self._half_open_calls += 1

        # Execute outside the lock
        try:
            result = await coro_func(*args, **kwargs)
            await self._on_success()
            return result
        except (PermissionError, asyncio.CancelledError):
            # A caller's authorization or cancellation is not provider health.
            async with self._lock:
                if self._state == CircuitState.HALF_OPEN:
                    self._half_open_calls = max(0, self._half_open_calls - 1)
            raise
        # rationale: breaker state machine guard; defaults to OPEN on any internal error
        except Exception:
            await self._on_failure()
            raise

    async def _on_success(self) -> None:
        """Record a successful call. Reset to CLOSED if in HALF_OPEN."""
        async with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                logger.info("circuit_breaker_recovered", name=self.name)
                self._transition(CircuitState.CLOSED)
            self._failure_count = 0

    async def _on_failure(self) -> None:
        """Record a failed call. Open circuit if threshold exceeded."""
        async with self._lock:
            self._failure_count += 1
            self._last_failure_time = time.monotonic()

            if self._state == CircuitState.HALF_OPEN:
                logger.warning("circuit_breaker_half_open_failed", name=self.name)
                self._transition(CircuitState.OPEN)
            elif self._failure_count >= self.failure_threshold:
                logger.warning(
                    "circuit_breaker_opened",
                    name=self.name,
                    failures=self._failure_count,
                    threshold=self.failure_threshold,
                )
                self._transition(CircuitState.OPEN)

    def _maybe_transition_to_half_open(self) -> None:
        """Check if enough time has passed to probe the provider."""
        if self._state != CircuitState.OPEN:
            return
        elapsed = time.monotonic() - self._last_failure_time
        if elapsed >= self.reset_timeout:
            logger.info("circuit_breaker_half_open", name=self.name, elapsed_s=round(elapsed))
            self._transition(CircuitState.HALF_OPEN)
            self._half_open_calls = 0

    def _transition(self, new_state: CircuitState) -> None:
        self._state = new_state
        set_circuit_breaker_state(self.name, int(new_state))
        if new_state == CircuitState.CLOSED:
            self._failure_count = 0

    def reset(self) -> None:
        """Force reset to CLOSED. For testing or manual recovery."""
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._half_open_calls = 0
        set_circuit_breaker_state(self.name, 0)

    def force_state(self, state: CircuitState) -> None:
        """Operator break-glass: force the breaker into a specific state.

        Used by admin endpoints when automated recovery isn't enough —
        e.g. force OPEN to drain traffic from a known-bad provider before
        the failure-threshold fires, or force CLOSED to bypass an
        erroneously-opened breaker after fixing the upstream issue.
        """
        logger.warning(
            "circuit_breaker_force_state",
            name=self.name,
            from_state=self._state.name,
            to_state=state.name,
        )
        self._state = state
        if state == CircuitState.CLOSED:
            self._failure_count = 0
            self._half_open_calls = 0
        elif state == CircuitState.OPEN:
            # Anchor the reset timer on "now" so the standard probe path
            # takes over after ``reset_timeout`` elapses.
            self._last_failure_time = time.monotonic()
        set_circuit_breaker_state(self.name, int(state))

    def snapshot(self) -> dict[str, Any]:
        """Return a JSON-serialisable view for the admin list endpoint."""
        return {
            "name": self.name,
            "state": self._state.name,
            "failure_count": self._failure_count,
            "failure_threshold": self.failure_threshold,
            "reset_timeout_seconds": self.reset_timeout,
            "half_open_calls": self._half_open_calls,
            "seconds_since_last_failure": (
                round(time.monotonic() - self._last_failure_time, 1)
                if self._last_failure_time else None
            ),
        }


# ---------------------------------------------------------------------------
# Global breaker instances — one per external dependency
# ---------------------------------------------------------------------------

_breakers: dict[str, AsyncCircuitBreaker] = {}


def get_breaker(
    name: str,
    failure_threshold: int = 5,
    reset_timeout_seconds: float = 60,
) -> AsyncCircuitBreaker:
    """Get or create a circuit breaker by name."""
    if name not in _breakers:
        _breakers[name] = AsyncCircuitBreaker(
            name=name,
            failure_threshold=failure_threshold,
            reset_timeout_seconds=reset_timeout_seconds,
        )
    return _breakers[name]


def list_breakers() -> list[dict[str, Any]]:
    """Return snapshots of every registered breaker (sorted by name)."""
    return [b.snapshot() for b in sorted(_breakers.values(), key=lambda b: b.name)]


def reset_all_breakers() -> None:
    """Reset all circuit breakers. For testing."""
    for b in _breakers.values():
        b.reset()
    _breakers.clear()
