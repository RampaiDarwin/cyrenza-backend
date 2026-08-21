"""Tenant-sliced metrics + cardinality cap.

The new PR-I4 metric helpers route every ``tenant_id`` through
``cyrenza.observability.cardinality.tenant_label()`` so an unbounded
tenant population cannot blow up label cardinality. Once the cap is
hit, additional tenants bucket into ``_other_``.
"""

from __future__ import annotations

import pytest

from cyrenza.observability.cardinality import (
    OTHER_LABEL,
    TENANT_LABEL_CAP,
    TenantLabelCap,
    tenant_label,
)


@pytest.fixture(autouse=True)
def _reset_singleton_before_each_test():
    TENANT_LABEL_CAP.reset()
    yield
    TENANT_LABEL_CAP.reset()


class TestTenantLabelCap:
    def test_tracks_first_n_tenants_verbatim(self):
        cap = TenantLabelCap(max_tenants=3)
        assert cap.label("a") == "a"
        assert cap.label("b") == "b"
        assert cap.label("c") == "c"
        assert cap.tracked_count() == 3

    def test_buckets_extras_into_other(self):
        cap = TenantLabelCap(max_tenants=2)
        cap.label("a")
        cap.label("b")
        assert cap.label("c") == OTHER_LABEL
        assert cap.label("d") == OTHER_LABEL

    def test_repeat_tenant_stays_tracked(self):
        cap = TenantLabelCap(max_tenants=2)
        cap.label("a")
        cap.label("b")
        # Even though the cap is full, the already-tracked tenant returns its own label
        assert cap.label("a") == "a"
        assert cap.label("b") == "b"

    def test_empty_tenant_id_buckets_to_other(self):
        cap = TenantLabelCap(max_tenants=10)
        assert cap.label("") == OTHER_LABEL

    def test_reset_clears_tracked_set(self):
        cap = TenantLabelCap(max_tenants=2)
        cap.label("a")
        cap.label("b")
        cap.label("c")  # bucketed
        cap.reset()
        assert cap.label("c") == "c"  # now gets its own slot

    def test_constructor_rejects_zero_max(self):
        with pytest.raises(ValueError):
            TenantLabelCap(max_tenants=0)

    def test_module_level_helper_uses_singleton(self):
        first = tenant_label("singleton-test")
        # Second call to the same ID should return the same label.
        second = tenant_label("singleton-test")
        assert first == "singleton-test"
        assert second == "singleton-test"


class TestRecordHelpersApplyCap:
    """Record helpers must route their tenant_id through the cap."""

    def test_request_helper_labels_unknown_tenants_as_other(self):
        from cyrenza.observability.metrics import (
            _METRICS_AVAILABLE,
            REQUESTS_BY_TENANT_TOTAL,
            record_request_by_tenant,
        )
        if not _METRICS_AVAILABLE:
            pytest.skip("prometheus_client not installed")

        # Fill the cap — singleton defaults to 200.
        for i in range(205):
            tenant_label(f"tenant-{i}")

        # Now record a fresh tenant — should bucket to _other_.
        record_request_by_tenant(
            tenant_id="brand-new-tenant-beyond-cap",
            endpoint="/v1/chat/completions",
            status=200,
        )

        # Counters expose both a `_total` series and a `_created` gauge;
        # we only care about `_total` here.
        total_other = 0.0
        for metric in REQUESTS_BY_TENANT_TOTAL.collect():
            for sample in metric.samples:
                if (
                    sample.name.endswith("_total")
                    and sample.labels.get("tenant_id") == OTHER_LABEL
                ):
                    total_other += sample.value
        assert total_other >= 1

    def test_tool_duration_helper_records_with_capped_label(self):
        from cyrenza.observability.metrics import (
            _METRICS_AVAILABLE,
            TOOL_DURATION_BY_TENANT,
            record_tool_duration_by_tenant,
        )
        if not _METRICS_AVAILABLE:
            pytest.skip("prometheus_client not installed")

        record_tool_duration_by_tenant(
            tenant_id="tenant-visible",
            tool_name="deal_analysis",
            success=True,
            duration_seconds=0.42,
        )

        # Histograms expose `_bucket`, `_count`, `_sum` — check `_count`.
        sample_found = False
        for metric in TOOL_DURATION_BY_TENANT.collect():
            for sample in metric.samples:
                if (
                    sample.name.endswith("_count")
                    and sample.labels.get("tenant_id") == "tenant-visible"
                    and sample.labels.get("tool_name") == "deal_analysis"
                    and sample.value >= 1
                ):
                    sample_found = True
                    break
        assert sample_found, (
            "record_tool_duration_by_tenant did not produce the expected sample"
        )

    def test_llm_tokens_helper_splits_input_output(self):
        from cyrenza.observability.metrics import (
            _METRICS_AVAILABLE,
            LLM_TOKENS_BY_TENANT_TOTAL,
            record_llm_tokens_by_tenant,
        )
        if not _METRICS_AVAILABLE:
            pytest.skip("prometheus_client not installed")

        record_llm_tokens_by_tenant(
            tenant_id="tenant-tokens",
            model_id="claude-opus-4-6",
            input_tokens=100,
            output_tokens=50,
        )

        found_input = found_output = 0.0
        for metric in LLM_TOKENS_BY_TENANT_TOTAL.collect():
            for sample in metric.samples:
                if (
                    # Skip the _created gauge that every Counter emits —
                    # its value is a Unix timestamp, not a count.
                    not sample.name.endswith("_total")
                ):
                    continue
                if (
                    sample.labels.get("tenant_id") == "tenant-tokens"
                    and sample.labels.get("model_id") == "claude-opus-4-6"
                ):
                    if sample.labels.get("token_type") == "input":
                        found_input = sample.value
                    elif sample.labels.get("token_type") == "output":
                        found_output = sample.value
        assert found_input == 100
        assert found_output == 50
