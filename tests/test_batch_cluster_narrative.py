"""Tier E1 — per-cluster narrative + CorpusRunRow lifecycle tests.

Covers:

* ``summarise_cluster`` — skip-on-empty short-circuit, success path,
  failure path returns empty, metric emission on each outcome.
* ``run_hierarchical_batch`` runs the narrative pass and attaches
  results to ``ClusterResult.narrative`` + ``aggregate.cluster_narratives``.
* Failed clusters don't get narratives.
* ``vault_analyze_corpus`` creates a ``CorpusRunRow`` with status
  ``pending`` → ``clustering`` → ``completed`` on happy path.
* Admission rejection leaves the row at ``status='rejected'`` for
  audit.
* Pipeline exception leaves the row at ``status='failed'``.
* Tool return carries ``corpus_run_id`` + narratives per cluster.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# =============================================================================
# summarise_cluster
# =============================================================================

class TestSummariseCluster:

    @pytest.mark.asyncio
    async def test_skips_when_batch_result_is_none(self):
        from cyrenza.tools.batch.cluster_narrative import summarise_cluster
        out = await summarise_cluster(
            cluster_id=0, file_count=5, batch_result=None,
        )
        assert out == ""

    @pytest.mark.asyncio
    async def test_skips_when_no_substantive_findings(self):
        """Empty stats + empty insights + no flags → no LLM call."""
        from cyrenza.tools.batch.cluster_narrative import summarise_cluster
        empty_result = {
            "cross_document_intelligence": {
                "statistical_summary": {},
                "insights": {},
            },
            "consistency_flags": [],
        }

        from cyrenza.llm.providers import get_provider
        with patch(
            "cyrenza.llm.providers.get_provider",
        ) as provider_patch:
            out = await summarise_cluster(
                cluster_id=0, file_count=5, batch_result=empty_result,
            )
        assert out == ""
        provider_patch.assert_not_called()

    @pytest.mark.asyncio
    async def test_happy_path_returns_narrative(self):
        from cyrenza.tools.batch.cluster_narrative import summarise_cluster

        batch_result = {
            "consistency_flags": [{"file_id": "f1", "message": "outlier"}],
            "cross_document_intelligence": {
                "statistical_summary": {
                    "field_distributions": {
                        "revenue": {"mean": 5_000_000, "max": 10_000_000},
                    },
                },
                "insights": {
                    "patterns": ["consistent contract structure"],
                    "anomalies": ["one outlier in Q3 2024"],
                    "recommendations": ["review outlier manually"],
                },
            },
        }

        async def _fake_stream(*_args, **_kwargs):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(
                delta_type="text_delta",
                text=(
                    "This cluster holds a set of commercial contracts with "
                    "consistent revenue distributions and one Q3 2024 "
                    "outlier.\n\nThe outlier warrants manual review; "
                    "other docs follow the firm's standard template."
                ),
            )

        fake_provider = MagicMock()
        fake_provider.stream = _fake_stream

        from cyrenza.llm.registry import ModelInfo
        fake_model = ModelInfo(
            model_id="fake", provider="anthropic", display_name="fake",
            context_window=200_000, max_output_tokens=8192,
            input_price_per_m=1.0, output_price_per_m=5.0,
        )

        with (
            patch(
                "cyrenza.llm.registry.resolve_model",
                return_value=fake_model,
            ),
            patch(
                "cyrenza.llm.providers.get_provider",
                return_value=fake_provider,
            ),
            patch(
                "cyrenza.observability.metrics.record_corpus_cluster_narrative",
            ) as metric_mock,
        ):
            out = await summarise_cluster(
                cluster_id=0, file_count=5,
                batch_result=batch_result,
                agent_prompt="You are a contract reviewer.",
                agent_industry="legal",
            )

        assert "cluster" in out.lower() or "contract" in out.lower()
        # Two-paragraph structure (at least one double-newline).
        assert "\n\n" in out
        metric_mock.assert_called_once()
        assert metric_mock.call_args.kwargs["outcome"] == "success"

    @pytest.mark.asyncio
    async def test_llm_failure_returns_empty_and_records_error(self):
        from cyrenza.tools.batch.cluster_narrative import summarise_cluster

        batch_result = {
            "consistency_flags": [],
            "cross_document_intelligence": {
                "statistical_summary": {
                    "field_distributions": {"x": {"mean": 1}},
                },
                "insights": {"patterns": ["p1"]},
            },
        }

        with (
            patch(
                "cyrenza.llm.registry.resolve_model",
                side_effect=RuntimeError("provider unavailable"),
            ),
            patch(
                "cyrenza.observability.metrics.record_corpus_cluster_narrative",
            ) as metric_mock,
        ):
            out = await summarise_cluster(
                cluster_id=0, file_count=5, batch_result=batch_result,
            )
        assert out == ""
        metric_mock.assert_called_once()
        assert metric_mock.call_args.kwargs["outcome"] == "error"

    @pytest.mark.asyncio
    async def test_empty_llm_output_records_empty_outcome(self):
        from cyrenza.tools.batch.cluster_narrative import summarise_cluster

        batch_result = {
            "consistency_flags": [],
            "cross_document_intelligence": {
                "statistical_summary": {
                    "field_distributions": {"x": {"mean": 1}},
                },
                "insights": {"patterns": ["p1"]},
            },
        }

        async def _silent_stream(*_args, **_kwargs):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(delta_type="text_delta", text="   \n  ")

        fake_provider = MagicMock()
        fake_provider.stream = _silent_stream

        from cyrenza.llm.registry import ModelInfo
        fake_model = ModelInfo(
            model_id="fake", provider="anthropic", display_name="fake",
            context_window=200_000, max_output_tokens=8192,
            input_price_per_m=1.0, output_price_per_m=5.0,
        )

        with (
            patch(
                "cyrenza.llm.registry.resolve_model",
                return_value=fake_model,
            ),
            patch(
                "cyrenza.llm.providers.get_provider",
                return_value=fake_provider,
            ),
            patch(
                "cyrenza.observability.metrics.record_corpus_cluster_narrative",
            ) as metric_mock,
        ):
            out = await summarise_cluster(
                cluster_id=0, file_count=5, batch_result=batch_result,
            )
        assert out == ""
        metric_mock.assert_called_once()
        assert metric_mock.call_args.kwargs["outcome"] == "empty"


# =============================================================================
# hierarchical.run_hierarchical_batch narrative integration
# =============================================================================

class TestNarrativeIntegration:

    @pytest.mark.asyncio
    async def test_attaches_narratives_to_cluster_results_and_aggregate(self):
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

        # Two clusters → two narratives.
        clusters_input = [["f1", "f2"], ["f3", "f4"]]

        async def _fake_pipeline(**kwargs):
            return {
                "total_processed": len(kwargs["file_ids"]),
                "total_failed": 0,
                "consistency_flags": [{"file_id": "f1", "msg": "x"}],
                "cross_document_intelligence": {
                    "statistical_summary": {
                        "field_distributions": {"revenue": {"mean": 100}},
                    },
                    "insights": {
                        "patterns": ["pattern A"], "anomalies": [],
                        "recommendations": [],
                    },
                },
            }

        narrative_calls: list = []

        async def _fake_summarise(**kwargs):
            narrative_calls.append(kwargs)
            return f"Narrative for cluster {kwargs['cluster_id']}"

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
                "cyrenza.tools.batch.cluster_narrative.summarise_cluster",
                side_effect=_fake_summarise,
            ),
        ):
            result = await run_hierarchical_batch(
                file_ids=["f1", "f2", "f3", "f4"],
                instruction="analyse", ctx=ctx,
            )

        assert result.cluster_count == 2
        # Both clusters got a narrative call.
        assert len(narrative_calls) == 2
        # ClusterResult.narrative populated.
        for cr in result.clusters:
            assert cr.narrative.startswith("Narrative for cluster")
        # Aggregate surfaces the narratives.
        assert len(result.aggregate["cluster_narratives"]) == 2
        assert all(
            "narrative" in n and "cluster_id" in n
            for n in result.aggregate["cluster_narratives"]
        )

    @pytest.mark.asyncio
    async def test_failed_cluster_gets_no_narrative(self):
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

        # One cluster fails, one succeeds.
        clusters_input = [["f1", "f2"], ["f3", "f4"]]

        async def _fake_pipeline(**kwargs):
            if "f1" in kwargs["file_ids"]:
                raise RuntimeError("cluster 0 exploded")
            return {
                "total_processed": 2, "total_failed": 0,
                "consistency_flags": [],
                "cross_document_intelligence": {
                    "statistical_summary": {
                        "field_distributions": {"x": {"mean": 1}},
                    },
                    "insights": {
                        "patterns": ["p"], "anomalies": [], "recommendations": [],
                    },
                },
            }

        summarise_mock = AsyncMock(return_value="Success narrative")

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
                "cyrenza.tools.batch.cluster_narrative.summarise_cluster",
                summarise_mock,
            ),
        ):
            result = await run_hierarchical_batch(
                file_ids=["f1", "f2", "f3", "f4"],
                instruction="analyse", ctx=ctx,
            )

        # Narrative fired only for the successful cluster.
        assert summarise_mock.await_count == 1
        by_id = {cr.cluster_id: cr for cr in result.clusters}
        # Failed cluster has no narrative.
        failed = [cr for cr in result.clusters if cr.error][0]
        assert failed.narrative == ""
        # Successful cluster has one.
        ok_cluster = [cr for cr in result.clusters if not cr.error][0]
        assert ok_cluster.narrative == "Success narrative"


# =============================================================================
# CorpusRunRow lifecycle
# =============================================================================

class TestCorpusRunRowLifecycle:

    def _mk_ctx(self):
        from cyrenza.tools.base import ToolContext
        db = MagicMock()
        db.add = MagicMock()
        db.flush = AsyncMock()
        return ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=db, redis=AsyncMock(),
            agent_name="corpus-agent", agent_industry="legal",
        )

    @pytest.mark.asyncio
    async def test_happy_path_creates_row_flips_to_completed(self):
        from cyrenza.tools.batch.admission import AdmissionResult
        from cyrenza.tools.batch.hierarchical import (
            ClusterResult,
            CorpusResult,
        )
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        ctx = self._mk_ctx()
        added_rows: list = []
        ctx.db.add = MagicMock(side_effect=lambda r: added_rows.append(r))

        canned = CorpusResult(
            total_documents=3, cluster_count=1, recursion_depth=1,
            clusters=[ClusterResult(
                cluster_id=0, file_ids=["f1", "f2", "f3"],
                batch_result={
                    "total_processed": 3, "total_failed": 0,
                    "consistency_flags": [],
                    "cross_document_intelligence": {},
                },
                batch_run_ids=["br-1", "br-2"],
                narrative="Two-paragraph narrative.",
            )],
            aggregate={"total_processed": 3, "total_failed": 0,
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
            ),
        ):
            result = await VaultAnalyzeCorpusTool().execute(
                {"file_ids": ["f1", "f2", "f3"], "instruction": "analyse"},
                ctx,
            )

        assert not result.is_error
        assert result.data["corpus_run_id"] == added_rows[0].id
        # Row ended up completed + carries result_data + cluster ids.
        corpus_run = added_rows[0]
        assert corpus_run.status == "completed"
        assert corpus_run.cluster_count == 1
        assert corpus_run.cluster_batch_run_ids == ["br-1", "br-2"]
        assert corpus_run.result_data is not None
        # Per-cluster narrative surfaces on the tool result.
        assert (
            result.data["clusters"][0]["narrative"]
            == "Two-paragraph narrative."
        )

    @pytest.mark.asyncio
    async def test_admission_rejection_leaves_row_rejected(self):
        from cyrenza.tools.batch.admission import (
            REASON_CONCURRENCY,
            AdmissionResult,
        )
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        ctx = self._mk_ctx()
        added_rows: list = []
        ctx.db.add = MagicMock(side_effect=lambda r: added_rows.append(r))

        rejection = AdmissionResult(
            ok=False, reason=REASON_CONCURRENCY,
            message="too many in flight",
        )

        with (
            patch(
                "cyrenza.tools.vault_analyze_corpus.check_batch_admission",
                new_callable=AsyncMock, return_value=rejection,
            ),
            patch(
                "cyrenza.tools.vault_analyze_corpus.release_batch_slot",
                new_callable=AsyncMock, return_value=None,
            ),
        ):
            result = await VaultAnalyzeCorpusTool().execute(
                {"file_ids": ["f1"], "instruction": "x"}, ctx,
            )

        assert result.is_error
        # Row persisted + marked rejected for audit.
        assert len(added_rows) == 1
        assert added_rows[0].status == "rejected"
        assert "too many" in (added_rows[0].last_error or "")

    @pytest.mark.asyncio
    async def test_pipeline_exception_leaves_row_failed(self):
        from cyrenza.tools.batch.admission import AdmissionResult
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        ctx = self._mk_ctx()
        added_rows: list = []
        ctx.db.add = MagicMock(side_effect=lambda r: added_rows.append(r))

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
                "cyrenza.pipeline.sse_accumulator.xadd_external_event",
                new_callable=AsyncMock, return_value="1-0",
            ),
            patch(
                "cyrenza.tools.batch.hierarchical.run_hierarchical_batch",
                new_callable=AsyncMock,
                side_effect=RuntimeError("pipeline exploded"),
            ),
        ):
            result = await VaultAnalyzeCorpusTool().execute(
                {"file_ids": ["f1"], "instruction": "x"}, ctx,
            )

        assert result.is_error
        corpus_run = added_rows[0]
        assert corpus_run.status == "failed"
        assert "pipeline exploded" in (corpus_run.last_error or "")

    @pytest.mark.asyncio
    async def test_approved_budget_stamped_onto_row(self):
        """When admission consumes a corpus-budget approval, the row
        records the approved spend for audit."""
        from cyrenza.tools.batch.admission import AdmissionResult
        from cyrenza.tools.batch.hierarchical import CorpusResult
        from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

        ctx = self._mk_ctx()
        added_rows: list = []
        ctx.db.add = MagicMock(side_effect=lambda r: added_rows.append(r))

        admission = AdmissionResult(
            ok=True, projected_spend_usd=120.0,
            corpus_budget_approval_id="approval-42",
        )

        canned = CorpusResult(
            total_documents=0, cluster_count=0, recursion_depth=1,
            clusters=[], aggregate={"total_processed": 0,
                                    "total_failed": 0,
                                    "cluster_count": 0,
                                    "themes": {"patterns": [], "anomalies": [],
                                               "recommendations": []},
                                    "numeric_field_presence": {},
                                    "flag_count": 0, "top_flags": [],
                                    "cluster_narratives": []},
        )

        with (
            patch(
                "cyrenza.tools.vault_analyze_corpus.check_batch_admission",
                new_callable=AsyncMock, return_value=admission,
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
            ),
        ):
            await VaultAnalyzeCorpusTool().execute(
                {"file_ids": ["f1"], "instruction": "x"}, ctx,
            )

        assert added_rows[0].budget_usd_approved == 120.0


# =============================================================================
# ClusterResult.narrative default
# =============================================================================

class TestClusterResultNarrative:

    def test_default_narrative_is_empty_string(self):
        from cyrenza.tools.batch.hierarchical import ClusterResult
        cr = ClusterResult(cluster_id=0, file_ids=["f1"])
        assert cr.narrative == ""


# =============================================================================
# Migration chain
# =============================================================================

def test_migration_049_reparented_to_048():
    """Regression guard: when 048 (corpus_runs) landed in E1, 049
    (corpus_budget_approvals) had to be re-parented to follow it."""
    import importlib.util
    from pathlib import Path

    migration_path = (
        Path(__file__).resolve().parent.parent
        / "alembic" / "versions"
        / "049_corpus_budget_approvals.py"
    )
    spec = importlib.util.spec_from_file_location(
        "_migration_049", str(migration_path),
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.down_revision == "048"
    assert mod.revision == "049"
