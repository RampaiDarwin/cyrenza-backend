"""One Assistant capability for preparing or inspecting decision material."""

from __future__ import annotations

from typing import Any

from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
from cyrenza.tools.deal_decision import DealDecisionTool


class DecisionMaterialTool(BaseTool):
    """Prepare a recommendation package without exposing decision-package CRUD."""

    _operations = DealDecisionTool()

    @property
    def name(self) -> str:
        return "decision_material"

    @property
    def description(self) -> str:
        return (
            "Prepare or inspect the active Deal's decision material from established "
            "evidence, analysis and Firm Standards. This capability may recommend and "
            "assemble; it cannot approve, decline, accept risk or exercise authority."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "instruction": {"type": "string", "minLength": 1},
                "package_id": {"type": "string"},
                "analysis_result_id": {"type": "string"},
                "recommendation": {
                    "type": "string",
                    "enum": ["approve", "decline", "conditional"],
                },
                "summary": {"type": "string"},
                "investment_thesis": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "key_risks": {"type": "array", "items": {"type": "object"}},
                "conditions": {"type": "array", "items": {"type": "string"}},
                "supporting_file_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "supporting_output_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
            "required": ["instruction"],
            "additionalProperties": False,
        }

    def authorization_requirement(self, args: dict[str, Any]):
        if args.get("package_id"):
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "prepare_decision")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        if args.get("package_id"):
            return await self._operations.safe_execute(
                {"action": "get", "package_id": str(args["package_id"])},
                ctx,
            )
        return await self._operations.safe_execute(
            {
                "action": "prepare",
                **(
                    {"underwriting_run_id": args["analysis_result_id"]}
                    if args.get("analysis_result_id")
                    else {}
                ),
                "recommendation": str(args.get("recommendation") or ""),
                "executive_summary": str(args.get("summary") or args["instruction"]),
                "investment_thesis": list(args.get("investment_thesis") or []),
                "key_risks": list(args.get("key_risks") or []),
                "conditions": list(args.get("conditions") or []),
                "supporting_deal_document_ids": list(args.get("supporting_file_ids") or []),
                "supporting_deliverable_ids": list(args.get("supporting_output_ids") or []),
            },
            ctx,
        )


__all__ = ["DecisionMaterialTool"]
