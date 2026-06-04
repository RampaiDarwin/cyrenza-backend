"""Tier A2 — worker / orchestrator / BatchRunRow lifecycle tests.

Covers:

* ``batch_process.execute`` creates a :class:`BatchRunRow` with
  ``status='processing'`` before invoking the orchestrator and flips
  to ``'completed'`` with ``result_data`` populated on success.
* Worker :func:`drain_batch_runs` picks up stale ``processing`` rows
  (producer-crashed) and rows whose retry backoff has expired.
* Retry backoff is exponential (10s, 60s, 300s) and DLQs at
  ``attempts >= max_attempts``.
* Orchestrator ``skip_file_ids`` path propagates through the
  extractor (resume-from-checkpoint test).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.tools.batch.admission import AdmissionResult

# =============================================================================
# Helpers
# =============================================================================

def _mock_file_row(file_id: str):
    row = MagicMock()
    row.id = file_id
    row.filename = f"{file_id}.pdf"
    row.tenant_id = "t-1"
    row.workspace_id = "ws-1"
    row.storage_path = f"/s/{file_id}.pdf"
    row.document_type = "pdf"
    return row


def _wire_mock_db(mock_db, file_rows_dict):
    """Chain the mock so ``db.execute(stmt).scalars().all()`` returns
    the list of file rows. Used by orchestrator + worker tests."""
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = list(file_rows_dict.values())
    mock_result = MagicMock()
    mock_result.scalars.return_value = mock_scalars
    mock_db.execute = AsyncMock(return_value=mock_result)
    mock_db.add = MagicMock(return_value=None)
    mock_db.flush = AsyncMock(return_value=None)
    return mock_db


# =============================================================================
# batch_process.execute → BatchRunRow lifecycle
# =============================================================================

class TestBatchProcessCreatesBatchRunRow:

    @pytest.mark.asyncio
    async def test_success_flips_status_to_completed(self):
        """On success: row is added, then status flipped to 'completed'
        with result_data populated."""
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.batch_process import BatchProcessTool

        file_ids = [f"f{i}" for i in range(3)]
        mock_rows = {fid: _mock_file_row(fid) for fid in file_ids}
        mock_db = _wire_mock_db(MagicMock(), mock_rows)
        mock_db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: list(mock_rows.values())),
        ))

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=mock_db, redis=AsyncMock(),
        )

        added_rows: list = []
        mock_db.add = MagicMock(side_effect=lambda r: added_rows.append(r))

        canned_result = {"plan_summary": "ok", "total_processed": 3,
                         "total_failed": 0, "results": [], "errors": [],
                         "cross_document_intelligence": {},
                         "consistency_flags": [],
                         "spreadsheet_url": None, "artifact_id": None,
                         "persistence_error": None,
                         "truncated_by_timeout": False, "progress_log": []}

        with (
            patch("cyrenza.tools.batch.batch_process.check_batch_admission",
                  new_callable=AsyncMock,
                  return_value=AdmissionResult(ok=True)),
            patch("cyrenza.tools.batch.batch_process.release_batch_slot",
                  new_callable=AsyncMock, return_value=None),
            patch(
                "cyrenza.tools.batch.batch_process.run_batch_pipeline",
                new_callable=AsyncMock, return_value=canned_result,
            ),
        ):
            result = await BatchProcessTool().execute(
                {"file_ids": file_ids, "instruction": "extract"},
                ctx,
            )

        # Row was added + status flipped to completed.
        assert not result.is_error
        assert len(added_rows) == 1
        batch_row = added_rows[0]
        # Tool sets status to 'processing' initially, orchestrator success
        # flips it to 'completed'.
        assert batch_row.status == "completed"
        assert batch_row.result_data == canned_result

    @pytest.mark.asyncio
    async def test_failure_leaves_row_in_processing_with_last_error(self):
        """When the orchestrator raises a non-integrity error, the row
        stays 'processing' with ``last_error`` populated so the worker
        drainer picks it up on the next tick."""
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.batch_process import BatchProcessTool

        file_ids = ["f1"]
        mock_rows = {"f1": _mock_file_row("f1")}
        mock_db = MagicMock()
        mock_db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: list(mock_rows.values())),
        ))
        mock_db.flush = AsyncMock(return_value=None)

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=mock_db, redis=AsyncMock(),
        )

        added_rows: list = []
        mock_db.add = MagicMock(side_effect=lambda r: added_rows.append(r))

        with (
            patch("cyrenza.tools.batch.batch_process.check_batch_admission",
                  new_callable=AsyncMock,
                  return_value=AdmissionResult(ok=True)),
            patch("cyrenza.tools.batch.batch_process.release_batch_slot",
                  new_callable=AsyncMock, return_value=None),
            patch(
                "cyrenza.tools.batch.batch_process.run_batch_pipeline",
                new_callable=AsyncMock,
                side_effect=RuntimeError("planner exploded"),
            ),
        ):
            result = await BatchProcessTool().execute(
                {"file_ids": file_ids, "instruction": "extract"},
                ctx,
            )

        assert result.is_error
        assert "Recovery queued" in (result.error_message or "")
        batch_row = added_rows[0]
        assert batch_row.status == "processing"
        assert "planner exploded" in (batch_row.last_error or "")


# =============================================================================
# worker.drain_batch_runs — stale row pickup + retry + DLQ
# =============================================================================

class TestDrainBatchRuns:

    def _make_row(
        self, *, status="processing", attempts=1, max_attempts=3,
        updated_at=None, next_retry_at=None,
    ):
        from cyrenza.models import BatchRunRow
        row = BatchRunRow(
            id="br-1", tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id="c-1",
            stream_id="stream-1",
            status=status, attempts=attempts, max_attempts=max_attempts,
            next_retry_at=next_retry_at,
            payload={"file_ids": ["f1"], "instruction": "extract",
                     "generate_spreadsheet": True},
            agent_context={"agent_name": "batch_process",
                           "agent_industry": "legal", "agent_prompt": "p"},
        )
        row.updated_at = updated_at or (
            datetime.now(timezone.utc) - timedelta(minutes=15)
        )
        row.created_at = row.updated_at
        return row

    @pytest.mark.asyncio
    async def test_stale_processing_row_is_picked_up_and_recovered(self):
        from cyrenza.tools.batch.worker import drain_batch_runs

        row = self._make_row()
        mock_db = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [row]
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.flush = AsyncMock(return_value=None)

        canned_result = {"plan_summary": "ok", "total_processed": 1,
                         "total_failed": 0, "results": [], "errors": [],
                         "cross_document_intelligence": {},
                         "consistency_flags": [],
                         "spreadsheet_url": None, "artifact_id": None,
                         "persistence_error": None,
                         "truncated_by_timeout": False, "progress_log": []}

        with patch(
            "cyrenza.tools.batch.worker.run_batch_pipeline",
            new_callable=AsyncMock, return_value=canned_result,
        ):
            processed = await drain_batch_runs(
                mock_db, AsyncMock(), max_batch=5,
            )

        assert processed == 1
        assert row.status == "completed"
        assert row.attempts == 2  # was 1, incremented on pickup
        assert row.result_data == canned_result
        assert row.last_error is None

    @pytest.mark.asyncio
    async def test_retryable_failure_schedules_next_retry(self):
        from cyrenza.tools.batch.worker import (
            _RETRY_DELAYS_SECONDS,
            drain_batch_runs,
        )

        row = self._make_row(attempts=1, max_attempts=3)
        mock_db = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [row]
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.flush = AsyncMock(return_value=None)

        with patch(
            "cyrenza.tools.batch.worker.run_batch_pipeline",
            new_callable=AsyncMock,
            side_effect=RuntimeError("transient"),
        ):
            processed = await drain_batch_runs(
                mock_db, AsyncMock(), max_batch=5,
            )

        assert processed == 1
        assert row.status == "retrying"
        assert row.attempts == 2
        assert "transient" in (row.last_error or "")
        # Next retry scheduled — delay[attempts-1] = delay[1] = 60s.
        now = datetime.now(timezone.utc)
        assert row.next_retry_at is not None
        delta = (row.next_retry_at - now).total_seconds()
        assert abs(delta - _RETRY_DELAYS_SECONDS[1]) < 5  # ~60s window

    @pytest.mark.asyncio
    async def test_exhausted_attempts_lands_in_dlq(self):
        from cyrenza.tools.batch.worker import drain_batch_runs

        # Row has already been retried twice; one more failure → DLQ.
        row = self._make_row(attempts=2, max_attempts=3)
        mock_db = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [row]
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.flush = AsyncMock(return_value=None)

        with patch(
            "cyrenza.tools.batch.worker.run_batch_pipeline",
            new_callable=AsyncMock,
            side_effect=RuntimeError("permanent"),
        ):
            await drain_batch_runs(mock_db, AsyncMock(), max_batch=5)

        assert row.status == "failed"
        assert row.attempts == 3  # 2 + 1 on pickup
        assert "permanent" in (row.last_error or "")


# =============================================================================
# Orchestrator — skip_file_ids resume path
# =============================================================================

class TestOrchestratorResumeFromCheckpoints:

    @pytest.mark.asyncio
    async def test_existing_checkpoints_are_passed_as_skip_file_ids(self):
        """When :func:`_load_existing_checkpoints` returns prior rows,
        the orchestrator passes their file_ids to
        :func:`extract_all_documents` via ``skip_file_ids`` and
        rehydrates them into the final result list."""
        from cyrenza.models import BatchExtractionRow
        from cyrenza.tools.batch.models import DocumentResult
        from cyrenza.tools.batch.orchestrator import (
            OrchestratorContext,
            run_batch_pipeline,
        )

        file_ids = ["f1", "f2", "f3"]
        mock_rows = {fid: _mock_file_row(fid) for fid in file_ids}
        mock_db = MagicMock()
        mock_db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: list(mock_rows.values())),
        ))
        mock_db.add = MagicMock()
        mock_db.flush = AsyncMock(return_value=None)

        # Pre-existing checkpoint for f1 only.
        checkpoint = BatchExtractionRow(
            id="be-1", batch_run_id="br-1", tenant_id="t-1",
            file_id="f1", category_id="contracts", filename="f1.pdf",
            extracted_data={"field": "value"}, confidence={"field": 0.9},
            completeness_score=0.9, content_truncated=False,
            processing_time_ms=100.0,
        )

        # Fresh extraction for f2, f3 only (f1 was skipped).
        fresh_results = [
            DocumentResult(
                file_id="f2", filename="f2.pdf", category_id="contracts",
                extracted_data={"x": 1}, confidence={}, completeness_score=0.5,
            ),
            DocumentResult(
                file_id="f3", filename="f3.pdf", category_id="contracts",
                extracted_data={"x": 2}, confidence={}, completeness_score=0.5,
            ),
        ]

        async def _noop(**_kwargs):
            return None

        ctx = OrchestratorContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id=None, message_id=None,
            db=mock_db, redis=AsyncMock(),
            agent_prompt="p", agent_name="batch_process",
            agent_industry="legal", tool_results_this_turn={},
            emit_progress=_noop,
        )

        extract_captures: dict = {}

        async def _capture_extract(**kwargs):
            extract_captures.update(kwargs)
            return fresh_results

        from cyrenza.tools.batch.models import (
            CrossDocumentIntelligence,
            DocumentCategory,
            DocumentRole,
            ExtractionPlan,
        )
        canned_plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="contracts",
                display_name="Target Documents",
                description="Test",
                file_ids=file_ids,
                extraction_schema={"x": "number"},
                role=DocumentRole.TARGET,
            )],
            total_documents=len(file_ids),
            summary=f"{len(file_ids)} docs",
        )

        with (
            patch(
                "cyrenza.tools.batch.orchestrator._load_existing_checkpoints",
                new_callable=AsyncMock,
                return_value={"f1": checkpoint},
            ),
            patch(
                "cyrenza.tools.batch.orchestrator._write_checkpoint",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.tools.batch.planner.create_extraction_plan",
                new_callable=AsyncMock, return_value=canned_plan,
            ),
            patch(
                "cyrenza.tools.batch.extractor.extract_all_documents",
                side_effect=_capture_extract,
            ),
            patch(
                "cyrenza.tools.batch.cross_intel.run_cross_document_intelligence",
                new_callable=AsyncMock,
                return_value=CrossDocumentIntelligence(),
            ),
        ):
            result = await run_batch_pipeline(
                batch_run_id="br-1", ctx=ctx, file_ids=file_ids,
                instruction="extract", generate_spreadsheet=False,
            )

        # Extractor was told to skip the already-checkpointed file.
        assert extract_captures["skip_file_ids"] == {"f1"}
        # Final result merged the 1 checkpoint + 2 fresh extractions.
        assert result["total_processed"] == 3
        assert result["resumed_from_checkpoint"] == 1


# =============================================================================
# /v1/batches/{id} endpoint
# =============================================================================

class TestBatchStatusEndpoint:

    @pytest.mark.asyncio
    async def test_returns_status_for_owning_tenant(self):
        from unittest.mock import MagicMock

        from cyrenza.models import BatchRunRow
        from cyrenza.routers.batches import get_batch_run_status

        row = BatchRunRow(
            id="br-1", tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id="c-1", stream_id="s-1",
            status="completed", attempts=1, max_attempts=3,
            payload={}, agent_context={},
            result_data={"foo": "bar"},
        )
        row.created_at = datetime.now(timezone.utc)
        row.updated_at = datetime.now(timezone.utc)

        session = MagicMock()
        session.get = AsyncMock(return_value=row)
        auth = MagicMock()
        auth.tenant_id = "t-1"

        body = await get_batch_run_status(
            batch_run_id="br-1", auth=auth, session=session,
        )
        assert body["status"] == "completed"
        assert body["result"] == {"foo": "bar"}

    @pytest.mark.asyncio
    async def test_404_for_cross_tenant_access(self):
        from unittest.mock import MagicMock

        from fastapi import HTTPException

        from cyrenza.models import BatchRunRow
        from cyrenza.routers.batches import get_batch_run_status

        row = BatchRunRow(
            id="br-1", tenant_id="other-tenant", workspace_id="ws",
            user_id="u", stream_id="s", status="processing",
            attempts=0, max_attempts=3, payload={}, agent_context={},
        )
        row.created_at = datetime.now(timezone.utc)
        row.updated_at = datetime.now(timezone.utc)

        session = MagicMock()
        session.get = AsyncMock(return_value=row)
        auth = MagicMock()
        auth.tenant_id = "t-1"

        with pytest.raises(HTTPException) as exc_info:
            await get_batch_run_status(
                batch_run_id="br-1", auth=auth, session=session,
            )
        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_404_for_missing_row(self):
        from unittest.mock import MagicMock

        from fastapi import HTTPException

        from cyrenza.routers.batches import get_batch_run_status

        session = MagicMock()
        session.get = AsyncMock(return_value=None)
        auth = MagicMock()
        auth.tenant_id = "t-1"

        with pytest.raises(HTTPException) as exc_info:
            await get_batch_run_status(
                batch_run_id="missing", auth=auth, session=session,
            )
        assert exc_info.value.status_code == 404
