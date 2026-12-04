from __future__ import annotations

import time

import pytest

from cyrenza.observability.runtime_readiness import RuntimeReadinessLedger


def test_runtime_readiness_tracks_success_failure_and_safe_failure_type():
    ledger = RuntimeReadinessLedger()
    ledger.mark_ready("tabular_recovery")
    assert ledger.is_fresh_and_ready("tabular_recovery", max_age=5) is True

    ledger.mark_failed("tabular_recovery", RuntimeError("secret DSN"))
    state = ledger.snapshot()["tabular_recovery"]
    assert state["status"] == "down"
    assert state["failure_type"] == "RuntimeError"
    assert "secret" not in str(state)
    assert ledger.is_fresh_and_ready("tabular_recovery", max_age=5) is False


def test_runtime_readiness_rejects_missing_and_stale_components(monkeypatch):
    ledger = RuntimeReadinessLedger()
    assert ledger.is_fresh_and_ready("stream_recovery", max_age=5) is False
    ledger.mark_ready("stream_recovery")
    current = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: current + 10)
    assert ledger.is_fresh_and_ready("stream_recovery", max_age=5) is False


def test_runtime_readiness_rejects_blank_component():
    ledger = RuntimeReadinessLedger()
    with pytest.raises(ValueError):
        ledger.mark_ready(" ")
