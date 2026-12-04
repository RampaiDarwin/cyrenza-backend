"""R10 — per-request cost accumulator + histogram.

Verifies:
* Two ``accumulate_request_cost`` calls under the same ``request_id``
  fold into a single histogram observation on flush.
* The label set matches the plan contract: ``tenant_id`` passes
  through ``TENANT_LABEL_CAP``, ``outcome`` reflects the status class.
* Calling flush for an unseen ``request_id`` is a safe no-op.
* ``accumulate_request_cost`` without a bound ``request_id`` no-ops
  (does not crash, does not create an entry).
"""

from __future__ import annotations

import pytest
import structlog

from cyrenza.observability import metrics as metrics_mod
from cyrenza.observability.cardinality import tenant_label
from cyrenza.observability.metrics import (
    _METRICS_AVAILABLE,
    REQUEST_COST_ACCUMULATOR_SIZE,
    REQUEST_COST_USD,
    accumulate_request_cost,
    flush_request_cost,
)


def _sample_for(labels: dict, suffix: str) -> float:
    """Read the histogram ``*_sum`` / ``*_count`` sample for the given
    label combination. Uses ``collect()`` so it's resilient to
    prometheus_client internal API shifts across versions."""
    # Ensure the label series exists before reading.
    REQUEST_COST_USD.labels(**labels)
    for family in REQUEST_COST_USD.collect():
        for sample in family.samples:
            if not sample.name.endswith(suffix):
                continue
            if all(sample.labels.get(k) == v for k, v in labels.items()):
                return float(sample.value)
    return 0.0


def _sum_for(labels: dict) -> float:
    return _sample_for(labels, "_sum")


def _count_for(labels: dict) -> float:
    return _sample_for(labels, "_count")


@pytest.fixture(autouse=True)
def _clear_accumulator():
    """Each test gets a fresh accumulator so ordering doesn't matter."""
    metrics_mod._request_cost_accumulator.clear()
    structlog.contextvars.clear_contextvars()
    yield
    metrics_mod._request_cost_accumulator.clear()
    structlog.contextvars.clear_contextvars()


@pytest.mark.skipif(not _METRICS_AVAILABLE, reason="prometheus_client missing")
@pytest.mark.asyncio
async def test_two_accumulations_fold_into_one_observation():
    request_id = "r10-test-001"
    structlog.contextvars.bind_contextvars(request_id=request_id)

    labels = {
        "tenant_id": tenant_label("tenant-abc"),
        "agent_id": "contract-review",
        "outcome": "ok",
    }
    sum_before = _sum_for(labels)
    count_before = _count_for(labels)

    await accumulate_request_cost(0.01, agent_id="contract-review", tenant_id="tenant-abc")
    await accumulate_request_cost(0.04, agent_id="contract-review", tenant_id="tenant-abc")

    await flush_request_cost(request_id, outcome="ok")

    assert _count_for(labels) - count_before == pytest.approx(1.0)
    assert _sum_for(labels) - sum_before == pytest.approx(0.05, rel=1e-6)
    assert request_id not in metrics_mod._request_cost_accumulator


@pytest.mark.skipif(not _METRICS_AVAILABLE, reason="prometheus_client missing")
@pytest.mark.asyncio
async def test_flush_unknown_request_id_is_noop():
    # No prior accumulate — flush should silently no-op.
    await flush_request_cost("never-seen-request", outcome="ok")
    assert "never-seen-request" not in metrics_mod._request_cost_accumulator


@pytest.mark.skipif(not _METRICS_AVAILABLE, reason="prometheus_client missing")
@pytest.mark.asyncio
async def test_accumulate_without_request_id_is_noop():
    # No request_id bound to contextvars — accumulate should no-op.
    structlog.contextvars.clear_contextvars()
    await accumulate_request_cost(0.50, agent_id="any", tenant_id="any")
    assert len(metrics_mod._request_cost_accumulator) == 0


@pytest.mark.skipif(not _METRICS_AVAILABLE, reason="prometheus_client missing")
@pytest.mark.asyncio
async def test_error_outcome_label_routes_separately():
    request_id = "r10-test-err"
    structlog.contextvars.bind_contextvars(request_id=request_id)

    err_labels = {
        "tenant_id": tenant_label("tenant-xyz"),
        "agent_id": "_none_",
        "outcome": "error",
    }
    count_before = _count_for(err_labels)

    await accumulate_request_cost(0.002, agent_id=None, tenant_id="tenant-xyz")
    await flush_request_cost(request_id, outcome="error")

    assert _count_for(err_labels) - count_before == pytest.approx(1.0)


@pytest.mark.skipif(not _METRICS_AVAILABLE, reason="prometheus_client missing")
@pytest.mark.asyncio
async def test_accumulator_size_gauge_tracks_live_entries():
    structlog.contextvars.bind_contextvars(request_id="r10-gauge-a")
    await accumulate_request_cost(0.01, agent_id="a", tenant_id="t")
    size_after_a = REQUEST_COST_ACCUMULATOR_SIZE._value.get()

    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id="r10-gauge-b")
    await accumulate_request_cost(0.01, agent_id="b", tenant_id="t")
    size_after_b = REQUEST_COST_ACCUMULATOR_SIZE._value.get()

    assert size_after_b >= size_after_a

    await flush_request_cost("r10-gauge-a", outcome="ok")
    await flush_request_cost("r10-gauge-b", outcome="ok")
    assert REQUEST_COST_ACCUMULATOR_SIZE._value.get() <= size_after_a
