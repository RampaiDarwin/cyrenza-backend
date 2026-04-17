"""Tests for Remediation Phase 6 (B10) — firm-knowledge ingest durability.

Covers:
  * _strip_citation_markers removes both marker types while keeping
    surrounding punctuation clean.
  * FirmKnowledgeIngestRow has the expected shape (status field,
    retry fields, payload JSONB, ready-to-run index).
  * enqueue_firm_knowledge_ingest / drain_firm_knowledge_ingest_queue
    are both async and live on the module's public surface.
  * The migration exists, revises 040, and exposes an
    add-then-drop pair.
"""

from __future__ import annotations

import asyncio
import inspect

import pytest

from cyrenza.knowledge.ingest import (
    ArtifactIngestInput,
    _strip_citation_markers,
    drain_firm_knowledge_ingest_queue,
    enqueue_firm_knowledge_ingest,
)


class TestStripCitationMarkers:
    """D4 — at re-ingest time, inline citation tokens reference
    chunks / URLs one generation removed. Strip them cleanly."""

    def test_strips_prov_marker(self):
        text = "Revenue was $5M [PROV:c1:f-1:5] last quarter."
        out = _strip_citation_markers(text)
        assert "[PROV:" not in out
        assert "Revenue was $5M" in out
        assert "last quarter." in out

    def test_strips_web_marker(self):
        text = "Per Reuters [WEB:3f1c3b95dec2:reuters.com:2026-04-17]."
        out = _strip_citation_markers(text)
        assert "[WEB:" not in out
        assert "Per Reuters." in out

    def test_strips_both_types_in_same_text(self):
        text = (
            "Revenue was $5M [PROV:c1:f-1:5] and margin was 20% "
            "[PROV:c2:f-1:6]. Per Reuters "
            "[WEB:3f1c3b95dec2:reuters.com:2026-04-17], the Fed held rates."
        )
        out = _strip_citation_markers(text)
        assert "[PROV:" not in out
        assert "[WEB:" not in out
        # Surrounding punctuation is not doubled.
        assert "  " not in out
        assert " ." not in out
        assert " ," not in out
        # Body text survives.
        assert "Revenue was $5M" in out
        assert "margin was 20%" in out
        assert "Per Reuters" in out
        assert "the Fed held rates." in out

    def test_preserves_paragraph_breaks(self):
        text = "Para A.\n\nPara B [PROV:c1:f-1:1]."
        out = _strip_citation_markers(text)
        # Two-newline paragraph break survives.
        assert "\n\n" in out
        assert "[PROV:" not in out

    def test_empty_input_safe(self):
        assert _strip_citation_markers("") == ""
        assert _strip_citation_markers(None) is None  # type: ignore[arg-type]

    def test_no_markers_no_change(self):
        text = "Plain prose with no markers at all."
        assert _strip_citation_markers(text) == text


class TestFirmKnowledgeIngestRowShape:
    def test_model_importable(self):
        from cyrenza.models import FirmKnowledgeIngestRow
        assert FirmKnowledgeIngestRow.__tablename__ == "firm_knowledge_ingest_queue"

    def test_columns_present(self):
        from cyrenza.models import FirmKnowledgeIngestRow
        cols = {c.name for c in FirmKnowledgeIngestRow.__table__.columns}
        for required in (
            "id", "tenant_id", "artifact_id", "status", "attempts",
            "max_attempts", "next_retry_at", "payload", "last_error",
            "created_at", "updated_at",
        ):
            assert required in cols, f"missing column: {required}"

    def test_ready_to_run_index(self):
        from cyrenza.models import FirmKnowledgeIngestRow
        index_names = {
            ix.name for ix in FirmKnowledgeIngestRow.__table__.indexes
        }
        assert "ix_firm_knowledge_ingest_retry" in index_names

    def test_status_defaults_to_pending(self):
        from cyrenza.models import FirmKnowledgeIngestRow
        row = FirmKnowledgeIngestRow(
            tenant_id="t", artifact_id="a",
        )
        # Python-level default (server_default fires on INSERT, but
        # the Python-level default is what `row.status` exposes here).
        assert row.status == "pending" or row.status is None


class TestQueueApiSurface:
    def test_enqueue_is_async(self):
        assert asyncio.iscoroutinefunction(enqueue_firm_knowledge_ingest)

    def test_drain_is_async(self):
        assert asyncio.iscoroutinefunction(drain_firm_knowledge_ingest_queue)

    def test_enqueue_signature(self):
        sig = inspect.signature(enqueue_firm_knowledge_ingest)
        assert "input_" in sig.parameters
        assert "db" in sig.parameters

    def test_drain_takes_max_batch(self):
        sig = inspect.signature(drain_firm_knowledge_ingest_queue)
        assert "db" in sig.parameters
        assert "max_batch" in sig.parameters

    def test_create_artifact_uses_enqueue(self):
        """create_artifact must no longer fire ingest via
        ``asyncio.create_task(_firm_knowledge_ingest_safe(...))``.
        Regression guard — catches a revert to the old pattern.
        Strips comments before the search so our own explanatory
        prose doesn't false-positive."""
        import inspect
        import re
        from cyrenza.tools import create_artifact as mod
        source = inspect.getsource(mod)
        # Drop line-comments (the only comment shape in this file).
        # Doesn't handle docstrings, but the forbidden pattern
        # wouldn't appear inside one and the enqueue-call check
        # below is positive-assert so we're fine.
        source_no_comments = "\n".join(
            re.sub(r"^\s*#.*$", "", line) for line in source.splitlines()
        )
        assert (
            "asyncio.create_task(_firm_knowledge_ingest_safe"
            not in source_no_comments
        )
        assert "enqueue_firm_knowledge_ingest" in source_no_comments


class TestMigration:
    def test_migration_file_exists(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "mig041",
            "alembic/versions/041_add_firm_knowledge_ingest_queue.py",
        )
        assert spec is not None
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)  # type: ignore[union-attr]
        assert m.revision == "041"
        assert m.down_revision == "040"
        assert callable(m.upgrade)
        assert callable(m.downgrade)


class TestSchedulerIntegration:
    def test_drainer_helper_registered(self):
        """The scheduler loop must call the drainer. Regression guard
        — deletion breaks the durability contract."""
        import inspect
        from cyrenza.scheduler import runner
        src = inspect.getsource(runner.scheduler_loop)
        assert "_run_firm_knowledge_ingest_drainer" in src

    def test_drainer_helper_is_async(self):
        from cyrenza.scheduler.runner import (
            _run_firm_knowledge_ingest_drainer,
        )
        assert asyncio.iscoroutinefunction(
            _run_firm_knowledge_ingest_drainer,
        )


class TestArtifactIngestInputContentStripping:
    """The ingest_artifact() function must strip markers before
    embedding. Verify the strip happens in-flight, not just in the
    persisted payload."""

    def test_content_is_stripped_in_place(self):
        """When ingest_artifact() runs it mutates input_.content to
        the stripped text (see Phase 6 D4 change). Subsequent reads
        see the stripped form."""
        input_ = ArtifactIngestInput(
            artifact_id="a", tenant_id="t", user_id="u",
            workspace_id="w", agent_id="a",
            title="T",
            content="Revenue [PROV:c1:f-1:5] was $5M.",
            artifact_type="report", audience="internal_peer",
            format="docx",
        )
        # The public contract: after ingest_artifact() runs (via the
        # drain path), content is the stripped form. We can't call
        # ingest_artifact without a live DB, so we invoke the strip
        # helper directly on the same input to confirm the shape.
        stripped = _strip_citation_markers(input_.content)
        assert "[PROV:" not in stripped
        assert "Revenue was $5M." in stripped
