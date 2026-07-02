"""Tier E3 — entity-graph enrichment + cluster drill-down tests.

Covers:

* ``top_entities_across_documents`` — aggregates across a file_ids
  window, enforces min_mentions, ranks by count, returns sample ids,
  best-effort on DB error, chunks large file_id lists.
* ``run_hierarchical_batch`` attaches ``top_entities`` to aggregate
  and threads them into the DOCX render call.
* ``VaultCorpusClusterDetailsTool`` — rejects missing id, tenant-ACL
  gate returns not_found (not 403), strips per-doc payloads when
  include_results=false, emits the drill-down metric.
* Registry wires the new tool.
* Legal agent YAMLs carry the new tools.
"""

from __future__ import annotations

from datetime import UTC
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# =============================================================================
# top_entities_across_documents
# =============================================================================

class TestTopEntitiesAcrossDocuments:

    def _mk_row(
        self, *, entity_text: str, entity_type: str,
        document_count: int, mean_confidence: float,
        display: str | None = None,
    ):
        row = MagicMock()
        row.entity_text = entity_text
        row.entity_text_display = display or entity_text.title()
        row.entity_type = entity_type
        row.document_count = document_count
        row.mean_confidence = mean_confidence
        return row

    @pytest.mark.asyncio
    async def test_empty_file_ids_returns_empty(self):
        from cyrenza.knowledge.document_graph import (
            top_entities_across_documents,
        )
        out = await top_entities_across_documents(
            file_ids=[], tenant_id="t-1", db=AsyncMock(),
        )
        assert out == []

    @pytest.mark.asyncio
    async def test_missing_tenant_returns_empty(self):
        from cyrenza.knowledge.document_graph import (
            top_entities_across_documents,
        )
        out = await top_entities_across_documents(
            file_ids=["f1"], tenant_id="", db=AsyncMock(),
        )
        assert out == []

    @pytest.mark.asyncio
    async def test_happy_path_ranks_by_document_count(self):
        from cyrenza.knowledge.document_graph import (
            top_entities_across_documents,
        )

        rows = [
            self._mk_row(
                entity_text="acme corp", entity_type="org",
                document_count=12, mean_confidence=0.9,
            ),
            self._mk_row(
                entity_text="john smith", entity_type="person",
                document_count=4, mean_confidence=0.8,
            ),
            # Filtered out — fewer than min_mentions=2.
            self._mk_row(
                entity_text="singleton", entity_type="org",
                document_count=1, mean_confidence=0.9,
            ),
        ]

        def _execute_side_effect(_stmt):
            # First call is the GROUP BY aggregation; sample-id calls
            # follow. Distinguish by whether the statement has the
            # GROUP BY shape — simpler: return the aggregation first
            # then sample ids per entity.
            if _execute_side_effect._calls == 0:
                _execute_side_effect._calls += 1
                return MagicMock(all=lambda: rows)
            _execute_side_effect._calls += 1
            # Sample-id query returns (doc_id,) tuples.
            return MagicMock(all=lambda: [("doc-1",), ("doc-2",)])

        _execute_side_effect._calls = 0
        db = AsyncMock()
        db.execute = AsyncMock(side_effect=_execute_side_effect)

        out = await top_entities_across_documents(
            file_ids=["f1", "f2", "f3"], tenant_id="t-1",
            db=db, limit=10, min_mentions=2,
        )

        assert len(out) == 2
        assert out[0]["entity_text_display"] == "Acme Corp"
        assert out[0]["document_count"] == 12
        assert out[0]["mean_confidence"] == 0.9
        assert "sample_document_ids" in out[0]
        # Filtered entry absent.
        display_names = [e["entity_text_display"] for e in out]
        assert "Singleton" not in display_names

    @pytest.mark.asyncio
    async def test_db_error_returns_empty(self):
        """A broken aggregation query never blocks the corpus
        aggregate path."""
        from cyrenza.knowledge.document_graph import (
            top_entities_across_documents,
        )
        db = AsyncMock()
        db.execute = AsyncMock(side_effect=RuntimeError("postgres down"))
        out = await top_entities_across_documents(
            file_ids=["f1"], tenant_id="t-1", db=db,
        )
        assert out == []

    @pytest.mark.asyncio
    async def test_chunks_large_file_id_lists(self):
        """file_ids larger than chunk_size get split so the IN clause
        stays planner-friendly."""
        from cyrenza.knowledge.document_graph import (
            top_entities_across_documents,
        )
        executed_counts: list = []

        def _capture(_stmt):
            executed_counts.append(1)
            return MagicMock(all=lambda: [])

        db = AsyncMock()
        db.execute = AsyncMock(side_effect=_capture)

        # 15_000 file_ids with chunk_size=5_000 → 3 aggregation calls.
        file_ids = [f"f{i}" for i in range(15_000)]
        await top_entities_across_documents(
            file_ids=file_ids, tenant_id="t-1", db=db,
            chunk_size=5_000,
        )
        # At least 3 executions (aggregation) — more if any entities
        # had triggered sample-id fetches (here they didn't).
        assert len(executed_counts) >= 3


# =============================================================================
# Hierarchical top_entities integration
# =============================================================================

class TestHierarchicalEntityEnrichment:

    @pytest.mark.asyncio
    async def test_top_entities_attached_to_aggregate(self):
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

        clusters_ids = [["f1"], ["f2"]]

        async def _fake_pipeline(**kwargs):
            return {
                "total_processed": 1, "total_failed": 0,
                "consistency_flags": [],
                "cross_document_intelligence": {
                    "statistical_summary": {"field_distributions": {}},
                    "insights": {
                        "patterns": [], "anomalies": [],
                        "recommendations": [],
                    },
                },
            }

        fake_entities = [
            {
                "entity_text_display": "Acme Corp",
                "entity_type": "org", "document_count": 3,
                "mean_confidence": 0.9, "sample_document_ids": ["f1"],
            },
        ]

        artifact_mock = AsyncMock(return_value=(None, None, None))

        with (
            patch(
                "cyrenza.tools.batch.hierarchical.cluster_documents",
                new_callable=AsyncMock, return_value=clusters_ids,
            ),
            patch(
                "cyrenza.tools.batch.orchestrator.run_batch_pipeline",
                side_effect=_fake_pipeline,
            ),
            patch(
                "cyrenza.knowledge.document_graph.top_entities_across_documents",
                new_callable=AsyncMock, return_value=fake_entities,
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
            result = await run_hierarchical_batch(
                file_ids=["f1", "f2"], instruction="x", ctx=ctx,
                corpus_stream_id="cs-xyz",
                corpus_run_id="cr-xyz",
            )

        # Aggregate carries top_entities.
        assert result.aggregate["top_entities"] == fake_entities
        # And it was threaded into the DOCX render call.
        artifact_mock.assert_awaited_once()
        assert (
            artifact_mock.await_args.kwargs["top_entities"]
            == fake_entities
        )

    @pytest.mark.asyncio
    async def test_empty_entities_do_not_add_key(self):
        """An empty return from the enrichment query must not attach
        an empty top_entities key — keeps the aggregate clean."""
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

        async def _fake_pipeline(**_k):
            return {
                "total_processed": 1, "total_failed": 0,
                "consistency_flags": [],
                "cross_document_intelligence": {
                    "statistical_summary": {"field_distributions": {}},
                    "insights": {
                        "patterns": [], "anomalies": [],
                        "recommendations": [],
                    },
                },
            }

        with (
            patch(
                "cyrenza.tools.batch.hierarchical.cluster_documents",
                new_callable=AsyncMock, return_value=[["f1"]],
            ),
            patch(
                "cyrenza.tools.batch.orchestrator.run_batch_pipeline",
                side_effect=_fake_pipeline,
            ),
            patch(
                "cyrenza.knowledge.document_graph.top_entities_across_documents",
                new_callable=AsyncMock, return_value=[],
            ),
            patch(
                "cyrenza.tools.batch.corpus_artifact.render_corpus_artifact",
                new_callable=AsyncMock, return_value=(None, None, None),
            ),
            patch(
                "cyrenza.tools.batch.cluster_narrative.summarise_cluster",
                new_callable=AsyncMock, return_value="",
            ),
        ):
            result = await run_hierarchical_batch(
                file_ids=["f1"], instruction="x", ctx=ctx,
                corpus_stream_id="cs-xyz",
                corpus_run_id="cr-xyz",
            )
        assert "top_entities" not in result.aggregate


# =============================================================================
# VaultCorpusClusterDetailsTool
# =============================================================================

class TestVaultCorpusClusterDetailsTool:

    def _mk_ctx(self):
        from cyrenza.tools.base import ToolContext
        db = MagicMock()
        db.get = AsyncMock()
        return ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=db, redis=AsyncMock(),
        )

    @pytest.mark.asyncio
    async def test_rejects_missing_batch_run_id(self):
        from cyrenza.tools.vault_corpus_cluster_details import (
            VaultCorpusClusterDetailsTool,
        )
        ctx = self._mk_ctx()
        result = await VaultCorpusClusterDetailsTool().execute(
            {"batch_run_id": ""}, ctx,
        )
        assert result.is_error
        assert "required" in (result.error_message or "").lower()

    @pytest.mark.asyncio
    async def test_not_found_on_missing_row(self):
        from cyrenza.tools.vault_corpus_cluster_details import (
            VaultCorpusClusterDetailsTool,
        )
        ctx = self._mk_ctx()
        ctx.db.get = AsyncMock(return_value=None)
        result = await VaultCorpusClusterDetailsTool().execute(
            {"batch_run_id": "br-missing"}, ctx,
        )
        assert result.is_error
        assert result.error_code == "not_found"

    @pytest.mark.asyncio
    async def test_cross_tenant_returns_not_found(self):
        """A batch_run_id owned by another tenant must 404-equivalent
        — don't leak existence."""
        from datetime import datetime

        from cyrenza.models import BatchRunRow
        from cyrenza.tools.vault_corpus_cluster_details import (
            VaultCorpusClusterDetailsTool,
        )

        ctx = self._mk_ctx()
        row = BatchRunRow(
            id="br-1", tenant_id="other-tenant",
            workspace_id="ws-x", user_id="u-x",
            stream_id="s-x", status="completed",
            attempts=1, max_attempts=3, payload={}, agent_context={},
            result_data={"total_processed": 5},
        )
        row.created_at = datetime.now(UTC)
        row.updated_at = datetime.now(UTC)
        ctx.db.get = AsyncMock(return_value=row)

        result = await VaultCorpusClusterDetailsTool().execute(
            {"batch_run_id": "br-1"}, ctx,
        )
        assert result.is_error
        assert result.error_code == "not_found"

    @pytest.mark.asyncio
    async def test_include_results_false_strips_heavy_payloads(self):
        from datetime import datetime

        from cyrenza.models import BatchRunRow
        from cyrenza.tools.vault_corpus_cluster_details import (
            VaultCorpusClusterDetailsTool,
        )

        ctx = self._mk_ctx()
        row = BatchRunRow(
            id="br-1", tenant_id="t-1",
            workspace_id="ws-1", user_id="u-1",
            stream_id="s-1", status="completed",
            attempts=1, max_attempts=3, payload={}, agent_context={},
            result_data={
                "plan_summary": "5 documents",
                "categories": [{"id": "c", "name": "C"}],
                "total_processed": 5, "total_failed": 0,
                "cross_document_intelligence": {"insights": {}},
                "consistency_flags": [{"msg": "x"}],
                "results": [{"file_id": "f1", "extracted_data": {"x": 1}}],
                "errors": [],
            },
        )
        row.created_at = datetime.now(UTC)
        row.updated_at = datetime.now(UTC)
        ctx.db.get = AsyncMock(return_value=row)

        result = await VaultCorpusClusterDetailsTool().execute(
            {"batch_run_id": "br-1"}, ctx,
        )
        assert not result.is_error
        assert result.data["total_processed"] == 5
        assert "cross_document_intelligence" in result.data
        assert "consistency_flags" in result.data
        # Heavy payloads stripped by default.
        assert "results" not in result.data
        assert "errors" not in result.data

    @pytest.mark.asyncio
    async def test_include_results_true_surfaces_per_doc_lists(self):
        from datetime import datetime

        from cyrenza.models import BatchRunRow
        from cyrenza.tools.vault_corpus_cluster_details import (
            VaultCorpusClusterDetailsTool,
        )

        ctx = self._mk_ctx()
        row = BatchRunRow(
            id="br-1", tenant_id="t-1",
            workspace_id="ws-1", user_id="u-1",
            stream_id="s-1", status="completed",
            attempts=1, max_attempts=3, payload={}, agent_context={},
            result_data={
                "total_processed": 5, "total_failed": 0,
                "cross_document_intelligence": {},
                "consistency_flags": [],
                "results": [{"file_id": f"f{i}"} for i in range(5)],
                "errors": [],
            },
        )
        row.created_at = datetime.now(UTC)
        row.updated_at = datetime.now(UTC)
        ctx.db.get = AsyncMock(return_value=row)

        result = await VaultCorpusClusterDetailsTool().execute(
            {"batch_run_id": "br-1", "include_results": True}, ctx,
        )
        assert not result.is_error
        assert "results" in result.data
        assert len(result.data["results"]) == 5

    @pytest.mark.asyncio
    async def test_emits_drill_down_metric(self):
        from datetime import datetime

        from cyrenza.models import BatchRunRow
        from cyrenza.tools.vault_corpus_cluster_details import (
            VaultCorpusClusterDetailsTool,
        )

        ctx = self._mk_ctx()
        row = BatchRunRow(
            id="br-1", tenant_id="t-1",
            workspace_id="ws-1", user_id="u-1",
            stream_id="s-1", status="completed",
            attempts=1, max_attempts=3, payload={}, agent_context={},
            result_data={"total_processed": 1},
        )
        row.created_at = datetime.now(UTC)
        row.updated_at = datetime.now(UTC)
        ctx.db.get = AsyncMock(return_value=row)

        with patch(
            "cyrenza.observability.metrics.record_corpus_cluster_drill_down",
        ) as metric_mock:
            await VaultCorpusClusterDetailsTool().execute(
                {"batch_run_id": "br-1"}, ctx,
            )
        metric_mock.assert_called_once()


# =============================================================================
# Registry + agent YAML wiring
# =============================================================================

class TestRegistryAndAgentYamlWiring:

    def test_cluster_details_tool_registered(self):
        from cyrenza.tools.registry import init_tool_registry
        registry = init_tool_registry()
        assert registry.get("vault_corpus_cluster_details") is not None

    def test_legal_yamls_reference_new_tools(self):
        # STALE (fixed): the legal vertical was archived in the CRE
        # refocus, so the live ``definitions/legal`` dir no longer
        # exists. These litigation/discovery specs — the only agents
        # wired to the corpus tools — now live under
        # ``definitions/_archived/legal`` and still carry the three
        # tool ids, so repoint the path there. The assertion (corpus
        # tools are wired into these specs) is unchanged.
        from pathlib import Path

        import yaml

        root = (
            Path(__file__).resolve().parent.parent
            / "cyrenza" / "agents" / "definitions" / "_archived" / "legal"
        )
        for name in ("litigation_support_v3.yaml", "discovery_research_v3.yaml"):
            spec_path = root / name
            content = yaml.safe_load(spec_path.read_text())
            # FORMAT ROT (fixed): the agent-spec ``tools`` list moved from
            # the old dict form (``- tool_id: x``) to the flat string form
            # (``- x``). Accept both so the assertion survives the schema
            # change.
            tool_ids = [
                t.get("tool_id") if isinstance(t, dict) else t
                for t in content.get("tools", [])
            ]
            assert "vault_analyze_corpus" in tool_ids, f"{name} missing vault_analyze_corpus"
            assert "vault_entity_search" in tool_ids, f"{name} missing vault_entity_search"
            assert (
                "vault_corpus_cluster_details" in tool_ids
            ), f"{name} missing vault_corpus_cluster_details"
