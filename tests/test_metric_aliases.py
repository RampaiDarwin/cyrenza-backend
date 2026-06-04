"""Finishing item 3 — master-plan Prometheus metric aliases.

Asserts every metric name the master plan specified is registered and
every recorder helper is callable with safe defaults.
"""

from __future__ import annotations

import pytest


class TestMetricsRegistered:
    def test_artifact_synthesis_latency_seconds(self):
        from cyrenza.observability.metrics import (
            _METRICS_AVAILABLE,
            ARTIFACT_SYNTHESIS_LATENCY,
        )
        assert _METRICS_AVAILABLE
        # Histogram ._name drops the unit suffix
        assert ARTIFACT_SYNTHESIS_LATENCY._name == "artifact_synthesis_latency_seconds"

    def test_artifact_quality_score(self):
        from cyrenza.observability.metrics import ARTIFACT_QUALITY_SCORE
        assert ARTIFACT_QUALITY_SCORE._name == "artifact_quality_score"

    def test_artifact_word_count(self):
        from cyrenza.observability.metrics import ARTIFACT_WORD_COUNT
        assert ARTIFACT_WORD_COUNT._name == "artifact_word_count"

    def test_artifact_synthesis_retries_total(self):
        from cyrenza.observability.metrics import ARTIFACT_SYNTHESIS_RETRIES_TOTAL
        # Counter ._name strips the _total suffix
        assert ARTIFACT_SYNTHESIS_RETRIES_TOTAL._name == "artifact_synthesis_retries"

    def test_learning_edits_clustered_total(self):
        from cyrenza.observability.metrics import LEARNING_EDITS_CLUSTERED_TOTAL
        assert LEARNING_EDITS_CLUSTERED_TOTAL._name == "learning_edits_clustered"


class TestRecorderHelpers:
    def test_artifact_recorder_callable(self):
        from cyrenza.observability.metrics import record_artifact_synthesis_result

        # Doesn't raise; increments observable histograms/counters.
        record_artifact_synthesis_result(
            artifact_type="investment_memo",
            audience="board",
            latency_seconds=12.5,
            quality_score=0.85,
            word_count=4200,
            retried=False,
        )

    def test_artifact_recorder_ticks_retry_counter_when_retried(self):
        from cyrenza.observability.metrics import (
            ARTIFACT_SYNTHESIS_RETRIES_TOTAL,
            record_artifact_synthesis_result,
        )

        before = ARTIFACT_SYNTHESIS_RETRIES_TOTAL.labels(
            artifact_type="report",
        )._value.get()
        record_artifact_synthesis_result(
            artifact_type="report", audience="executive",
            latency_seconds=8.0, quality_score=0.75,
            word_count=3000, retried=True,
        )
        after = ARTIFACT_SYNTHESIS_RETRIES_TOTAL.labels(
            artifact_type="report",
        )._value.get()
        assert after == before + 1

    def test_artifact_recorder_does_not_tick_retry_on_first_try(self):
        from cyrenza.observability.metrics import (
            ARTIFACT_SYNTHESIS_RETRIES_TOTAL,
            record_artifact_synthesis_result,
        )

        before = ARTIFACT_SYNTHESIS_RETRIES_TOTAL.labels(
            artifact_type="memo",
        )._value.get()
        record_artifact_synthesis_result(
            artifact_type="memo", audience="client",
            latency_seconds=5.0, quality_score=0.90,
            word_count=2500, retried=False,
        )
        after = ARTIFACT_SYNTHESIS_RETRIES_TOTAL.labels(
            artifact_type="memo",
        )._value.get()
        assert after == before  # no increment without retried=True

    def test_learning_edits_clustered_recorder(self):
        from cyrenza.observability.metrics import (
            LEARNING_EDITS_CLUSTERED_TOTAL,
            record_learning_edits_clustered,
        )

        before = LEARNING_EDITS_CLUSTERED_TOTAL.labels(
            tenant_id="tfinish", edit_type="additions",
        )._value.get()
        record_learning_edits_clustered("tfinish", "additions", count=7)
        after = LEARNING_EDITS_CLUSTERED_TOTAL.labels(
            tenant_id="tfinish", edit_type="additions",
        )._value.get()
        assert after == before + 7


class TestCallSiteWiring:
    """Source-level checks that the recorder helpers are actually called at
    the documented integration points."""

    def test_engine_records_on_first_pass_success(self):
        from pathlib import Path

        src = Path("cyrenza/tools/artifact_synthesis/engine.py").read_text()
        assert "record_artifact_synthesis_result" in src
        # Must fire on BOTH the first-pass-pass and the retry-pass paths.
        assert src.count("record_artifact_synthesis_result") >= 2

    def test_edit_clustering_records(self):
        from pathlib import Path

        src = Path("cyrenza/learning/edit_clustering.py").read_text()
        assert "record_learning_edits_clustered" in src
