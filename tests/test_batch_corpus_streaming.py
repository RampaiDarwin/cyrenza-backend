"""Tier E4 — corpus SSE streaming + resume endpoint tests.

Covers:

* ``initialise_meta`` / ``xadd_external_event`` / ``finalise_meta``
  — external-writer helpers (the corpus worker path).
* ``_emit_corpus_progress`` — no-op when stream_id is None;
  best-effort on Redis failure; correct payload on success.
* ``run_hierarchical_batch`` emits ``corpus_started`` →
  ``corpus_clustering_done`` → one ``cluster_done`` per cluster →
  ``corpus_reducing`` → ``corpus_completed`` in order.
* ``vault_analyze_corpus`` generates + returns a stream_id and
  initialises the SSE meta before the orchestrator runs.
* ``/v1/batches/{stream_id}/events`` — 404 for missing / wrong-tenant
  streams; replay of persisted events; closes on
  ``corpus_completed`` / ``corpus_failed`` terminals.
* ``is_terminal_event`` recognises the new corpus terminals.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.pipeline.sse_accumulator import (
    finalise_meta,
    initialise_meta,
    is_terminal_event,
    xadd_external_event,
)


# =============================================================================
# External-writer helpers
# =============================================================================

class TestExternalWriterHelpers:

    @pytest.mark.asyncio
    async def test_initialise_meta_writes_hash_and_ttl(self):
        redis = AsyncMock()
        redis.hset = AsyncMock()
        redis.expire = AsyncMock()
        ok = await initialise_meta(
            redis, stream_id="s-1", tenant_id="t-1",
            user_id="u-1", conversation_id="c-1",
        )
        assert ok is True
        redis.hset.assert_awaited_once()
        redis.expire.assert_awaited_once()
        # Meta payload includes required fields.
        mapping = redis.hset.await_args.kwargs.get("mapping") or \
            redis.hset.await_args.args[-1]
        assert mapping["tenant_id"] == "t-1"
        assert mapping["user_id"] == "u-1"
        assert mapping["status"] == "in_progress"

    @pytest.mark.asyncio
    async def test_initialise_meta_redis_down_returns_false(self):
        redis = AsyncMock()
        redis.hset = AsyncMock(side_effect=RuntimeError("redis down"))
        ok = await initialise_meta(
            redis, stream_id="s-1", tenant_id="t-1",
        )
        assert ok is False

    @pytest.mark.asyncio
    async def test_xadd_external_event_returns_entry_id(self):
        redis = AsyncMock()
        redis.xadd = AsyncMock(return_value=b"1234567890-0")
        entry = await xadd_external_event(
            redis, stream_id="s-1",
            event_type="cluster_done", data={"cluster_id": 3},
        )
        assert entry == "1234567890-0"

    @pytest.mark.asyncio
    async def test_xadd_external_event_failure_returns_none(self):
        redis = AsyncMock()
        redis.xadd = AsyncMock(side_effect=RuntimeError("boom"))
        entry = await xadd_external_event(
            redis, stream_id="s-1",
            event_type="cluster_done", data={"cluster_id": 3},
        )
        assert entry is None

    @pytest.mark.asyncio
    async def test_finalise_meta_updates_status(self):
        redis = AsyncMock()
        redis.hset = AsyncMock()
        redis.expire = AsyncMock()
        await finalise_meta(
            redis, stream_id="s-1",
            status="completed", event_count=42,
        )
        redis.hset.assert_awaited_once()
        mapping = redis.hset.await_args.kwargs.get("mapping") or \
            redis.hset.await_args.args[-1]
        assert mapping["status"] == "completed"
        assert mapping["event_count"] == "42"


# =============================================================================
# Corpus terminal events
# =============================================================================

class TestCorpusTerminalEvents:

    def test_corpus_completed_is_terminal(self):
        assert is_terminal_event("corpus_completed") is True

    def test_corpus_failed_is_terminal(self):
        assert is_terminal_event("corpus_failed") is True

    def test_chat_terminals_still_recognised(self):
        assert is_terminal_event("message_stop") is True
        assert is_terminal_event("stream_error") is True

    def test_cluster_done_not_terminal(self):
        # Mid-run cluster completion events must NOT be terminal or
        # the resume endpoint stops after the first one.
        assert is_terminal_event("cluster_done") is False
        assert is_terminal_event("corpus_clustering_done") is False
        assert is_terminal_event("corpus_reducing") is False


# =============================================================================
# _emit_corpus_progress
# =============================================================================

class TestEmitCorpusProgress:

    @pytest.mark.asyncio
    async def test_noop_when_stream_id_is_none(self):
        from cyrenza.tools.batch.hierarchical import _emit_corpus_progress
        redis = AsyncMock()
        await _emit_corpus_progress(
            redis=redis, stream_id=None,
            event_type="cluster_done", data={"cluster_id": 1},
        )
        redis.xadd.assert_not_called()

    @pytest.mark.asyncio
    async def test_emits_xadd_on_real_stream_id(self):
        from cyrenza.tools.batch.hierarchical import _emit_corpus_progress
        xadd_mock = AsyncMock(return_value="1-0")
        with patch(
            "cyrenza.pipeline.sse_accumulator.xadd_external_event",
            xadd_mock,
        ):
            await _emit_corpus_progress(
                redis=AsyncMock(), stream_id="s-1",
                event_type="cluster_done", data={"cluster_id": 1},
            )
        xadd_mock.assert_awaited_once()
        kwargs = xadd_mock.await_args.kwargs
        assert kwargs["event_type"] == "cluster_done"
        assert kwargs["data"]["cluster_id"] == 1

    @pytest.mark.asyncio
    async def test_redis_outage_does_not_raise(self):
        """A dropped progress emit never propagates to the caller."""
        from cyrenza.tools.batch.hierarchical import _emit_corpus_progress
        with patch(
            "cyrenza.pipeline.sse_accumulator.xadd_external_event",
            new_callable=AsyncMock,
            side_effect=RuntimeError("redis unreachable"),
        ):
            # Should not raise.
            await _emit_corpus_progress(
                redis=AsyncMock(), stream_id="s-1",
                event_type="cluster_done", data={},
            )


# =============================================================================
# run_hierarchical_batch event sequence
# =============================================================================

class TestHierarchicalProgressSequence:

    @pytest.mark.asyncio
    async def test_emits_started_cluster_done_completed_in_order(self):
        from cyrenza.tools.batch.hierarchical import run_hierarchical_batch
        from cyrenza.tools.batch.orchestrator import OrchestratorContext

        mock_db = MagicMock()
        mock_db.add = MagicMock()
        mock_db.flush = AsyncMock()

        async def _noop(**_k):
            return None

        ctx = OrchestratorContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id=None, message_id=None,
            db=mock_db, redis=AsyncMock(),
            agent_prompt="p", agent_name="corpus-agent",
            agent_industry="legal",
            tool_results_this_turn={}, emit_progress=_noop,
        )

        clusters_input = [["f1", "f2"], ["f3", "f4"]]

        async def _fake_pipeline(**kwargs):
            return {
                "total_processed": len(kwargs["file_ids"]),
                "total_failed": 0,
                "consistency_flags": [],
                "cross_document_intelligence": {
                    "statistical_summary": {"field_distributions": {}},
                    "insights": {
                        "patterns": [], "anomalies": [], "recommendations": [],
                    },
                },
            }

        emitted: list = []

        async def _capture_emit(*_a, **kwargs):
            emitted.append((kwargs["event_type"], kwargs.get("data") or {}))

        with (
            patch(
                "cyrenza.tools.batch.hierarchical.cluster_documents",
                new_callable=AsyncMock, return_value=clusters_input,
            ),
            patch(
                "cyrenza.tools.batch.orchestrator.run_batch_pipeline",
                side_effect=_fake_pipeline,
            ),
            patch(
                "cyrenza.tools.batch.hierarchical._emit_corpus_progress",
                side_effect=_capture_emit,
            ),
        ):
            await run_hierarchical_batch(
                file_ids=["f1", "f2", "f3", "f4"],
                instruction="analyse", ctx=ctx,
                corpus_stream_id="cs-xyz",
            )

        event_types = [e[0] for e in emitted]
        # Required event types, in the expected order.
        assert event_types[0] == "corpus_started"
        assert event_types[1] == "corpus_clustering_done"
        # Two cluster_done events for the 2 clusters.
        cluster_done_events = [
            e for e in emitted if e[0] == "cluster_done"
        ]
        assert len(cluster_done_events) == 2
        # Each carries cluster_id + done_count + total_clusters.
        assert all(
            "cluster_id" in e[1] and "done_count" in e[1]
            and "total_clusters" in e[1]
            for e in cluster_done_events
        )
        assert "corpus_reducing" in event_types
        assert event_types[-1] == "corpus_completed"

    @pytest.mark.asyncio
    async def test_empty_file_ids_emits_started_and_completed(self):
        """Empty input short-circuits but still emits the terminal so
        a subscribed FE unblocks immediately."""
        from cyrenza.tools.batch.hierarchical import run_hierarchical_batch
        from cyrenza.tools.batch.orchestrator import OrchestratorContext

        async def _noop(**_k):
            return None

        ctx = OrchestratorContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id=None, message_id=None,
            db=MagicMock(), redis=AsyncMock(),
            agent_prompt="", agent_name="", agent_industry="",
            tool_results_this_turn={}, emit_progress=_noop,
        )

        emitted: list = []

        async def _capture_emit(*_a, **kwargs):
            emitted.append(kwargs["event_type"])

        with patch(
            "cyrenza.tools.batch.hierarchical._emit_corpus_progress",
            side_effect=_capture_emit,
        ):
            await run_hierarchical_batch(
                file_ids=[], instruction="x", ctx=ctx,
                corpus_stream_id="cs-abc",
            )

        assert "corpus_started" in emitted
        assert "corpus_completed" in emitted


# =============================================================================
# vault_analyze_corpus stream_id wiring
# =============================================================================

class TestVaultAnalyzeCorpusStreamID:

    @pytest.mark.asyncio
    async def test_tool_returns_stream_url_and_initialises_meta(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.admission import AdmissionResult
        from cyrenza.tools.batch.hierarchical import (
            ClusterResult,
            CorpusResult,
        )
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        # Tier E1 — tool persists a CorpusRunRow; db.flush must be async.
        db_mock = MagicMock()
        db_mock.add = MagicMock()
        db_mock.flush = AsyncMock()

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=db_mock, redis=AsyncMock(),
            agent_name="corpus-agent", agent_industry="legal",
        )

        canned = CorpusResult(
            total_documents=2, cluster_count=1, recursion_depth=1,
            clusters=[ClusterResult(
                cluster_id=0, file_ids=["f1", "f2"],
                batch_result={
                    "total_processed": 2, "total_failed": 0,
                    "consistency_flags": [],
                    "cross_document_intelligence": {},
                },
                batch_run_ids=["br-1"],
            )],
            aggregate={"total_processed": 2, "total_failed": 0,
                       "cluster_count": 1, "themes": {
                           "patterns": [], "anomalies": [],
                           "recommendations": []},
                       "numeric_field_presence": {},
                       "flag_count": 0, "top_flags": []},
        )

        init_mock = AsyncMock(return_value=True)
        fin_mock = AsyncMock()

        with (
            patch(
                "cyrenza.tools.vault_analyze_corpus.check_batch_admission",
                new_callable=AsyncMock,
                return_value=AdmissionResult(ok=True),
            ),
            patch(
                "cyrenza.tools.vault_analyze_corpus.release_batch_slot",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.pipeline.sse_accumulator.initialise_meta",
                init_mock,
            ),
            patch(
                "cyrenza.pipeline.sse_accumulator.finalise_meta",
                fin_mock,
            ),
            patch(
                "cyrenza.tools.batch.hierarchical.run_hierarchical_batch",
                new_callable=AsyncMock, return_value=canned,
            ),
        ):
            result = await VaultAnalyzeCorpusTool().execute(
                {"file_ids": ["f1", "f2"], "instruction": "analyse"},
                ctx,
            )

        assert not result.is_error
        # Tool surfaces the stream identifiers so a FE can subscribe.
        assert result.data["stream_id"]
        assert result.data["stream_url"].startswith("/v1/batches/")
        assert result.data["stream_url"].endswith("/events")
        # Meta initialised BEFORE the hierarchical run.
        init_mock.assert_awaited_once()
        # Meta finalised on success.
        fin_mock.assert_awaited_once()
        assert fin_mock.await_args.kwargs["status"] == "completed"

    @pytest.mark.asyncio
    async def test_exception_emits_corpus_failed_terminal(self):
        """A pipeline blow-up must emit corpus_failed + flip meta so
        subscribed FEs aren't left hanging on XREAD BLOCK."""
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.admission import AdmissionResult
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        db_mock = MagicMock()
        db_mock.add = MagicMock()
        db_mock.flush = AsyncMock()

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=db_mock, redis=AsyncMock(),
        )

        fin_mock = AsyncMock()
        xadd_mock = AsyncMock(return_value="1-0")

        with (
            patch(
                "cyrenza.tools.vault_analyze_corpus.check_batch_admission",
                new_callable=AsyncMock,
                return_value=AdmissionResult(ok=True),
            ),
            patch(
                "cyrenza.tools.vault_analyze_corpus.release_batch_slot",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.pipeline.sse_accumulator.initialise_meta",
                new_callable=AsyncMock, return_value=True,
            ),
            patch(
                "cyrenza.pipeline.sse_accumulator.finalise_meta",
                fin_mock,
            ),
            patch(
                "cyrenza.pipeline.sse_accumulator.xadd_external_event",
                xadd_mock,
            ),
            patch(
                "cyrenza.tools.batch.hierarchical.run_hierarchical_batch",
                new_callable=AsyncMock,
                side_effect=RuntimeError("pipeline blew up"),
            ),
        ):
            result = await VaultAnalyzeCorpusTool().execute(
                {"file_ids": ["f1"], "instruction": "x"}, ctx,
            )

        assert result.is_error
        # Terminal event emitted so subscribed FEs stop waiting.
        terminal_calls = [
            c for c in xadd_mock.await_args_list
            if c.kwargs.get("event_type") == "corpus_failed"
        ]
        assert len(terminal_calls) == 1
        # Meta flipped to failed.
        fin_mock.assert_awaited_once()
        assert fin_mock.await_args.kwargs["status"] == "failed"


# =============================================================================
# /v1/batches/{stream_id}/events endpoint
# =============================================================================

class TestBatchesEventsEndpoint:

    @pytest.mark.asyncio
    async def test_404_when_meta_missing(self):
        from fastapi import HTTPException

        from cyrenza.routers.batches import batches_events_resume

        request = MagicMock()
        request.headers = {}
        auth = MagicMock()
        auth.tenant_id = "t-1"

        with (
            patch(
                "cyrenza.routers.batches.fetch_stream_meta",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.routers.batches.get_redis",
                return_value=AsyncMock(),
            ),
        ):
            with pytest.raises(HTTPException) as exc:
                await batches_events_resume(
                    stream_id="missing", request=request, auth=auth,
                )
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_404_when_meta_belongs_to_other_tenant(self):
        from fastapi import HTTPException

        from cyrenza.routers.batches import batches_events_resume

        request = MagicMock()
        request.headers = {}
        auth = MagicMock()
        auth.tenant_id = "t-1"

        with (
            patch(
                "cyrenza.routers.batches.fetch_stream_meta",
                new_callable=AsyncMock,
                return_value={"tenant_id": "other-tenant", "status": "in_progress"},
            ),
            patch(
                "cyrenza.routers.batches.get_redis",
                return_value=AsyncMock(),
            ),
        ):
            with pytest.raises(HTTPException) as exc:
                await batches_events_resume(
                    stream_id="s-1", request=request, auth=auth,
                )
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_replays_completed_stream_and_closes(self):
        """Completed stream — resume replays persisted events +
        returns without XREAD blocking."""
        from cyrenza.routers.batches import _corpus_resume_generator

        replayed = [
            ("1-0", "corpus_started", '{"total_documents": 2}'),
            ("2-0", "cluster_done", '{"cluster_id": 0}'),
            ("3-0", "corpus_completed", '{"cluster_count": 1}'),
        ]

        with patch(
            "cyrenza.routers.batches.read_events_after",
            new_callable=AsyncMock, return_value=replayed,
        ):
            frames = []
            async for frame in _corpus_resume_generator(
                redis=AsyncMock(),
                stream_id="s-1",
                meta={"tenant_id": "t-1", "status": "completed"},
                last_event_id=None,
            ):
                frames.append(frame)

        # 3 events replayed — generator stops at corpus_completed.
        assert len(frames) == 3
        decoded = b"".join(frames).decode("utf-8")
        assert "corpus_started" in decoded
        assert "cluster_done" in decoded
        assert "corpus_completed" in decoded

    @pytest.mark.asyncio
    async def test_router_registered(self):
        from cyrenza.routers.batches import router
        paths = {r.path for r in router.routes}
        assert "/batches/{stream_id}/events" in paths
        assert "/batches/{batch_run_id}" in paths
