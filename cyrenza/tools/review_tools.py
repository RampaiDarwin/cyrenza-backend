"""Narrow Assistant surfaces over the internal Deal review implementation."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import Any

from sqlalchemy import select

from cyrenza.cre.professional_work import attach_component
from cyrenza.models import (
    DealProfessionalWorkComponentRow,
    DealProfessionalWorkRow,
)
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult
from cyrenza.tools.tabular_review import DealReviewTool

EVIDENCE_ACTIONS = (
    "review_schema",
    "get_table",
    "list_variances",
    "list_diligence",
    "create_diligence",
)
TABULAR_ACTIONS = (
    "list",
    "create",
    "add_column",
    "add_row",
    "add_source",
    "run",
    "summarize",
    "get_grid",
    "add_comment",
    "propose_promotion",
    "list_templates",
    "export_ready",
)
TABULAR_MUTATIONS = {
    "create", "add_column", "add_row", "add_source", "run", "add_comment",
}


class _ReviewSurface(BaseTool):
    actions: tuple[str, ...] = ()
    _implementation = DealReviewTool()

    @property
    def parameters(self) -> dict[str, Any]:
        schema = deepcopy(self._implementation.parameters)
        schema["properties"]["action"]["enum"] = list(self.actions)
        schema["properties"]["professional_work_id"] = {"type": "string"}
        return schema

    async def _bound_context(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
        *,
        require_binding: bool,
        review_id: str | None = None,
    ) -> tuple[ToolContext | None, DealProfessionalWorkRow | None, ToolResult | None]:
        work_id = str(
            args.get("professional_work_id") or ctx.professional_work_id or ""
        )
        if not work_id:
            if require_binding:
                return None, None, ToolResult.error(
                    "professional_work_id is required for production work.",
                    code=ErrorCode.VALIDATION,
                )
            return ctx, None, None
        work = await ctx.db.scalar(select(DealProfessionalWorkRow).where(
            DealProfessionalWorkRow.id == work_id,
            DealProfessionalWorkRow.tenant_id == ctx.tenant_id,
            DealProfessionalWorkRow.workspace_id == ctx.workspace_id,
            DealProfessionalWorkRow.deal_id == ctx.deal_id,
        ))
        if work is None or work.status in {"completed", "cancelled"}:
            return None, None, ToolResult.error(
                "Professional work cannot receive this review action.",
                code=ErrorCode.VALIDATION,
            )
        if review_id:
            component = await ctx.db.scalar(
                select(DealProfessionalWorkComponentRow.id).where(
                    DealProfessionalWorkComponentRow.professional_work_id == work.id,
                    DealProfessionalWorkComponentRow.tabular_review_id == review_id,
                )
            )
            if component is None:
                return None, None, ToolResult.error(
                    "The Tabular Review is not bound to this professional work.",
                    code=ErrorCode.VALIDATION,
                )
        return replace(ctx, professional_work_id=work.id), work, None


class EvidenceReviewTool(_ReviewSurface):
    """Inspect evidence and create source-linked diligence findings."""

    actions = EVIDENCE_ACTIONS

    @property
    def name(self) -> str:
        return "evidence_review"

    @property
    def description(self) -> str:
        return (
            "Inspect the active Deal's CRE evidence schedules, variances and "
            "diligence register. Cyrenza may create a finding inside explicit "
            "professional work, but cannot approve extracted rows, resolve "
            "variances, close findings or accept risk."
        )

    def authorization_requirement(self, args: dict[str, Any]):
        if str(args.get("action") or "") == "create_diligence":
            return ToolAuthorizationRequirement("editor", "review")
        return ToolAuthorizationRequirement("viewer", "read")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        if action not in self.actions:
            return ToolResult.error(
                "That evidence action is reserved to a professional user.",
                code=ErrorCode.PERMISSION,
            )
        bound_ctx, work, error = await self._bound_context(
            args, ctx, require_binding=action == "create_diligence",
        )
        if error:
            return error
        result = await self._implementation.execute(args, bound_ctx or ctx)
        if result.is_error or action != "create_diligence" or work is None:
            return result
        issue_id = str(((result.data or {}).get("issue") or {}).get("issue_id") or "")
        if issue_id:
            await attach_component(
                ctx.db,
                work=work,
                component_type="diligence_issue",
                component_id=issue_id,
                role="finding",
                user_id=ctx.user_id,
            )
            await ctx.db.commit()
            result.data["professional_work_id"] = work.id
        return result


class TabularReviewTool(_ReviewSurface):
    """Produce saved flexible reviews without granting professional approval."""

    actions = TABULAR_ACTIONS

    @property
    def name(self) -> str:
        return "tabular_review"

    @property
    def description(self) -> str:
        return (
            "Create and run a saved Tabular Review inside explicit professional "
            "work. Read grids and promotion proposals, but never review, verify, "
            "lock or promote cells, resolve comments, or activate a Firm template."
        )

    def authorization_requirement(self, args: dict[str, Any]):
        if str(args.get("action") or "") in TABULAR_MUTATIONS:
            return ToolAuthorizationRequirement("editor", "review")
        return ToolAuthorizationRequirement("viewer", "read")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        if action not in self.actions:
            return ToolResult.error(
                "That Tabular Review action is reserved to a professional user.",
                code=ErrorCode.PERMISSION,
            )
        review_id = str(
            args.get("review_id")
            or (ctx.active_component_id if ctx.active_surface == "tabular" else "")
            or ""
        )
        bound_ctx, _, error = await self._bound_context(
            args,
            ctx,
            require_binding=action in TABULAR_MUTATIONS,
            review_id=(review_id if action in TABULAR_MUTATIONS and action != "create" else None),
        )
        if error:
            return error
        return await self._implementation.execute(args, bound_ctx or ctx)


__all__ = ["EvidenceReviewTool", "TabularReviewTool"]
