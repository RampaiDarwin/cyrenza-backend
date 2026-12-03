"""One Assistant capability for deterministic CRE economics and valuation."""

from __future__ import annotations

from typing import Any

from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
from cyrenza.tools.deal_analysis import DealAnalysisTool
from cyrenza.tools.deal_valuation import DealValuationTool


class TransactionAnalysisTool(BaseTool):
    """Establish transaction economics without exposing analysis run CRUD."""

    _economics = DealAnalysisTool()
    _valuation = DealValuationTool()

    @property
    def name(self) -> str:
        return "transaction_analysis"

    @property
    def description(self) -> str:
        return (
            "Perform deterministic CRE transaction economics or valuation for the "
            "active Deal. Provide the professional instruction and supplied assumptions; "
            "the capability selects and validates the governing CRE method. It returns "
            "missing required inputs rather than inventing them."
            " This capability requires an active Deal. Independent document comparisons "
            "and their calculated economics belong in Tabular; do not create a Deal "
            "merely to perform those calculations."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "instruction": {"type": "string", "minLength": 1},
                "kind": {
                    "type": "string",
                    "enum": ["economics", "valuation"],
                },
                "inputs": {
                    "type": "object",
                    "description": "Explicit professional assumptions and admitted input references.",
                    "additionalProperties": True,
                },
                "result_id": {
                    "type": "string",
                    "description": "An existing result when the instruction asks to inspect it.",
                },
                "valuation_date": {"type": "string", "format": "date"},
                "currency": {"type": "string"},
            },
            "required": ["instruction", "kind"],
            "additionalProperties": False,
        }

    def authorization_requirement(self, args: dict[str, Any]):
        if args.get("result_id") or not args.get("inputs"):
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "run_analysis")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        kind = str(args["kind"])
        result_id = str(args.get("result_id") or "").strip()
        inputs = dict(args.get("inputs") or {})
        if kind == "economics":
            if result_id:
                return await self._economics.safe_execute(
                    {"action": "get_run", "run_id": result_id},
                    ctx,
                )
            if not inputs:
                return await self._economics.safe_execute(
                    {"action": "input_schema"},
                    ctx,
                )
            return await self._economics.safe_execute(
                {"action": "run", "inputs": inputs},
                ctx,
            )

        if result_id:
            return await self._valuation.safe_execute(
                {"action": "get", "valuation_run_id": result_id},
                ctx,
            )
        if not inputs:
            return await self._valuation.safe_execute(
                {"action": "input_schema"},
                ctx,
            )
        valuation_args: dict[str, Any] = {
            "action": "run",
            "valuation_date": args.get("valuation_date"),
            "currency": args.get("currency"),
        }
        valuation_args.update(inputs)
        return await self._valuation.safe_execute(valuation_args, ctx)


__all__ = ["TransactionAnalysisTool"]
