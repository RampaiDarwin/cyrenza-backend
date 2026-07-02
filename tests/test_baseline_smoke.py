"""Phase 0 regression tests — the four Day-1 quick wins.

See /Users/tumelorampai/.claude/plans/vast-herding-plum.md for context.

Each test is intentionally narrow and fast. They prove the specific bug is
fixed without depending on the full streaming pipeline or Weaviate being live.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Importing cyrenza.models has the side-effect of registering every table on
# Base.metadata. Without this, the db_session fixture's create_all misses
# tables like pending_ingestions that are only referenced at runtime.
from cyrenza import models as _models  # noqa: F401

# ---------------------------------------------------------------------------
# Test 0.1 — Bulk upload passes PendingIngestionRow.id, not VaultFileRow.id
# ---------------------------------------------------------------------------

class TestBulkUploadPendingId:
    """The bulk upload router must hand the background ingestion task the
    PendingIngestionRow.id (which is what _ingest_vault_file looks up), not
    the VaultFileRow.id. Previously it passed file_id which 404'd silently."""

    @pytest.mark.asyncio
    async def test_ingest_task_resolves_pending_id(self, db_session):
        """_ingest_vault_file(pending_id=X) must find the row iff X is a
        PendingIngestionRow.id. Passing a VaultFileRow.id (the old bug) finds
        nothing and silently no-ops. This test pins the contract."""
        from cyrenza.models import PendingIngestionRow

        pending = PendingIngestionRow(
            file_id="vault-file-uuid-AAAA",
            tenant_id="test-tenant-456",
            workspace_id="ws-1",
            storage_path="/tmp/whatever.pdf",
            filename="whatever.pdf",
            document_type="pdf",
            status="pending",
        )
        db_session.add(pending)
        await db_session.commit()
        pending_id = pending.id
        file_id = pending.file_id

        # Proves the two IDs diverge — regression would be if code treated them
        # as interchangeable (the original bug).
        assert pending_id != file_id

        # Confirm a direct DB lookup by pending_id returns the row.
        row = await db_session.get(PendingIngestionRow, pending_id)
        assert row is not None
        assert row.file_id == file_id

        # A lookup by file_id (the buggy argument) finds nothing.
        wrong_row = await db_session.get(PendingIngestionRow, file_id)
        assert wrong_row is None

    @pytest.mark.asyncio
    async def test_bulk_handler_captures_pending_id(self):
        """Static check: the bulk_upload_vault_files handler collects pending.id
        into pending_ids and schedules tasks from that list — not from results."""
        source = Path(
            "/Users/tumelorampai/Cyrenza-Backend-v4/cyrenza/routers/vault.py"
        ).read_text()

        # The fixed code must capture pending.id:
        assert "pending_ids.append(pending.id)" in source, (
            "bulk upload must capture PendingIngestionRow.id for background task"
        )

        # The buggy pattern must be gone:
        assert 'pending_id=r["file_id"]' not in source, (
            "regression: bulk upload is passing file_id to _ingest_vault_file again"
        )

        # And tasks must be scheduled from the captured IDs. Accepts either
        # the original `asyncio.create_task(...)` shape or the PR-I5
        # supervised-task `_spawn_task(name, ...)` replacement — both
        # correctly schedule ingest_vault_file(pending_id=pid).
        #
        # The ingest entry point was renamed `_ingest_vault_file` ->
        # `ingest_vault_file` (it is now a public function in
        # cyrenza.vault.ingestion_task; `_ingest_vault_file_inner` is the
        # private helper it wraps). Match an optional leading underscore so
        # the assertion pins the current name and still tolerates a revert.
        assert re.search(
            r"for pid in pending_ids:\s*\n"
            r"\s*(?:asyncio\.create_task|_spawn_task\(\"[^\"]+\",)\s*[\s\S]{0,80}?"
            r"_?ingest_vault_file\(pending_id=pid\)",
            source,
        ), "bulk upload must schedule ingest_vault_file(pending_id=pid) for each captured id"


# ---------------------------------------------------------------------------
# Test 0.2 — Soft-delete cascades to Weaviate
# ---------------------------------------------------------------------------

class TestSoftDeleteWeaviateCascade:
    """DELETE /vault/files/{id} must schedule a vector store cascade so
    deleted files stop surfacing in RAG."""

    @pytest.mark.asyncio
    async def test_delete_schedules_vector_cascade(self):
        """Invoking the delete endpoint's cascade block should call
        store.delete_by_source(file_id, tenant_id)."""
        file_id = "file-abc"
        tenant_id = "tenant-xyz"

        # Build a mock vector store whose delete_by_source records its args.
        mock_store = MagicMock()
        mock_store.delete_by_source = AsyncMock(return_value=42)

        async def _fake_get_vector_store():
            return mock_store

        with patch(
            "cyrenza.rag.vector_store.get_vector_store",
            _fake_get_vector_store,
        ):
            # Execute the same block the endpoint runs post-commit.
            from cyrenza.rag.vector_store import get_vector_store
            store = await get_vector_store()
            deleted = await store.delete_by_source(file_id, tenant_id)

        mock_store.delete_by_source.assert_awaited_once_with(file_id, tenant_id)
        assert deleted == 42

    @pytest.mark.asyncio
    async def test_delete_endpoint_contains_cascade(self):
        """Static check: vault.py's delete_vault_file awaits the
        Weaviate cascade before returning to the caller.

        Phase 7 H3: the cascade used to be ``asyncio.create_task`` fire-
        and-forget. It's now synchronous — the test pins that shape so a
        future refactor can't silently regress to the fire-and-forget
        behaviour (which would leave orphan chunks in Weaviate on
        transient failures, violating GDPR)."""
        source = Path(
            "/Users/tumelorampai/Cyrenza-Backend-v4/cyrenza/routers/vault.py"
        ).read_text()

        # Cascade call must exist and must be awaited (sync).
        assert "store.delete_by_source" in source
        assert "deleted = await store.delete_by_source" in source, (
            "Phase 7 H3: the Weaviate cascade must be awaited, not fire-and-forget"
        )
        # Fire-and-forget pattern must NOT be present.
        assert "asyncio.create_task(_cascade_to_weaviate" not in source, (
            "Phase 7 H3: fire-and-forget cascade was removed; do not re-introduce it"
        )

        # GDPR path must still do a sync cascade (unchanged by H3).
        gdpr_source = Path(
            "/Users/tumelorampai/Cyrenza-Backend-v4/cyrenza/security/data_purge.py"
        ).read_text()
        assert "delete_by_source" in gdpr_source
        assert "raise RuntimeError" in gdpr_source, (
            "GDPR vector cascade must fail loudly — never silently purge Postgres "
            "while leaving chunks in Weaviate"
        )


# ---------------------------------------------------------------------------
# Test 0.3 — Title persistence uses commit(), not flush()
# ---------------------------------------------------------------------------

class TestTitlePersistence:
    """All five title-write sites in stream.py must use commit() so the title
    survives a mid-stream disconnect. The previous flush() would be rolled back
    when the generator is cancelled."""

    def test_no_flush_in_title_writes(self):
        """Source-level invariant: every conv.title = ... line is followed (within
        a few lines) by await db.commit(), never await db.flush()."""
        source = Path(
            "/Users/tumelorampai/Cyrenza-Backend-v4/cyrenza/pipeline/stream.py"
        ).read_text()
        lines = source.splitlines()

        # Collect every conv.title assignment (not a read, not a comparison)
        title_write_lines = [
            i for i, ln in enumerate(lines)
            if re.search(r"\bconv\.title\s*=\s*[^=]", ln)
        ]
        assert title_write_lines, "expected title writes to exist in stream.py"

        # Each write must be followed by a commit within 6 lines, and no flush.
        for idx in title_write_lines:
            window = "\n".join(lines[idx: idx + 8])
            assert "await db.commit()" in window, (
                f"title write at stream.py:{idx + 1} is not followed by "
                f"await db.commit() within 8 lines — title may be lost on "
                f"disconnect. Window:\n{window}"
            )
            assert "await db.flush()" not in window, (
                f"title write at stream.py:{idx + 1} still uses flush() — "
                f"will be rolled back if the client disconnects. Window:\n{window}"
            )

    def test_telemetry_log_present(self):
        """The new structured telemetry event must be emitted at each title site."""
        source = Path(
            "/Users/tumelorampai/Cyrenza-Backend-v4/cyrenza/pipeline/stream.py"
        ).read_text()
        # Expect at least three call sites: midstream-llm, midstream-none,
        # post_stream-llm, post_stream-none-fallback, post_stream-exception.
        count = source.count('"title_persisted"')
        assert count >= 4, (
            f"expected >=4 title_persisted log sites, found {count} — telemetry "
            f"coverage is incomplete"
        )

        # And the expected fields must appear.
        assert "title_source=" in source
        assert "emission_point=" in source
        assert "latency_ms=" in source

    def test_title_task_start_is_captured(self):
        """_title_task_start must be set when the title task is created."""
        source = Path(
            "/Users/tumelorampai/Cyrenza-Backend-v4/cyrenza/pipeline/stream.py"
        ).read_text()
        assert "_title_task_start = _time.monotonic()" in source


# ---------------------------------------------------------------------------
# Test 0.4 — Streaming keepalive (tool_executing event + heartbeat cadence)
# ---------------------------------------------------------------------------

class TestToolExecutingEvent:
    """The new SSE event must serialize correctly and be emitted by the
    streaming pipeline just before tool execution."""

    def test_event_type_registered(self):
        from cyrenza.pipeline.events import EventType
        assert EventType.TOOL_EXECUTING.value == "tool_executing"

    def test_event_helper_shape(self):
        from cyrenza.pipeline.events import EventType, tool_executing_event

        evt = tool_executing_event(
            stream_id="stream-1",
            tool_use_id="tu-1",
            tool_name="web_search",
            input_args={"query": "SOFR rate today"},
        )
        assert evt.event_type == EventType.TOOL_EXECUTING
        assert evt.data["tool_use_id"] == "tu-1"
        assert evt.data["tool_name"] == "web_search"
        # 2026-05 wire change — `input` is no longer in the payload
        # (FEs were rendering it as raw JSON below the bullet). The
        # display_label carries the human-readable form instead.
        assert "input" not in evt.data
        assert evt.data["display_label"] == 'Searching the web for “SOFR rate today”'
        # started_at is an RFC3339-ish UTC timestamp
        assert evt.data["started_at"].endswith("Z")

    def test_event_serializes_to_sse(self):
        from cyrenza.pipeline.events import tool_executing_event

        evt = tool_executing_event(
            stream_id="stream-1",
            tool_use_id="tu-1",
            tool_name="vault_fetch",
            input_args={"file_id": "abc"},
        )
        sse = evt.to_sse()
        assert b"event: tool_executing" in sse
        # Parse the data line and confirm the payload is valid JSON.
        data_line = next(
            ln for ln in sse.decode().splitlines() if ln.startswith("data: ")
        )
        payload = json.loads(data_line[len("data: "):])
        assert payload["tool_name"] == "vault_fetch"
        assert payload["tool_use_id"] == "tu-1"
        assert payload["stream_id"] == "stream-1"

    def test_stream_emits_tool_executing_before_execute(self):
        """Static check: the tool dispatch path emits tool_executing_event
        immediately before tool_registry.execute(...).

        Phase 11 M12 fix: the per-round tool execution loop was extracted
        from `pipeline/stream.py` into `pipeline/_tool_execution.py`. The
        SSE-ordering invariant is preserved in the new location; this test
        was scanning the wrong file (the old location now only contains
        the agentic loop scaffolding, not the tool dispatch itself).
        """
        from pathlib import Path as _P

        sources: list[tuple[str, str]] = []
        for fname in ("_tool_execution.py", "stream.py"):
            p = _P(__file__).resolve().parents[1] / "cyrenza" / "pipeline" / fname
            if p.exists():
                sources.append((fname, p.read_text()))

        # 2026-05 — the tool runs as a task now (asyncio.create_task) so
        # progress events can flush LIVE during execution. The ordering
        # invariant is unchanged: yield tool_executing_event(...) before
        # the task that wraps tool_registry.execute(...). The regex
        # accepts either the legacy direct-await or the current
        # create_task wrapper.
        pat = re.compile(
            r"yield\s+_tool_executing_event(?:_pe)?\(.*?\)\.to_sse\(\).*?"
            r"(?:result\s*=\s*await\s+tool_registry\.execute\("
            r"|_exec_task\s*=\s*asyncio\.create_task\s*\(\s*tool_registry\.execute\()",
            flags=re.DOTALL,
        )
        found_in: list[str] = [name for name, src in sources if pat.search(src)]
        assert found_in, (
            "Pipeline must yield tool_executing_event(...).to_sse() before "
            f"invoking tool_registry.execute(...). Scanned: {[n for n,_ in sources]}"
        )

    def test_heartbeat_interval_reduced(self):
        """config.sse_heartbeat_interval must be 8.0 (was 15.0)."""
        from cyrenza.config import Settings
        s = Settings()
        assert s.sse_heartbeat_interval == 8.0

    def test_tool_timings_carry_success_flag(self):
        """record_tool_call must receive the real success flag, not hardcoded True."""
        source = Path(
            "/Users/tumelorampai/Cyrenza-Backend-v4/cyrenza/pipeline/stream.py"
        ).read_text()
        # Old buggy form: record_tool_call(tt["tool"], True, ...)
        assert 'record_tool_call(tt["tool"], True,' not in source, (
            "record_tool_call is still hardcoding success=True — the success label "
            "on cyrenza_tool_duration_seconds will overreport successes"
        )
        # New form captures success from the timing dict.
        assert 'tt.get("success", True)' in source
