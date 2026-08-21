"""Phase 5 — per-tool rolling-window failure tracker.

The legacy ``consecutive_tool_errors`` counter in ``stream.py``
reset on any success, which meant a tool failing 2-out-of-3 rounds
in a flapping pattern never tripped any break: a single success
zeroed the counter. This tracker records a small per-tool ring of
failure timestamps and opens the circuit when the window is
saturated within a short wall-clock span.

Scope is **per-turn** (not persisted). A new turn gets a fresh
tracker — we do not want yesterday's Vault evidence failures to
short-circuit today's conversation. For cross-turn state see
``observability/circuit_breaker.py``.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class ToolCircuitTracker:
    """Per-turn, per-tool rolling-window failure tracker.

    Defaults (window_size=3, window_seconds=60) mean: 3 failures in
    60s opens the circuit. Chosen to be lenient enough to tolerate
    transient 5xx blips and strict enough to stop a hard-down tool
    from being retried six rounds in a row.
    """
    window_size: int = 3
    window_seconds: float = 60.0
    _failures: dict[str, deque[float]] = field(default_factory=dict)

    def record_success(self, tool_name: str) -> None:
        """Successes **do not** clear the failure window (that was the
        old bug — one success zeroed everything). They *do* expire
        failures older than the window when next queried.
        """
        # No-op: window-based expiry happens in ``record_failure`` and
        # ``is_open``. Keeping this method on the tracker surface so
        # the caller can stay symmetric and telemetry hooks can attach
        # here later.
        return None

    def record_failure(self, tool_name: str, now: float | None = None) -> bool:
        """Record a failure; return True iff this failure pushed the
        tool over the threshold (i.e. the circuit is now open).
        """
        now = now if now is not None else time.monotonic()
        buf = self._failures.setdefault(tool_name, deque(maxlen=self.window_size))
        buf.append(now)
        return self.is_open(tool_name, now=now)

    def is_open(self, tool_name: str, now: float | None = None) -> bool:
        """True iff the tool has ``window_size`` failures within
        ``window_seconds`` of ``now``.
        """
        buf = self._failures.get(tool_name)
        if not buf or len(buf) < self.window_size:
            return False
        now = now if now is not None else time.monotonic()
        # Expire anything outside the window from the left.
        while buf and (now - buf[0]) > self.window_seconds:
            buf.popleft()
        return len(buf) >= self.window_size
