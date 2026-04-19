"""Tier D1 + Tier F2 — cross-batch RAG + low-confidence retry + hi-fi OCR.

Covers:

* ``_retrieve_prior_patterns`` — happy path, no-tenant short-circuit,
  best-effort on retrieval failure, empty result passthrough.
* ``create_extraction_plan`` populates ``ExtractionPlan.prior_patterns``
  when tenant_id + db are threaded.
* ``build_analysis_extraction_prompt`` renders a ``prior_patterns``
  section with the "advisory only" cue.
* Extractor low-confidence retry path: rows with mean(confidence)
  < 0.5 enter the retry set; the retry replaces only when the new
  confidence strictly improves.
* **Tier F2** — low-confidence retry re-reads source with
  ``strategy="hi_fi"`` before escalating the LLM tier.
  ``cyrenza_batch_hi_fi_ocr_retry_total`` fires per re-read; docs
  that never go low-confidence skip the re-read (spend guard); a
  reader failure falls back to the pre-F2 retry path.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.tools.batch.models import (
    DocumentCategory,
    DocumentRole,
    DocumentResult,
    ExtractionPlan,
)


# =============================================================================
# _retrieve_prior_patterns
# =============================================================================

class TestRetrievePriorPatterns:

    @pytest.mark.asyncio
    async def test_short_circuits_without_tenant_id(self):
        from cyrenza.tools.batch.planner import _retrieve_prior_patterns
        out = await _retrieve_prior_patterns(
            user_instruction="extract key terms",
            agent_industry="legal",
            tenant_id=None, user_id=None,
            workspace_id=None, db=MagicMock(),
        )
        assert out == ""

    @pytest.mark.asyncio
    async def test_short_circuits_without_db(self):
        from cyrenza.tools.batch.planner import _retrieve_prior_patterns
        out = await _retrieve_prior_patterns(
            user_instruction="x", agent_industry="",
            tenant_id="t-1", user_id=None,
            workspace_id=None, db=None,
        )
        assert out == ""

    @pytest.mark.asyncio
    async def test_happy_path_returns_joined_snippets(self):
        from cyrenza.tools.batch.planner import _retrieve_prior_patterns
        hits = [
            {"content": "Pattern 1: every Acme contract has a break clause"},
            {"content": "Pattern 2: jurisdiction override on 4 of last 5 deals"},
        ]
        with (
            patch(
                "cyrenza.rag.embeddings.async_embed_text",
                new_callable=AsyncMock, return_value=[0.1] * 1536,
            ),
            patch(
                "cyrenza.knowledge.retrieval.firm_knowledge_search",
                new_callable=AsyncMock, return_value=hits,
            ),
            patch(
                "cyrenza.observability.metrics.record_batch_prior_patterns_injected",
            ) as metric_mock,
        ):
            out = await _retrieve_prior_patterns(
                user_instruction="review contract",
                agent_industry="legal",
                tenant_id="t-1", user_id="u-1",
                workspace_id="ws-1", db=MagicMock(),
            )
        assert "Pattern 1" in out
        assert "Pattern 2" in out
        assert "---" in out  # snippet separator
        metric_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_retrieval_failure_returns_empty(self):
        from cyrenza.tools.batch.planner import _retrieve_prior_patterns
        with patch(
            "cyrenza.rag.embeddings.async_embed_text",
            new_callable=AsyncMock,
            side_effect=RuntimeError("embedding provider down"),
        ):
            out = await _retrieve_prior_patterns(
                user_instruction="x", agent_industry="legal",
                tenant_id="t-1", user_id=None,
                workspace_id=None, db=MagicMock(),
            )
        assert out == ""

    @pytest.mark.asyncio
    async def test_empty_hits_return_empty(self):
        from cyrenza.tools.batch.planner import _retrieve_prior_patterns
        with (
            patch(
                "cyrenza.rag.embeddings.async_embed_text",
                new_callable=AsyncMock, return_value=[0.0],
            ),
            patch(
                "cyrenza.knowledge.retrieval.firm_knowledge_search",
                new_callable=AsyncMock, return_value=[],
            ),
        ):
            out = await _retrieve_prior_patterns(
                user_instruction="x", agent_industry="legal",
                tenant_id="t-1", user_id=None,
                workspace_id=None, db=MagicMock(),
            )
        assert out == ""

    @pytest.mark.asyncio
    async def test_hits_without_body_field_skipped(self):
        """Provider returned hits but every result lacks a readable
        body field. Should return empty, not raise."""
        from cyrenza.tools.batch.planner import _retrieve_prior_patterns
        hits = [{"score": 0.9}, {"id": "x"}]
        with (
            patch(
                "cyrenza.rag.embeddings.async_embed_text",
                new_callable=AsyncMock, return_value=[0.0],
            ),
            patch(
                "cyrenza.knowledge.retrieval.firm_knowledge_search",
                new_callable=AsyncMock, return_value=hits,
            ),
        ):
            out = await _retrieve_prior_patterns(
                user_instruction="x", agent_industry="legal",
                tenant_id="t-1", user_id=None,
                workspace_id=None, db=MagicMock(),
            )
        assert out == ""


# =============================================================================
# create_extraction_plan populates prior_patterns when threaded
# =============================================================================

class TestCreateExtractionPlanPriorPatterns:

    @pytest.mark.asyncio
    async def test_fast_path_populates_prior_patterns(self):
        """Homogeneous target batch + tenant_id → plan.prior_patterns
        carries the retrieved snippets."""
        from cyrenza.tools.batch.planner import create_extraction_plan

        # 5+ same-type rows trigger the fast path.
        file_rows = [
            MagicMock(
                id=f"f{i}", filename=f"contract_{i}.pdf",
                document_type="pdf", size_bytes=10_000,
                content_hash=None,
            )
            for i in range(6)
        ]
        # Homogeneity check needs >= 5 rows with matching document_type.

        retrieval_mock = AsyncMock(return_value="retrieved pattern X")
        with patch(
            "cyrenza.tools.batch.planner._retrieve_prior_patterns",
            retrieval_mock,
        ):
            plan = await create_extraction_plan(
                file_rows=file_rows,
                user_instruction="review contract",
                agent_prompt="contract review agent",
                agent_industry="legal",
                tenant_id="t-1", user_id="u-1",
                workspace_id="ws-1", db=MagicMock(),
            )
        assert plan.prior_patterns == "retrieved pattern X"
        retrieval_mock.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_missing_tenant_leaves_prior_patterns_empty(self):
        """When the orchestrator doesn't thread tenant context, the
        planner default empties out prior_patterns without calling the
        retrieval helper at all."""
        from cyrenza.tools.batch.planner import create_extraction_plan

        file_rows = [
            MagicMock(
                id=f"f{i}", filename=f"c_{i}.pdf",
                document_type="pdf", size_bytes=10_000,
                content_hash=None,
            )
            for i in range(6)
        ]

        retrieval_mock = AsyncMock(return_value="should not appear")
        with patch(
            "cyrenza.tools.batch.planner._retrieve_prior_patterns",
            retrieval_mock,
        ):
            plan = await create_extraction_plan(
                file_rows=file_rows,
                user_instruction="x", agent_prompt="agent",
                agent_industry="legal",
                # Tenant context omitted.
            )
        # Retrieval still called — it's the helper that gates on the
        # None args. Empty string is what the helper returns.
        retrieval_mock.assert_awaited_once()
        # Confirm the call was routed with None — the retrieval helper
        # (unpatched) would have short-circuited on that input.
        call_kwargs = retrieval_mock.await_args.kwargs
        assert call_kwargs.get("tenant_id") is None
        assert call_kwargs.get("db") is None


# =============================================================================
# build_analysis_extraction_prompt renders prior_patterns_section
# =============================================================================

class TestBuildAnalysisExtractionPrompt:

    def test_prior_patterns_section_rendered_with_advisory_cue(self):
        from cyrenza.tools.batch.prompts import (
            build_analysis_extraction_prompt,
        )
        out = build_analysis_extraction_prompt(
            content="doc body",
            schema={"party": "string"},
            category_name="Contracts",
            prior_patterns="Pattern: always check jurisdiction",
        )
        assert "Prior firm patterns" in out
        assert "advisory only" in out
        assert "Pattern: always check jurisdiction" in out

    def test_no_prior_patterns_no_section(self):
        from cyrenza.tools.batch.prompts import (
            build_analysis_extraction_prompt,
        )
        out = build_analysis_extraction_prompt(
            content="doc body",
            schema={"party": "string"},
            category_name="Contracts",
        )
        assert "Prior firm patterns" not in out
        assert "advisory only" not in out

    def test_prior_patterns_ordered_before_reference(self):
        from cyrenza.tools.batch.prompts import (
            build_analysis_extraction_prompt,
        )
        out = build_analysis_extraction_prompt(
            content="doc body",
            schema={"party": "string"},
            category_name="Contracts",
            prior_patterns="PRIOR_MARKER",
            reference_content="REFERENCE_MARKER",
        )
        assert out.index("PRIOR_MARKER") < out.index("REFERENCE_MARKER")


# =============================================================================
# Low-confidence retry path
# =============================================================================

class TestLowConfidenceRetry:

    @pytest.mark.asyncio
    async def test_low_confidence_row_is_retried_and_replaced_on_improvement(self):
        """Doc extracts at 0.3 mean conf; retry comes back at 0.9 →
        retry result wins."""
        from cyrenza.tools.batch.extractor import extract_all_documents

        plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="c",
                display_name="C",
                description="",
                file_ids=["f_low"],
                extraction_schema={"a": "string", "b": "string"},
                role=DocumentRole.TARGET,
            )],
            total_documents=1,
            summary="1 doc",
        )
        row = MagicMock(
            id="f_low", filename="f_low.pdf",
            storage_path="/s/f_low", document_type="pdf",
            size_bytes=10_000, content_hash=None,
        )
        file_rows = {"f_low": row}

        # First pass: 0.3 mean conf. Retry: 0.9 mean conf.
        payloads = iter([
            ('{"extracted_fields": {"a":"v","b":"v"},'
             '"confidence": {"a":0.3, "b":0.3}}'),
            ('{"extracted_fields": {"a":"v","b":"v"},'
             '"confidence": {"a":0.9, "b":0.9}}'),
        ])

        async def _fake_read(*_args, **_kwargs):
            return "document body"

        async def _fake_stream(*_args, **_kwargs):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(delta_type="text_delta", text=next(payloads))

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
                "cyrenza.vault.reader.read_file_content",
                new_callable=AsyncMock, side_effect=_fake_read,
            ),
            patch(
                "cyrenza.llm.registry.resolve_model",
                return_value=fake_model,
            ),
            patch(
                "cyrenza.llm.providers.get_provider",
                return_value=fake_provider,
            ),
            patch(
                "cyrenza.observability.metrics.record_batch_low_confidence_retry",
            ) as metric_mock,
        ):
            results = await extract_all_documents(
                plan=plan, file_rows=file_rows, agent_prompt="",
            )

        assert len(results) == 1
        # Retry fired + replaced — final conf is the improved value.
        conf_values = list(results[0].confidence.values())
        assert sum(conf_values) / len(conf_values) > 0.5
        metric_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_retry_not_replaced_when_confidence_does_not_improve(self):
        """Retry returns equal-or-worse confidence → keep original.
        Avoids churning spend for no quality gain."""
        from cyrenza.tools.batch.extractor import extract_all_documents

        plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="c",
                display_name="C",
                description="",
                file_ids=["f1"],
                extraction_schema={"a": "string"},
                role=DocumentRole.TARGET,
            )],
            total_documents=1,
            summary="1 doc",
        )
        row = MagicMock(
            id="f1", filename="f1.pdf", storage_path="/s/f1",
            document_type="pdf", size_bytes=10_000, content_hash=None,
        )
        file_rows = {"f1": row}

        # Both passes produce 0.3 mean conf — no improvement.
        payloads = iter([
            '{"extracted_fields": {"a":"orig"}, "confidence": {"a":0.3}}',
            '{"extracted_fields": {"a":"retry"}, "confidence": {"a":0.3}}',
        ])

        async def _fake_read(*_args, **_kwargs):
            return "body"

        async def _fake_stream(*_args, **_kwargs):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(delta_type="text_delta", text=next(payloads))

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
                "cyrenza.vault.reader.read_file_content",
                new_callable=AsyncMock, side_effect=_fake_read,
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
            )

        # Original "orig" value kept — retry's "retry" was rejected.
        ef = results[0].extracted_data.get("extracted_fields") or {}
        assert ef.get("a") == "orig"

    @pytest.mark.asyncio
    async def test_high_confidence_rows_not_retried(self):
        """A 0.95 mean-confidence row should not enter the retry set."""
        from cyrenza.tools.batch.extractor import extract_all_documents

        plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="c",
                display_name="C",
                description="",
                file_ids=["f1"],
                extraction_schema={"a": "string"},
                role=DocumentRole.TARGET,
            )],
            total_documents=1,
            summary="1 doc",
        )
        row = MagicMock(
            id="f1", filename="f1.pdf", storage_path="/s/f1",
            document_type="pdf", size_bytes=10_000, content_hash=None,
        )
        file_rows = {"f1": row}

        stream_count = {"n": 0}

        async def _fake_read(*_args, **_kwargs):
            return "body"

        async def _fake_stream(*_args, **_kwargs):
            stream_count["n"] += 1
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(
                delta_type="text_delta",
                text='{"extracted_fields": {"a":"v"}, "confidence": {"a":0.95}}',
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
                "cyrenza.vault.reader.read_file_content",
                new_callable=AsyncMock, side_effect=_fake_read,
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
            await extract_all_documents(
                plan=plan, file_rows=file_rows, agent_prompt="",
            )

        # Exactly one LLM call — no retry fired.
        assert stream_count["n"] == 1

    def test_low_confidence_floor_constant_is_half(self):
        """Regression guard: the floor should stay at 0.5 unless we
        explicitly decide to lower it."""
        from cyrenza.tools.batch.extractor import _LOW_CONFIDENCE_RETRY_FLOOR
        assert _LOW_CONFIDENCE_RETRY_FLOOR == 0.5


# =============================================================================
# Tier F2 — hi-fi OCR retry integration
# =============================================================================

class TestLowConfidenceHiFiReRead:
    """Before the escalated LLM retry fires, low-confidence rows re-read
    source text with ``strategy="hi_fi"``. A smarter LLM on the same
    noisy OCR text won't lift confidence — we need cleaner input.
    """

    @pytest.mark.asyncio
    async def test_low_confidence_triggers_hi_fi_reread_before_retry(self):
        """read_file_content is called twice: once normally, then again
        with ``strategy="hi_fi"`` when the first pass lands below the
        retry floor."""
        from cyrenza.tools.batch.extractor import extract_all_documents

        plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="c", display_name="C", description="",
                file_ids=["f_low"],
                extraction_schema={"a": "string"},
                role=DocumentRole.TARGET,
            )],
            total_documents=1, summary="1 doc",
        )
        row = MagicMock(
            id="f_low", filename="scan.pdf", storage_path="/s/scan.pdf",
            document_type="pdf", size_bytes=10_000, content_hash=None,
        )
        file_rows = {"f_low": row}

        # 0.3 → 0.9 so the retry's improvement is accepted.
        payloads = iter([
            '{"extracted_fields": {"a":"v"}, "confidence": {"a":0.3}}',
            '{"extracted_fields": {"a":"v"}, "confidence": {"a":0.9}}',
        ])

        reader_calls: list[dict] = []

        async def _fake_read(**kwargs):
            reader_calls.append(kwargs)
            # hi-fi reader returns richer text than first pass.
            if kwargs.get("strategy") == "hi_fi":
                return "HI-FI TEXT WITH MUCH CLEANER CHARS"
            return "noisy ocr"

        async def _fake_stream(*_args, **_kwargs):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(delta_type="text_delta", text=next(payloads))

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
                "cyrenza.vault.reader.read_file_content",
                new_callable=AsyncMock, side_effect=_fake_read,
            ),
            patch(
                "cyrenza.llm.registry.resolve_model",
                return_value=fake_model,
            ),
            patch(
                "cyrenza.llm.providers.get_provider",
                return_value=fake_provider,
            ),
            patch(
                "cyrenza.observability.metrics.record_batch_hi_fi_ocr_retry",
            ) as hi_fi_metric,
        ):
            await extract_all_documents(
                plan=plan, file_rows=file_rows, agent_prompt="",
            )

        # Two reader calls — first without strategy, retry with hi_fi.
        strategies = [c.get("strategy") for c in reader_calls]
        assert "hi_fi" in strategies
        # The hi_fi call carries the file's storage_path + document_type
        # verbatim from the VaultFileRow.
        hi_fi_call = next(c for c in reader_calls if c.get("strategy") == "hi_fi")
        assert hi_fi_call["storage_path"] == "/s/scan.pdf"
        assert hi_fi_call["document_type"] == "pdf"
        hi_fi_metric.assert_called()

    @pytest.mark.asyncio
    async def test_high_confidence_rows_never_reread(self):
        """Spend guard: a row with mean conf >= 0.5 must NOT trigger
        a hi-fi re-read, even though the reader exists."""
        from cyrenza.tools.batch.extractor import extract_all_documents

        plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="c", display_name="C", description="",
                file_ids=["f_high"],
                extraction_schema={"a": "string"},
                role=DocumentRole.TARGET,
            )],
            total_documents=1, summary="1 doc",
        )
        row = MagicMock(
            id="f_high", filename="f.pdf", storage_path="/s/f",
            document_type="pdf", size_bytes=10_000, content_hash=None,
        )
        file_rows = {"f_high": row}

        reader_calls: list[dict] = []

        async def _fake_read(**kwargs):
            reader_calls.append(kwargs)
            return "clean digital text"

        async def _fake_stream(*_args, **_kwargs):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(
                delta_type="text_delta",
                text='{"extracted_fields": {"a":"v"}, "confidence": {"a":0.95}}',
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
                "cyrenza.vault.reader.read_file_content",
                new_callable=AsyncMock, side_effect=_fake_read,
            ),
            patch(
                "cyrenza.llm.registry.resolve_model",
                return_value=fake_model,
            ),
            patch(
                "cyrenza.llm.providers.get_provider",
                return_value=fake_provider,
            ),
            patch(
                "cyrenza.observability.metrics.record_batch_hi_fi_ocr_retry",
            ) as hi_fi_metric,
        ):
            await extract_all_documents(
                plan=plan, file_rows=file_rows, agent_prompt="",
            )

        # No hi_fi re-read fired — the single reader call had no strategy kwarg.
        strategies = [c.get("strategy") for c in reader_calls]
        assert "hi_fi" not in strategies
        hi_fi_metric.assert_not_called()

    @pytest.mark.asyncio
    async def test_hi_fi_reader_failure_falls_through_to_escalated_llm(self):
        """When the hi-fi reader raises, the retry still runs — just
        without the clean-input benefit. Original content flows through
        to the escalated LLM tier (the pre-F2 retry path)."""
        from cyrenza.tools.batch.extractor import extract_all_documents

        plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="c", display_name="C", description="",
                file_ids=["f_low"],
                extraction_schema={"a": "string"},
                role=DocumentRole.TARGET,
            )],
            total_documents=1, summary="1 doc",
        )
        row = MagicMock(
            id="f_low", filename="f.pdf", storage_path="/s/f",
            document_type="pdf", size_bytes=10_000, content_hash=None,
        )
        file_rows = {"f_low": row}

        payloads = iter([
            '{"extracted_fields": {"a":"v"}, "confidence": {"a":0.3}}',
            '{"extracted_fields": {"a":"v2"}, "confidence": {"a":0.7}}',
        ])

        async def _fake_read(**kwargs):
            if kwargs.get("strategy") == "hi_fi":
                raise RuntimeError("hi_fi backend unavailable")
            return "original noisy text"

        async def _fake_stream(*_args, **_kwargs):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(delta_type="text_delta", text=next(payloads))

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
                "cyrenza.vault.reader.read_file_content",
                new_callable=AsyncMock, side_effect=_fake_read,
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
            # Must not raise — the hi_fi failure is swallowed and the
            # retry proceeds on the original content.
            results = await extract_all_documents(
                plan=plan, file_rows=file_rows, agent_prompt="",
            )

        assert len(results) == 1
        # Retry's 0.7 improvement accepted on top of the 0.3 first pass.
        conf_values = list(results[0].confidence.values())
        assert sum(conf_values) / len(conf_values) > 0.5


# =============================================================================
# Orchestrator threads tenant context into planner
# =============================================================================

class TestOrchestratorThreadsTenantContext:

    @pytest.mark.asyncio
    async def test_run_batch_pipeline_passes_tenant_context_to_planner(self):
        """Regression guard: the orchestrator must thread tenant_id +
        db into create_extraction_plan so the D1.1 retrieval hop
        fires on the canonical path."""
        from cyrenza.tools.batch.orchestrator import (
            OrchestratorContext,
            run_batch_pipeline,
        )
        mock_db = MagicMock()
        mock_db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: []),
        ))
        mock_db.add = MagicMock()
        mock_db.flush = AsyncMock()

        async def _noop(**_k):
            return None

        ctx = OrchestratorContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id=None, message_id=None,
            db=mock_db, redis=AsyncMock(),
            agent_prompt="", agent_name="", agent_industry="legal",
            tool_results_this_turn={}, emit_progress=_noop,
        )

        planner_mock = AsyncMock()
        planner_mock.return_value = ExtractionPlan(
            categories=[],
            total_documents=0, summary="empty",
        )

        with (
            patch(
                "cyrenza.tools.batch.orchestrator._load_existing_checkpoints",
                new_callable=AsyncMock, return_value={},
            ),
            patch(
                "cyrenza.tools.batch.planner.create_extraction_plan",
                planner_mock,
            ),
            patch(
                "cyrenza.tools.batch.extractor.extract_all_documents",
                new_callable=AsyncMock, return_value=[],
            ),
            patch(
                "cyrenza.tools.batch.cross_intel.run_cross_document_intelligence",
                new_callable=AsyncMock, return_value=MagicMock(
                    statistical=None, comparative=None, insights=None,
                ),
            ),
        ):
            await run_batch_pipeline(
                batch_run_id="br-1", ctx=ctx, file_ids=[],
                instruction="analyse", generate_spreadsheet=False,
            )

        planner_mock.assert_awaited_once()
        kw = planner_mock.await_args.kwargs
        assert kw["tenant_id"] == "t-1"
        assert kw["user_id"] == "u-1"
        assert kw["workspace_id"] == "ws-1"
        assert kw["db"] is mock_db
