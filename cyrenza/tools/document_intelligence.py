"""Narrow document-interpretation surface for the Cyrenza Assistant."""

from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select

from cyrenza.cre.professional_work import (
    attach_component,
    transition_professional_work,
)
from cyrenza.models import (
    DealDocumentInterpretationRunRow,
    DealDocumentRelationshipRow,
    DealDocumentRow,
    DealProductionExceptionRow,
    DealProfessionalWorkRow,
    DealRow,
    DocumentCandidateFactRow,
    DocumentCandidateFactSourceRow,
)
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class DocumentIntelligenceTool(BaseTool):
    """Interpret and inspect documents without granting evidence authority."""

    @property
    def name(self) -> str:
        return "document_intelligence"

    @property
    def description(self) -> str:
        return (
            "Interpret an active Deal document and inspect its classification, "
            "typed candidate facts, exact sources, production exceptions and "
            "document relationships. Interpretation admits only facts that pass "
            "server-owned gates. The Assistant cannot confirm classifications or "
            "relationships, approve disputed candidates, or resolve exceptions."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list_documents",
                        "interpret",
                        "list_runs",
                        "get_run",
                        "candidate_facts",
                        "exceptions",
                        "relationships",
                    ],
                },
                "document_id": {"type": "string"},
                "interpretation_run_id": {"type": "string"},
                "professional_work_id": {"type": "string"},
                "admission_status": {
                    "type": "string",
                    "enum": ["candidate", "admitted", "needs_review", "rejected", "stale"],
                },
                "status": {"type": "string"},
                "route": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 250},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        if str(args.get("action") or "") == "interpret":
            return ToolAuthorizationRequirement("editor", "manage_evidence")
        return ToolAuthorizationRequirement("viewer", "read")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        deal = await _active_deal(ctx)
        if deal is None:
            return ToolResult.error(
                "An active Deal is required for document intelligence.",
                code=ErrorCode.VALIDATION,
            )
        action = str(args.get("action") or "")
        limit = min(max(int(args.get("limit") or 100), 1), 250)
        document_id = str(args.get("document_id") or "").strip()
        document = None
        if document_id:
            document = await ctx.db.scalar(
                select(DealDocumentRow).where(
                    DealDocumentRow.id == document_id,
                    DealDocumentRow.deal_id == deal.id,
                    DealDocumentRow.tenant_id == ctx.tenant_id,
                )
            )
            if document is None:
                return ToolResult.error(
                    "Deal document not found.",
                    code=ErrorCode.NOT_FOUND,
                )
        if action == "list_documents":
            rows = list(
                (
                    await ctx.db.scalars(
                        select(DealDocumentRow)
                        .where(
                            DealDocumentRow.deal_id == deal.id,
                            DealDocumentRow.tenant_id == ctx.tenant_id,
                        )
                        .order_by(DealDocumentRow.created_at.desc())
                        .limit(limit)
                    )
                ).all()
            )
            return ToolResult.success(
                {
                    "deal_id": deal.id,
                    "count": len(rows),
                    "documents": [_document(row) for row in rows],
                }
            )
        if action == "interpret":
            if document is None:
                return ToolResult.error(
                    "document_id is required.",
                    code=ErrorCode.VALIDATION,
                )
            work_id = str(args.get("professional_work_id") or ctx.professional_work_id or "")
            work = (
                await ctx.db.scalar(
                    select(DealProfessionalWorkRow).where(
                        DealProfessionalWorkRow.id == work_id,
                        DealProfessionalWorkRow.tenant_id == ctx.tenant_id,
                        DealProfessionalWorkRow.workspace_id == ctx.workspace_id,
                        DealProfessionalWorkRow.deal_id == deal.id,
                    )
                )
                if work_id
                else None
            )
            if work is None or work.status in {"completed", "cancelled"}:
                return ToolResult.error(
                    "professional_work_id is required before interpreting Deal evidence.",
                    code=ErrorCode.VALIDATION,
                )
            run = DealDocumentInterpretationRunRow(
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                deal_id=deal.id,
                deal_document_id=document.id,
                status="queued",
                declared_document_kind=document.document_kind,
            )
            ctx.db.add(run)
            await ctx.db.flush()
            await attach_component(
                ctx.db,
                work=work,
                component_type="document_interpretation_run",
                component_id=run.id,
                role="evidence",
                user_id=ctx.user_id,
            )
            if work.status == "scoped":
                await transition_professional_work(
                    ctx.db,
                    work=work,
                    deal=deal,
                    user_id=ctx.user_id,
                    status="in_progress",
                    change_summary="Deal document interpretation queued",
                )
            await ctx.db.commit()
            from cyrenza.cre.document_processing import (
                schedule_deal_document_processing,
            )

            schedule_deal_document_processing(run.id)
            return ToolResult.success(
                {
                    "interpretation_run_id": run.id,
                    "professional_work_id": work.id,
                    "status": "queued",
                },
                preview_text=f"Document interpretation queued: {document.document_kind}",
            )
        if action in {"list_runs", "get_run"}:
            run_stmt = select(DealDocumentInterpretationRunRow).where(
                DealDocumentInterpretationRunRow.deal_id == deal.id,
                DealDocumentInterpretationRunRow.tenant_id == ctx.tenant_id,
            )
            if document is not None:
                run_stmt = run_stmt.where(DealDocumentInterpretationRunRow.deal_document_id == document.id)
            if action == "get_run":
                run_id = str(args.get("interpretation_run_id") or "")
                row = await ctx.db.scalar(run_stmt.where(DealDocumentInterpretationRunRow.id == run_id))
                if row is None:
                    return ToolResult.error(
                        "Interpretation run not found.",
                        code=ErrorCode.NOT_FOUND,
                    )
                return ToolResult.success({"run": _run(row)})
            run_rows = list(
                (
                    await ctx.db.scalars(
                        run_stmt.order_by(DealDocumentInterpretationRunRow.created_at.desc()).limit(limit)
                    )
                ).all()
            )
            return ToolResult.success(
                {
                    "count": len(run_rows),
                    "runs": [_run(run_row) for run_row in run_rows],
                }
            )
        if action == "candidate_facts":
            candidate_stmt = select(DocumentCandidateFactRow).where(
                DocumentCandidateFactRow.deal_id == deal.id,
                DocumentCandidateFactRow.tenant_id == ctx.tenant_id,
            )
            if document is not None:
                candidate_stmt = candidate_stmt.where(DocumentCandidateFactRow.deal_document_id == document.id)
            if args.get("interpretation_run_id"):
                candidate_stmt = candidate_stmt.where(
                    DocumentCandidateFactRow.interpretation_run_id == str(args["interpretation_run_id"])
                )
            if args.get("admission_status"):
                candidate_stmt = candidate_stmt.where(
                    DocumentCandidateFactRow.admission_status == str(args["admission_status"])
                )
            candidate_rows = list(
                (
                    await ctx.db.scalars(
                        candidate_stmt.order_by(DocumentCandidateFactRow.created_at.desc()).limit(limit)
                    )
                ).all()
            )
            sources = (
                list(
                    (
                        await ctx.db.scalars(
                            select(DocumentCandidateFactSourceRow).where(
                                DocumentCandidateFactSourceRow.candidate_fact_id.in_(
                                    [candidate_row.id for candidate_row in candidate_rows]
                                ),
                                DocumentCandidateFactSourceRow.tenant_id == ctx.tenant_id,
                                DocumentCandidateFactSourceRow.deal_id == deal.id,
                            )
                        )
                    ).all()
                )
                if candidate_rows
                else []
            )
            by_fact: dict[str, list[DocumentCandidateFactSourceRow]] = {}
            for source in sources:
                by_fact.setdefault(source.candidate_fact_id, []).append(source)
            return ToolResult.success(
                {
                    "count": len(candidate_rows),
                    "candidates": [
                        _candidate(
                            candidate_row,
                            by_fact.get(candidate_row.id, []),
                        )
                        for candidate_row in candidate_rows
                    ],
                }
            )
        if action == "exceptions":
            exception_stmt = select(DealProductionExceptionRow).where(
                DealProductionExceptionRow.deal_id == deal.id,
                DealProductionExceptionRow.tenant_id == ctx.tenant_id,
            )
            if document is not None:
                exception_stmt = exception_stmt.where(DealProductionExceptionRow.deal_document_id == document.id)
            if args.get("status"):
                exception_stmt = exception_stmt.where(DealProductionExceptionRow.status == str(args["status"]))
            if args.get("route"):
                exception_stmt = exception_stmt.where(DealProductionExceptionRow.route == str(args["route"]))
            if args.get("interpretation_run_id"):
                exception_stmt = exception_stmt.where(
                    DealProductionExceptionRow.context["interpretation_run_id"].as_string()
                    == str(args["interpretation_run_id"])
                )
            exception_rows = list(
                (
                    await ctx.db.scalars(
                        exception_stmt.order_by(DealProductionExceptionRow.created_at.desc()).limit(limit)
                    )
                ).all()
            )
            return ToolResult.success(
                {
                    "count": len(exception_rows),
                    "exceptions": [_exception(exception_row) for exception_row in exception_rows],
                }
            )
        if action == "relationships":
            relationship_stmt = select(DealDocumentRelationshipRow).where(
                DealDocumentRelationshipRow.deal_id == deal.id,
                DealDocumentRelationshipRow.tenant_id == ctx.tenant_id,
            )
            if args.get("status"):
                relationship_stmt = relationship_stmt.where(DealDocumentRelationshipRow.status == str(args["status"]))
            if document is not None:
                relationship_stmt = relationship_stmt.where(
                    or_(
                        DealDocumentRelationshipRow.from_document_id == document.id,
                        DealDocumentRelationshipRow.to_document_id == document.id,
                    )
                )
            relationship_rows = list(
                (
                    await ctx.db.scalars(
                        relationship_stmt.order_by(DealDocumentRelationshipRow.created_at.desc()).limit(limit)
                    )
                ).all()
            )
            return ToolResult.success(
                {
                    "count": len(relationship_rows),
                    "relationships": [_relationship(relationship_row) for relationship_row in relationship_rows],
                }
            )
        if action in {
            "approve_candidate",
            "confirm_classification",
            "decide_relationship",
            "resolve_exception",
        }:
            return ToolResult.error(
                "That document decision is reserved to an authenticated professional action.",
                code=ErrorCode.PERMISSION,
            )
        return ToolResult.error(
            "Unsupported document-intelligence action.",
            code=ErrorCode.VALIDATION,
        )


async def _active_deal(ctx: ToolContext) -> DealRow | None:
    if not ctx.deal_id:
        return None
    return await ctx.db.scalar(
        select(DealRow).where(
            DealRow.id == ctx.deal_id,
            DealRow.tenant_id == ctx.tenant_id,
            DealRow.workspace_id == ctx.workspace_id,
        )
    )


def _document(row: DealDocumentRow) -> dict[str, Any]:
    return {
        "document_id": row.id,
        "document_kind": row.document_kind,
        "extraction_status": row.extraction_status,
        "review_status": row.review_status,
        "relevance_status": row.relevance_status,
        "effective_date": row.effective_date,
        "as_of_date": row.as_of_date,
    }


def _run(row: DealDocumentInterpretationRunRow) -> dict[str, Any]:
    return {
        "interpretation_run_id": row.id,
        "deal_document_id": row.deal_document_id,
        "structure_id": row.structure_id,
        "status": row.status,
        "attempts": row.attempts,
        "max_attempts": row.max_attempts,
        "next_retry_at": row.next_retry_at,
        "outcome": row.outcome,
        "declared_document_kind": row.declared_document_kind,
        "predicted_document_kind": row.predicted_document_kind,
        "classification_confidence": row.classification_confidence,
        "classification_candidates": row.classification_candidates or [],
        "classification_requires_confirmation": row.classification_requires_confirmation,
        "evidence_contract_kind": row.evidence_contract_kind,
        "evidence_contract_version": row.evidence_contract_version,
        "metrics": row.metrics or {},
        "error": row.error,
        "completed_at": row.completed_at,
    }


def _candidate(
    row: DocumentCandidateFactRow,
    sources: list[DocumentCandidateFactSourceRow],
) -> dict[str, Any]:
    return {
        "candidate_fact_id": row.id,
        "deal_document_id": row.deal_document_id,
        "interpretation_run_id": row.interpretation_run_id,
        "canonical_key": row.canonical_key,
        "scope_type": row.scope_type,
        "scope_id": row.scope_id,
        "value": row.value,
        "display_value": row.display_value,
        "data_type": row.data_type,
        "unit": row.unit,
        "currency": row.currency,
        "period": row.period or {},
        "definition": row.definition,
        "extraction_method": row.extraction_method,
        "confidence": row.confidence,
        "validation_status": row.validation_status,
        "validation_findings": row.validation_findings or [],
        "admission_status": row.admission_status,
        "admitted_field_id": row.admitted_field_id,
        "sources": [_source(source) for source in sources],
    }


def _source(row: DocumentCandidateFactSourceRow) -> dict[str, Any]:
    return {
        "source_id": row.id,
        "canonical_node_id": row.canonical_node_id,
        "page_number": row.page_number,
        "sheet_name": row.sheet_name,
        "table_name": row.table_name,
        "row_label": row.row_label,
        "column_label": row.column_label,
        "cell_range": row.cell_range,
        "bounding_box": row.bounding_box,
        "source_locator": row.source_locator or {},
        "quoted_text": row.quoted_text,
        "source_hash": row.source_hash,
    }


def _exception(row: DealProductionExceptionRow) -> dict[str, Any]:
    return {
        "exception_id": row.id,
        "deal_document_id": row.deal_document_id,
        "category": row.category,
        "route": row.route,
        "severity": row.severity,
        "status": row.status,
        "title": row.title,
        "detail": row.detail,
        "context": row.context or {},
        "assigned_user_id": row.assigned_user_id,
    }


def _relationship(row: DealDocumentRelationshipRow) -> dict[str, Any]:
    return {
        "relationship_id": row.id,
        "from_document_id": row.from_document_id,
        "to_document_id": row.to_document_id,
        "relationship_type": row.relationship_type,
        "status": row.status,
        "effective_date": row.effective_date,
        "confidence": row.confidence,
        "evidence": row.evidence or [],
        "rationale": row.rationale,
    }


__all__ = ["DocumentIntelligenceTool"]
