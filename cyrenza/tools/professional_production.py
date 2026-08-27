"""Governed professional work-product production for the Assistant."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from cyrenza.cre.production import (
    ProductionConflictError,
    complete_evaluation,
    create_deliverable,
    create_deliverable_version,
    create_evaluation,
    create_finding,
)
from cyrenza.cre.professional_work import transition_professional_work
from cyrenza.cre.tabular import build_tabular_output_context
from cyrenza.models import (
    ArtifactRow,
    DealProductionDeliverableRow,
    DealProfessionalWorkRow,
    DealRow,
    DealTabularReviewRow,
    DeliverableEvaluationRow,
    EvaluationFindingRow,
    ProductionDeliverableVersionRow,
)
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult
from cyrenza.tools.create_artifact import CreateArtifactTool


class ProfessionalProductionTool(BaseTool):
    """Produce standalone working material or a governed Deal output."""

    @property
    def name(self) -> str:
        return "professional_production"

    @property
    def description(self) -> str:
        return (
            "Produce standalone conversation working material, or create and inspect a "
            "governed professional CRE deliverable for the active Deal. Use "
            "produce_working_material only when the user has not asked to connect the "
            "document to a Deal. Governed production captures the exact source snapshot, "
            "version and automated artifact evaluation. Human review, findings "
            "resolution, promotion and acceptance are reserved to authorized people "
            "outside the Assistant."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list", "get", "create", "produce",
                        "produce_working_material",
                    ],
                },
                "deliverable_id": {"type": "string"},
                "professional_work_id": {"type": "string"},
                "deliverable_type": {"type": "string"},
                "title": {"type": "string"},
                "scope": {"type": "object"},
                "exclusions": {"type": "array", "items": {"type": "string"}},
                "responsibility_boundary": {"type": "object"},
                "acceptance_requirements": {"type": "array", "items": {"type": "string"}},
                "source_cutoff_at": {"type": "string"},
                "due_at": {"type": "string"},
                "responsible_user_id": {"type": "string"},
                "artifact": CreateArtifactTool().parameters,
                "output_context": {"type": "object"},
                "tabular_review_ids": {
                    "type": "array", "items": {"type": "string"},
                },
                "policy_version_ids": {"type": "array", "items": {"type": "string"}},
                "production_metadata": {"type": "object"},
                "change_summary": {"type": "string"},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        action = str(args.get("action") or "")
        if action in {"list", "get"}:
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "produce_deliverable")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        if action == "produce_working_material":
            return await _produce_working_material(args, ctx)

        deal = await _active_deal(ctx)
        if deal is None:
            return ToolResult.error("An active Deal is required.", code=ErrorCode.VALIDATION)
        if action == "list":
            rows = list((await ctx.db.scalars(select(DealProductionDeliverableRow).where(
                DealProductionDeliverableRow.deal_id == deal.id,
            ).order_by(DealProductionDeliverableRow.updated_at.desc()).limit(100))).all())
            return ToolResult.success({
                "count": len(rows), "deliverables": [_deliverable(row) for row in rows],
            })
        if action == "create":
            try:
                work_id = str(
                    args.get("professional_work_id")
                    or ctx.professional_work_id
                    or ""
                ) or None
                if not work_id:
                    return ToolResult.error(
                        "professional_work_id is required. Scope the assignment with "
                        "professional_work before opening a deliverable.",
                        code=ErrorCode.VALIDATION,
                    )
                work = await ctx.db.get(DealProfessionalWorkRow, work_id)
                if work is None or work.tenant_id != deal.tenant_id or work.deal_id != deal.id:
                    return ToolResult.error(
                        "Professional work not found in the active Deal.",
                        code=ErrorCode.NOT_FOUND,
                    )
                row = await create_deliverable(
                    ctx.db, deal=deal, user_id=ctx.user_id,
                    deliverable_type=str(args.get("deliverable_type") or ""),
                    title=str(args.get("title") or ""),
                    scope=dict(args.get("scope") or {}),
                    exclusions=list(args.get("exclusions") or []),
                    responsibility_boundary=dict(args.get("responsibility_boundary") or {}),
                    acceptance_requirements=list(args.get("acceptance_requirements") or []) or None,
                    source_cutoff_at=_datetime(args.get("source_cutoff_at")),
                    due_at=_datetime(args.get("due_at")),
                    responsible_user_id=args.get("responsible_user_id"),
                    professional_work_id=work.id,
                )
                if work.status == "scoped":
                    await transition_professional_work(
                        ctx.db,
                        work=work,
                        deal=deal,
                        user_id=ctx.user_id,
                        status="in_progress",
                        change_summary="Professional deliverable opened",
                    )
                await ctx.db.commit()
                return ToolResult.success(
                    {**_deliverable(row), "professional_work_id": work.id},
                    preview_text=f"Production opened: {row.title}",
                )
            except ValueError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

        deliverable_id = str(
            args.get("deliverable_id")
            or (
                ctx.active_component_id
                if ctx.active_surface == "deliverable" else ""
            )
            or ""
        )
        deliverable = await _deliverable_row(ctx, deal, deliverable_id)
        if deliverable is None:
            return ToolResult.error("Production deliverable not found.", code=ErrorCode.NOT_FOUND)
        if action == "get":
            return ToolResult.success(await _detail(ctx, deliverable))
        if action == "produce":
            artifact_args = dict(args.get("artifact") or {})
            output_context = dict(args.get("output_context") or {})
            tabular_contexts = []
            for review_id in list(args.get("tabular_review_ids") or []):
                review = await ctx.db.scalar(select(DealTabularReviewRow).where(
                    DealTabularReviewRow.id == str(review_id),
                    DealTabularReviewRow.tenant_id == deal.tenant_id,
                    DealTabularReviewRow.deal_id == deal.id,
                ))
                if review is None:
                    return ToolResult.error(
                        "A selected Tabular Review was not found in the active Deal.",
                        code=ErrorCode.NOT_FOUND,
                    )
                tabular_context = await build_tabular_output_context(ctx.db, review)
                if not tabular_context["production_ready"]:
                    return ToolResult.error(
                        f"{review.title} is not an accepted, exception-free schedule.",
                        code=ErrorCode.VALIDATION,
                    )
                tabular_contexts.append(tabular_context)
            if tabular_contexts:
                output_context = {
                    **output_context,
                    "tabular_schedules": tabular_contexts,
                }
            if not artifact_args and not output_context:
                return ToolResult.error(
                    "produce requires a rendered artifact or a structured output_context.",
                    code=ErrorCode.VALIDATION,
                )
            artifact = None
            rendered_data: dict[str, Any] = {}
            if artifact_args:
                artifact_args.setdefault("title", deliverable.title)
                artifact_args.setdefault("artifact_type", deliverable.deliverable_type)
                rendered = await CreateArtifactTool().safe_execute(artifact_args, ctx)
                if rendered.is_error:
                    return rendered
                rendered_data = dict(rendered.data or {})
                artifact_id = str((rendered.data or {}).get("artifact_id") or "")
                artifact = await ctx.db.get(ArtifactRow, artifact_id)
                if artifact is None:
                    return ToolResult.error("Rendered artifact was not persisted.", code=ErrorCode.INTERNAL)
            try:
                version = await create_deliverable_version(
                    ctx.db, deliverable=deliverable, user_id=ctx.user_id,
                    artifact=artifact, output_context=output_context,
                    policy_version_ids=list(args.get("policy_version_ids") or []),
                    production_metadata={
                        **dict(args.get("production_metadata") or {}),
                        "tabular_reviews": [{
                            "review_id": item["review_id"],
                            "review_version": item["review_version"],
                        } for item in tabular_contexts],
                    },
                    change_summary=args.get("change_summary"), produced_by="cyrenza",
                )
                evaluation = await _record_artifact_evaluation(
                    ctx,
                    version=version,
                    review=dict(rendered_data.get("review") or {}),
                )
                if artifact is not None:
                    artifact.metadata_ = {
                        **dict(artifact.metadata_ or {}),
                        "material_state": "authoritative_deal_work",
                        "authoritative_deal_work": True,
                        "deliverable_id": deliverable.id,
                    }
                await ctx.db.commit()
                return ToolResult.success({
                    **rendered_data,
                    "deliverable": _deliverable(deliverable), "version": _version(version),
                    "artifact_id": version.artifact_id,
                    "material_state": "authoritative_deal_work",
                    "automated_evaluation": _evaluation(evaluation),
                }, preview_text=f"Produced governed version {version.version}: {deliverable.title}")
            except (ValueError, ProductionConflictError) as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

        return ToolResult.error("Unsupported production action.", code=ErrorCode.VALIDATION)


async def _produce_working_material(
    args: dict[str, Any], ctx: ToolContext,
) -> ToolResult:
    """Render a draft without silently creating authoritative Deal state."""
    artifact_args = dict(args.get("artifact") or {})
    if not artifact_args:
        return ToolResult.error(
            "produce_working_material requires an artifact specification.",
            code=ErrorCode.VALIDATION,
        )
    if not ctx.conversation_id:
        return ToolResult.error(
            "Conversation context is required for working material.",
            code=ErrorCode.VALIDATION,
        )

    # A conversation may have an active Deal for contextual reading. Standalone
    # working material must still remain outside authoritative Deal state until
    # the user explicitly promotes it through the authenticated endpoint.
    working_ctx = replace(
        ctx,
        deal_id=None,
        professional_work_id=None,
        active_surface=None,
        active_component_id=None,
    )
    rendered = await CreateArtifactTool().safe_execute(artifact_args, working_ctx)
    if rendered.is_error:
        return rendered

    artifact_id = str((rendered.data or {}).get("artifact_id") or "")
    artifact = await ctx.db.get(ArtifactRow, artifact_id)
    if artifact is None:
        return ToolResult.error(
            "Working material was rendered but not persisted.",
            code=ErrorCode.INTERNAL,
        )
    artifact.deal_id = None
    artifact.metadata_ = {
        **dict(artifact.metadata_ or {}),
        "material_state": "conversation_working_material",
        "authoritative_deal_work": False,
        "created_by_capability": "professional_production",
        "created_at": datetime.now(UTC).isoformat(),
    }
    await ctx.db.commit()
    return ToolResult.success(
        {
            **dict(rendered.data or {}),
            "material_state": "conversation_working_material",
            "deal_id": None,
            "professional_work_id": None,
        },
        preview_text=f"Draft created: {artifact.title}",
    )


async def _active_deal(ctx: ToolContext):
    if not ctx.deal_id:
        return None
    return await ctx.db.scalar(select(DealRow).where(
        DealRow.id == ctx.deal_id, DealRow.tenant_id == ctx.tenant_id,
        DealRow.workspace_id == ctx.workspace_id,
    ))


async def _deliverable_row(ctx, deal, row_id):
    return await ctx.db.scalar(select(DealProductionDeliverableRow).where(
        DealProductionDeliverableRow.id == row_id,
        DealProductionDeliverableRow.deal_id == deal.id,
        DealProductionDeliverableRow.tenant_id == ctx.tenant_id,
    ))


async def _record_artifact_evaluation(
    ctx: ToolContext,
    *,
    version: ProductionDeliverableVersionRow,
    review: dict[str, Any],
) -> DeliverableEvaluationRow:
    """Persist the renderer's quality verdict without giving the model evaluator powers."""
    review_status = str(review.get("status") or "not_reviewed")
    status = {
        "passed": "passed",
        "failed": "failed",
        "not_reviewed": "not_evaluated",
    }.get(review_status, "not_evaluated")
    evaluation = await create_evaluation(
        ctx.db,
        version=version,
        evaluation_type="cre_structure",
        evaluator_type="artifact_reviewer",
        evaluator_id=str(review.get("reviewed_by") or "") or None,
        user_id=ctx.user_id,
    )
    issues = [item for item in (review.get("issues") or []) if isinstance(item, dict)]
    for issue in issues:
        reviewer_severity = str(issue.get("severity") or "minor").lower()
        severity = "t2" if reviewer_severity in {"major", "blocking"} else "t1"
        description = str(issue.get("description") or "Artifact review finding").strip()
        await create_finding(
            ctx.db,
            version=version,
            evaluation=evaluation,
            user_id=ctx.user_id,
            payload={
                "severity": severity,
                "category": "deliverable_quality",
                "title": str(issue.get("code") or description)[:200],
                "description": description,
                "affected_object_type": "artifact",
                "affected_object_id": version.artifact_id,
                "affected_path": str(issue.get("location") or "") or None,
                "source_links": {},
                "economic_impact": {},
                "detected_by": "cyrenza_artifact_reviewer",
                "root_cause": None,
                "preventability": str(issue.get("suggested_fix") or "") or None,
            },
        )
    summary = {
        "passed": "Automated artifact review passed.",
        "failed": "Automated artifact review found matters requiring professional review.",
        "not_evaluated": "Automated artifact review was unavailable or not applicable.",
    }[status]
    return await complete_evaluation(
        ctx.db,
        evaluation=evaluation,
        status=status,
        summary=summary,
        metrics={
            "review_status": review_status,
            "reviewer_issue_count": len(issues),
            "retry_count": int(review.get("retry_count") or 0),
        },
    )


async def _detail(ctx, deliverable):
    versions = list((await ctx.db.scalars(select(ProductionDeliverableVersionRow).where(
        ProductionDeliverableVersionRow.deliverable_id == deliverable.id,
    ).order_by(ProductionDeliverableVersionRow.version.desc()))).all())
    version_ids = [row.id for row in versions]
    evaluations = []
    findings = []
    if version_ids:
        evaluations = list((await ctx.db.scalars(select(DeliverableEvaluationRow).where(
            DeliverableEvaluationRow.deliverable_version_id.in_(version_ids),
        ).order_by(DeliverableEvaluationRow.created_at))).all())
        findings = list((await ctx.db.scalars(select(EvaluationFindingRow).where(
            EvaluationFindingRow.deliverable_version_id.in_(version_ids),
        ).order_by(EvaluationFindingRow.created_at))).all())
    return {
        "deliverable": _deliverable(deliverable),
        "versions": [_version(row) for row in versions],
        "evaluations": [_evaluation(row) for row in evaluations],
        "findings": [_finding(row) for row in findings],
    }


def _deliverable(row):
    return {
        "deliverable_id": row.id, "deal_id": row.deal_id,
        "deliverable_type": row.deliverable_type, "title": row.title,
        "status": row.status, "scope": row.scope or {},
        "exclusions": row.exclusions or [],
        "responsibility_boundary": row.responsibility_boundary or {},
        "acceptance_requirements": row.acceptance_requirements or [],
        "responsible_user_id": row.responsible_user_id,
    }


def _version(row):
    return {
        "version_id": row.id, "version": row.version, "status": row.status,
        "artifact_id": row.artifact_id, "source_snapshot": row.source_snapshot or {},
        "policy_version_ids": row.policy_version_ids or [],
        "change_summary": row.change_summary,
    }


def _evaluation(row):
    return {
        "evaluation_id": row.id, "evaluation_type": row.evaluation_type,
        "evaluator_type": row.evaluator_type, "status": row.status,
        "summary": row.summary, "metrics": row.metrics or {},
    }


def _finding(row):
    return {
        "finding_id": row.id, "severity": row.severity, "category": row.category,
        "status": row.status, "title": row.title, "description": row.description,
        "source_links": row.source_links or {}, "economic_impact": row.economic_impact or {},
        "resolution": row.resolution,
    }


def _datetime(value):
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


__all__ = ["ProfessionalProductionTool"]
