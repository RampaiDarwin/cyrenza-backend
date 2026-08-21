"""Agent-facing actions for the active CRE deal."""
from __future__ import annotations

import json
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class DealStateTool(BaseTool):
    user_visible = False

    def authorization_requirement(self, args: dict[str, Any]):
        from cyrenza.tools.authorization import ToolAuthorizationRequirement

        return ToolAuthorizationRequirement("viewer", "read")

    @property
    def name(self) -> str:
        return "deal_state"

    @property
    def description(self) -> str:
        return (
            "Read the complete authoritative state of the active CRE Deal. "
            "The active deal comes from the conversation; never ask for or "
            "invent a deal ID. Use status before answering questions about "
            "documents, extraction, reconciliation, diligence, underwriting, "
            "decision, production, policy, and Property-performance state."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["status"],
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
                user_id=ctx.user_id,
                tenant_role=getattr(ctx, "tenant_role", "user") or "user",
            )
            payload = json.loads(context.rsplit("\n", 1)[-1])
            return ToolResult.success(
                payload,
                preview_text=f"Deal status: {deal.name}",
            )
        return ToolResult.error(
            "Unsupported deal action.", code=ErrorCode.VALIDATION,
        )


__all__ = ["DealStateTool"]
