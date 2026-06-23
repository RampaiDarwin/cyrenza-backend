"""
Phase 5 — per-turn per-tool rolling-window circuit tracker.

The old ``consecutive_tool_errors`` counter reset on any success.
That hid a very common pattern: a tool that fails 2 out of 3 times
could keep being invoked because a single success (often on a
different, unrelated tool) zeroed the counter. The per-tool rolling
window catches that.
"""
from __future__ import annotations

from cyrenza.pipeline.tool_circuit import ToolCircuitTracker


def test_new_tracker_reports_all_tools_closed():
    tracker = ToolCircuitTracker()
    assert tracker.is_open("vault_search") is False
    assert tracker.is_open("web_search") is False


def test_three_failures_open_the_circuit():
    tracker = ToolCircuitTracker(window_size=3, window_seconds=60)
    # First two failures: still closed.
    assert tracker.record_failure("web_search", now=0.0) is False
    assert tracker.record_failure("web_search", now=1.0) is False
    # Third failure inside the window: opens.
    assert tracker.record_failure("web_search", now=2.0) is True
    assert tracker.is_open("web_search", now=2.0) is True


def test_failures_outside_window_do_not_open():
    tracker = ToolCircuitTracker(window_size=3, window_seconds=60)
    tracker.record_failure("web_search", now=0.0)
    tracker.record_failure("web_search", now=10.0)
    # This third failure is >60s after the first, so the window
    # slides forward and we still only have two failures inside it.
    assert tracker.record_failure("web_search", now=100.0) is False
    assert tracker.is_open("web_search", now=100.0) is False


def test_per_tool_independence():
    tracker = ToolCircuitTracker()
    tracker.record_failure("web_search", now=0.0)
    tracker.record_failure("web_search", now=1.0)
    tracker.record_failure("web_search", now=2.0)
    # web_search is open but vault_search must stay closed.
    assert tracker.is_open("web_search", now=2.0) is True
    assert tracker.is_open("vault_search", now=2.0) is False


def test_success_does_not_clear_window():
    """The *key* phase-5 bug fix: a success in between failures must
    not clear the failure window. Otherwise a tool flapping 2-out-
    of-3 never opens the circuit.
    """
    tracker = ToolCircuitTracker(window_size=3, window_seconds=60)
    tracker.record_failure("web_search", now=0.0)
    tracker.record_failure("web_search", now=1.0)
    tracker.record_success("web_search")  # legacy counter would zero here
    # Third failure still opens — because the window did NOT reset.
    assert tracker.record_failure("web_search", now=2.0) is True


def test_window_slides_naturally():
    """Old failures drop off as wall clock advances past window_seconds."""
    tracker = ToolCircuitTracker(window_size=3, window_seconds=10)
    tracker.record_failure("vault_search", now=0.0)
    tracker.record_failure("vault_search", now=1.0)
    tracker.record_failure("vault_search", now=2.0)
    assert tracker.is_open("vault_search", now=2.0) is True

    # 30 seconds later, all three failures are outside the window.
    assert tracker.is_open("vault_search", now=30.0) is False
