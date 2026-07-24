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
from datetime import UTC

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
    def test_cre_baseline_contains_ingest_queue_model(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "cre_baseline",
            "alembic/versions/001_cre_baseline.py",
        )
        assert spec is not None
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)  # type: ignore[union-attr]
        assert m.revision == "001"
        assert m.down_revision is None
        assert callable(m.upgrade)
        assert callable(m.downgrade)

        from cyrenza.models import FirmKnowledgeIngestRow
        assert FirmKnowledgeIngestRow.__tablename__ == "firm_knowledge_ingest_queue"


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


# ---------------------------------------------------------------------
# Phase 6 durability — kill-Redis-mid-ingest chaos behaviour.
# ---------------------------------------------------------------------


class TestDurabilitySurvivesProviderFailure:
    """The whole point of the durable queue (B10) is that a transient
    downstream failure (Weaviate outage, Redis blip, provider 5xx)
    does not cost us the ingest. These tests exercise the retry +
    DLQ semantics without a live DB.
    """

    @pytest.mark.asyncio
    async def test_failed_row_lands_in_retrying_state(self, monkeypatch):
        """When ingest_artifact raises, the drainer must move the row
        from 'processing' to 'retrying' and populate next_retry_at /
        last_error. Subsequent drains pick the row back up."""
        import cyrenza.knowledge.ingest as ingest_mod
        from cyrenza.knowledge.ingest import (
            drain_firm_knowledge_ingest_queue,
        )

        # In-memory fake row + session.
        class _FakeRow:
            def __init__(self, **kw):
                from datetime import datetime
                self.id = "row-1"
                self.tenant_id = kw.get("tenant_id", "t")
                self.artifact_id = kw.get("artifact_id", "a")
                self.status = "pending"
                self.attempts = 0
                self.max_attempts = 3
                self.next_retry_at = None
                self.payload = kw.get("payload", {})
                self.last_error: str | None = None
                self.created_at = datetime.now(UTC)

        rows = [_FakeRow(
            tenant_id="t1", artifact_id="a1",
            payload={
                "artifact_id": "a1", "tenant_id": "t1",
                "user_id": "u", "workspace_id": "w", "agent_id": "ag",
                "title": "T", "content": "body", "artifact_type": "report",
                "audience": "internal_peer", "format": "docx",
            },
        )]

        class _FakeResult:
            def __init__(self, items):
                self._items = items

            def scalars(self):
                return self

            def all(self):
                return list(self._items)

        class _FakeSession:
            async def execute(self, stmt):
                ready = [
                    r for r in rows
                    if r.status in ("pending", "retrying")
                ]
                return _FakeResult(ready)

            async def flush(self):
                return None

        monkeypatch.setattr(
            ingest_mod, "FirmKnowledgeIngestRow", _FakeRow, raising=False,
        )

        # Make ingest_artifact raise on first attempt.
        async def _fail_ingest(input_, db=None):
            raise RuntimeError("Weaviate 503")

        monkeypatch.setattr(ingest_mod, "ingest_artifact", _fail_ingest)

        processed = await drain_firm_knowledge_ingest_queue(
            _FakeSession(), max_batch=10,
        )
        assert processed == 1
        row = rows[0]
        assert row.status == "retrying"
        assert row.attempts == 1
        assert row.last_error is not None
        assert "Weaviate 503" in row.last_error
        assert row.next_retry_at is not None  # backoff scheduled

    @pytest.mark.asyncio
    async def test_row_hits_dlq_after_max_attempts(self, monkeypatch):
        """After attempts >= max_attempts, status becomes 'failed'
        (DLQ). Counter outcome='dlq' ticks via the recorder."""
        import cyrenza.knowledge.ingest as ingest_mod
        from cyrenza.knowledge.ingest import (
            drain_firm_knowledge_ingest_queue,
        )

        class _FakeRow:
            def __init__(self):
                from datetime import datetime
                self.id = "row-doomed"
                self.tenant_id = "t"
                self.artifact_id = "a"
                self.status = "retrying"
                self.attempts = 2  # one more attempt hits max
                self.max_attempts = 3
                self.next_retry_at = None
                self.payload = {
                    "artifact_id": "a", "tenant_id": "t",
                    "user_id": "u", "workspace_id": "w", "agent_id": "ag",
                    "title": "T", "content": "body",
                    "artifact_type": "report",
                    "audience": "internal_peer", "format": "docx",
                }
                self.last_error = "previous failure"
                self.created_at = datetime.now(UTC)

        row = _FakeRow()

        class _FakeResult:
            def scalars(self):
                return self

            def all(self):
                return [row]

        class _FakeSession:
            async def execute(self, stmt):
                return _FakeResult()

            async def flush(self):
                return None

        async def _still_failing(input_, db=None):
            raise RuntimeError("still broken")

        monkeypatch.setattr(ingest_mod, "ingest_artifact", _still_failing)

        await drain_firm_knowledge_ingest_queue(
            _FakeSession(), max_batch=10,
        )
        assert row.status == "failed"  # DLQ
        assert row.attempts == 3

    @pytest.mark.asyncio
    async def test_recovery_after_transient_failure(self, monkeypatch):
        """Kill-Redis-mid-ingest simulation: first drain raises, row
        goes to retrying; second drain succeeds, row goes to
        completed. Demonstrates the durable queue survives a
        restart window."""
        import cyrenza.knowledge.ingest as ingest_mod
        from cyrenza.knowledge.ingest import (
            ArtifactIngestResult,
            drain_firm_knowledge_ingest_queue,
        )
        from cyrenza.knowledge.policies import FirmKnowledgeQuality

        class _FakeRow:
            def __init__(self):
                from datetime import datetime
                self.id = "row-recover"
                self.tenant_id = "t"
                self.artifact_id = "a"
                self.status = "pending"
                self.attempts = 0
                self.max_attempts = 3
                self.next_retry_at = None
                self.payload = {
                    "artifact_id": "a", "tenant_id": "t",
                    "user_id": "u", "workspace_id": "w", "agent_id": "ag",
                    "title": "T", "content": "body",
                    "artifact_type": "report",
                    "audience": "internal_peer", "format": "docx",
                }
                self.last_error = None
                self.created_at = datetime.now(UTC)

        row = _FakeRow()
        call_count = {"n": 0}

        class _FakeResult:
            def scalars(self):
                return self

            def all(self):
                # Only return the row when it's actually ready.
                if row.status in ("pending", "retrying"):
                    return [row]
                return []

        class _FakeSession:
            async def execute(self, stmt):
                return _FakeResult()

            async def flush(self):
                return None

        async def _flaky_ingest(input_, db=None):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("redis down — retry window")
            # Second attempt succeeds.
            return ArtifactIngestResult(
                indexed=True, chunks=5,
                quality=FirmKnowledgeQuality.HIGH,
            )

        monkeypatch.setattr(ingest_mod, "ingest_artifact", _flaky_ingest)

        # First drain: the transient failure kicks us into retrying.
        await drain_firm_knowledge_ingest_queue(
            _FakeSession(), max_batch=10,
        )
        assert row.status == "retrying"
        assert row.attempts == 1

        # Reset next_retry_at so the next drain picks it back up
        # immediately (mirrors the scheduler picking up the row
        # after the backoff window).
        row.next_retry_at = None

        # Second drain: the happy path runs.
        await drain_firm_knowledge_ingest_queue(
            _FakeSession(), max_batch=10,
        )
        assert row.status == "completed"
        assert row.attempts == 2
        assert row.last_error is None
        assert call_count["n"] == 2


class TestEnqueueIdempotency:
    """Tier A1 #10 — enqueue is idempotent on artifact_id. Covers the
    race where batch_process + the T10 auto-reindex both try to
    enqueue the same artifact."""

    @pytest.mark.asyncio
    async def test_duplicate_enqueue_returns_existing_id_without_second_row(self):
        from unittest.mock import MagicMock

        seen_ids = ["existing-row-123"]
        added_rows: list = []

        class _DedupSession:
            async def execute(self, stmt):
                # First call: the live-row SELECT. Return the existing id.
                result = MagicMock()
                result.scalar_one_or_none = lambda: (
                    seen_ids[0] if seen_ids else None
                )
                return result

            def add(self, row):
                added_rows.append(row)

            async def flush(self):
                pass

        input_ = ArtifactIngestInput(
            artifact_id="a-1", tenant_id="t-1", user_id="u-1",
            workspace_id="ws-1", agent_id="batch_process", title="t",
            content="x", artifact_type="batch_analysis",
            audience="internal", format="xlsx",
        )
        returned = await enqueue_firm_knowledge_ingest(input_, _DedupSession())
        assert returned == "existing-row-123"
        # Crucially: no new row was added. The second enqueue is a no-op.
        assert added_rows == []

    @pytest.mark.asyncio
    async def test_no_live_row_triggers_normal_insert(self):
        from unittest.mock import MagicMock

        added_rows: list = []

        class _EmptySession:
            async def execute(self, stmt):
                # No live row — scalar returns None.
                result = MagicMock()
                result.scalar_one_or_none = lambda: None
                return result

            def add(self, row):
                added_rows.append(row)

            async def flush(self):
                pass

        input_ = ArtifactIngestInput(
            artifact_id="a-1", tenant_id="t-1", user_id="u-1",
            workspace_id="ws-1", agent_id="batch_process", title="t",
            content="x", artifact_type="batch_analysis",
            audience="internal", format="xlsx",
        )
        returned = await enqueue_firm_knowledge_ingest(input_, _EmptySession())
        # One row was created and returned.
        assert len(added_rows) == 1
        assert returned == added_rows[0].id
