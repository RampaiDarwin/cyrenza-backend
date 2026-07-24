"""Agent-facing actions for the active CRE deal."""
from __future__ import annotations

import json
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class DealWorkspaceTool(BaseTool):
    user_visible = False

    @property
    def name(self) -> str:
        return "deal_workspace"

    @property
    def description(self) -> str:
        return (
            "Read the current state of the active CRE deal or synchronize its "
            "diligence issue register from material reconciliation variances. "
            "The active deal comes from the conversation; never ask for or "
            "invent a deal ID. Use status before answering questions about "
            "documents, extraction, reconciliation, diligence, underwriting, "
            "or decision state. Use sync_diligence after reconciliation."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["status", "sync_diligence"],
                },
            },
            "required": ["action"],
        }

    async def execute(
        self, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        deal_id = getattr(ctx, "deal_id", None)
        if not deal_id:
            return ToolResult.error(
                "No active deal is attached to this conversation.",
                code=ErrorCode.VALIDATION,
            )
        from cyrenza.models import DealRow

        deal = await ctx.db.get(DealRow, deal_id)
        if (
            deal is None
            or deal.tenant_id != ctx.tenant_id
            or deal.workspace_id != ctx.workspace_id
        ):
            return ToolResult.error(
                "Active deal not found.", code=ErrorCode.NOT_FOUND,
            )

        action = str(args.get("action") or "")
        if action == "status":
            from cyrenza.cre.context import build_deal_context

            context = await build_deal_context(
                ctx.db,
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                deal_id=deal.id,
            )
            payload = json.loads(context.rsplit("\n", 1)[-1])
            return ToolResult.success(
                payload,
                preview_text=f"Deal status: {deal.name}",
            )
        if action == "sync_diligence":
            from cyrenza.cre.diligence import sync_material_variance_issues

            changed = await sync_material_variance_issues(
                ctx.db, deal=deal, created_by_user_id=ctx.user_id,
            )
            await ctx.db.commit()
            return ToolResult.success(
                {"deal_id": deal.id, "changed": changed},
                preview_text=f"Diligence register synchronized: {changed} changes",
            )
        return ToolResult.error(
            "Unsupported deal action.", code=ErrorCode.VALIDATION,
        )
