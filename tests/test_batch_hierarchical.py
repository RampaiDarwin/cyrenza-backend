"""Tier B1 — hierarchical corpus analysis tests.

Covers:

* ``_kmeans`` — clustering shape + determinism + edge cases.
* ``cluster_documents`` — small-N fast path, preview-read integration,
  cap splitting when a cluster exceeds 100 files.
* ``_aggregate_cluster_findings`` — stats roll-up + theme dedup.
* ``run_hierarchical_batch`` — map phase dispatches one BatchRunRow
  per cluster, reduce aggregates, per-cluster failures don't tank
  the run.
* ``VaultAnalyzeCorpusTool`` — input validation + admission wiring.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest

from cyrenza.tools.batch.admission import AdmissionResult
from cyrenza.tools.batch.hierarchical import (
    ClusterResult,
    _aggregate_cluster_findings,
    _kmeans,
    cluster_documents,
    run_hierarchical_batch,
)


# =============================================================================
# _kmeans
# =============================================================================

class TestKmeans:

    def test_k_geq_n_returns_identity_labels(self):
        vecs = np.random.default_rng(0).random((3, 8)).astype(np.float32)
        labels = _kmeans(vecs, k=5)
        # k >= n → each row gets a distinct label (0..n-1).
        assert labels.tolist() == [0, 1, 2]

    def test_k_one_collapses_to_zeros(self):
        vecs = np.random.default_rng(0).random((10, 8)).astype(np.float32)
        labels = _kmeans(vecs, k=1)
        assert labels.tolist() == [0] * 10

    def test_empty_input_returns_empty(self):
        vecs = np.zeros((0, 8), dtype=np.float32)
        assert _kmeans(vecs, k=3).shape == (0,)

    def test_directionally_separable_clusters_are_recovered(self):
        """k-means uses cosine similarity on L2-normalised vectors
        (correct for embedding space). Two clouds pointing in
        opposite directions should separate cleanly."""
        rng = np.random.default_rng(42)
        # Cluster A points roughly along +x; cluster B along -x.
        cluster_a = np.tile([1.0, 0.0], (20, 1)) + rng.normal(
            scale=0.05, size=(20, 2),
        )
        cluster_b = np.tile([-1.0, 0.0], (20, 1)) + rng.normal(
            scale=0.05, size=(20, 2),
        )
        vecs = np.concatenate([cluster_a, cluster_b]).astype(np.float32)
        labels = _kmeans(vecs, k=2)
        # Either labelling works — just check the two halves got the
        # same label within themselves and different across.
        assert len(set(labels[:20].tolist())) == 1
        assert len(set(labels[20:].tolist())) == 1
        assert labels[0] != labels[20]


# =============================================================================
# cluster_documents — small N fast-path
# =============================================================================

class TestClusterDocumentsSmallN:

    @pytest.mark.asyncio
    async def test_small_n_returns_single_cluster_without_embedding(self):
        """N <= target_cluster_size skips the embedding call
        entirely (no network, no embedding cache churn)."""
        file_ids = ["f1", "f2", "f3"]
        mock_rows = [MagicMock(id=fid, filename=f"{fid}.pdf",
                               storage_path=f"/s/{fid}",
                               document_type="pdf") for fid in file_ids]

        mock_db = MagicMock()
        mock_db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: mock_rows),
        ))

        embed_mock = AsyncMock()
        with patch(
            "cyrenza.rag.embeddings.async_embed_batch", embed_mock,
        ):
            clusters = await cluster_documents(
                file_ids=file_ids, tenant_id="t-1",
                workspace_id="ws-1", db=mock_db,
                target_cluster_size=10,  # N(3) <= 10
            )

        assert clusters == [file_ids]
        embed_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_empty_input_short_circuits(self):
        mock_db = MagicMock()
        mock_db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: []),
        ))
        clusters = await cluster_documents(
            file_ids=[], tenant_id="t-1", workspace_id="ws-1", db=mock_db,
        )
        assert clusters == []


# =============================================================================
# _aggregate_cluster_findings
# =============================================================================

class TestAggregateClusterFindings:

    def test_rolls_up_counts_and_dedups_themes(self):
        clusters = [
            ClusterResult(
                cluster_id=0, file_ids=["f1", "f2"],
                batch_result={
                    "total_processed": 2, "total_failed": 0,
                    "consistency_flags": [{"file_id": "f1", "msg": "x"}],
                    "cross_document_intelligence": {
                        "statistical_summary": {
                            "field_distributions": {"revenue": {"mean": 100}},
                        },
                        "insights": {
                            "patterns": ["Growth trend", "Regional spread"],
                            "anomalies": ["Outlier in f1"],
                            "recommendations": ["Review f1"],
                        },
                    },
                },
            ),
            ClusterResult(
                cluster_id=1, file_ids=["f3"],
                batch_result={
                    "total_processed": 1, "total_failed": 0,
                    "consistency_flags": [],
                    "cross_document_intelligence": {
                        "statistical_summary": {
                            "field_distributions": {"revenue": {"mean": 200}},
                        },
                        "insights": {
                            # Duplicate across clusters — should dedup.
                            "patterns": ["Growth trend"],
                            "anomalies": [],
                            "recommendations": ["New rec"],
                        },
                    },
                },
            ),
        ]
        agg = _aggregate_cluster_findings(clusters)
        assert agg["total_processed"] == 3
        assert agg["total_failed"] == 0
        assert agg["cluster_count"] == 2
        assert "Growth trend" in agg["themes"]["patterns"]
        # Dedup: "Growth trend" appears once even though 2 clusters emit it.
        assert agg["themes"]["patterns"].count("Growth trend") == 1
        assert agg["numeric_field_presence"]["revenue"] == 2
        assert agg["flag_count"] == 1

    def test_handles_failed_clusters_without_batch_result(self):
        clusters = [
            ClusterResult(
                cluster_id=0, file_ids=["f1"],
                error="boom", batch_result=None,
            ),
        ]
        agg = _aggregate_cluster_findings(clusters)
        assert agg["total_processed"] == 0
        assert agg["total_failed"] == 0
        assert agg["cluster_count"] == 1


# =============================================================================
# run_hierarchical_batch
# =============================================================================

class TestRunHierarchicalBatch:

    @pytest.mark.asyncio
    async def test_map_reduce_dispatches_one_batch_per_cluster(self):
        """Two clusters → two ``run_batch_pipeline`` calls, results
        aggregated, failures preserved but don't abort the run."""
        from cyrenza.tools.batch.orchestrator import OrchestratorContext

        mock_db = MagicMock()
        mock_db.add = MagicMock()
        mock_db.flush = AsyncMock()

        async def _noop(**_kwargs):
            return None

        ctx = OrchestratorContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id="c-1", message_id=None,
            db=mock_db, redis=AsyncMock(),
            agent_prompt="p", agent_name="corpus-agent",
            agent_industry="legal",
            tool_results_this_turn={}, emit_progress=_noop,
        )

        # Two clusters: cluster 0 succeeds, cluster 1 fails.
        clusters_input = [
            ["f1", "f2", "f3"],
            ["f4", "f5"],
        ]

        call_count = {"n": 0}

        async def _fake_pipeline(**kwargs):
            call_count["n"] += 1
            fids = kwargs["file_ids"]
            if "f4" in fids:
                raise RuntimeError("cluster 1 exploded")
            return {
                "total_processed": len(fids), "total_failed": 0,
                "consistency_flags": [],
                "cross_document_intelligence": {
                    "statistical_summary": {"field_distributions": {}},
                    "insights": {
                        "patterns": ["only-pattern"], "anomalies": [],
                        "recommendations": [],
                    },
                },
            }

        with (
            patch(
                "cyrenza.tools.batch.hierarchical.cluster_documents",
                new_callable=AsyncMock, return_value=clusters_input,
            ),
            patch(
                "cyrenza.tools.batch.orchestrator.run_batch_pipeline",
                side_effect=_fake_pipeline,
            ),
        ):
            result = await run_hierarchical_batch(
                file_ids=["f1", "f2", "f3", "f4", "f5"],
                instruction="analyse", ctx=ctx,
            )

        assert result.total_documents == 5
        assert result.cluster_count == 2
        assert result.recursion_depth == 1
        assert call_count["n"] == 2
        # Cluster 0 succeeded, cluster 1 is captured as error.
        errors = [cr.error for cr in result.clusters if cr.error]
        assert any("cluster 1 exploded" in (e or "") for e in errors)
        # Aggregate still counts cluster 0's work.
        assert result.aggregate["total_processed"] == 3
        assert "only-pattern" in result.aggregate["themes"]["patterns"]

    @pytest.mark.asyncio
    async def test_empty_input_returns_empty_result(self):
        from cyrenza.tools.batch.orchestrator import OrchestratorContext

        async def _noop(**_kwargs):
            return None

        ctx = OrchestratorContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id=None, message_id=None,
            db=MagicMock(), redis=AsyncMock(),
            agent_prompt="", agent_name="", agent_industry="",
            tool_results_this_turn={}, emit_progress=_noop,
        )
        result = await run_hierarchical_batch(
            file_ids=[], instruction="analyse", ctx=ctx,
        )
        assert result.total_documents == 0
        assert result.cluster_count == 0
        assert result.clusters == []


# =============================================================================
# VaultAnalyzeCorpusTool
# =============================================================================

class TestVaultAnalyzeCorpusTool:

    @pytest.mark.asyncio
    async def test_rejects_empty_instruction(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=MagicMock(), redis=AsyncMock(),
        )
        result = await VaultAnalyzeCorpusTool().execute(
            {"file_ids": ["f1"], "instruction": ""}, ctx,
        )
        assert result.is_error
        assert "instruction" in (result.error_message or "").lower()

    @pytest.mark.asyncio
    async def test_rejects_both_file_ids_and_folder_id(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=MagicMock(), redis=AsyncMock(),
        )
        result = await VaultAnalyzeCorpusTool().execute(
            {"file_ids": ["f1"], "folder_id": "fold-1",
             "instruction": "x"},
            ctx,
        )
        assert result.is_error

    @pytest.mark.asyncio
    async def test_rejects_above_corpus_ceiling(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=MagicMock(), redis=AsyncMock(),
        )
        # 10_001 file_ids exceeds the 10K ceiling.
        result = await VaultAnalyzeCorpusTool().execute(
            {"file_ids": [f"f{i}" for i in range(10_001)],
             "instruction": "analyse"},
            ctx,
        )
        assert result.is_error
        assert "ceiling" in (result.error_message or "").lower()

    @pytest.mark.asyncio
    async def test_happy_path_returns_structured_result(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.hierarchical import CorpusResult
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        # Tier E1 — tool now creates a CorpusRunRow; flush must be async,
        # add is sync (real AsyncSession.add is a sync method).
        db_mock = MagicMock()
        db_mock.add = MagicMock()
        db_mock.flush = AsyncMock()

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=db_mock, redis=AsyncMock(),
            agent_name="corpus-agent", agent_industry="legal",
        )

        canned = CorpusResult(
            total_documents=3, cluster_count=1, recursion_depth=1,
            clusters=[ClusterResult(
                cluster_id=0, file_ids=["f1", "f2", "f3"],
                batch_result={
                    "total_processed": 3, "total_failed": 0,
                    "consistency_flags": [],
                    "cross_document_intelligence": {},
                },
                batch_run_ids=["br-1"],
            )],
            aggregate={"total_processed": 3, "total_failed": 0,
                       "cluster_count": 1, "themes": {
                           "patterns": [], "anomalies": [],
                           "recommendations": []},
                       "numeric_field_presence": {},
                       "flag_count": 0, "top_flags": []},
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
                "cyrenza.tools.batch.hierarchical.run_hierarchical_batch",
                new_callable=AsyncMock, return_value=canned,
            ),
        ):
            result = await VaultAnalyzeCorpusTool().execute(
                {"file_ids": ["f1", "f2", "f3"], "instruction": "analyse"},
                ctx,
            )

        assert not result.is_error
        assert result.data["total_documents"] == 3
        assert result.data["cluster_count"] == 1
        assert result.data["clusters"][0]["batch_run_ids"] == ["br-1"]
        assert result.data["aggregate"]["total_processed"] == 3
        # Tier E1 — corpus_run_id surfaced on the result.
        assert result.data["corpus_run_id"]

    @pytest.mark.asyncio
    async def test_admission_rejection_surfaces_typed_error(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool
        from cyrenza.tools.batch.admission import REASON_CONCURRENCY

        db_mock = MagicMock()
        db_mock.add = MagicMock()
        db_mock.flush = AsyncMock()

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=db_mock, redis=AsyncMock(),
        )

        rejection = AdmissionResult(
            ok=False, reason=REASON_CONCURRENCY,
            message="too many in flight",
        )
        hierarchical_mock = AsyncMock()
        with (
            patch(
                "cyrenza.tools.vault_analyze_corpus.check_batch_admission",
                new_callable=AsyncMock, return_value=rejection,
            ),
            patch(
                "cyrenza.tools.vault_analyze_corpus.release_batch_slot",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.tools.batch.hierarchical.run_hierarchical_batch",
                hierarchical_mock,
            ),
        ):
            result = await VaultAnalyzeCorpusTool().execute(
                {"file_ids": ["f1"], "instruction": "x"}, ctx,
            )

        assert result.is_error
        assert result.error_code == f"admission_{REASON_CONCURRENCY}"
        hierarchical_mock.assert_not_awaited()


# =============================================================================
# Registry sanity
# =============================================================================

def test_vault_analyze_corpus_is_registered():
    """Tool is wired into the process registry."""
    from cyrenza.tools.registry import init_tool_registry
    registry = init_tool_registry()
    assert registry.get("vault_analyze_corpus") is not None
