"""In-process health ledger for Cyrenza's durable worker drainers.

Task liveness alone is insufficient: the scheduler intentionally catches an
individual drainer failure so one broken queue does not kill every other queue.
This ledger records whether each load-bearing drainer last completed
successfully and when.  `/readyz` can therefore reject an alive-but-ineffective
process without exposing internal exception messages.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class RuntimeComponentState:
    ready: bool
    checked_at: float
    failure_type: str | None = None


class RuntimeReadinessLedger:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[str, RuntimeComponentState] = {}

    def mark_ready(self, component: str) -> None:
        self._mark(component, ready=True)

    def mark_failed(self, component: str, exc: BaseException | None = None) -> None:
        self._mark(
            component,
            ready=False,
            failure_type=exc.__class__.__name__ if exc is not None else "failed",
        )

    def _mark(
        self,
        component: str,
        *,
        ready: bool,
        failure_type: str | None = None,
    ) -> None:
        name = (component or "").strip()
        if not name:
            raise ValueError("runtime readiness component name is required")
        with self._lock:
            self._states[name] = RuntimeComponentState(
                ready=ready,
                checked_at=time.monotonic(),
                failure_type=failure_type,
            )

    def snapshot(self) -> dict[str, dict[str, object]]:
        now = time.monotonic()
        with self._lock:
            states = dict(self._states)
        return {
            name: {
                "status": "up" if state.ready else "down",
                "age_seconds": round(max(0.0, now - state.checked_at), 1),
                **(
                    {"failure_type": state.failure_type}
                    if state.failure_type
                    else {}
                ),
            }
            for name, state in sorted(states.items())
        }

    def is_fresh_and_ready(self, component: str, *, max_age: float) -> bool:
        with self._lock:
            state = self._states.get(component)
        return bool(
            state
            and state.ready
            and (time.monotonic() - state.checked_at) <= max_age
        )

    def reset(self) -> None:
        with self._lock:
            self._states.clear()


RUNTIME_READINESS = RuntimeReadinessLedger()


def mark_runtime_ready(component: str) -> None:
    RUNTIME_READINESS.mark_ready(component)


def mark_runtime_failed(
    component: str,
    exc: BaseException | None = None,
) -> None:
    RUNTIME_READINESS.mark_failed(component, exc)
