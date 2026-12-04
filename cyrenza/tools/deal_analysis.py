"""Authoritative Deal-specific Analysis actions for the Cyrenza Assistant."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.auth.middleware import AuthContext
from cyrenza.cre.analysis import (
    AnalysisReviewError,
    policy_evaluations_for_run,
    run_governed_analysis,
)
from cyrenza.cre.underwriting import UnderwritingReadinessError
from cyrenza.cre.underwriting_inputs import underwriting_input_schema
from cyrenza.models import (
    ArtifactRow,
    DealRow,
    DealUnderwritingRunRow,
    DealUnderwritingScenarioRow,
)
from cyrenza.security.derived_access import require_analysis_evidence_access
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class DealAnalysisTool(BaseTool):
    """Use the same deterministic, policy-bound Analysis path as the API."""

    @property
    def name(self) -> str:
        return "deal_analysis"

    @property
    def description(self) -> str:
        return (
            "Read or run Analysis for the active CRE Deal. "
            "Cyrenza automatically uses the Deal's transaction-specific deterministic "
            "engine, governed Deal evidence, Firm Policy and professional-production "
            "record. Never use generic defaults and never invent a Deal ID. Use "
            "input_schema before requesting assumptions that are not already governed."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["input_schema", "list_runs", "get_run", "run"],
                },
                "run_id": {"type": "string"},
                "inputs": {
                    "type": "object",
                    "description": "Deal-type-specific assumptions accepted by input_schema.",
                    "additionalProperties": True,
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        action = str(args.get("action") or "")
        if action in {"input_schema", "list_runs", "get_run"}:
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "run_analysis")

    async def _active_deal(self, ctx: ToolContext) -> DealRow | None:
        if not ctx.deal_id:
            return None
        return await ctx.db.scalar(select(DealRow).where(
            DealRow.id == ctx.deal_id,
            DealRow.tenant_id == ctx.tenant_id,
            DealRow.workspace_id == ctx.workspace_id,
        ))

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        auth = AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role)
        deal = await self._active_deal(ctx)
        if deal is None:
            return ToolResult.error(
                "No active Deal is attached to this conversation.",
                code=ErrorCode.VALIDATION,
            )
        action = str(args.get("action") or "")
        if action == "review":
            return ToolResult.error(
                "Analysis approval is reserved to an authenticated professional action.",
                code=ErrorCode.PERMISSION,
            )
        if action == "input_schema":
            return ToolResult.success({
                "deal_id": deal.id,
                **underwriting_input_schema(deal.deal_type),
            })
        if action == "list_runs":
            limit = min(max(int(args.get("limit") or 25), 1), 100)
            rows = list((await ctx.db.scalars(
                select(DealUnderwritingRunRow)
                .where(DealUnderwritingRunRow.deal_id == deal.id)
                .order_by(DealUnderwritingRunRow.created_at.desc())
                .limit(limit)
            )).all())
            visible = []
            for row in rows:
                try:
                    await require_analysis_evidence_access(run=row, auth=auth, session=ctx.db)
                except HTTPException as exc:
                    if exc.status_code not in {403, 404}:
                        raise
                else:
                    visible.append(row)
            return ToolResult.success({
                "deal_id": deal.id,
                "runs": [_serialize_run(row) for row in visible],
            })

        run_id = str(
            args.get("run_id")
            or (
                ctx.active_component_id
                if ctx.active_surface == "analysis" else ""
            )
            or ""
        ).strip()
        if action == "run":
            try:
                governed = await run_governed_analysis(
                    ctx.db,
                    deal=deal,
                    user_id=ctx.user_id,
                    requested=dict(args.get("inputs") or {}),
                    professional_work_id=ctx.professional_work_id,
                )
            except UnderwritingReadinessError as exc:
                return ToolResult.error(
                    f"Deal Analysis is blocked by readiness: {exc.readiness}",
                    code=ErrorCode.VALIDATION,
                )
            except AnalysisReviewError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            result = governed.execution
            return ToolResult.success({
                "deal_id": deal.id,
                "deal_type": deal.deal_type,
                "run": _serialize_run(result.run),
                "scenarios": [_serialize_scenario(row) for row in result.scenarios],
                "artifact": _serialize_artifact(result.artifact),
                "policy_evaluations": [
                    _serialize_policy(row) for row in governed.policy_evaluations
                ],
            }, preview_text=(
                f"Preliminary calculations: {deal.name}"
                if ((result.run.readiness or {}).get("professional_depth") or {}).get("ready") is False
                else f"Analysis produced: {deal.name}"
            ))

        if not run_id:
            return ToolResult.error("run_id is required.", code=ErrorCode.VALIDATION)
        run = await ctx.db.scalar(select(DealUnderwritingRunRow).where(
            DealUnderwritingRunRow.id == run_id,
            DealUnderwritingRunRow.deal_id == deal.id,
            DealUnderwritingRunRow.tenant_id == ctx.tenant_id,
        ))
        if run is None:
            return ToolResult.error("Analysis run not found.", code=ErrorCode.NOT_FOUND)
        try:
            await require_analysis_evidence_access(run=run, auth=auth, session=ctx.db)
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
            return ToolResult.error("Analysis run not available.", code=ErrorCode.NOT_FOUND)
        if action == "get_run":
            scenarios = list((await ctx.db.scalars(
                select(DealUnderwritingScenarioRow)
                .where(DealUnderwritingScenarioRow.underwriting_run_id == run.id)
                .order_by(DealUnderwritingScenarioRow.scenario_name)
            )).all())
            artifact = (
                await ctx.db.get(ArtifactRow, run.model_artifact_id)
                if run.model_artifact_id else None
            )
            policies = await policy_evaluations_for_run(ctx.db, run.id)
            return ToolResult.success({
                "run": _serialize_run(run),
                "scenarios": [_serialize_scenario(row) for row in scenarios],
                "artifact": _serialize_artifact(artifact) if artifact else None,
                "policy_evaluations": [_serialize_policy(row) for row in policies],
            })
        return ToolResult.error("Unsupported Analysis action.", code=ErrorCode.VALIDATION)


def _serialize_run(row) -> dict[str, Any]:
    return {
        "run_id": row.id,
        "deal_id": row.deal_id,
        "status": row.status,
        "review_status": row.review_status,
        "review_note": row.review_note,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "reviewed_at": row.reviewed_at,
        "source_snapshot": row.source_snapshot or {},
        "assumptions": row.assumptions or {},
        "readiness": row.readiness or {},
        "metrics": row.metrics or {},
        "warnings": row.warnings or [],
        "model_artifact_id": row.model_artifact_id,
        "production_deliverable_id": row.production_deliverable_id,
        "production_version_id": row.production_version_id,
        "policy_evaluation_ids": row.policy_evaluation_ids or [],
        "created_at": row.created_at,
    }


def _serialize_scenario(row) -> dict[str, Any]:
    return {
        "scenario_id": row.id,
        "name": row.scenario_name,
        "assumptions": row.assumptions or {},
        "metrics": row.metrics or {},
    }


def _serialize_artifact(row) -> dict[str, Any]:
    return {
        "artifact_id": row.id,
        "title": row.title,
        "format": row.format,
        "download_url": row.download_url,
        "size_bytes": row.size_bytes,
    }


def _serialize_policy(row) -> dict[str, Any]:
    return {
        "evaluation_id": row.id,
        "policy_version_id": row.policy_version_id,
        "status": row.status,
        "results": row.results or [],
    }


__all__ = ["DealAnalysisTool"]
