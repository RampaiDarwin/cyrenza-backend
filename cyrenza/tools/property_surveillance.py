"""Persistent Property performance and surveillance for the Assistant."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from cyrenza.cre.property_performance import (
    PropertyPerformanceConflictError,
    approve_performance_period,
    create_lifecycle_deal,
    create_surveillance_review,
    evaluate_property_covenants,
)
from cyrenza.models import (
    DealRow,
    DealUnderwritingRunRow,
    PropertyCovenantDefinitionRow,
    PropertyCovenantResultRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    PropertySurveillanceReviewRow,
)
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class PropertySurveillanceTool(BaseTool):
    """Follow the enduring Property without rewriting its original Deal."""

    @property
    def name(self) -> str:
        return "property_surveillance"

    @property
    def description(self) -> str:
        return (
            "Record and approve actual Property performance, manage deterministic "
            "debt covenants, compare actuals with approved underwriting and business "
            "plan, and open a linked asset-review, refinance, or workout Deal when a "
            "material surveillance exception requires it."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "status", "record_period", "approve_period", "add_covenant",
                        "test_covenants", "run_surveillance", "open_lifecycle_deal",
                    ],
                },
                "period_id": {"type": "string"},
                "period_start": {"type": "string"},
                "period_end": {"type": "string"},
                "period_type": {"type": "string"},
                "actual_metrics": {"type": "object"},
                "budget_metrics": {"type": "object"},
                "business_plan_metrics": {"type": "object"},
                "operating_statement": {"type": "object"},
                "rent_roll_summary": {"type": "object"},
                "debt_snapshot": {"type": "object"},
                "valuation_snapshot": {"type": "object"},
                "capex_snapshot": {"type": "object"},
                "source_links": {"type": "object"},
                "covenant": {"type": "object"},
                "baseline_underwriting_run_id": {"type": "string"},
                "materiality_thresholds": {"type": "object"},
                "surveillance_review_id": {"type": "string"},
                "lifecycle_deal_type": {
                    "type": "string", "enum": ["asset_review", "refinance", "workout"],
                },
                "reason": {"type": "string"},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        action = str(args.get("action") or "")
        if action == "status":
            return ToolAuthorizationRequirement("viewer", "read")
        if action == "approve_period":
            return ToolAuthorizationRequirement("admin", "approve_property_performance")
        return ToolAuthorizationRequirement("editor", "record_property_performance")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        deal, prop = await _active_property(ctx)
        if deal is None or prop is None:
            return ToolResult.error(
                "The active Deal is not linked to a Property.", code=ErrorCode.VALIDATION,
            )
        action = str(args.get("action") or "")
        if action == "status":
            periods = list((await ctx.db.scalars(select(PropertyPerformancePeriodRow).where(
                PropertyPerformancePeriodRow.property_id == prop.id,
            ).order_by(PropertyPerformancePeriodRow.period_end.desc()).limit(24))).all())
            reviews = list((await ctx.db.scalars(select(PropertySurveillanceReviewRow).where(
                PropertySurveillanceReviewRow.property_id == prop.id,
            ).order_by(PropertySurveillanceReviewRow.created_at.desc()).limit(24))).all())
            return ToolResult.success({
                "property": {"property_id": prop.id, "name": prop.name},
                "performance_periods": [_period(row) for row in periods],
                "surveillance_reviews": [_surveillance(row) for row in reviews],
            })
        if action == "record_period":
            try:
                recorded_period = PropertyPerformancePeriodRow(
                    tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                    property_id=prop.id, period_start=_date(args.get("period_start")),
                    period_end=_date(args.get("period_end")),
                    period_type=str(args.get("period_type") or "monthly"), status="draft",
                    actual_metrics=dict(args.get("actual_metrics") or {}),
                    budget_metrics=dict(args.get("budget_metrics") or {}),
                    business_plan_metrics=dict(args.get("business_plan_metrics") or {}),
                    operating_statement=dict(args.get("operating_statement") or {}),
                    rent_roll_summary=dict(args.get("rent_roll_summary") or {}),
                    debt_snapshot=dict(args.get("debt_snapshot") or {}),
                    valuation_snapshot=dict(args.get("valuation_snapshot") or {}),
                    capex_snapshot=dict(args.get("capex_snapshot") or {}),
                    source_links=dict(args.get("source_links") or {}),
                    created_by_user_id=ctx.user_id,
                )
                if recorded_period.period_end < recorded_period.period_start:
                    raise ValueError("period_end cannot precede period_start")
                ctx.db.add(recorded_period)
                await ctx.db.commit()
                return ToolResult.success(
                    _period(recorded_period),
                    preview_text=f"Recorded {recorded_period.period_type} Property period",
                )
            except IntegrityError:
                await ctx.db.rollback()
                return ToolResult.error(
                    "That Property reporting period already exists.",
                    code=ErrorCode.VALIDATION,
                )
            except ValueError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

        period = await _period_row(ctx, prop, args.get("period_id"))
        if action in {"approve_period", "test_covenants", "run_surveillance"} and period is None:
            return ToolResult.error("Property performance period not found.", code=ErrorCode.NOT_FOUND)
        try:
            if action == "approve_period":
                await approve_performance_period(ctx.db, period=period, user_id=ctx.user_id)
                await ctx.db.commit()
                return ToolResult.success(_period(period), preview_text="Property period approved")
            if action == "add_covenant":
                payload = dict(args.get("covenant") or {})
                covenant = PropertyCovenantDefinitionRow(
                    tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                    property_id=prop.id, name=str(payload["name"]),
                    covenant_type=str(payload["covenant_type"]),
                    metric_path=str(payload["metric_path"]), operator=str(payload["operator"]),
                    threshold=Decimal(str(payload["threshold"])), unit=payload.get("unit"),
                    effective_from=_date(payload["effective_from"]),
                    effective_to=_date(payload.get("effective_to")) if payload.get("effective_to") else None,
                    cure_terms=dict(payload.get("cure_terms") or {}),
                    source_links=dict(payload.get("source_links") or {}),
                    status="active", created_by_user_id=ctx.user_id,
                )
                ctx.db.add(covenant)
                await ctx.db.commit()
                return ToolResult.success({"covenant_id": covenant.id, "name": covenant.name})
            if action == "test_covenants":
                rows = await evaluate_property_covenants(
                    ctx.db, prop=prop, period=period, user_id=ctx.user_id,
                )
                await ctx.db.commit()
                return ToolResult.success({"results": [_covenant_result(row) for row in rows]})
            if action == "run_surveillance":
                run = await ctx.db.get(
                    DealUnderwritingRunRow, str(args.get("baseline_underwriting_run_id") or ""),
                )
                if run is None or run.deal_id != deal.id or run.tenant_id != ctx.tenant_id:
                    return ToolResult.error("Approved baseline analysis not found.", code=ErrorCode.NOT_FOUND)
                surveillance_review = await create_surveillance_review(
                    ctx.db, prop=prop, period=period, baseline_deal=deal,
                    baseline_run=run, user_id=ctx.user_id,
                    materiality_thresholds=dict(args.get("materiality_thresholds") or {}),
                )
                await ctx.db.commit()
                return ToolResult.success(
                    _surveillance(surveillance_review),
                    preview_text="Property surveillance completed",
                )
            if action == "open_lifecycle_deal":
                review = await ctx.db.get(
                    PropertySurveillanceReviewRow, str(args.get("surveillance_review_id") or ""),
                )
                if review is None or review.property_id != prop.id or review.tenant_id != ctx.tenant_id:
                    return ToolResult.error("Surveillance review not found.", code=ErrorCode.NOT_FOUND)
                next_deal = await create_lifecycle_deal(
                    ctx.db, review=review, prop=prop, baseline_deal=deal,
                    user_id=ctx.user_id, deal_type=str(args.get("lifecycle_deal_type") or ""),
                    reason=str(args.get("reason") or "Material surveillance exception"),
                )
                await ctx.db.commit()
                return ToolResult.success({
                    "deal_id": next_deal.id, "deal_type": next_deal.deal_type,
                    "property_id": prop.id, "name": next_deal.name,
                }, preview_text=f"Opened {next_deal.deal_type.replace('_', ' ')} Deal")
        except (ValueError, KeyError, PropertyPerformanceConflictError) as exc:
            await ctx.db.rollback()
            return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        return ToolResult.error("Unsupported Property action.", code=ErrorCode.VALIDATION)


async def _active_property(ctx):
    if not ctx.deal_id:
        return None, None
    deal = await ctx.db.scalar(select(DealRow).where(
        DealRow.id == ctx.deal_id, DealRow.tenant_id == ctx.tenant_id,
        DealRow.workspace_id == ctx.workspace_id,
    ))
    prop = await ctx.db.get(PropertyRow, deal.property_id) if deal and deal.property_id else None
    return deal, prop


async def _period_row(ctx, prop, row_id):
    if not row_id:
        return None
    return await ctx.db.scalar(select(PropertyPerformancePeriodRow).where(
        PropertyPerformancePeriodRow.id == str(row_id),
        PropertyPerformancePeriodRow.property_id == prop.id,
        PropertyPerformancePeriodRow.tenant_id == ctx.tenant_id,
    ))


def _period(row):
    return {
        "period_id": row.id, "period_start": row.period_start,
        "period_end": row.period_end, "period_type": row.period_type,
        "status": row.status, "actual_metrics": row.actual_metrics or {},
        "budget_metrics": row.budget_metrics or {},
        "business_plan_metrics": row.business_plan_metrics or {},
        "source_links": row.source_links or {},
    }


def _covenant_result(row: PropertyCovenantResultRow):
    return {
        "result_id": row.id, "covenant_id": row.covenant_definition_id,
        "status": row.status, "actual_value": row.actual_value,
        "operator": row.operator, "threshold": row.threshold,
        "headroom": row.headroom, "details": row.details or {},
    }


def _surveillance(row):
    return {
        "surveillance_review_id": row.id, "status": row.status,
        "performance_period_id": row.performance_period_id,
        "comparison": row.comparison or {}, "exceptions": row.exceptions or [],
        "requires_reunderwriting": row.requires_reunderwriting,
        "recommended_deal_type": row.recommended_deal_type,
        "production_deliverable_id": row.production_deliverable_id,
        "production_version_id": row.production_version_id,
        "triggered_deal_id": row.triggered_deal_id,
    }


def _date(value):
    if isinstance(value, date):
        return value
    if not value:
        raise ValueError("A date is required")
    return date.fromisoformat(str(value))


__all__ = ["PropertySurveillanceTool"]
