"""Audit follow-through fixes — Plan-3 Item #3.

Closes 4 blockers + 1 major surfaced by the 304-file bundle audit:

* ``artifact_preview.generate_preview`` now refuses to mutate an
  artifact whose ``tenant_id`` doesn't match the caller's
  ``tenant_id`` (defense-in-depth for the background-task spawn).
* Three record helpers in ``cyrenza.observability.metrics`` now route
  ``tenant_id`` through ``tenant_label()`` so unbounded tenant
  populations don't blow up Prometheus label cardinality.
* ``GET /v1/users/me/export-data`` no longer echoes the raw exception
  string back to the client (the exception path through
  ``generate_user_export`` touches storage paths + file IO that can
  carry PII or internal infrastructure detail).

Each fix gets two layers: a behaviour test where feasible, and an
AST-pinning test that fails if a future refactor regresses the
guarantee.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CYRENZA = REPO_ROOT / "cyrenza"


# ---------------------------------------------------------------------------
# B1 — artifact_preview.py cross-tenant mutation guard
# ---------------------------------------------------------------------------


class TestArtifactPreviewTenantGuard:
    """generate_preview must verify artifact.tenant_id == caller tenant_id
    before mutating preview_url. Without this, a misrouted background task
    (or a future caller bug) could mutate another tenant's row."""

    def test_source_has_tenant_id_equality_guard(self):
        """AST-pinning: the equality check must be present in the file."""
        src = (CYRENZA / "tools" / "artifact_preview.py").read_text()
        # The literal guard form — kept stable so a refactor that drops
        # the comparison is caught here.
        assert "artifact.tenant_id == tenant_id" in src, (
            "artifact_preview.generate_preview must compare "
            "artifact.tenant_id against the caller's tenant_id "
            "before mutating the row."
        )

    def test_source_logs_tenant_mismatch_when_detected(self):
        """When a mismatch IS detected, ops must see it. The warning log
        line is the only signal a misrouted task ever happened."""
        src = (CYRENZA / "tools" / "artifact_preview.py").read_text()
        assert "artifact_preview_tenant_mismatch" in src, (
            "Tenant mismatch must emit a warning log so ops can detect "
            "misrouted background tasks."
        )


# ---------------------------------------------------------------------------
# B2/B3/B4 — record_* helpers route through tenant_label()
# ---------------------------------------------------------------------------


class TestMetricsTenantLabelDiscipline:
    """Three legacy helpers passed raw tenant_id straight to
    ``.labels(tenant_id=...)``, bypassing the cardinality cap. Per-helper
    behaviour tests below; the AST gate at the bottom of this file
    enforces the convention going forward.
    """

    @pytest.fixture(autouse=True)
    def _reset_cap(self):
        from cyrenza.observability.cardinality import TENANT_LABEL_CAP
        TENANT_LABEL_CAP.reset()
        yield
        TENANT_LABEL_CAP.reset()

    def test_record_memory_consolidation_buckets_overflow_to_other(self):
        from cyrenza.observability.cardinality import OTHER_LABEL, tenant_label
        from cyrenza.observability.metrics import (
            MEMORY_CONSOLIDATIONS_TOTAL,
            _METRICS_AVAILABLE,
            record_memory_consolidation,
        )
        if not _METRICS_AVAILABLE:
            pytest.skip("prometheus_client not installed")

        # Saturate the singleton cap (default 200).
        for i in range(205):
            tenant_label(f"tenant-{i}")

        record_memory_consolidation("brand-new-tenant-beyond-cap")

        total_other = 0.0
        for metric in MEMORY_CONSOLIDATIONS_TOTAL.collect():
            for s in metric.samples:
                if (
                    s.name.endswith("_total")
                    and s.labels.get("tenant_id") == OTHER_LABEL
                ):
                    total_other += s.value
        assert total_other >= 1, (
            "record_memory_consolidation must cap overflow to _other_; "
            "the raw tenant_id otherwise creates unbounded cardinality."
        )

    def test_record_memory_consolidation_failure_buckets_overflow_to_other(self):
        from cyrenza.observability.cardinality import OTHER_LABEL, tenant_label
        from cyrenza.observability.metrics import (
            MEMORY_CONSOLIDATION_FAILURES_TOTAL,
            _METRICS_AVAILABLE,
            record_memory_consolidation_failure,
        )
        if not _METRICS_AVAILABLE:
            pytest.skip("prometheus_client not installed")

        for i in range(205):
            tenant_label(f"failtenant-{i}")

        record_memory_consolidation_failure("overflow-tenant")

        total_other = 0.0
        for metric in MEMORY_CONSOLIDATION_FAILURES_TOTAL.collect():
            for s in metric.samples:
                if (
                    s.name.endswith("_total")
                    and s.labels.get("tenant_id") == OTHER_LABEL
                ):
                    total_other += s.value
        assert total_other >= 1

    def test_record_learning_edits_clustered_buckets_overflow_to_other(self):
        from cyrenza.observability.cardinality import OTHER_LABEL, tenant_label
        from cyrenza.observability.metrics import (
            LEARNING_EDITS_CLUSTERED_TOTAL,
            _METRICS_AVAILABLE,
            record_learning_edits_clustered,
        )
        if not _METRICS_AVAILABLE:
            pytest.skip("prometheus_client not installed")

        for i in range(205):
            tenant_label(f"learntenant-{i}")

        record_learning_edits_clustered(
            tenant_id="overflow-learn-tenant", edit_type="rephrase",
        )

        total_other = 0.0
        for metric in LEARNING_EDITS_CLUSTERED_TOTAL.collect():
            for s in metric.samples:
                if (
                    s.name.endswith("_total")
                    and s.labels.get("tenant_id") == OTHER_LABEL
                ):
                    total_other += s.value
        assert total_other >= 1


# ---------------------------------------------------------------------------
# M1 — gdpr.py export-data error sanitisation
# ---------------------------------------------------------------------------


class TestGdprExportErrorSanitisation:
    """The /v1/users/me/export-data endpoint used to interpolate the raw
    exception into the 500 response. ``generate_user_export`` touches
    storage paths, file IO, and embedding data — any of those can carry
    PII or infra detail."""

    def test_source_does_not_interpolate_exception_into_http_detail(self):
        src = (CYRENZA / "routers" / "gdpr.py").read_text()
        # Pin the absence of the regression. The previous form was:
        #   raise HTTPException(500, f"Export failed: {str(e)[:200]}")
        assert 'f"Export failed: {str(e)' not in src, (
            "gdpr.py must not interpolate exception detail into the "
            "client-visible 500 message — log server-side and return a "
            "generic message instead."
        )

    def test_source_logs_export_failure_server_side(self):
        """The exception detail still has to land somewhere — confirm
        the warning log line exists so ops can investigate failures."""
        src = (CYRENZA / "routers" / "gdpr.py").read_text()
        assert "gdpr_export_failed" in src, (
            "Server-side log line must capture the exception detail."
        )


# ---------------------------------------------------------------------------
# CI gate — every record_*(tenant_id=..., ...) helper in metrics.py
# must route the tenant_id through tenant_label() before .labels()
# ---------------------------------------------------------------------------


METRICS_FILE = CYRENZA / "observability" / "metrics.py"

# Functions that receive a `tenant_id` parameter but don't actually pass
# it to a Prometheus label (e.g. they only forward to another helper that
# already caps). Add to this allowlist with a # rationale: ... comment.
_TENANT_LABEL_GATE_ALLOWLIST: set[str] = set()


def _record_functions_with_tenant_id_param() -> list[ast.FunctionDef]:
    """Walk metrics.py and return every top-level ``def record_*`` whose
    signature includes a ``tenant_id`` parameter."""
    tree = ast.parse(METRICS_FILE.read_text())
    out: list[ast.FunctionDef] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        if not node.name.startswith("record_"):
            continue
        param_names = {a.arg for a in node.args.args}
        if "tenant_id" not in param_names:
            continue
        out.append(node)
    return out


def _function_calls_tenant_label(fn: ast.FunctionDef) -> bool:
    """True if the function body invokes ``tenant_label(...)``."""
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Name) and f.id == "tenant_label":
            return True
        if isinstance(f, ast.Attribute) and f.attr == "tenant_label":
            return True
    return False


def test_every_record_helper_with_tenant_id_routes_through_cap():
    """CI gate. Any ``record_*(tenant_id=..., ...)`` helper that bypasses
    ``tenant_label()`` lets unbounded tenant populations blow up
    Prometheus label cardinality.

    The bug Plan-3 Item #3 fixed regressed three legacy helpers
    (``record_memory_consolidation``, ``record_memory_consolidation_failure``,
    ``record_learning_edits_clustered``). Adding new helpers without the
    cap would silently re-introduce the same risk; this gate catches
    that at PR time.
    """
    failures: list[str] = []
    for fn in _record_functions_with_tenant_id_param():
        if fn.name in _TENANT_LABEL_GATE_ALLOWLIST:
            continue
        if not _function_calls_tenant_label(fn):
            failures.append(
                f"cyrenza/observability/metrics.py:{fn.lineno} — "
                f"`{fn.name}` accepts tenant_id but does not call "
                "tenant_label() before .labels(). Wrap the label so "
                "Prometheus cardinality stays bounded, or add the "
                "function name to the allowlist with a rationale."
            )
    assert not failures, (
        "Tenant-label cardinality discipline regressed:\n"
        + "\n".join(failures)
    )
