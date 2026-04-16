"""Phase 5 — metadata + migration doc-anchor tests.

Verifies that the canonical `MEMORY_TYPES` list contains `user_profile`,
the decay half-life map is extended, and the metrics are registered.
"""

from __future__ import annotations

from pathlib import Path


class TestMemoryTypesConstant:
    def test_memory_types_registered(self):
        from cyrenza.memory.store import MEMORY_TYPES

        assert "user_profile" in MEMORY_TYPES
        # Existing values are preserved.
        for expected in ("fact", "entity", "decision", "preference", "task_status"):
            assert expected in MEMORY_TYPES

    def test_no_duplicates(self):
        from cyrenza.memory.store import MEMORY_TYPES

        assert len(MEMORY_TYPES) == len(set(MEMORY_TYPES))


class TestDecayHalfLives:
    def test_user_profile_has_long_half_life(self):
        from cyrenza.memory.recall import DECAY_HALF_LIVES

        assert DECAY_HALF_LIVES["user_profile"] == 180


class TestConsolidationMetrics:
    def test_success_counter_registered(self):
        from cyrenza.observability.metrics import (
            MEMORY_CONSOLIDATIONS_TOTAL,
            _METRICS_AVAILABLE,
        )
        assert _METRICS_AVAILABLE
        # Prometheus Counter strips the `_total` suffix from ._name — the
        # full metric name comes back with _total when collected.
        assert MEMORY_CONSOLIDATIONS_TOTAL._name == "cyrenza_memory_consolidations"

    def test_failure_counter_registered(self):
        from cyrenza.observability.metrics import (
            MEMORY_CONSOLIDATION_FAILURES_TOTAL,
            _METRICS_AVAILABLE,
        )
        assert _METRICS_AVAILABLE
        assert MEMORY_CONSOLIDATION_FAILURES_TOTAL._name == (
            "cyrenza_memory_consolidation_failures"
        )

    def test_record_helpers_callable(self):
        from cyrenza.observability.metrics import (
            record_memory_consolidation,
            record_memory_consolidation_failure,
        )
        # Must not raise.
        record_memory_consolidation("some-tenant")
        record_memory_consolidation_failure("some-tenant")


class TestSchedulerWiring:
    def test_scheduler_imports_new_jobs(self):
        """Source-level: scheduler_loop must invoke both Phase 5 jobs."""
        src = Path("cyrenza/scheduler/runner.py").read_text()
        assert "_run_memory_consolidation" in src
        assert "_run_user_profile_sync" in src
        assert "last_consolidation_run" in src
        assert "last_profile_sync" in src


class TestAlembicDocAnchor:
    def test_018_exists(self):
        p = Path("alembic/versions/018_user_profile_memory_type.py")
        assert p.exists()
        text = p.read_text()
        assert 'revision: str = "018"' in text
        assert 'down_revision' in text
