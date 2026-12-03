"""Governed valuation analysis for the active CRE Deal."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.auth.middleware import AuthContext
from cyrenza.cre.professional_work import ensure_deal_production_work
from cyrenza.cre.valuation import ValuationInputError, execute_governed_valuation
from cyrenza.models import DealRow, DealValuationRunRow
from cyrenza.security.derived_access import require_analysis_evidence_access
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class DealValuationTool(BaseTool):
    @property
    def name(self) -> str:
        return "deal_valuation"

    @property
    def description(self) -> str:
        return (
            "Run deterministic direct-capitalization, DCF and comparable valuation "
            "methods from admitted Deal facts, explicit assumptions and market "
            "evidence retrieved in this execution. The result remains pending "
            "professional review; the Assistant cannot approve a valuation."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string", "enum": ["input_schema", "list", "get", "run"],
                },
                "valuation_run_id": {"type": "string"},
                "valuation_date": {"type": "string", "format": "date"},
                "currency": {"type": "string"},
                "methods": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": [
                            "direct_capitalization", "discounted_cash_flow", "comparables",
                        ],
                    },
                },
                "direct_capitalization": {
                    "type": "object", "additionalProperties": True,
                },
                "discounted_cash_flow": {
                    "type": "object", "additionalProperties": True,
                },
                "comparables": {"type": "object", "additionalProperties": True},
                "method_weights": {"type": "object"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        if str(args.get("action") or "") in {"input_schema", "list", "get"}:
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "run_analysis")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        auth = AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role)
        deal = await _deal(ctx)
        if deal is None:
            return ToolResult.error("An active Deal is required.", code=ErrorCode.VALIDATION)
        action = str(args.get("action") or "")
        if action == "input_schema":
            return ToolResult.success({
                "rates": "Decimal fractions: 0.075 means 7.5%.",
                "direct_capitalization": {
                    "required": ["noi_field_id", "cap_rate", "cap_rate_basis"],
                    "optional": ["market_reference_ids"],
                },
                "discounted_cash_flow": {
                    "required": [
                        "cash_flow_field_ids", "terminal_noi_field_id",
                        "discount_rate", "terminal_cap_rate",
                    ],
                    "optional": [
                        "sale_cost_rate", "assumption_basis", "market_reference_ids",
                    ],
                },
                "comparables": {
                    "required": ["observations"],
                    "observation": [
                        "market_reference_id", "indicated_value", "weight",
                        "adjustment_basis",
                    ],
                    "minimum_observations": 2,
                },
                "admission": (
                    "Every field ID must be current, system-validated or "
                    "human-approved, and source-linked."
                ),
            })
        if action == "list":
            limit = min(max(int(args.get("limit") or 25), 1), 100)
            rows = list((await ctx.db.scalars(select(DealValuationRunRow).where(
                DealValuationRunRow.deal_id == deal.id,
                DealValuationRunRow.tenant_id == ctx.tenant_id,
            ).order_by(DealValuationRunRow.created_at.desc()).limit(limit))).all())
            visible = []
            for candidate in rows:
                try:
                    await require_analysis_evidence_access(run=candidate, auth=auth, session=ctx.db)
                except HTTPException as exc:
                    if exc.status_code not in {403, 404}:
                        raise
                else:
                    visible.append(_run(candidate))
            return ToolResult.success({
                "count": len(visible), "runs": visible,
            })
        if action == "get":
            row = await ctx.db.scalar(select(DealValuationRunRow).where(
                DealValuationRunRow.id == str(args.get("valuation_run_id") or ""),
                DealValuationRunRow.deal_id == deal.id,
                DealValuationRunRow.tenant_id == ctx.tenant_id,
            ))
            if row is None:
                return ToolResult.error("Valuation run not found.", code=ErrorCode.NOT_FOUND)
            await require_analysis_evidence_access(run=row, auth=auth, session=ctx.db)
            return ToolResult.success({"run": _run(row)})
        if action == "run":
            try:
                work = await ensure_deal_production_work(
                    ctx.db,
                    deal=deal,
                    user_id=ctx.user_id,
                    professional_work_id=ctx.professional_work_id,
                    assignment_type="valuation_analysis",
                    title=f"{deal.name} valuation",
                    purpose="Establish the evidence-backed valuation for this Deal.",
                    expected_outputs=["valuation analysis"],
                )
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            try:
                valuation_date = date.fromisoformat(str(args.get("valuation_date") or ""))
            except ValueError:
                return ToolResult.error(
                    "valuation_date is required.", code=ErrorCode.VALIDATION,
                )
            requested: dict[str, Any] = {
                key: args[key]
                for key in (
                    "methods", "direct_capitalization", "discounted_cash_flow",
                    "comparables", "method_weights",
                )
                if key in args
            }
            try:
                execution = await execute_governed_valuation(
                    ctx.db,
                    deal=deal,
                    work=work,
                    user_id=ctx.user_id,
                    valuation_date=valuation_date,
                    currency=str(args.get("currency") or deal.currency or ""),
                    requested=requested,
                    available_market_evidence=_market_evidence(ctx),
                )
            except ValuationInputError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {"run": _run(execution.run)},
                preview_text="Governed valuation completed for professional review",
            )
        if action == "review":
            return ToolResult.error(
                "Valuation approval is reserved to an authenticated professional action.",
                code=ErrorCode.PERMISSION,
            )
        return ToolResult.error(
            "Unsupported valuation action.", code=ErrorCode.VALIDATION,
        )


async def _deal(ctx):
    if not ctx.deal_id:
        return None
    return await ctx.db.scalar(select(DealRow).where(
        DealRow.id == ctx.deal_id,
        DealRow.tenant_id == ctx.tenant_id,
        DealRow.workspace_id == ctx.workspace_id,
    ))


def _market_evidence(ctx: ToolContext) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in ctx.tool_results_this_turn.get("market_data", []):
        if not isinstance(row, dict):
            continue
        if row.get("provider") == "costar":
            reference_id = f"costar:{row.get('resource_id')}:{row.get('qualifier')}"
        elif row.get("url_hash"):
            reference_id = f"web:{row['url_hash']}"
        else:
            continue
        result[reference_id] = {"reference_id": reference_id, **row}
    return result


def _run(row: DealValuationRunRow) -> dict[str, Any]:
    return {
        "valuation_run_id": row.id,
        "deal_id": row.deal_id,
        "status": row.status,
        "review_status": row.review_status,
        "valuation_date": row.valuation_date,
        "currency": row.currency,
        "methods": row.methods or [],
        "source_snapshot": row.source_snapshot or {},
        "assumptions": row.assumptions or {},
        "market_evidence": row.market_evidence or [],
        "method_results": row.method_results or [],
        "conclusion": row.conclusion or {},
        "warnings": row.warnings or [],
        "input_hash": row.input_hash,
    }


__all__ = ["DealValuationTool"]
