"""Batch document processing — orchestrates Plan → Extract → Synthesize → Intelligence."""

from __future__ import annotations

import time
import uuid

import structlog
from typing import Any

from sqlalchemy import select

from cyrenza.models import VaultFileRow
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult

logger = structlog.get_logger(__name__)


class BatchProcessTool(BaseTool):
    @property
    def name(self) -> str:
        return "batch_process"

    @property
    def description(self) -> str:
        return (
            "Process multiple documents in bulk. Classifies into 4 roles "
            "(target, reference, context, linking), extracts structured data with "
            "domain-specific analysis, runs cross-document intelligence (statistical "
            "patterns, comparative matrix, insight synthesis), and generates an XLSX "
            "spreadsheet. Use when the user has 3+ files to analyze."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "file_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of vault file IDs to process",
                },
                "instruction": {
                    "type": "string",
                    "description": "What to extract or analyze from the documents",
                },
                "generate_spreadsheet": {
                    "type": "boolean",
                    "description": "Whether to generate an XLSX spreadsheet of results (default true)",
                    "default": True,
                },
            },
            "required": ["file_ids"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        file_ids = args["file_ids"]
        instruction = args.get("instruction", "")

        if not file_ids:
            return ToolResult.error("No file IDs provided")
        if len(file_ids) > 100:
            return ToolResult.error(
                f"Too many files ({len(file_ids)}). Maximum is 100 files per batch. "
                f"Split into smaller batches for best results."
            )

        # Fetch all file rows with workspace isolation
        stmt = select(VaultFileRow).where(
            VaultFileRow.id.in_(file_ids),
            VaultFileRow.tenant_id == ctx.tenant_id,
            VaultFileRow.workspace_id == ctx.workspace_id,
        )
        result = await ctx.db.execute(stmt)
        file_rows = {row.id: row for row in result.scalars().all()}

        progress_log: list[dict[str, Any]] = []

        try:
            # Phase 1: Plan
            phase_start = time.monotonic()
            from cyrenza.tools.batch.planner import create_extraction_plan

            plan = await create_extraction_plan(
                file_rows=list(file_rows.values()),
                user_instruction=instruction,
                agent_prompt=ctx.agent_prompt,
            )
            plan_ms = round((time.monotonic() - phase_start) * 1000, 1)
            progress_log.append({"phase": "plan", "ms": plan_ms,
                                  "categories": len(plan.categories)})
            logger.info("batch_plan_complete", categories=len(plan.categories),
                         total=plan.total_documents, summary=plan.summary,
                         duration_ms=plan_ms)

            # Phase 2: Extract
            phase_start = time.monotonic()
            from cyrenza.tools.batch.extractor import extract_all_documents

            results = await extract_all_documents(
                plan=plan,
                file_rows=file_rows,
                agent_prompt=ctx.agent_prompt,
            )
            extract_ms = round((time.monotonic() - phase_start) * 1000, 1)
            successful = [r for r in results if r.extracted_data]
            failed = [r for r in results if r.error]
            progress_log.append({"phase": "extract", "ms": extract_ms,
                                  "successful": len(successful), "failed": len(failed)})

            # Phase 3a: XLSX generation
            phase_start = time.monotonic()
            from cyrenza.tools.batch.synthesizer import generate_xlsx

            xlsx_url = None
            if args.get("generate_spreadsheet", True):
                xlsx_bytes = await generate_xlsx(results, plan)
                if xlsx_bytes and len(xlsx_bytes) > 100:
                    try:
                        from cyrenza.vault.storage import upload_bytes, get_download_url
                        path = f"batch-results/{ctx.tenant_id}/{uuid.uuid4()}.xlsx"
                        await upload_bytes(xlsx_bytes, path)
                        xlsx_url = await get_download_url(path)
                    except Exception as e:
                        logger.warning("xlsx_upload_failed", error=str(e))
            xlsx_ms = round((time.monotonic() - phase_start) * 1000, 1)
            progress_log.append({"phase": "xlsx", "ms": xlsx_ms})

            # Phase 3b: Cross-document intelligence
            phase_start = time.monotonic()
            from cyrenza.tools.batch.cross_intel import run_cross_document_intelligence

            cross_intel = await run_cross_document_intelligence(
                results, plan, ctx.agent_prompt,
            )
            intel_ms = round((time.monotonic() - phase_start) * 1000, 1)
            progress_log.append({"phase": "cross_intel", "ms": intel_ms})

            # Build cross-document intelligence section
            ci: dict[str, Any] = {}
            if cross_intel.statistical:
                s = cross_intel.statistical
                ci["statistical_summary"] = {
                    "field_distributions": s.field_distributions,
                    "categorical_frequencies": s.categorical_frequencies,
                    "completeness_by_document": s.completeness_by_document,
                }
            if cross_intel.comparative:
                ci["comparison_matrix"] = {"fields": cross_intel.comparative.fields,
                    "documents": cross_intel.comparative.documents,
                    "rankings": cross_intel.comparative.rankings}
            if cross_intel.insights:
                ci["insights"] = cross_intel.insights

            flags = cross_intel.statistical.consistency_flags[:50] if cross_intel.statistical else []

            return ToolResult.success({
                "plan_summary": plan.summary,
                "categories": [{"id": c.category_id, "name": c.display_name,
                    "file_count": len(c.file_ids),
                    "role": c.role.value if hasattr(c.role, "value") else c.role,
                } for c in plan.categories],
                "total_processed": len(successful),
                "total_failed": len(failed),
                "results": [{"file_id": r.file_id, "filename": r.filename,
                    "category": r.category_id, "extracted_data": r.extracted_data,
                    "confidence": r.confidence, "risk_assessment": r.risk_assessment,
                    "completeness_score": r.completeness_score,
                } for r in successful],
                "errors": [{"file_id": r.file_id, "filename": r.filename,
                    "error": r.error} for r in failed],
                "cross_document_intelligence": ci,
                "consistency_flags": flags,
                "spreadsheet_url": xlsx_url,
                "progress_log": progress_log,
            })

        except Exception as e:
            logger.error("batch_extract_failed", error=str(e))
            return ToolResult.error(f"Batch extraction failed: {e}")
