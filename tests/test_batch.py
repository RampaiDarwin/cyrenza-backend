"""
Tests for batch document processing pipeline: planner role detection,
cross-intel (statistical, outliers, duplicates, comparative), XLSX generation.
"""

from __future__ import annotations

import io

import pytest

from cyrenza.tools.batch.models import (
    DocumentRole,
    ExtractionPlan,
    DocumentCategory,
    DocumentResult,
    StatisticalSummary,
)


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
        assert r.completeness_score == 0.0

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
        from cyrenza.tools.batch.batch_process import BatchProcessTool
        from cyrenza.tools.batch.models import CrossDocumentIntelligence
        from cyrenza.tools.base import ToolContext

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
        canned_xlsx = b"PK\x03\x04" + b"x" * 200  # > 100 bytes to pass size check
        canned_intel = CrossDocumentIntelligence(
            statistical=StatisticalSummary(
                field_distributions={"value": {"min": 100, "max": 600, "mean": 350}},
                categorical_frequencies={},
                completeness_by_document={},
            ),
            comparative=None,
            insights={"patterns": ["Values increase linearly"], "anomalies": [], "recommendations": []},
        )

        with (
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
                "cyrenza.vault.storage.upload_bytes",
                new_callable=AsyncMock,
                return_value="artifacts/batch/output.xlsx",
            ),
            patch(
                "cyrenza.vault.storage.get_download_url",
                new_callable=AsyncMock,
                return_value="https://storage.example.com/output.xlsx",
            ),
        ):
            result = await tool.execute(
                {"file_ids": file_ids, "instruction": "Extract key contract terms"},
                ctx,
            )

        assert not result.is_error
        assert result.data["total_processed"] == 6
        assert result.data["spreadsheet_url"] is not None
        assert "cross_document_intelligence" in result.data
