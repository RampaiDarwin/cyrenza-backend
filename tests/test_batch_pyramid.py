"""Tier E2 — pyramid synthesis + corpus-level DOCX deliverable tests.

Covers:

* ``_should_recurse`` — gates on ``corpus_pyramid_threshold``.
* ``_serialise_cluster_for_pyramid`` — compact synthetic-doc shape,
  caps at 3000 chars, pulls narrative + stats + flags.
* ``_pyramid_reduce`` — success path, best-effort failure path,
  creates a BatchRunRow for observability.
* ``run_hierarchical_batch`` — recursion_depth=1 below threshold,
  recursion_depth=2 above, pyramid result attached to aggregate.
* Extractor ``synthetic_content`` mode — skips vault read, uses
  supplied text.
* Orchestrator constructs ``_SyntheticRow`` stand-ins for pyramid
  file_ids.
* ``render_corpus_artifact`` — findings shape, integrity-gate + soft
  degrade, persist + ingest enqueue.
* ``corpus_analysis`` template loaded by the synthesis engine.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# =============================================================================
# _should_recurse + threshold config
# =============================================================================

class TestShouldRecurse:

    def test_below_threshold_returns_false(self):
        from cyrenza.tools.batch.hierarchical import _should_recurse
        assert _should_recurse(10) is False

    def test_at_threshold_returns_false(self):
        """50 == default threshold, >50 is the recursion trigger."""
        from cyrenza.tools.batch.hierarchical import _should_recurse
        assert _should_recurse(50) is False

    def test_above_threshold_returns_true(self):
        from cyrenza.tools.batch.hierarchical import _should_recurse
        assert _should_recurse(51) is True
        assert _should_recurse(500) is True

    def test_threshold_setting_exists(self):
        from cyrenza.config import get_settings
        assert hasattr(get_settings(), "corpus_pyramid_threshold")


# =============================================================================
# _serialise_cluster_for_pyramid
# =============================================================================

class TestSerialiseClusterForPyramid:

    def test_narrative_and_stats_appear_in_body(self):
        from cyrenza.tools.batch.hierarchical import (
            ClusterResult,
            _serialise_cluster_for_pyramid,
        )
        cr = ClusterResult(
            cluster_id=3, file_ids=["f1", "f2"],
            narrative="Two-paragraph narrative about contracts.",
            batch_result={
                "consistency_flags": [{"msg": "outlier"}],
                "cross_document_intelligence": {
                    "statistical_summary": {
                        "field_distributions": {"revenue": {"mean": 1}},
                    },
                    "insights": {"patterns": ["p1"]},
                },
            },
            batch_run_ids=["br-1"],
        )
        body = _serialise_cluster_for_pyramid(cr)
        assert "Cluster 3" in body
        assert "Two-paragraph narrative" in body
        assert "revenue" in body
        assert "patterns" in body

    def test_caps_at_3000_chars(self):
        from cyrenza.tools.batch.hierarchical import (
            ClusterResult,
            _serialise_cluster_for_pyramid,
        )
        cr = ClusterResult(
            cluster_id=0, file_ids=["f"] * 100,
            narrative="x" * 10_000,
        )
        body = _serialise_cluster_for_pyramid(cr)
        assert len(body) <= 3000

    def test_errored_cluster_still_serialises_with_error_note(self):
        from cyrenza.tools.batch.hierarchical import (
            ClusterResult,
            _serialise_cluster_for_pyramid,
        )
        cr = ClusterResult(
            cluster_id=2, file_ids=["f1"],
            error="timeout after 120s",
            narrative="partial finding",
        )
        body = _serialise_cluster_for_pyramid(cr)
        assert "error" in body.lower()


# =============================================================================
# _pyramid_reduce
# =============================================================================

class TestPyramidReduce:

    def _make_cluster(self, cluster_id: int, narrative: str = "narr"):
        from cyrenza.tools.batch.hierarchical import ClusterResult
        return ClusterResult(
            cluster_id=cluster_id, file_ids=[f"f{cluster_id}_1"],
            narrative=narrative,
            batch_result={
                "consistency_flags": [],
                "cross_document_intelligence": {
                    "statistical_summary": {
                        "field_distributions": {"x": {"mean": 1}},
                    },
                    "insights": {"patterns": ["p"]},
                },
            },
        )

    def _make_ctx(self):
        from cyrenza.tools.batch.orchestrator import OrchestratorContext

        async def _noop(**_k):
            return None

        db = MagicMock()
        db.add = MagicMock()
        db.flush = AsyncMock()
        return OrchestratorContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id=None, message_id=None,
            db=db, redis=AsyncMock(),
            agent_prompt="p", agent_name="corpus-agent",
            agent_industry="legal",
            tool_results_this_turn={}, emit_progress=_noop,
        )

    @pytest.mark.asyncio
    async def test_happy_path_creates_meta_batch_run_row(self):
        from cyrenza.tools.batch.hierarchical import _pyramid_reduce

        ctx = self._make_ctx()
        clusters = [self._make_cluster(i) for i in range(3)]

        added_rows: list = []
        ctx.db.add = MagicMock(side_effect=lambda r: added_rows.append(r))

        canned_pipeline = {
            "total_processed": 3, "total_failed": 0,
            "consistency_flags": [],
            "cross_document_intelligence": {
                "insights": {"patterns": ["meta-pattern"]},
            },
        }

        with patch(
            "cyrenza.tools.batch.orchestrator.run_batch_pipeline",
            new_callable=AsyncMock, return_value=canned_pipeline,
        ):
            result = await _pyramid_reduce(
                cluster_results=clusters, instruction="analyse",
                ctx=ctx, depth=1, corpus_stream_id="cs-xyz",
            )

        assert result["depth"] == 1
        assert result["synthetic_doc_count"] == 3
        assert result["meta_batch_run_id"]
        # Parent BatchRunRow persisted + flipped to completed.
        assert len(added_rows) == 1
        assert added_rows[0].status == "completed"

    @pytest.mark.asyncio
    async def test_empty_clusters_returns_empty_dict(self):
        from cyrenza.tools.batch.hierarchical import _pyramid_reduce

        ctx = self._make_ctx()
        result = await _pyramid_reduce(
            cluster_results=[], instruction="analyse",
            ctx=ctx, depth=1, corpus_stream_id=None,
        )
        assert result == {}

    @pytest.mark.asyncio
    async def test_depth_ceiling_returns_empty(self):
        from cyrenza.tools.batch.hierarchical import (
            _PYRAMID_MAX_DEPTH,
            _pyramid_reduce,
        )
        ctx = self._make_ctx()
        result = await _pyramid_reduce(
            cluster_results=[self._make_cluster(0)],
            instruction="x", ctx=ctx,
            depth=_PYRAMID_MAX_DEPTH, corpus_stream_id=None,
        )
        assert result == {}

    @pytest.mark.asyncio
    async def test_pipeline_failure_marks_row_failed_returns_error_dict(self):
        from cyrenza.tools.batch.hierarchical import _pyramid_reduce

        ctx = self._make_ctx()
        added_rows: list = []
        ctx.db.add = MagicMock(side_effect=lambda r: added_rows.append(r))

        with patch(
            "cyrenza.tools.batch.orchestrator.run_batch_pipeline",
            new_callable=AsyncMock,
            side_effect=RuntimeError("meta-batch failed"),
        ):
            result = await _pyramid_reduce(
                cluster_results=[self._make_cluster(0)],
                instruction="x", ctx=ctx, depth=1,
                corpus_stream_id=None,
            )
        assert "error" in result
        assert "meta-batch failed" in result["error"]
        assert added_rows[0].status == "failed"


# =============================================================================
# Extractor synthetic_content mode
# =============================================================================

class TestExtractorSyntheticContent:

    @pytest.mark.asyncio
    async def test_synthetic_content_skips_vault_read(self):
        """When synthetic_content[file_id] is supplied, the extractor
        uses it directly and never calls read_file_content."""
        from cyrenza.tools.batch.extractor import extract_all_documents
        from cyrenza.tools.batch.models import (
            DocumentCategory,
            DocumentRole,
            ExtractionPlan,
        )

        plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="c",
                display_name="C",
                description="",
                file_ids=["synth-1"],
                extraction_schema={"x": "string"},
                role=DocumentRole.TARGET,
            )],
            total_documents=1,
            summary="1 synthetic doc",
        )

        synth_row = MagicMock(
            id="synth-1", filename="synthetic.txt",
            storage_path="", document_type="txt",
            size_bytes=1000, content_hash=None,
        )
        file_rows = {"synth-1": synth_row}

        read_mock = AsyncMock()

        async def _fake_stream(*_a, **_k):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(
                delta_type="text_delta",
                text='{"extracted_fields": {"x":"v"}, "confidence": {"x":0.9}}',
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
                "cyrenza.vault.reader.read_file_content", read_mock,
            ),
            patch(
                "cyrenza.llm.registry.resolve_model",
                return_value=fake_model,
            ),
            patch(
                "cyrenza.llm.providers.get_provider",
                return_value=fake_provider,
            ),
        ):
            results = await extract_all_documents(
                plan=plan, file_rows=file_rows, agent_prompt="",
                synthetic_content={"synth-1": "synthetic body text"},
            )

        assert len(results) == 1
        # Vault read never fired — text came from synthetic_content.
        read_mock.assert_not_called()


# =============================================================================
# Orchestrator _SyntheticRow injection
# =============================================================================

class TestOrchestratorSyntheticRow:

    @pytest.mark.asyncio
    async def test_synthetic_file_ids_get_in_memory_rows(self):
        """When synthetic_content is provided, the orchestrator
        fabricates row stand-ins so the extractor's row-lookup path
        doesn't need to branch."""
        from cyrenza.tools.batch.orchestrator import (
            OrchestratorContext,
            _SyntheticRow,
            run_batch_pipeline,
        )

        async def _noop(**_k):
            return None

        db = MagicMock()
        db.add = MagicMock()
        db.flush = AsyncMock()
        db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: []),
        ))

        ctx = OrchestratorContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id=None, message_id=None,
            db=db, redis=AsyncMock(),
            agent_prompt="p", agent_name="agent", agent_industry="legal",
            tool_results_this_turn={}, emit_progress=_noop,
        )

        captured_rows: dict = {}

        async def _capture_extract(*, plan, file_rows, **_):
            captured_rows.update(file_rows)
            return []

        from cyrenza.tools.batch.models import (
            CrossDocumentIntelligence,
            DocumentCategory,
            DocumentRole,
            ExtractionPlan,
        )

        with (
            patch(
                "cyrenza.tools.batch.orchestrator._load_existing_checkpoints",
                new_callable=AsyncMock, return_value={},
            ),
            patch(
                "cyrenza.tools.batch.planner.create_extraction_plan",
                new_callable=AsyncMock,
                return_value=ExtractionPlan(
                    categories=[DocumentCategory(
                        category_id="c", display_name="C",
                        description="", file_ids=["synth-0", "synth-1"],
                        extraction_schema={"x": "string"},
                        role=DocumentRole.TARGET,
                    )],
                    total_documents=2, summary="2 synthetic",
                ),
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
            await run_batch_pipeline(
                batch_run_id="br-1", ctx=ctx,
                file_ids=["synth-0", "synth-1"],
                instruction="analyse", generate_spreadsheet=False,
                synthetic_content={
                    "synth-0": "body 0", "synth-1": "body 1",
                },
            )

        # Synthetic rows were fabricated for the extractor.
        assert "synth-0" in captured_rows
        assert "synth-1" in captured_rows
        assert isinstance(captured_rows["synth-0"], _SyntheticRow)
        assert captured_rows["synth-0"].filename == "synthetic_synth-0.txt"


# =============================================================================
# run_hierarchical_batch recursion_depth integration
# =============================================================================

class TestHierarchicalPyramidIntegration:

    def _make_orch_ctx(self):
        from cyrenza.tools.batch.orchestrator import OrchestratorContext

        async def _noop(**_k):
            return None

        db = MagicMock()
        db.add = MagicMock()
        db.flush = AsyncMock()
        return OrchestratorContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id=None, message_id=None,
            db=db, redis=AsyncMock(),
            agent_prompt="p", agent_name="corpus-agent",
            agent_industry="legal",
            tool_results_this_turn={}, emit_progress=_noop,
        )

    @pytest.mark.asyncio
    async def test_below_threshold_recursion_depth_is_one(self):
        from cyrenza.tools.batch.hierarchical import run_hierarchical_batch

        ctx = self._make_orch_ctx()
        clusters_ids = [["f1"], ["f2"]]  # 2 clusters — below threshold

        async def _fake_pipeline(**kwargs):
            return {
                "total_processed": 1, "total_failed": 0,
                "consistency_flags": [],
                "cross_document_intelligence": {
                    "statistical_summary": {"field_distributions": {}},
                    "insights": {
                        "patterns": [], "anomalies": [], "recommendations": [],
                    },
                },
            }

        pyramid_mock = AsyncMock()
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
                "cyrenza.tools.batch.hierarchical._pyramid_reduce",
                pyramid_mock,
            ),
            patch(
                "cyrenza.tools.batch.corpus_artifact.render_corpus_artifact",
                artifact_mock,
            ),
        ):
            result = await run_hierarchical_batch(
                file_ids=["f1", "f2"], instruction="x", ctx=ctx,
                corpus_stream_id="cs-xyz",
                corpus_run_id="cr-xyz",
            )

        assert result.recursion_depth == 1
        # Pyramid should NOT fire below threshold.
        pyramid_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_above_threshold_recursion_depth_is_two(self):
        from cyrenza.tools.batch.hierarchical import run_hierarchical_batch

        ctx = self._make_orch_ctx()

        # Force 60 clusters (above the default 50 threshold).
        clusters_ids = [[f"f{i}"] for i in range(60)]

        async def _fake_pipeline(**kwargs):
            return {
                "total_processed": 1, "total_failed": 0,
                "consistency_flags": [],
                "cross_document_intelligence": {
                    "statistical_summary": {"field_distributions": {}},
                    "insights": {
                        "patterns": [], "anomalies": [], "recommendations": [],
                    },
                },
            }

        pyramid_mock = AsyncMock(return_value={
            "meta_batch_run_id": "meta-1",
            "depth": 1, "synthetic_doc_count": 60,
        })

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
                "cyrenza.tools.batch.hierarchical._pyramid_reduce",
                pyramid_mock,
            ),
            patch(
                "cyrenza.tools.batch.corpus_artifact.render_corpus_artifact",
                new_callable=AsyncMock, return_value=(None, None, None),
            ),
            # Skip the narrative pass for speed.
            patch(
                "cyrenza.tools.batch.cluster_narrative.summarise_cluster",
                new_callable=AsyncMock, return_value="",
            ),
        ):
            result = await run_hierarchical_batch(
                file_ids=[f"f{i}" for i in range(60)],
                instruction="x", ctx=ctx,
                corpus_stream_id="cs-xyz",
                corpus_run_id="cr-xyz",
            )

        assert result.recursion_depth == 2
        pyramid_mock.assert_awaited_once()
        assert "pyramid" in result.aggregate


# =============================================================================
# corpus_artifact render + persistence
# =============================================================================

class TestRenderCorpusArtifact:

    def _make_ctx(self):
        ctx = MagicMock()
        ctx.tenant_id = "t-1"
        ctx.workspace_id = "ws-1"
        ctx.user_id = "u-1"
        ctx.conversation_id = "c-1"
        ctx.message_id = None
        ctx.agent_name = "corpus-analyst"
        ctx.agent_industry = "legal"
        ctx.db = MagicMock()
        ctx.db.add = MagicMock()
        ctx.db.flush = AsyncMock()
        ctx.redis = AsyncMock()
        return ctx

    @pytest.mark.asyncio
    async def test_integrity_failure_returns_none_none_reason(self):
        from cyrenza.tools.artifact_integrity import IntegrityCheck
        from cyrenza.tools.batch.corpus_artifact import render_corpus_artifact

        ctx = self._make_ctx()
        synthesis_result = MagicMock()
        synthesis_result.sections = [
            MagicMock(heading="Executive Summary", body="body")
        ]
        synthesis_result.total_words.return_value = 50
        synthesis_result.to_markdown.return_value = "x"

        with (
            patch(
                "cyrenza.tools.artifact_synthesis.engine.synthesize_artifact",
                new_callable=AsyncMock, return_value=synthesis_result,
            ),
            patch(
                "cyrenza.tools.create_artifact._create_docx",
                return_value=b"PK\x00\x00",  # tiny — integrity rejects
            ),
            patch(
                "cyrenza.tools.artifact_integrity.verify_artifact_produced",
                return_value=IntegrityCheck(
                    ok=False, detail="too small", reason="empty_output",
                ),
            ),
        ):
            artifact_id, url, reason = await render_corpus_artifact(
                corpus_run_id="cr-1", stream_id="s-1",
                total_documents=100, cluster_count=5,
                recursion_depth=1, aggregate={},
                cluster_narratives=[], timings_ms={},
                budget_usd_approved=None, ctx=ctx,
                instruction="x",
            )

        assert artifact_id is None
        assert url is None
        assert "integrity_failed" in (reason or "")

    @pytest.mark.asyncio
    async def test_happy_path_returns_id_and_url(self):
        from cyrenza.tools.artifact_integrity import IntegrityCheck
        from cyrenza.tools.batch.corpus_artifact import render_corpus_artifact

        ctx = self._make_ctx()
        synthesis_result = MagicMock()
        synthesis_result.sections = [
            MagicMock(heading="Executive Summary", body="body")
        ]
        synthesis_result.total_words.return_value = 2500
        synthesis_result.to_markdown.return_value = "# Exec Summary\n..."

        with (
            patch(
                "cyrenza.tools.artifact_synthesis.engine.synthesize_artifact",
                new_callable=AsyncMock, return_value=synthesis_result,
            ),
            patch(
                "cyrenza.tools.create_artifact._create_docx",
                return_value=b"PK" + b"x" * 5000,  # > 500 byte floor
            ),
            patch(
                "cyrenza.tools.artifact_integrity.verify_artifact_produced",
                return_value=IntegrityCheck(ok=True, detail=""),
            ),
            patch(
                "cyrenza.vault.storage.store_artifact",
                new_callable=AsyncMock,
                return_value=("corpus/foo.docx", "https://x/download"),
            ),
            patch(
                "cyrenza.tools._artifact_persistence.persist_artifact",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.knowledge.ingest.enqueue_firm_knowledge_ingest",
                new_callable=AsyncMock, return_value="ingest-1",
            ),
            patch(
                "cyrenza.observability.metrics.record_corpus_artifact_rendered",
            ) as metric_mock,
        ):
            artifact_id, url, reason = await render_corpus_artifact(
                corpus_run_id="cr-1", stream_id="s-1",
                total_documents=100, cluster_count=5,
                recursion_depth=1,
                aggregate={
                    "total_processed": 100, "total_failed": 0,
                    "themes": {"patterns": [], "anomalies": [],
                               "recommendations": []},
                    "top_flags": [], "flag_count": 0,
                    "numeric_field_presence": {},
                },
                cluster_narratives=[{
                    "cluster_id": 0, "file_count": 5,
                    "narrative": "Narrative text.",
                    "batch_run_ids": ["br-1"],
                }],
                timings_ms={"cluster_ms": 100},
                budget_usd_approved=500.0, ctx=ctx,
                instruction="analyse",
            )

        assert artifact_id
        assert url == "https://x/download"
        assert reason is None
        metric_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_synthesis_failure_returns_reason(self):
        from cyrenza.tools.batch.corpus_artifact import render_corpus_artifact

        ctx = self._make_ctx()

        with patch(
            "cyrenza.tools.artifact_synthesis.engine.synthesize_artifact",
            new_callable=AsyncMock,
            side_effect=RuntimeError("synthesis blew up"),
        ):
            artifact_id, url, reason = await render_corpus_artifact(
                corpus_run_id="cr-1", stream_id="s-1",
                total_documents=100, cluster_count=5,
                recursion_depth=1, aggregate={},
                cluster_narratives=[], timings_ms={},
                budget_usd_approved=None, ctx=ctx,
                instruction="x",
            )
        assert artifact_id is None
        assert "synthesis blew up" in (reason or "")


# =============================================================================
# corpus_analysis template is loadable
# =============================================================================

class TestCorpusAnalysisTemplate:

    def test_template_registered(self):
        """Regression guard: dropping the yaml must land the type in
        the TEMPLATES registry and resolve_template picks it up
        instead of falling back to REPORT."""
        from cyrenza.tools.artifact_synthesis.templates import (
            TEMPLATES,
            resolve_template,
        )
        assert "corpus_analysis" in TEMPLATES
        sections = resolve_template("corpus_analysis")
        headings = [s.heading for s in sections]
        assert "Executive Summary" in headings
        assert "Corpus Overview" in headings
        assert "Cluster Summaries" in headings
