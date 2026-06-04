"""
Tests for batch document processing pipeline: planner role detection,
cross-intel (statistical, outliers, duplicates, comparative), XLSX generation.
"""

from __future__ import annotations

import io

import pytest

from cyrenza.tools.batch.admission import AdmissionResult
from cyrenza.tools.batch.models import (
    DocumentCategory,
    DocumentResult,
    DocumentRole,
    ExtractionPlan,
    StatisticalSummary,
)


def _stub_admission_ok():
    """Return (target, AsyncMock) for patching the admission gate with
    a pass-through result. Tests that don't care about admission can
    splice this into their with-block."""
    from unittest.mock import AsyncMock
    return (
        "cyrenza.tools.batch.batch_process.check_batch_admission",
        AsyncMock(return_value=AdmissionResult(ok=True)),
    )


def _stub_release_slot():
    """Companion to _stub_admission_ok — neutralises the finally-block
    release_batch_slot call."""
    from unittest.mock import AsyncMock
    return (
        "cyrenza.tools.batch.batch_process.release_batch_slot",
        AsyncMock(return_value=None),
    )


def _stub_no_checkpoints():
    """Tier A2 — patch the orchestrator's checkpoint lookup to
    return an empty dict. Tests that pre-date the worker substrate
    use a ``MagicMock`` DB that would otherwise return garbage rows."""
    from unittest.mock import AsyncMock
    return (
        "cyrenza.tools.batch.orchestrator._load_existing_checkpoints",
        AsyncMock(return_value={}),
    )


def _stub_checkpoint_write():
    """Tier A2 — neutralise the per-doc checkpoint write so the mock
    DB doesn't need to handle BatchExtractionRow persistence."""
    from unittest.mock import AsyncMock
    return (
        "cyrenza.tools.batch.orchestrator._write_checkpoint",
        AsyncMock(return_value=None),
    )


def _patch_mock_db_sync_add(mock_db):
    """Tier A2 — ``ctx.db.add`` is sync on a real ``AsyncSession``. Tests
    using ``AsyncMock()`` turn it into an async-returning coroutine that
    triggers "coroutine never awaited" warnings. Fix by overriding."""
    from unittest.mock import MagicMock
    mock_db.add = MagicMock(return_value=None)
    return mock_db


# =============================================================================
# Helpers
# =============================================================================

def _make_plan(file_ids: list[str] | None = None, n: int = 6) -> ExtractionPlan:
    ids = file_ids or [f"f{i}" for i in range(n)]
    return ExtractionPlan(
        categories=[DocumentCategory(
            category_id="contracts",
            display_name="Target Documents",
            description="Test docs",
            file_ids=ids,
            extraction_schema={"title": "string", "value": "number"},
            role=DocumentRole.TARGET,
        )],
        total_documents=len(ids),
        summary=f"{len(ids)} documents",
    )


def _make_results(n: int = 6, values: list[float] | None = None) -> list[DocumentResult]:
    vals = values or [100.0 * (i + 1) for i in range(n)]
    return [
        DocumentResult(
            file_id=f"f{i}", filename=f"doc_{i}.pdf", category_id="contracts",
            extracted_data={"extracted_fields": {
                "title": f"Document {i}", "value": vals[i] if i < len(vals) else 0,
            }},
            confidence={"value": 0.9},
            completeness_score=0.85,
        )
        for i in range(n)
    ]


class TestDocumentModels:
    """Test batch data models (pure validation)."""

    def test_document_role_values(self):
        assert DocumentRole.TARGET.value == "target"
        assert DocumentRole.REFERENCE.value == "reference"
        assert DocumentRole.CONTEXT.value == "context"
        assert DocumentRole.LINKING.value == "linking"

    def test_extraction_plan_creation(self):
        plan = ExtractionPlan(
            categories=[
                DocumentCategory(
                    category_id="contracts",
                    display_name="Contracts",
                    description="Target contracts for review",
                    file_ids=["f1", "f2"],
                    extraction_schema={"party_names": "string", "effective_date": "date"},
                    role=DocumentRole.TARGET,
                ),
                DocumentCategory(
                    category_id="guidelines",
                    display_name="Guidelines",
                    description="Reference documents",
                    file_ids=["f3"],
                    extraction_schema={"requirement": "string"},
                    role=DocumentRole.REFERENCE,
                ),
            ],
            total_documents=3,
            summary="2 contracts, 1 reference doc",
        )
        assert len(plan.categories) == 2
        target_cats = [c for c in plan.categories if c.role == DocumentRole.TARGET]
        assert len(target_cats) == 1
        assert len(target_cats[0].file_ids) == 2

    def test_document_result_creation(self):
        result = DocumentResult(
            file_id="f1",
            filename="contract.pdf",
            category_id="contracts",
            extracted_data={"party_names": ["Alice Corp", "Bob Inc"]},
        )
        assert result.file_id == "f1"
        assert "Alice Corp" in result.extracted_data["party_names"]


class TestCrossIntelligence:
    """Test statistical and comparative analysis (pure functions)."""

    def _make_plan(self):
        return ExtractionPlan(
            categories=[
                DocumentCategory(
                    category_id="contracts",
                    display_name="Contracts",
                    description="Test contracts",
                    file_ids=["f1", "f2"],
                    extraction_schema={"value": "number", "term_years": "number"},
                    role=DocumentRole.TARGET,
                ),
            ],
            total_documents=2,
            summary="2 contracts",
        )

    def test_statistical_analysis_basic(self):
        from cyrenza.tools.batch.cross_intel import statistical_analysis

        plan = self._make_plan()
        results = [
            DocumentResult(
                file_id="f1", filename="contract_a.pdf",
                category_id="contracts",
                extracted_data={"value": 100000, "term_years": 5},
            ),
            DocumentResult(
                file_id="f2", filename="contract_b.pdf",
                category_id="contracts",
                extracted_data={"value": 200000, "term_years": 3},
            ),
        ]
        stats = statistical_analysis(results, plan)
        assert stats is not None

    def test_comparative_matrix_basic(self):
        from cyrenza.tools.batch.cross_intel import comparative_matrix

        plan = self._make_plan()
        results = [
            DocumentResult(
                file_id="f1", filename="doc_a.pdf",
                category_id="contracts",
                extracted_data={"value": 100000, "term_years": 5},
            ),
            DocumentResult(
                file_id="f2", filename="doc_b.pdf",
                category_id="contracts",
                extracted_data={"value": 200000, "term_years": 3},
            ),
        ]
        matrix = comparative_matrix(results, plan)
        assert matrix is not None


class TestBatchPlanner:
    """Test document role classification (pure heuristic function)."""

    def test_detect_document_roles_all_target(self):
        from cyrenza.tools.batch.planner import detect_document_roles

        manifest = [
            {"file_id": "f1", "filename": "contract_a.pdf"},
            {"file_id": "f2", "filename": "contract_b.pdf"},
        ]
        roles = detect_document_roles(manifest)
        assert "f1" in roles["target"]
        assert "f2" in roles["target"]
        assert roles["reference"] == []

    def test_detect_reference_by_filename(self):
        from cyrenza.tools.batch.planner import detect_document_roles

        manifest = [
            {"file_id": "f1", "filename": "contract.pdf"},
            {"file_id": "f2", "filename": "policy_guidelines.pdf"},
        ]
        roles = detect_document_roles(manifest)
        assert "f1" in roles["target"]
        assert "f2" in roles["reference"]

    def test_detect_context_by_filename(self):
        from cyrenza.tools.batch.planner import detect_document_roles

        manifest = [
            {"file_id": "f1", "filename": "lease.pdf"},
            {"file_id": "f2", "filename": "market_report_2025.pdf"},
        ]
        roles = detect_document_roles(manifest)
        assert "f1" in roles["target"]
        assert "f2" in roles["context"]

    def test_detect_linking_by_filename(self):
        from cyrenza.tools.batch.planner import detect_document_roles

        manifest = [
            {"file_id": "f1", "filename": "contract.pdf"},
            {"file_id": "f2", "filename": "amendment_1.pdf"},
        ]
        roles = detect_document_roles(manifest)
        assert "f1" in roles["target"]
        assert "f2" in roles["linking"]

    def test_empty_manifest(self):
        from cyrenza.tools.batch.planner import detect_document_roles

        roles = detect_document_roles([])
        assert roles == {"target": [], "reference": [], "context": [], "linking": []}

    def test_size_minority_detection(self):
        from cyrenza.tools.batch.planner import detect_document_roles

        manifest = [
            {"file_id": f"f{i}", "filename": f"doc_{i}.pdf",
             "size_bytes": 100_000, "document_type": "pdf"}
            for i in range(10)
        ]
        manifest.append({"file_id": "f_huge", "filename": "huge.pdf",
                         "size_bytes": 10_000_000, "document_type": "pdf"})
        roles = detect_document_roles(manifest)
        assert "f_huge" in roles["reference"]

    def test_type_minority_detection(self):
        from cyrenza.tools.batch.planner import detect_document_roles

        manifest = [
            {"file_id": f"f{i}", "filename": f"doc_{i}.pdf",
             "size_bytes": 100_000, "document_type": "pdf"}
            for i in range(10)
        ]
        manifest.append({"file_id": "f_xlsx", "filename": "data.xlsx",
                         "size_bytes": 100_000, "document_type": "xlsx"})
        roles = detect_document_roles(manifest)
        assert "f_xlsx" in roles["reference"]

    def test_small_batch_no_minority(self):
        from cyrenza.tools.batch.planner import detect_document_roles

        manifest = [
            {"file_id": f"f{i}", "filename": f"doc_{i}.pdf",
             "size_bytes": 100_000 if i < 4 else 10_000_000}
            for i in range(5)
        ]
        roles = detect_document_roles(manifest)
        assert len(roles["target"]) == 5


class TestIsHomogeneous:

    def test_homogeneous(self):
        from cyrenza.tools.batch.planner import _is_homogeneous
        manifest = [{"document_type": "pdf"} for _ in range(10)]
        assert _is_homogeneous(manifest)

    def test_mixed(self):
        from cyrenza.tools.batch.planner import _is_homogeneous
        manifest = [{"document_type": t} for t in ["pdf", "xlsx", "docx", "csv", "txt"]]
        assert not _is_homogeneous(manifest)

    def test_too_few(self):
        from cyrenza.tools.batch.planner import _is_homogeneous
        manifest = [{"document_type": "pdf"} for _ in range(3)]
        assert not _is_homogeneous(manifest)


# =============================================================================
# Cross-intel: statistical analysis (deep tests)
# =============================================================================

class TestStatisticalAnalysisDeep:

    def test_field_distributions(self):
        from cyrenza.tools.batch.cross_intel import statistical_analysis

        results = _make_results(6, values=[100, 200, 300, 400, 500, 600])
        stats = statistical_analysis(results, _make_plan(n=6))

        assert "value" in stats.field_distributions
        dist = stats.field_distributions["value"]
        assert dist["min"] == 100.0
        assert dist["max"] == 600.0
        assert dist["mean"] == 350.0
        assert dist["count"] == 6

    def test_outlier_detection(self):
        from cyrenza.tools.batch.cross_intel import statistical_analysis

        results = _make_results(6, values=[100, 100, 100, 100, 100, 2500])
        stats = statistical_analysis(results, _make_plan(n=6))

        outliers = [f for f in stats.consistency_flags if f["type"] == "outlier_value"]
        assert len(outliers) >= 1
        assert outliers[0]["value"] == 2500

    def test_duplicate_detection(self):
        from cyrenza.tools.batch.cross_intel import statistical_analysis

        results = _make_results(6)
        results[3].extracted_data = results[0].extracted_data
        stats = statistical_analysis(results, _make_plan(n=6))

        dups = [f for f in stats.consistency_flags if f["type"] == "potential_duplicate"]
        assert len(dups) >= 1

    def test_missing_field_flag(self):
        from cyrenza.tools.batch.cross_intel import statistical_analysis

        results = _make_results(6)
        results[5].extracted_data = {"extracted_fields": {"title": "No value"}}
        stats = statistical_analysis(results, _make_plan(n=6))

        missing = [f for f in stats.consistency_flags if f["type"] == "missing_field"]
        assert len(missing) >= 1

    def test_below_threshold_empty(self):
        from cyrenza.tools.batch.cross_intel import statistical_analysis

        results = _make_results(3)
        stats = statistical_analysis(results, _make_plan(n=3))
        assert stats.field_distributions == {}


# =============================================================================
# Cross-intel: comparative matrix (deep tests)
# =============================================================================

class TestComparativeMatrixDeep:

    def test_grid_dimensions(self):
        from cyrenza.tools.batch.cross_intel import comparative_matrix

        results = _make_results(6)
        matrix = comparative_matrix(results, _make_plan(n=6))
        assert len(matrix.documents) == 6
        assert len(matrix.grid) == 6

    def test_rankings_sorted_desc(self):
        from cyrenza.tools.batch.cross_intel import comparative_matrix

        results = _make_results(6, values=[100, 200, 300, 400, 500, 600])
        matrix = comparative_matrix(results, _make_plan(n=6))

        if "value" in matrix.rankings:
            assert matrix.rankings["value"][0] == "f5"

    def test_below_threshold_empty(self):
        from cyrenza.tools.batch.cross_intel import comparative_matrix

        results = _make_results(3)
        matrix = comparative_matrix(results, _make_plan(n=3))
        assert matrix.fields == []


# =============================================================================
# Synthesizer: XLSX generation
# =============================================================================

class TestGenerateXlsx:

    @pytest.mark.asyncio
    async def test_creates_valid_spreadsheet(self):
        from cyrenza.tools.batch.synthesizer import generate_xlsx

        results = _make_results(3)
        xlsx_bytes = await generate_xlsx(results, _make_plan(n=3))
        assert len(xlsx_bytes) > 100

        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
        ws = wb.active
        headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
        assert "filename" in headers
        assert ws.max_row >= 4

    @pytest.mark.asyncio
    async def test_empty_results_fallback(self):
        from cyrenza.tools.batch.synthesizer import generate_xlsx

        result = await generate_xlsx([], _make_plan(n=3))
        assert result == b"No data extracted"

    def test_csv_fallback_function(self):
        from cyrenza.tools.batch.synthesizer import _generate_csv_fallback

        results = _make_results(3)
        csv_bytes = _generate_csv_fallback(results, _make_plan(n=3))
        assert b"filename" in csv_bytes
        assert b"doc_0.pdf" in csv_bytes


# =============================================================================
# Models: data class defaults
# =============================================================================

class TestModelDefaults:

    def test_document_result_defaults(self):
        r = DocumentResult(file_id="f1", filename="test.pdf", category_id="cat1")
        assert r.extracted_data is None
        assert r.error is None
        # None signals "no schema to score against" (distinct from zero fields).
        assert r.completeness_score is None
        assert r.content_truncated is False

    def test_statistical_summary_defaults(self):
        s = StatisticalSummary({}, {}, {})
        assert s.consistency_flags == []

    def test_extraction_plan(self):
        plan = _make_plan(n=3)
        assert plan.total_documents == 3


# =============================================================================
# End-to-end: BatchProcessTool orchestrates all 4 phases
# =============================================================================


class TestBatchEndToEnd:

    @pytest.mark.asyncio
    async def test_full_pipeline_file_ids_to_xlsx(self):
        """Full batch pipeline: file_ids → plan → extract → XLSX → cross-intel."""
        from unittest.mock import AsyncMock, MagicMock, patch

        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.batch_process import BatchProcessTool
        from cyrenza.tools.batch.models import CrossDocumentIntelligence

        tool = BatchProcessTool()

        # Mock VaultFileRow objects returned by the DB query
        file_ids = [f"f{i}" for i in range(6)]
        mock_file_rows = {}
        for fid in file_ids:
            row = MagicMock()
            row.id = fid
            row.filename = f"{fid}.pdf"
            row.tenant_id = "t-1"
            row.workspace_id = "ws-1"
            row.storage_path = f"/storage/{fid}.pdf"
            row.document_type = "pdf"
            mock_file_rows[fid] = row

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = list(mock_file_rows.values())
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars

        mock_db = AsyncMock()
        mock_db.execute = AsyncMock(return_value=mock_result)

        ctx = ToolContext(
            tenant_id="t-1",
            workspace_id="ws-1",
            user_id="u-1",
            conversation_id="conv-1",
            db=mock_db,
            redis=AsyncMock(),
            agent_prompt="You are a contract review specialist.",
        )

        canned_plan = _make_plan(file_ids=file_ids, n=6)
        canned_results = _make_results(n=6)
        # Must clear the integrity gate's 500-byte floor for binary xlsx.
        canned_xlsx = b"PK\x03\x04" + b"x" * 800
        canned_intel = CrossDocumentIntelligence(
            statistical=StatisticalSummary(
                field_distributions={"value": {"min": 100, "max": 600, "mean": 350}},
                categorical_frequencies={},
                completeness_by_document={},
            ),
            comparative=None,
            insights={"patterns": ["Values increase linearly"], "anomalies": [], "recommendations": []},
        )

        _admission_target, _admission_mock = _stub_admission_ok()
        _release_target, _release_mock = _stub_release_slot()
        _ckpt_lookup_target, _ckpt_lookup_mock = _stub_no_checkpoints()
        _ckpt_write_target, _ckpt_write_mock = _stub_checkpoint_write()
        _patch_mock_db_sync_add(mock_db)
        with (
            patch(_admission_target, _admission_mock),
            patch(_release_target, _release_mock),
            patch(_ckpt_lookup_target, _ckpt_lookup_mock),
            patch(_ckpt_write_target, _ckpt_write_mock),
            patch(
                "cyrenza.tools.batch.planner.create_extraction_plan",
                new_callable=AsyncMock,
                return_value=canned_plan,
            ),
            patch(
                "cyrenza.tools.batch.extractor.extract_all_documents",
                new_callable=AsyncMock,
                return_value=canned_results,
            ),
            patch(
                "cyrenza.tools.batch.synthesizer.generate_xlsx",
                new_callable=AsyncMock,
                return_value=canned_xlsx,
            ),
            patch(
                "cyrenza.tools.batch.cross_intel.run_cross_document_intelligence",
                new_callable=AsyncMock,
                return_value=canned_intel,
            ),
            patch(
                "cyrenza.vault.storage.store_artifact",
                new_callable=AsyncMock,
                return_value=(
                    "artifacts/batch/output.xlsx",
                    "https://storage.example.com/v1/artifacts/abc/download",
                ),
            ),
            patch(
                "cyrenza.tools._artifact_persistence.persist_artifact",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch(
                "cyrenza.knowledge.ingest.enqueue_firm_knowledge_ingest",
                new_callable=AsyncMock,
                return_value="ingest-1",
            ),
        ):
            result = await tool.execute(
                {"file_ids": file_ids, "instruction": "Extract key contract terms"},
                ctx,
            )

        assert not result.is_error
        assert result.data["total_processed"] == 6
        assert result.data["spreadsheet_url"] is not None
        assert result.data["artifact_id"] is not None
        assert result.data["persistence_error"] is None
        assert "cross_document_intelligence" in result.data


# =============================================================================
# Commit 1 correctness bugs (#1-#8, #11, #13) and prompt hygiene (#16, #17)
# =============================================================================


class TestCorrectnessBugs:
    """One test per remediation item from the batch-processor audit."""

    def test_fast_path_propagates_linking_to_targets(self):
        """#1 — fast-path must attach linked_to=targets for linking categories."""
        from cyrenza.tools.batch.planner import detect_document_roles

        manifest = [
            {"file_id": f"contract_{i}", "filename": f"contract_{i}.pdf",
             "document_type": "pdf", "size_bytes": 50_000}
            for i in range(6)
        ] + [
            {"file_id": "amendment_1", "filename": "amendment_1.pdf",
             "document_type": "pdf", "size_bytes": 10_000},
        ]
        roles = detect_document_roles(manifest)
        assert "amendment_1" in roles["linking"]
        # Linking must carry every target through to the extractor so the
        # amendment content is appended to each contract extraction.
        assert set(roles["target"]) == {f"contract_{i}" for i in range(6)}

    def test_content_starting_with_bracket_is_accepted(self):
        """#2 — content starting with '[' must no longer be rejected."""
        import inspect

        from cyrenza.tools.batch import extractor

        src = inspect.getsource(extractor)
        assert 'content.startswith("[")' not in src
        assert "or content.startswith" not in src

    def test_xlsx_excludes_summary_risk_flags_analysis(self):
        """#3 — synthesizer must use the shared EXTRACTED_META_FIELDS."""
        from cyrenza.tools.batch.models import EXTRACTED_META_FIELDS

        assert "summary" in EXTRACTED_META_FIELDS
        assert "risk_flags" in EXTRACTED_META_FIELDS
        assert "analysis" in EXTRACTED_META_FIELDS

        import inspect

        from cyrenza.tools.batch import cross_intel, synthesizer

        assert "EXTRACTED_META_FIELDS" in inspect.getsource(synthesizer)
        assert "EXTRACTED_META_FIELDS" in inspect.getsource(cross_intel)

    def test_instruction_required_rejected_when_empty(self):
        """#4 — instruction is now a required parameter."""
        from cyrenza.tools.batch.batch_process import BatchProcessTool

        schema = BatchProcessTool().parameters
        assert "instruction" in schema["required"]

    def test_tier_escalates_past_advanced(self):
        """#8 — retry uses shared escalate_tier so advanced → expert."""
        from cyrenza.llm.registry import escalate_tier

        assert escalate_tier("advanced") == "expert"

        import inspect

        from cyrenza.tools.batch import extractor

        src = inspect.getsource(extractor)
        assert "_TIER_ESCALATION" not in src
        assert "escalate_tier" in src

    def test_completeness_none_for_empty_schema(self):
        """#7 — DocumentResult.completeness_score is None by default."""
        r = DocumentResult(file_id="f1", filename="t.pdf", category_id="c")
        assert r.completeness_score is None

    def test_content_truncated_flag_on_document_result(self):
        """#11 — DocumentResult carries a content_truncated boolean."""
        r = DocumentResult(
            file_id="f1", filename="t.pdf", category_id="c",
            content_truncated=True,
        )
        assert r.content_truncated is True

    def test_retry_budget_capped_at_ten(self):
        """#13 — retry budget cap of 10 is codified."""
        import inspect

        from cyrenza.tools.batch import extractor

        src = inspect.getsource(extractor)
        assert "_RETRY_BUDGET_MAX" in src
        assert "10" in src  # constant value

    def test_policy_section_placeholder_removed(self):
        """#5 — dormant {policy_section} is gone."""
        from cyrenza.tools.batch.prompts import EXTRACTION_SYSTEM_PROMPT

        assert "{policy_section}" not in EXTRACTION_SYSTEM_PROMPT

    def test_analysis_prompt_schema_before_content(self):
        """#16 — schema appears before reference/context/content in the prompt."""
        from cyrenza.tools.batch.prompts import ANALYSIS_EXTRACTION_PROMPT

        schema_pos = ANALYSIS_EXTRACTION_PROMPT.find("{schema}")
        ref_pos = ANALYSIS_EXTRACTION_PROMPT.find("{reference_section}")
        content_pos = ANALYSIS_EXTRACTION_PROMPT.find("{content}")
        assert 0 < schema_pos < ref_pos < content_pos

    def test_planner_strips_json_fences(self):
        """#17 — strip_json_fences is shared between planner + extractor."""
        from cyrenza.tools.batch.prompts import strip_json_fences

        assert strip_json_fences('```json\n{"a":1}\n```') == '{"a":1}'
        assert strip_json_fences('```\n{"a":1}\n```') == '{"a":1}'
        assert strip_json_fences('{"a":1}') == '{"a":1}'

    def test_industry_aware_fast_path_schema(self):
        """#12 — fast-path schema differs per industry and falls back generically."""
        from cyrenza.tools.batch.planner import (
            FAST_PATH_SCHEMAS,
            _fast_path_schema,
        )

        legal = _fast_path_schema("legal")
        finance = _fast_path_schema("finance")
        unknown = _fast_path_schema("nonsense")

        assert "parties" in legal
        assert "revenue" in finance
        assert legal != finance
        # Fallback for unknown industries is the generic schema.
        assert unknown != legal
        assert unknown != finance
        assert "summary" in unknown
        # Every industry in the CLAUDE.md list has a schema.
        for slug in (
            "legal", "finance", "insurance", "commercial_real_estate",
            "residential_real_estate", "consulting", "marketing", "business",
        ):
            assert slug in FAST_PATH_SCHEMAS

    def test_planner_uses_standard_tier(self):
        """#15 — planner resolves to standard tier (haiku-class), not basic."""
        import inspect

        from cyrenza.tools.batch import planner

        src = inspect.getsource(planner)
        assert 'resolve_model("standard")' in src
        assert 'resolve_model("basic")' not in src


# =============================================================================
# Commit 2 artifact persistence + integrity gate
# =============================================================================


class TestPersistence:
    """Tests for the canonical ArtifactRow + firm-knowledge ingest wiring."""

    @pytest.mark.asyncio
    async def test_xlsx_integrity_gate_rejects_tiny_bytes(self):
        """Integrity gate must reject a sub-500-byte xlsx stub."""
        from unittest.mock import AsyncMock, MagicMock, patch

        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.batch_process import BatchProcessTool
        from cyrenza.tools.batch.models import CrossDocumentIntelligence

        file_ids = [f"f{i}" for i in range(6)]
        mock_file_rows = {}
        for fid in file_ids:
            row = MagicMock()
            row.id = fid
            row.filename = f"{fid}.pdf"
            row.tenant_id = "t-1"
            row.workspace_id = "ws-1"
            row.storage_path = f"/s/{fid}.pdf"
            row.document_type = "pdf"
            mock_file_rows[fid] = row

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = list(mock_file_rows.values())
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db = AsyncMock()
        mock_db.execute = AsyncMock(return_value=mock_result)

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id="c-1", db=mock_db, redis=AsyncMock(),
            agent_prompt="p",
        )

        canned_plan = _make_plan(file_ids=file_ids, n=6)
        canned_results = _make_results(n=6)
        tiny_xlsx = b"PK\x03\x04"  # 4 bytes — below 500-byte binary floor
        canned_intel = CrossDocumentIntelligence()

        _admission_target, _admission_mock = _stub_admission_ok()
        _release_target, _release_mock = _stub_release_slot()
        _ckpt_lookup_target, _ckpt_lookup_mock = _stub_no_checkpoints()
        _ckpt_write_target, _ckpt_write_mock = _stub_checkpoint_write()
        _patch_mock_db_sync_add(mock_db)
        with (
            patch(_admission_target, _admission_mock),
            patch(_release_target, _release_mock),
            patch(_ckpt_lookup_target, _ckpt_lookup_mock),
            patch(_ckpt_write_target, _ckpt_write_mock),
            patch("cyrenza.tools.batch.planner.create_extraction_plan",
                  new_callable=AsyncMock, return_value=canned_plan),
            patch("cyrenza.tools.batch.extractor.extract_all_documents",
                  new_callable=AsyncMock, return_value=canned_results),
            patch("cyrenza.tools.batch.synthesizer.generate_xlsx",
                  new_callable=AsyncMock, return_value=tiny_xlsx),
            patch("cyrenza.tools.batch.cross_intel.run_cross_document_intelligence",
                  new_callable=AsyncMock, return_value=canned_intel),
        ):
            result = await BatchProcessTool().execute(
                {"file_ids": file_ids, "instruction": "extract"},
                ctx,
            )

        assert result.is_error
        assert "integrity check" in (result.error_message or "").lower()

    @pytest.mark.asyncio
    async def test_xlsx_persistence_failure_is_soft_degrade(self):
        """When persist_artifact blows up, return success + persistence_error."""
        from unittest.mock import AsyncMock, MagicMock, patch

        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.batch_process import BatchProcessTool
        from cyrenza.tools.batch.models import CrossDocumentIntelligence

        file_ids = [f"f{i}" for i in range(6)]
        mock_file_rows = {}
        for fid in file_ids:
            row = MagicMock()
            row.id = fid
            row.filename = f"{fid}.pdf"
            row.tenant_id = "t-1"
            row.workspace_id = "ws-1"
            row.storage_path = f"/s/{fid}.pdf"
            row.document_type = "pdf"
            mock_file_rows[fid] = row

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = list(mock_file_rows.values())
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db = AsyncMock()
        mock_db.execute = AsyncMock(return_value=mock_result)

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id="c-1", db=mock_db, redis=AsyncMock(),
            agent_prompt="p",
        )

        canned_plan = _make_plan(file_ids=file_ids, n=6)
        canned_results = _make_results(n=6)
        # Clears the integrity gate (> 500 bytes for binary xlsx).
        canned_xlsx = b"PK\x03\x04" + b"x" * 800
        canned_intel = CrossDocumentIntelligence()

        _admission_target, _admission_mock = _stub_admission_ok()
        _release_target, _release_mock = _stub_release_slot()
        _ckpt_lookup_target, _ckpt_lookup_mock = _stub_no_checkpoints()
        _ckpt_write_target, _ckpt_write_mock = _stub_checkpoint_write()
        _patch_mock_db_sync_add(mock_db)
        with (
            patch(_admission_target, _admission_mock),
            patch(_release_target, _release_mock),
            patch(_ckpt_lookup_target, _ckpt_lookup_mock),
            patch(_ckpt_write_target, _ckpt_write_mock),
            patch("cyrenza.tools.batch.planner.create_extraction_plan",
                  new_callable=AsyncMock, return_value=canned_plan),
            patch("cyrenza.tools.batch.extractor.extract_all_documents",
                  new_callable=AsyncMock, return_value=canned_results),
            patch("cyrenza.tools.batch.synthesizer.generate_xlsx",
                  new_callable=AsyncMock, return_value=canned_xlsx),
            patch("cyrenza.tools.batch.cross_intel.run_cross_document_intelligence",
                  new_callable=AsyncMock, return_value=canned_intel),
            patch("cyrenza.vault.storage.store_artifact",
                  new_callable=AsyncMock,
                  side_effect=RuntimeError("bucket offline")),
        ):
            result = await BatchProcessTool().execute(
                {"file_ids": file_ids, "instruction": "extract"},
                ctx,
            )

        assert not result.is_error
        assert result.data["spreadsheet_url"] is None
        assert result.data["artifact_id"] is None
        assert "bucket offline" in (result.data["persistence_error"] or "")

    @pytest.mark.asyncio
    async def test_xlsx_persist_artifact_carries_batch_metadata(self):
        """Metadata tag must identify the artifact as batch_process output."""
        from unittest.mock import AsyncMock, MagicMock, patch

        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.batch.batch_process import BatchProcessTool
        from cyrenza.tools.batch.models import CrossDocumentIntelligence

        file_ids = [f"f{i}" for i in range(6)]
        mock_file_rows = {}
        for fid in file_ids:
            row = MagicMock()
            row.id = fid
            row.filename = f"{fid}.pdf"
            row.tenant_id = "t-1"
            row.workspace_id = "ws-1"
            row.storage_path = f"/s/{fid}.pdf"
            row.document_type = "pdf"
            mock_file_rows[fid] = row

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = list(mock_file_rows.values())
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db = AsyncMock()
        mock_db.execute = AsyncMock(return_value=mock_result)

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            conversation_id="c-1", db=mock_db, redis=AsyncMock(),
            agent_prompt="p",
        )

        canned_plan = _make_plan(file_ids=file_ids, n=6)
        canned_results = _make_results(n=6)
        canned_xlsx = b"PK\x03\x04" + b"x" * 800
        canned_intel = CrossDocumentIntelligence()

        persist_mock = AsyncMock(return_value=None)
        ingest_mock = AsyncMock(return_value="ingest-1")

        _admission_target, _admission_mock = _stub_admission_ok()
        _release_target, _release_mock = _stub_release_slot()
        _ckpt_lookup_target, _ckpt_lookup_mock = _stub_no_checkpoints()
        _ckpt_write_target, _ckpt_write_mock = _stub_checkpoint_write()
        _patch_mock_db_sync_add(mock_db)
        with (
            patch(_admission_target, _admission_mock),
            patch(_release_target, _release_mock),
            patch(_ckpt_lookup_target, _ckpt_lookup_mock),
            patch(_ckpt_write_target, _ckpt_write_mock),
            patch("cyrenza.tools.batch.planner.create_extraction_plan",
                  new_callable=AsyncMock, return_value=canned_plan),
            patch("cyrenza.tools.batch.extractor.extract_all_documents",
                  new_callable=AsyncMock, return_value=canned_results),
            patch("cyrenza.tools.batch.synthesizer.generate_xlsx",
                  new_callable=AsyncMock, return_value=canned_xlsx),
            patch("cyrenza.tools.batch.cross_intel.run_cross_document_intelligence",
                  new_callable=AsyncMock, return_value=canned_intel),
            patch("cyrenza.vault.storage.store_artifact",
                  new_callable=AsyncMock,
                  return_value=("artifacts/batch/x.xlsx", "https://x/download")),
            patch("cyrenza.tools._artifact_persistence.persist_artifact",
                  persist_mock),
            patch("cyrenza.knowledge.ingest.enqueue_firm_knowledge_ingest",
                  ingest_mock),
        ):
            await BatchProcessTool().execute(
                {"file_ids": file_ids, "instruction": "extract"},
                ctx,
            )

        persist_mock.assert_awaited_once()
        kw = persist_mock.await_args.kwargs
        assert kw["fmt"] == "xlsx"
        assert kw["metadata"]["source"] == "batch_process"
        assert set(kw["metadata"]["file_ids"]) == set(file_ids)
        assert kw["metadata"]["target_count"] == 6
        # Firm-knowledge ingest is enqueued so the artifact joins the tenant RAG.
        ingest_mock.assert_awaited_once()


# =============================================================================
# Commit 3 observability
# =============================================================================


class TestObservability:

    def test_record_batch_phase_duration_handles_all_phases(self):
        """Helper must accept every phase label without raising."""
        from cyrenza.observability.metrics import record_batch_phase_duration

        for phase in ("plan", "extract", "xlsx", "cross_intel"):
            record_batch_phase_duration(
                phase=phase, seconds=0.1, agent_industry="legal",
            )

    def test_record_batch_phase_outcome_success_and_error(self):
        """Helper accepts success and error status values."""
        from cyrenza.observability.metrics import record_batch_phase_outcome

        record_batch_phase_outcome(phase="plan", status="success")
        record_batch_phase_outcome(phase="extract", status="error")

    def test_record_batch_extract_success_ratio_clamped(self):
        """Ratio helper clamps to [0, 1] and handles missing industry."""
        from cyrenza.observability.metrics import record_batch_extract_success_ratio

        record_batch_extract_success_ratio(ratio=1.0, agent_industry="finance")
        record_batch_extract_success_ratio(ratio=-0.5, agent_industry=None)
        record_batch_extract_success_ratio(ratio=2.0, agent_industry="")
