"""Persistent Property performance and surveillance for the Assistant."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from cyrenza.cre.property_performance import (
    PropertyPerformanceConflictError,
    create_surveillance_review,
    evaluate_property_covenants,
)
from cyrenza.cre.surveillance_evidence import (
    SurveillanceEvidenceError,
    build_surveillance_metrics,
)
from cyrenza.models import (
    DealRow,
    DealUnderwritingRunRow,
    ProfessionalWorkRow,
    ProfessionalWorkSubjectRow,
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
            "Record evidence-bound actual Property performance, test active "
            "deterministic covenants, and compare an approved period with approved "
            "underwriting and plan baselines. Cyrenza cannot approve a period, "
            "activate a covenant, or open a new lifecycle Deal."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "status", "record_period", "test_covenants", "run_surveillance",
                    ],
                },
                "period_id": {"type": "string"},
                "period_start": {"type": "string"},
                "period_end": {"type": "string"},
                "period_type": {"type": "string"},
                "metric_bindings": {
                    "type": "object",
                    "description": (
                        "Map section.metric_path to a current admitted Professional Work fact ID."
                    ),
                    "additionalProperties": {"type": "string"},
                },
                "baseline_underwriting_run_id": {"type": "string"},
                "materiality_thresholds": {"type": "object"},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        action = str(args.get("action") or "")
        if action == "status":
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "record_property_performance")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        deal, prop, work = await _active_property_context(ctx, args)
        if prop is None:
            return ToolResult.error(
                "The active Professional Work or Deal is not linked to one Property.",
                code=ErrorCode.VALIDATION,
            )
        action = str(args.get("action") or "")
        if action in {"approve_period", "add_covenant", "open_lifecycle_deal"}:
            return ToolResult.error(
                "That Property-governance action is reserved to an authenticated user action.",
                code=ErrorCode.PERMISSION,
            )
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
                if work is None or work.status not in {"scoped", "in_progress", "returned"}:
                    raise ValueError(
                        "Source-connected Property facts are required before recording surveillance"
                    )
                metric_payload, source_links = await build_surveillance_metrics(
                    ctx.db,
                    tenant_id=ctx.tenant_id,
                    professional_work_id=work.id,
                    property_id=prop.id,
                    metric_bindings=dict(args.get("metric_bindings") or {}),
                )
                recorded_period = PropertyPerformancePeriodRow(
                    tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                    property_id=prop.id, professional_work_id=work.id,
                    period_start=_date(args.get("period_start")),
                    period_end=_date(args.get("period_end")),
                    period_type=str(args.get("period_type") or "monthly"), status="draft",
                    actual_metrics=metric_payload["actual_metrics"],
                    budget_metrics=metric_payload["budget_metrics"],
                    business_plan_metrics=metric_payload["business_plan_metrics"],
                    operating_statement=metric_payload["operating_statement"],
                    rent_roll_summary=metric_payload["rent_roll_summary"],
                    debt_snapshot=metric_payload["debt_snapshot"],
                    valuation_snapshot=metric_payload["valuation_snapshot"],
                    capex_snapshot=metric_payload["capex_snapshot"],
                    source_links=source_links,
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
            except (ValueError, SurveillanceEvidenceError) as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

        period = await _period_row(ctx, prop, args.get("period_id"))
        if action in {"approve_period", "test_covenants", "run_surveillance"} and period is None:
            return ToolResult.error("Property performance period not found.", code=ErrorCode.NOT_FOUND)
        try:
            if action == "test_covenants":
                rows = await evaluate_property_covenants(
                    ctx.db, prop=prop, period=period, user_id=ctx.user_id,
                )
                await ctx.db.commit()
                return ToolResult.success({"results": [_covenant_result(row) for row in rows]})
            if action == "run_surveillance":
                if deal is None:
                    return ToolResult.error(
                        "An approved Deal underwriting baseline is required for surveillance comparison.",
                        code=ErrorCode.VALIDATION,
                    )
                run = await ctx.db.get(
                    DealUnderwritingRunRow, str(args.get("baseline_underwriting_run_id") or ""),
                )
                if run is None or run.deal_id != deal.id or run.tenant_id != ctx.tenant_id:
                    return ToolResult.error("Approved baseline analysis not found.", code=ErrorCode.NOT_FOUND)
                if run.status != "completed" or run.review_status != "approved":
                    return ToolResult.error(
                        "Surveillance requires an approved completed baseline analysis.",
                        code=ErrorCode.VALIDATION,
                    )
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
        except (ValueError, KeyError, PropertyPerformanceConflictError) as exc:
            await ctx.db.rollback()
            return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        return ToolResult.error("Unsupported Property action.", code=ErrorCode.VALIDATION)


async def _active_property_context(ctx, args):
    work_id = str(ctx.professional_work_id or "")
    work = await ctx.db.scalar(select(ProfessionalWorkRow).where(
        ProfessionalWorkRow.id == work_id,
        ProfessionalWorkRow.tenant_id == ctx.tenant_id,
        ProfessionalWorkRow.workspace_id == ctx.workspace_id,
    )) if work_id else None
    deal_id = work.deal_context_id if work else ctx.deal_id
    deal = await ctx.db.scalar(select(DealRow).where(
        DealRow.id == deal_id,
        DealRow.tenant_id == ctx.tenant_id,
        DealRow.workspace_id == ctx.workspace_id,
    )) if deal_id else None
    property_ids: list[str] = []
    if work is not None:
        property_ids = list((await ctx.db.scalars(select(
            ProfessionalWorkSubjectRow.property_id,
        ).where(
            ProfessionalWorkSubjectRow.professional_work_id == work.id,
            ProfessionalWorkSubjectRow.subject_type == "property",
            ProfessionalWorkSubjectRow.property_id.is_not(None),
        ).order_by(ProfessionalWorkSubjectRow.position))).all())
    if not property_ids and deal and deal.property_id:
        property_ids = [deal.property_id]
    if len(property_ids) != 1:
        return deal, None, work
    prop = await ctx.db.scalar(select(PropertyRow).where(
        PropertyRow.id == property_ids[0],
        PropertyRow.tenant_id == ctx.tenant_id,
        PropertyRow.workspace_id == ctx.workspace_id,
    ))
    return deal, prop, work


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
        "status": row.status,
        "actual_metrics": row.actual_metrics or {},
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
