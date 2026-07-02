"""Tier E6 — temporal clustering mode tests.

Covers:

* ``_temporal_cluster`` — sorts by created_at ascending, splits into
  k equal windows, caps at _CLUSTER_SIZE_CAP, handles missing
  timestamps by sorting to end.
* ``cluster_documents(clustering_mode="temporal")`` — skips embedding
  entirely; unknown mode falls open to semantic.
* ``vault_analyze_corpus`` — accepts/validates the new arg, threads
  it through the orchestrator, records it in the CorpusRunRow
  payload.
* ``run_hierarchical_batch`` — temporal mode short-circuits the
  embedding call.
* Legal agent YAMLs document the mode.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _mk_row(file_id: str, created_at: datetime | None):
    row = MagicMock()
    row.id = file_id
    row.filename = f"{file_id}.pdf"
    row.storage_path = f"/s/{file_id}.pdf"
    row.document_type = "pdf"
    row.size_bytes = 10_000
    row.created_at = created_at
    row.content_hash = None
    return row


# =============================================================================
# _temporal_cluster pure helper
# =============================================================================

class TestTemporalClusterHelper:

    def test_sorts_ascending_and_splits_into_windows(self):
        from cyrenza.tools.batch.hierarchical import _temporal_cluster

        base = datetime(2024, 1, 1, tzinfo=UTC)
        rows = [
            _mk_row("f-oldest", base),
            _mk_row("f-mid", base + timedelta(days=30)),
            _mk_row("f-newest", base + timedelta(days=60)),
        ]
        # target=1 ⇒ k=3 ⇒ 3 single-file windows.
        clusters = _temporal_cluster(rows, target=1)
        assert len(clusters) == 3
        # Oldest-first ordering.
        assert clusters[0] == ["f-oldest"]
        assert clusters[1] == ["f-mid"]
        assert clusters[2] == ["f-newest"]

    def test_missing_timestamp_sorts_last(self):
        """Rows with created_at=None must land in the last window so
        they don't pollute the oldest bucket."""
        from cyrenza.tools.batch.hierarchical import _temporal_cluster

        base = datetime(2024, 1, 1, tzinfo=UTC)
        rows = [
            _mk_row("f-known", base),
            _mk_row("f-unknown", None),
        ]
        clusters = _temporal_cluster(rows, target=1)
        # Both in separate windows (k=2, window=1). f-unknown is last.
        flat = [fid for cluster in clusters for fid in cluster]
        assert flat.index("f-known") < flat.index("f-unknown")

    def test_target_larger_than_n_yields_single_cluster(self):
        from cyrenza.tools.batch.hierarchical import _temporal_cluster

        rows = [
            _mk_row(f"f{i}", datetime.now(UTC))
            for i in range(3)
        ]
        # Temporal _helper_ is called only by the clustering path after
        # the small-N fast-path in cluster_documents; calling it directly
        # with target=10 should still produce one window.
        clusters = _temporal_cluster(rows, target=10)
        assert len(clusters) == 1
        assert len(clusters[0]) == 3

    def test_splits_preserve_all_file_ids(self):
        """A 10-row batch with target=3 should produce ~4 windows
        covering every input id exactly once, in chronological order
        (windows may vary in size — ceiling-divide rounding is
        acceptable for the tail window)."""
        from cyrenza.tools.batch.hierarchical import _temporal_cluster

        base = datetime(2024, 1, 1, tzinfo=UTC)
        rows = [
            _mk_row(f"f{i}", base + timedelta(days=i))
            for i in range(10)
        ]
        clusters = _temporal_cluster(rows, target=3)
        # Every file_id present exactly once across windows.
        flat = [fid for cluster in clusters for fid in cluster]
        assert sorted(flat) == sorted(r.id for r in rows)
        # Chronological order preserved.
        assert flat == [f"f{i}" for i in range(10)]


# =============================================================================
# cluster_documents(clustering_mode="temporal")
# =============================================================================

class TestClusterDocumentsTemporal:

    @pytest.mark.asyncio
    async def test_temporal_skips_embedding_call(self):
        """Temporal mode must not invoke the embedding batch."""
        from cyrenza.tools.batch.hierarchical import cluster_documents

        base = datetime(2024, 1, 1, tzinfo=UTC)
        rows = [
            _mk_row(f"f{i}", base + timedelta(days=i))
            for i in range(500)
        ]

        db = AsyncMock()
        db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: rows),
        ))

        embed_mock = AsyncMock()
        preview_read_mock = AsyncMock(return_value="body")

        with (
            patch(
                "cyrenza.rag.embeddings.async_embed_batch", embed_mock,
            ),
            patch(
                "cyrenza.vault.reader.read_file_content",
                preview_read_mock,
            ),
        ):
            clusters = await cluster_documents(
                file_ids=[r.id for r in rows],
                tenant_id="t-1", workspace_id="ws-1", db=db,
                target_cluster_size=50,
                clustering_mode="temporal",
            )

        # Temporal bypasses both preview reads AND embedding.
        embed_mock.assert_not_awaited()
        preview_read_mock.assert_not_awaited()
        # 500 / 50 = 10 windows.
        assert len(clusters) == 10

    @pytest.mark.asyncio
    async def test_unknown_mode_falls_open_to_semantic(self):
        """An unknown clustering_mode from a new client shouldn't
        break the pipeline — log + fall back to semantic."""
        from cyrenza.tools.batch.hierarchical import cluster_documents

        rows = [
            _mk_row(f"f{i}", datetime.now(UTC))
            for i in range(3)
        ]

        db = AsyncMock()
        db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: rows),
        ))

        # Small N (3) + target default 200 → single cluster fast path.
        clusters = await cluster_documents(
            file_ids=[r.id for r in rows],
            tenant_id="t-1", workspace_id="ws-1", db=db,
            clustering_mode="nonsense",
        )
        # Falls open to semantic; with N<target, returns single cluster.
        assert len(clusters) == 1

    @pytest.mark.asyncio
    async def test_empty_file_ids_returns_empty_in_temporal(self):
        from cyrenza.tools.batch.hierarchical import cluster_documents
        db = AsyncMock()
        db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: []),
        ))
        clusters = await cluster_documents(
            file_ids=[], tenant_id="t-1", workspace_id="ws-1",
            db=db, clustering_mode="temporal",
        )
        assert clusters == []

    @pytest.mark.asyncio
    async def test_temporal_respects_cluster_size_cap(self):
        """A window that exceeds _CLUSTER_SIZE_CAP (100) must be split
        so downstream batch_process ceiling isn't violated."""
        from cyrenza.tools.batch.hierarchical import cluster_documents

        base = datetime(2024, 1, 1, tzinfo=UTC)
        rows = [
            _mk_row(f"f{i}", base + timedelta(hours=i))
            for i in range(250)
        ]

        db = AsyncMock()
        db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: rows),
        ))

        # target=200, so _temporal_cluster produces 2 windows of ~125
        # each — cap enforcement in cluster_documents splits each to
        # ≤100.
        clusters = await cluster_documents(
            file_ids=[r.id for r in rows],
            tenant_id="t-1", workspace_id="ws-1", db=db,
            target_cluster_size=200, clustering_mode="temporal",
        )
        assert all(len(c) <= 100 for c in clusters)


# =============================================================================
# run_hierarchical_batch threads clustering_mode
# =============================================================================

class TestRunHierarchicalBatchClusteringMode:

    @pytest.mark.asyncio
    async def test_temporal_mode_is_passed_to_cluster_documents(self):
        from cyrenza.tools.batch.hierarchical import run_hierarchical_batch
        from cyrenza.tools.batch.orchestrator import OrchestratorContext

        async def _noop(**_k):
            return None

        db = MagicMock()
        db.add = MagicMock()
        db.flush = AsyncMock()
        ctx = OrchestratorContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id=None, message_id=None,
            db=db, redis=AsyncMock(),
            agent_prompt="p", agent_name="corpus-agent",
            agent_industry="legal",
            tool_results_this_turn={}, emit_progress=_noop,
        )

        cluster_mock = AsyncMock(return_value=[["f1"]])
        artifact_mock = AsyncMock(return_value=(None, None, None))

        async def _fake_pipeline(**_k):
            return {
                "total_processed": 1, "total_failed": 0,
                "consistency_flags": [],
                "cross_document_intelligence": {},
            }

        with (
            patch(
                "cyrenza.tools.batch.hierarchical.cluster_documents",
                cluster_mock,
            ),
            patch(
                "cyrenza.tools.batch.orchestrator.run_batch_pipeline",
                side_effect=_fake_pipeline,
            ),
            patch(
                "cyrenza.tools.batch.corpus_artifact.render_corpus_artifact",
                artifact_mock,
            ),
            patch(
                "cyrenza.tools.batch.cluster_narrative.summarise_cluster",
                new_callable=AsyncMock, return_value="",
            ),
        ):
            await run_hierarchical_batch(
                file_ids=["f1"], instruction="x", ctx=ctx,
                corpus_stream_id="cs", corpus_run_id="cr",
                clustering_mode="temporal",
            )

        # cluster_documents received the temporal flag.
        cluster_mock.assert_awaited_once()
        assert (
            cluster_mock.await_args.kwargs["clustering_mode"] == "temporal"
        )


# =============================================================================
# vault_analyze_corpus tool surface
# =============================================================================

class TestVaultAnalyzeCorpusClusteringMode:

    @pytest.mark.asyncio
    async def test_tool_rejects_invalid_mode(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        db = MagicMock()
        db.add = MagicMock()
        db.flush = AsyncMock()
        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=db, redis=AsyncMock(),
        )
        result = await VaultAnalyzeCorpusTool().execute(
            {
                "file_ids": ["f1"], "instruction": "x",
                "clustering_mode": "bogus",
            },
            ctx,
        )
        assert result.is_error
        assert "clustering_mode" in (result.error_message or "")

    @pytest.mark.asyncio
    async def test_tool_records_mode_on_corpus_run_payload(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.admission import AdmissionResult
        from cyrenza.tools.batch.hierarchical import CorpusResult
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        db = MagicMock()
        added: list = []
        db.add = MagicMock(side_effect=lambda r: added.append(r))
        db.flush = AsyncMock()
        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=db, redis=AsyncMock(),
            agent_name="corpus-agent", agent_industry="legal",
        )

        canned = CorpusResult(
            total_documents=1, cluster_count=1, recursion_depth=1,
            clusters=[], aggregate={"total_processed": 1, "total_failed": 0,
                                    "cluster_count": 1, "themes": {
                                        "patterns": [], "anomalies": [],
                                        "recommendations": []},
                                    "numeric_field_presence": {},
                                    "flag_count": 0, "top_flags": [],
                                    "cluster_narratives": []},
        )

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
                new_callable=AsyncMock,
            ),
            patch(
                "cyrenza.tools.batch.hierarchical.run_hierarchical_batch",
                new_callable=AsyncMock, return_value=canned,
            ) as hier_mock,
        ):
            await VaultAnalyzeCorpusTool().execute(
                {
                    "file_ids": ["f1"], "instruction": "x",
                    "clustering_mode": "temporal",
                },
                ctx,
            )

        # Mode stamped onto the CorpusRunRow for audit.
        corpus_row = added[0]
        assert corpus_row.payload.get("clustering_mode") == "temporal"
        # And threaded through to the orchestrator call.
        hier_mock.assert_awaited_once()
        assert (
            hier_mock.await_args.kwargs["clustering_mode"] == "temporal"
        )

    @pytest.mark.asyncio
    async def test_default_mode_is_semantic(self):
        """Existing call sites (no clustering_mode) get semantic — the
        established behaviour doesn't change."""
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.admission import AdmissionResult
        from cyrenza.tools.batch.hierarchical import CorpusResult
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        db = MagicMock()
        db.add = MagicMock()
        db.flush = AsyncMock()
        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=db, redis=AsyncMock(),
        )

        canned = CorpusResult(
            total_documents=1, cluster_count=1, recursion_depth=1,
            clusters=[], aggregate={"total_processed": 0, "total_failed": 0,
                                    "cluster_count": 0, "themes": {
                                        "patterns": [], "anomalies": [],
                                        "recommendations": []},
                                    "numeric_field_presence": {},
                                    "flag_count": 0, "top_flags": [],
                                    "cluster_narratives": []},
        )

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
                new_callable=AsyncMock,
            ),
            patch(
                "cyrenza.tools.batch.hierarchical.run_hierarchical_batch",
                new_callable=AsyncMock, return_value=canned,
            ) as hier_mock,
        ):
            await VaultAnalyzeCorpusTool().execute(
                {"file_ids": ["f1"], "instruction": "x"}, ctx,
            )

        assert (
            hier_mock.await_args.kwargs["clustering_mode"] == "semantic"
        )

    def test_tool_parameters_advertise_both_modes(self):
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool
        params = VaultAnalyzeCorpusTool().parameters
        mode_param = params["properties"]["clustering_mode"]
        assert set(mode_param["enum"]) == {"semantic", "temporal"}
        assert mode_param["default"] == "semantic"


# =============================================================================
# Legal agent YAMLs document temporal mode
# =============================================================================

class TestLegalYamlsDocumentTemporal:

    @pytest.mark.skip(
        reason=(
            "STALE: the temporal-mode PROSE in agent tool_usage_guidance was "
            "removed from every agent spec, and the legal vertical (the only "
            "agents that carried it) was archived in the CRE refocus. The "
            "underlying feature is intact and still asserted at the tool-schema "
            "level by test_clustering_mode_param_in_tool_schema above "
            "(enum {semantic, temporal}); neither the live nor the archived "
            "litigation/discovery specs contain the 'clustering_mode'/'temporal' "
            "strings this test greps for, so there is no valid path to repoint to."
        )
    )
    def test_yamls_mention_temporal_mode(self):
        from pathlib import Path

        root = (
            Path(__file__).resolve().parent.parent
            / "cyrenza" / "agents" / "definitions" / "legal"
        )
        for name in ("litigation_support_v3.yaml", "discovery_research_v3.yaml"):
            text = (root / name).read_text()
            assert "clustering_mode" in text, (
                f"{name} missing temporal-mode guidance"
            )
            assert "temporal" in text
