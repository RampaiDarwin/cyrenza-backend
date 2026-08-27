"""Structured Firm Intelligence for Assistant use."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import or_, select

from cyrenza.app_utils import list_firm_workspace_ids
from cyrenza.cre.firm_policy import (
    FirmPolicyConflictError,
    evaluate_active_policies,
    request_policy_exception,
)
from cyrenza.cre.precedents import rank_comparable_precedents
from cyrenza.models import (
    DealDecisionPackageRow,
    DealInvestmentDecisionRow,
    DealPolicyEvaluationRow,
    DealPolicyExceptionRow,
    DealProfessionalWorkRow,
    DealRow,
    DealUnderwritingPrecedentRow,
    DealUnderwritingRunRow,
    FirmIntelligenceRecordRow,
    FirmPolicyRuleRow,
    FirmPolicySetRow,
    FirmPolicyVersionRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    PropertySurveillanceReviewRow,
)
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

LEGACY_FAMILIES = {
    "firm_playbook": {"assumption", "benchmark", "criteria"},
    "precedents": {"decision", "risk", "relationship"},
    "outcomes": {"outcome"},
}

CANONICAL_FAMILIES = {
    "standards": "standards",
    "firm_playbook": "standards",
    "precedent": "precedent",
    "precedents": "precedent",
    "performance": "performance",
    "outcomes": "performance",
}

_FIRM_QUALIFIER_BAD = re.compile(r"[^A-Za-z0-9_\- ]+")


class FirmIntelligenceTool(BaseTool):
    """Use structured firm judgment, outcomes, and executable CRE policy."""

    @property
    def name(self) -> str:
        return "firm_intelligence"

    @property
    def description(self) -> str:
        return (
            "Search the firm's governed Standards, final Deal Precedent, approved "
            "Performance Learning, and prior deliverables across the firm, or rank "
            "comparable precedent for the active Deal. Also inspect and "
            "deterministically apply the active Deal's versioned Firm Standards or "
            "request an exception for reserved human authority. Use this "
            "when firm judgment matters or before claiming no prior firm work exists."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "search", "get", "comparables", "list_policy_sets",
                        "get_policy_version", "evaluate_policy",
                        "request_policy_exception",
                    ],
                },
                "record_id": {"type": "string"},
                "family": {
                    "type": "string",
                    "enum": [
                        "standards", "precedent", "performance",
                        "firm_playbook", "precedents", "outcomes",
                    ],
                },
                "record_kind": {
                    "type": "string",
                    "enum": ["standard", "precedent", "performance", "record"],
                },
                "record_types": {"type": "array", "items": {"type": "string"}},
                "query": {"type": "string"},
                "asset_class": {"type": "string"},
                "deal_type": {"type": "string"},
                "market": {"type": "string"},
                "decision": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                "policy_version_id": {"type": "string"},
                "underwriting_run_id": {"type": "string"},
                "decision_package_id": {"type": "string"},
                "deliverable_version_id": {"type": "string"},
                "policy_evaluation_id": {"type": "string"},
                "policy_rule_id": {"type": "string"},
                "rationale": {"type": "string"},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        action = str(args.get("action") or "")
        if action in {"evaluate_policy", "request_policy_exception"}:
            return ToolAuthorizationRequirement("editor", "review")
        return ToolAuthorizationRequirement("viewer", "read")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        workspace_ids = await _visible_workspaces(ctx)
        action = str(args.get("action") or "")
        if action == "decide_policy_exception":
            return ToolResult.error(
                "Firm Policy exception decisions are reserved to authenticated firm authority.",
                code=ErrorCode.PERMISSION,
            )
        if action in {
            "list_policy_sets", "get_policy_version", "evaluate_policy",
            "request_policy_exception",
        }:
            return await _policy_action(action, args, ctx)
        if action == "get":
            record = await _get_canonical_firm_intelligence(
                ctx,
                record_id=str(args.get("record_id") or ""),
                record_kind=str(args.get("record_kind") or ""),
                workspace_ids=workspace_ids,
            )
            if record is None:
                return ToolResult.error(
                    "Firm Intelligence record not found.",
                    code=ErrorCode.NOT_FOUND,
                )
            return ToolResult.success({"record": record})
        if action == "comparables":
            if not ctx.deal_id:
                return ToolResult.error("An active Deal is required.", code=ErrorCode.VALIDATION)
            deal = await ctx.db.scalar(select(DealRow).where(
                DealRow.id == ctx.deal_id, DealRow.tenant_id == ctx.tenant_id,
                DealRow.workspace_id.in_(workspace_ids or ["-"]),
            ))
            if deal is None:
                return ToolResult.error("Active Deal not found.", code=ErrorCode.NOT_FOUND)
            prop = await ctx.db.get(PropertyRow, deal.property_id) if deal.property_id else None
            candidates = list((await ctx.db.scalars(
                select(DealUnderwritingPrecedentRow).where(
                    DealUnderwritingPrecedentRow.tenant_id == ctx.tenant_id,
                    DealUnderwritingPrecedentRow.workspace_id.in_(workspace_ids or ["-"]),
                    DealUnderwritingPrecedentRow.deal_id != deal.id,
                ).order_by(DealUnderwritingPrecedentRow.decided_at.desc()).limit(500)
            )).all())
            ranked = rank_comparable_precedents(
                deal=deal, property_row=prop, precedents=candidates,
            )[:min(int(args.get("limit") or 10), 50)]
            return ToolResult.success({
                "deal_id": deal.id,
                "precedents": [_precedent(row, score, reasons) for row, score, reasons in ranked],
            }, preview_text=f"{len(ranked)} comparable firm precedents",
                presentation=_precedent_presentation(
                    [_precedent(row, score, reasons) for row, score, reasons in ranked],
                    title=f"Comparable precedent for {deal.name}",
                ))
        if action == "search":
            search_text = str(args.get("query") or "").strip()
            limit = min(int(args.get("limit") or 25), 100)
            canonical_records = await _search_canonical_firm_intelligence(
                ctx,
                args=args,
                workspace_ids=workspace_ids,
                limit=limit,
            )
            legacy_rows = await _search_legacy_firm_intelligence(
                ctx,
                args=args,
                workspace_ids=workspace_ids,
                limit=limit,
            )
            legacy_records = [_record(row) for row in legacy_rows]
            prior_artifacts: list[dict[str, Any]] = []
            if search_text:
                try:
                    prior_artifacts = await _search_prior_artifacts(
                        ctx,
                        query=search_text,
                        limit=min(int(args.get("limit") or 25), 20),
                    )
                # rationale: prior-deliverable verification depends on embeddings and vector storage; any provider failure makes a categorical Firm Intelligence denial unsafe
                except Exception as exc:
                    return ToolResult.error(
                        "Firm Intelligence verification is inconclusive because "
                        f"prior deliverable retrieval failed: {exc}",
                        code=ErrorCode.PROVIDER,
                    )
            records = [*canonical_records, *legacy_records][:limit]
            return ToolResult.success({
                "count": len(records),
                "records": records,
                "canonical_count": len(canonical_records),
                "legacy_record_count": len(legacy_records),
                "prior_artifact_count": len(prior_artifacts),
                "prior_artifacts": prior_artifacts,
                "verification_query": search_text or None,
                "verification_complete": bool(search_text),
            }, preview_text=(
                f"{len(records)} Firm Intelligence records · "
                f"{len(prior_artifacts)} prior deliverables"
            ), presentation=_firm_record_presentation(
                records,
                title=(
                    f"Firm Intelligence for “{search_text}”"
                    if search_text else "Firm Intelligence"
                ),
            ))
        return ToolResult.error("Unsupported Firm Intelligence action.", code=ErrorCode.VALIDATION)


async def _search_canonical_firm_intelligence(
    ctx: ToolContext,
    *,
    args: dict[str, Any],
    workspace_ids: list[str],
    limit: int,
) -> list[dict[str, Any]]:
    """Search the three governed Firm Intelligence record families.

    These rows are the same authoritative units used by the Firm Intelligence
    product: published policy versions, final human Deal decisions, and
    approved property-performance periods. Generic knowledge records remain a
    compatibility corpus; they are not allowed to replace these units.
    """
    if not workspace_ids:
        return []
    requested = str(args.get("family") or "")
    requested_family = CANONICAL_FAMILIES.get(requested)
    families = (
        {requested_family}
        if requested_family
        else {"standards", "precedent", "performance"}
    )
    search_text = str(args.get("query") or "").strip()
    market = str(args.get("market") or "").strip()
    asset_class = str(args.get("asset_class") or "").strip()
    deal_type = str(args.get("deal_type") or "").strip()
    decision = str(args.get("decision") or "").strip()
    records: list[dict[str, Any]] = []

    if "standards" in families:
        standard_statement = (
            select(FirmPolicyVersionRow, FirmPolicySetRow)
            .join(
                FirmPolicySetRow,
                FirmPolicySetRow.id == FirmPolicyVersionRow.policy_set_id,
            )
            .where(
                FirmPolicyVersionRow.tenant_id == ctx.tenant_id,
                FirmPolicyVersionRow.workspace_id.in_(workspace_ids),
                FirmPolicyVersionRow.status == "active",
            )
        )
        if search_text:
            like = f"%{search_text}%"
            standard_statement = standard_statement.where(or_(
                FirmPolicySetRow.name.ilike(like),
                FirmPolicySetRow.description.ilike(like),
                FirmPolicyVersionRow.change_summary.ilike(like),
            ))
        standard_rows = list((await ctx.db.execute(
            standard_statement.order_by(
                FirmPolicyVersionRow.effective_from.desc().nullslast(),
                FirmPolicySetRow.name,
            ).limit(limit),
        )).all())
        for version, policy_set in standard_rows:
            scope = version.scope or {}
            if deal_type and scope.get("deal_types") and deal_type not in scope["deal_types"]:
                continue
            if asset_class and scope.get("asset_classes") and asset_class not in scope["asset_classes"]:
                continue
            records.append(_canonical_standard(version, policy_set))

    if "precedent" in families:
        precedent_statement = (
            select(DealInvestmentDecisionRow, DealRow, PropertyRow)
            .join(DealRow, DealRow.id == DealInvestmentDecisionRow.deal_id)
            .outerjoin(PropertyRow, PropertyRow.id == DealRow.property_id)
            .where(
                DealInvestmentDecisionRow.tenant_id == ctx.tenant_id,
                DealInvestmentDecisionRow.workspace_id.in_(workspace_ids),
            )
        )
        if search_text:
            like = f"%{search_text}%"
            precedent_statement = precedent_statement.where(or_(
                DealRow.name.ilike(like),
                DealRow.subject_label.ilike(like),
                PropertyRow.name.ilike(like),
            ))
        if deal_type:
            precedent_statement = precedent_statement.where(
                DealRow.deal_type == deal_type,
            )
        if asset_class:
            precedent_statement = precedent_statement.where(
                PropertyRow.asset_class == asset_class,
            )
        if decision:
            precedent_statement = precedent_statement.where(
                DealInvestmentDecisionRow.decision == decision,
            )
        if market:
            like = f"%{market}%"
            precedent_statement = precedent_statement.where(or_(
                PropertyRow.name.ilike(like),
                PropertyRow.city.ilike(like),
                PropertyRow.region.ilike(like),
                PropertyRow.country_code.ilike(like),
            ))
        precedent_rows = list((await ctx.db.execute(
            precedent_statement.order_by(
                DealInvestmentDecisionRow.decided_at.desc(),
            ).limit(limit),
        )).all())
        records.extend(
            _canonical_precedent(decision_row, deal, property_row)
            for decision_row, deal, property_row in precedent_rows
        )

    if "performance" in families:
        performance_statement = (
            select(
                PropertyPerformancePeriodRow,
                PropertyRow,
                DealProfessionalWorkRow,
                DealRow,
            )
            .join(
                PropertyRow,
                PropertyRow.id == PropertyPerformancePeriodRow.property_id,
            )
            .join(
                DealProfessionalWorkRow,
                DealProfessionalWorkRow.id
                == PropertyPerformancePeriodRow.professional_work_id,
            )
            .join(DealRow, DealRow.id == DealProfessionalWorkRow.deal_id)
            .where(
                PropertyPerformancePeriodRow.tenant_id == ctx.tenant_id,
                PropertyPerformancePeriodRow.workspace_id.in_(workspace_ids),
                PropertyPerformancePeriodRow.status == "approved",
            )
        )
        if search_text:
            like = f"%{search_text}%"
            performance_statement = performance_statement.where(or_(
                PropertyRow.name.ilike(like),
                DealRow.name.ilike(like),
            ))
        if deal_type:
            performance_statement = performance_statement.where(
                DealRow.deal_type == deal_type,
            )
        if asset_class:
            performance_statement = performance_statement.where(
                PropertyRow.asset_class == asset_class,
            )
        if market:
            like = f"%{market}%"
            performance_statement = performance_statement.where(or_(
                PropertyRow.name.ilike(like),
                PropertyRow.city.ilike(like),
                PropertyRow.region.ilike(like),
                PropertyRow.country_code.ilike(like),
            ))
        performance_rows = list((await ctx.db.execute(
            performance_statement.order_by(
                PropertyPerformancePeriodRow.period_end.desc(),
            ).limit(limit),
        )).all())
        period_ids = [row[0].id for row in performance_rows]
        reviews = list((await ctx.db.scalars(
            select(PropertySurveillanceReviewRow).where(
                PropertySurveillanceReviewRow.performance_period_id.in_(period_ids),
            ).order_by(PropertySurveillanceReviewRow.created_at.desc()),
        )).all()) if period_ids else []
        review_by_period: dict[str, PropertySurveillanceReviewRow] = {}
        for review in reviews:
            review_by_period.setdefault(review.performance_period_id, review)
        records.extend(
            _canonical_performance(
                period,
                property_row,
                work,
                deal,
                review_by_period.get(period.id),
            )
            for period, property_row, work, deal in performance_rows
        )

    records.sort(
        key=lambda value: str(value.get("effective_at") or ""),
        reverse=True,
    )
    return records[:limit]


async def _search_legacy_firm_intelligence(
    ctx: ToolContext,
    *,
    args: dict[str, Any],
    workspace_ids: list[str],
    limit: int,
) -> list[FirmIntelligenceRecordRow]:
    if not workspace_ids:
        return []
    query = select(FirmIntelligenceRecordRow).where(
        FirmIntelligenceRecordRow.tenant_id == ctx.tenant_id,
        FirmIntelligenceRecordRow.workspace_id.in_(workspace_ids),
    )
    family = str(args.get("family") or "")
    canonical_family = CANONICAL_FAMILIES.get(family)
    legacy_family = (
        family
        if family in LEGACY_FAMILIES
        else {
            "standards": "firm_playbook",
            "precedent": "precedents",
            "performance": "outcomes",
        }.get(canonical_family or "")
    )
    selected = set(str(item) for item in args.get("record_types") or [])
    if legacy_family:
        family_types = LEGACY_FAMILIES[legacy_family]
        selected = selected.intersection(family_types) if selected else set(family_types)
    if selected:
        query = query.where(FirmIntelligenceRecordRow.record_type.in_(selected))
    if args.get("asset_class"):
        query = query.where(FirmIntelligenceRecordRow.asset_class == args["asset_class"])
    if args.get("deal_type"):
        query = query.where(FirmIntelligenceRecordRow.deal_type == args["deal_type"])
    if args.get("decision"):
        query = query.where(
            FirmIntelligenceRecordRow.content["decision"].as_string()
            == args["decision"],
        )
    market = str(args.get("market") or "").strip()
    if market:
        like = f"%{market}%"
        query = query.where(or_(
            FirmIntelligenceRecordRow.city.ilike(like),
            FirmIntelligenceRecordRow.region.ilike(like),
            FirmIntelligenceRecordRow.country_code.ilike(like),
        ))
    search_text = str(args.get("query") or "").strip()
    if search_text:
        like = f"%{search_text}%"
        query = query.where(or_(
            FirmIntelligenceRecordRow.title.ilike(like),
            FirmIntelligenceRecordRow.summary.ilike(like),
        ))
    return list((await ctx.db.scalars(
        query.order_by(
            FirmIntelligenceRecordRow.effective_at.desc().nullslast(),
            FirmIntelligenceRecordRow.created_at.desc(),
        ).limit(limit),
    )).all())


async def _get_canonical_firm_intelligence(
    ctx: ToolContext,
    *,
    record_id: str,
    record_kind: str,
    workspace_ids: list[str],
) -> dict[str, Any] | None:
    if not record_id or not workspace_ids:
        return None
    kinds = (
        [record_kind]
        if record_kind
        else ["standard", "precedent", "performance", "record"]
    )
    if "standard" in kinds:
        standard_result = (await ctx.db.execute(
            select(FirmPolicyVersionRow, FirmPolicySetRow)
            .join(
                FirmPolicySetRow,
                FirmPolicySetRow.id == FirmPolicyVersionRow.policy_set_id,
            )
            .where(
                FirmPolicyVersionRow.id == record_id,
                FirmPolicyVersionRow.tenant_id == ctx.tenant_id,
                FirmPolicyVersionRow.workspace_id.in_(workspace_ids),
                FirmPolicyVersionRow.status.in_({"active", "retired"}),
            ),
        )).one_or_none()
        if standard_result:
            return _canonical_standard(*standard_result)
    if "precedent" in kinds:
        precedent_result = (await ctx.db.execute(
            select(DealInvestmentDecisionRow, DealRow, PropertyRow)
            .join(DealRow, DealRow.id == DealInvestmentDecisionRow.deal_id)
            .outerjoin(PropertyRow, PropertyRow.id == DealRow.property_id)
            .where(
                DealInvestmentDecisionRow.id == record_id,
                DealInvestmentDecisionRow.tenant_id == ctx.tenant_id,
                DealInvestmentDecisionRow.workspace_id.in_(workspace_ids),
            ),
        )).one_or_none()
        if precedent_result:
            return _canonical_precedent(*precedent_result)
    if "performance" in kinds:
        performance_result = (await ctx.db.execute(
            select(
                PropertyPerformancePeriodRow,
                PropertyRow,
                DealProfessionalWorkRow,
                DealRow,
            )
            .join(
                PropertyRow,
                PropertyRow.id == PropertyPerformancePeriodRow.property_id,
            )
            .join(
                DealProfessionalWorkRow,
                DealProfessionalWorkRow.id
                == PropertyPerformancePeriodRow.professional_work_id,
            )
            .join(DealRow, DealRow.id == DealProfessionalWorkRow.deal_id)
            .where(
                PropertyPerformancePeriodRow.id == record_id,
                PropertyPerformancePeriodRow.tenant_id == ctx.tenant_id,
                PropertyPerformancePeriodRow.workspace_id.in_(workspace_ids),
                PropertyPerformancePeriodRow.status == "approved",
            ),
        )).one_or_none()
        if performance_result:
            period, property_row, work, deal = performance_result
            review = await ctx.db.scalar(
                select(PropertySurveillanceReviewRow).where(
                    PropertySurveillanceReviewRow.performance_period_id
                    == period.id,
                ).order_by(PropertySurveillanceReviewRow.created_at.desc()).limit(1),
            )
            return _canonical_performance(
                period, property_row, work, deal, review,
            )
    if "record" in kinds:
        record_row = await ctx.db.get(FirmIntelligenceRecordRow, record_id)
        if (
            record_row is not None
            and record_row.tenant_id == ctx.tenant_id
            and record_row.workspace_id in workspace_ids
        ):
            return _record(record_row)
    return None


def _canonical_standard(
    version: FirmPolicyVersionRow,
    policy_set: FirmPolicySetRow,
) -> dict[str, Any]:
    marker = _build_firm_marker(version.id, version.id, policy_set.name)
    return {
        "record_id": version.id,
        "record_kind": "standard",
        "family": "standards",
        "workspace_id": version.workspace_id,
        "title": policy_set.name,
        "summary": policy_set.description or version.change_summary or "Published Firm Standard",
        "status": version.status,
        "version": version.version,
        "scope": version.scope or {},
        "effective_at": version.effective_from,
        "effective_to": version.effective_to,
        "href": f"/firm-intelligence/standards/{version.id}",
        **({"citation_marker": marker} if marker else {}),
    }


def _canonical_precedent(
    decision: DealInvestmentDecisionRow,
    deal: DealRow,
    property_row: PropertyRow | None,
) -> dict[str, Any]:
    marker = _build_firm_marker(decision.id, deal.id, deal.name)
    return {
        "record_id": decision.id,
        "record_kind": "precedent",
        "family": "precedent",
        "workspace_id": decision.workspace_id,
        "deal_id": deal.id,
        "title": deal.name,
        "summary": decision.rationale,
        "deal_type": deal.deal_type,
        "asset_class": property_row.asset_class if property_row else None,
        "market": {
            "city": property_row.city if property_row else None,
            "region": property_row.region if property_row else None,
            "country_code": property_row.country_code if property_row else None,
        },
        "decision": decision.decision,
        "decision_gate_type": decision.decision_gate_type,
        "conditions": decision.conditions or [],
        "decided_by_user_id": decision.decided_by_user_id,
        "effective_at": decision.decided_at,
        "href": f"/firm-intelligence/precedent/{decision.id}",
        **({"citation_marker": marker} if marker else {}),
    }


def _canonical_performance(
    period: PropertyPerformancePeriodRow,
    property_row: PropertyRow,
    work: DealProfessionalWorkRow,
    deal: DealRow,
    review: PropertySurveillanceReviewRow | None,
) -> dict[str, Any]:
    largest = _largest_variance((review.comparison or {}) if review else {})
    if review is None:
        state = "awaiting_comparison"
    elif review.requires_reunderwriting or (
        largest and largest.get("direction") == "adverse"
    ):
        state = "underperforming"
    elif largest and largest.get("direction") == "favorable":
        state = "outperforming"
    else:
        state = "on_plan"
    marker = _build_firm_marker(period.id, deal.id, property_row.name)
    return {
        "record_id": period.id,
        "record_kind": "performance",
        "family": "performance",
        "workspace_id": period.workspace_id,
        "deal_id": deal.id,
        "professional_work_id": work.id,
        "title": property_row.name,
        "summary": (
            f"{period.period_type.title()} performance through "
            f"{period.period_end.isoformat()}."
        ),
        "deal_type": deal.deal_type,
        "asset_class": property_row.asset_class,
        "market": {
            "city": property_row.city,
            "region": property_row.region,
            "country_code": property_row.country_code,
        },
        "performance_state": state,
        "measurement_period": {
            "start": period.period_start,
            "end": period.period_end,
            "type": period.period_type,
        },
        "actual_metrics": period.actual_metrics or {},
        "comparison": (review.comparison or {}) if review else {},
        "largest_material_variance": largest,
        "source_links": period.source_links or {},
        "effective_at": period.period_end,
        "href": f"/firm-intelligence/performance/{period.id}",
        **({"citation_marker": marker} if marker else {}),
    }


def _largest_variance(comparison: dict[str, Any]) -> dict[str, Any] | None:
    metrics = comparison.get("metrics")
    if not isinstance(metrics, dict):
        return None
    candidates: list[dict[str, Any]] = []
    for metric, metric_value in metrics.items():
        if not isinstance(metric_value, dict):
            continue
        for baseline, value in metric_value.items():
            if baseline == "actual" or not isinstance(value, dict):
                continue
            variance_pct = value.get("variance_pct")
            if not isinstance(variance_pct, (int, float)):
                continue
            threshold = value.get("threshold")
            material_magnitude = value.get("material_magnitude")
            if material_magnitude is None:
                material_magnitude = bool(
                    value.get("material")
                    or (
                        isinstance(threshold, (int, float))
                        and abs(float(variance_pct)) >= float(threshold)
                    )
                )
            if not material_magnitude:
                continue
            candidates.append({
                "metric": metric,
                "baseline": baseline,
                "variance": value.get("variance"),
                "variance_pct": variance_pct,
                "direction": value.get("direction") or (
                    "adverse" if value.get("adverse") else "favorable"
                ),
                "threshold": threshold,
                "material_magnitude": True,
            })
    return max(
        candidates,
        key=lambda value: abs(float(value.get("variance_pct") or 0)),
        default=None,
    )


async def _policy_action(
    action: str,
    args: dict[str, Any],
    ctx: ToolContext,
) -> ToolResult:
    """Expose policy execution without exposing policy authoring to the model."""

    if action == "list_policy_sets":
        sets = list((await ctx.db.scalars(
            select(FirmPolicySetRow).where(
                FirmPolicySetRow.tenant_id == ctx.tenant_id,
            ).order_by(FirmPolicySetRow.name)
        )).all())
        versions = list((await ctx.db.scalars(
            select(FirmPolicyVersionRow).where(
                FirmPolicyVersionRow.tenant_id == ctx.tenant_id,
            ).order_by(
                FirmPolicyVersionRow.policy_set_id,
                FirmPolicyVersionRow.version.desc(),
            )
        )).all())
        by_set: dict[str, list[FirmPolicyVersionRow]] = {}
        for version in versions:
            by_set.setdefault(version.policy_set_id, []).append(version)
        return ToolResult.success({
            "policy_sets": [
                {
                    **_policy_set(row),
                    "versions": [_policy_version(version) for version in by_set.get(row.id, [])],
                }
                for row in sets
            ],
        }, preview_text=f"{len(sets)} Firm Policy sets")

    if action == "get_policy_version":
        version = await _firm_row(
            ctx, FirmPolicyVersionRow, args.get("policy_version_id"),
        )
        if version is None:
            return ToolResult.error("Firm Policy version not found.", code=ErrorCode.NOT_FOUND)
        policy_set = await _firm_row(ctx, FirmPolicySetRow, version.policy_set_id)
        rules = list((await ctx.db.scalars(
            select(FirmPolicyRuleRow).where(
                FirmPolicyRuleRow.tenant_id == ctx.tenant_id,
                FirmPolicyRuleRow.policy_version_id == version.id,
            ).order_by(FirmPolicyRuleRow.position, FirmPolicyRuleRow.rule_code)
        )).all())
        return ToolResult.success({
            "policy_set": _policy_set(policy_set) if policy_set else None,
            "version": _policy_version(version),
            "rules": [_policy_rule(row) for row in rules],
        })

    deal = await _active_deal(ctx)
    if deal is None:
        return ToolResult.error("An active Deal is required.", code=ErrorCode.VALIDATION)

    if action == "evaluate_policy":
        run = await _optional_deal_row(
            ctx, deal, DealUnderwritingRunRow, args.get("underwriting_run_id"),
        )
        package = await _optional_deal_row(
            ctx, deal, DealDecisionPackageRow, args.get("decision_package_id"),
        )
        try:
            evaluations = await evaluate_active_policies(
                ctx.db,
                deal=deal,
                user_id=ctx.user_id,
                underwriting_run=run,
                decision_package=package,
                deliverable_version_id=(
                    str(args["deliverable_version_id"])
                    if args.get("deliverable_version_id") else None
                ),
            )
            await ctx.db.commit()
            return ToolResult.success({
                "deal_id": deal.id,
                "evaluations": [_policy_evaluation(row) for row in evaluations],
            }, preview_text=f"Evaluated {len(evaluations)} applicable Firm Policy versions")
        except ValueError as exc:
            await ctx.db.rollback()
            return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

    evaluation = await _deal_row(
        ctx, deal, DealPolicyEvaluationRow, args.get("policy_evaluation_id"),
    )
    if evaluation is None:
        return ToolResult.error("Firm Policy evaluation not found.", code=ErrorCode.NOT_FOUND)

    try:
        if action == "request_policy_exception":
            rule = await _firm_row(ctx, FirmPolicyRuleRow, args.get("policy_rule_id"))
            if rule is None or rule.policy_version_id != evaluation.policy_version_id:
                return ToolResult.error("Firm Policy rule not found.", code=ErrorCode.NOT_FOUND)
            rationale = str(args.get("rationale") or "").strip()
            if len(rationale) < 10:
                return ToolResult.error(
                    "A specific professional rationale is required.",
                    code=ErrorCode.VALIDATION,
                )
            row = await request_policy_exception(
                ctx.db,
                evaluation=evaluation,
                rule=rule,
                user_id=ctx.user_id,
                rationale=rationale,
            )
            await ctx.db.commit()
            return ToolResult.success(
                {"exception": _policy_exception(row)},
                preview_text="Firm Policy exception requested",
            )

    except FirmPolicyConflictError as exc:
        await ctx.db.rollback()
        return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

    return ToolResult.error("Unsupported Firm Policy action.", code=ErrorCode.VALIDATION)


async def _active_deal(ctx: ToolContext) -> DealRow | None:
    if not ctx.deal_id:
        return None
    return await ctx.db.scalar(select(DealRow).where(
        DealRow.id == ctx.deal_id,
        DealRow.tenant_id == ctx.tenant_id,
        DealRow.workspace_id == ctx.workspace_id,
    ))


async def _workspace_row(ctx: ToolContext, model, row_id):
    if not row_id:
        return None
    row = await ctx.db.get(model, str(row_id))
    if (
        row is None
        or row.tenant_id != ctx.tenant_id
        or row.workspace_id != ctx.workspace_id
    ):
        return None
    return row


async def _firm_row(ctx: ToolContext, model, row_id):
    if not row_id:
        return None
    row = await ctx.db.get(model, str(row_id))
    if row is None or row.tenant_id != ctx.tenant_id:
        return None
    return row


async def _deal_row(ctx: ToolContext, deal: DealRow, model, row_id):
    row = await _workspace_row(ctx, model, row_id)
    if row is None or row.deal_id != deal.id:
        return None
    return row


async def _optional_deal_row(ctx, deal, model, row_id):
    if not row_id:
        return None
    row = await _deal_row(ctx, deal, model, row_id)
    if row is None:
        raise ValueError(f"{model.__name__} does not belong to the active Deal")
    return row


def _policy_set(row: FirmPolicySetRow) -> dict[str, Any]:
    return {
        "policy_set_id": row.id,
        "name": row.name,
        "description": row.description,
        "status": row.status,
        "updated_at": row.updated_at,
    }


def _policy_version(row: FirmPolicyVersionRow) -> dict[str, Any]:
    return {
        "policy_version_id": row.id,
        "policy_set_id": row.policy_set_id,
        "version": row.version,
        "status": row.status,
        "scope": row.scope or {},
        "effective_from": row.effective_from,
        "effective_to": row.effective_to,
        "change_summary": row.change_summary,
    }


def _policy_rule(row: FirmPolicyRuleRow) -> dict[str, Any]:
    return {
        "policy_rule_id": row.id,
        "rule_code": row.rule_code,
        "category": row.category,
        "rule_type": row.rule_type,
        "severity": row.severity,
        "title": row.title,
        "description": row.description,
        "definition": row.definition or {},
        "failure_message": row.failure_message,
        "exception_permitted": row.exception_permitted,
        "required_approval_role": row.required_approval_role,
    }


def _policy_evaluation(row: DealPolicyEvaluationRow) -> dict[str, Any]:
    return {
        "policy_evaluation_id": row.id,
        "deal_id": row.deal_id,
        "policy_version_id": row.policy_version_id,
        "underwriting_run_id": row.underwriting_run_id,
        "decision_package_id": row.decision_package_id,
        "deliverable_version_id": row.deliverable_version_id,
        "status": row.status,
        "results": row.results or [],
        "evaluated_by": row.evaluated_by,
        "evaluated_at": row.evaluated_at,
    }


def _policy_exception(row: DealPolicyExceptionRow) -> dict[str, Any]:
    return {
        "policy_exception_id": row.id,
        "policy_evaluation_id": row.policy_evaluation_id,
        "policy_rule_id": row.policy_rule_id,
        "status": row.status,
        "rationale": row.rationale,
        "requested_by_user_id": row.requested_by_user_id,
        "decided_by_user_id": row.decided_by_user_id,
        "decision_note": row.decision_note,
        "decided_at": row.decided_at,
    }


async def _visible_workspaces(ctx: ToolContext) -> list[str]:
    return await list_firm_workspace_ids(
        tenant_id=ctx.tenant_id,
        session=ctx.db,
    )


async def _search_prior_artifacts(
    ctx: ToolContext,
    *,
    query: str,
    limit: int,
) -> list[dict[str, Any]]:
    """Search prior firm deliverables behind the structured FI boundary."""

    from cyrenza.knowledge.retrieval import firm_knowledge_search
    from cyrenza.rag.embeddings import embed_text

    hits = await firm_knowledge_search(
        query_vector=embed_text(query),
        query_text=query,
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        workspace_id=ctx.workspace_id,
        top_k=max(1, min(limit, 20)),
        firm_only=True,
        db=ctx.db,
    )
    shaped = []
    for hit in hits:
        artifact_id = str(
            hit.get("artifact_id")
            or hit.get("source_file_id")
            or hit.get("id")
            or ""
        )
        deal_id = str(hit.get("deal_id") or "")
        marker = _build_firm_marker(artifact_id, deal_id, query)
        row = {
            "artifact_id": artifact_id,
            "deal_id": deal_id or None,
            "title": hit.get("title") or hit.get("filename") or "Prior firm deliverable",
            "snippet": str(hit.get("content") or hit.get("text") or "")[:500],
            "score": float(hit.get("score") or 0.0),
        }
        if marker:
            row["citation_marker"] = marker
        shaped.append(row)
    if ctx.deal_id:
        shaped.sort(key=lambda row: row.get("deal_id") != ctx.deal_id)
    return shaped[:limit]


def _record(row: FirmIntelligenceRecordRow) -> dict[str, Any]:
    source_links = row.source_links or {}
    artifact_id = str(
        source_links.get("artifact_id")
        or source_links.get("memo_artifact_id")
        or source_links.get("production_artifact_id")
        or ""
    )
    marker = _build_firm_marker(
        artifact_id,
        str(row.deal_id or ""),
        row.title,
    )
    family = (
        "standards"
        if row.record_type in LEGACY_FAMILIES["firm_playbook"]
        else "performance"
        if row.record_type in LEGACY_FAMILIES["outcomes"]
        else "precedent"
    )
    payload = {
        "record_id": row.id,
        "record_kind": "record",
        "family": family,
        "workspace_id": row.workspace_id,
        "deal_id": row.deal_id, "record_type": row.record_type,
        "title": row.title, "summary": row.summary, "content": row.content or {},
        "source_links": source_links, "tags": row.tags or [],
        "asset_class": row.asset_class, "deal_type": row.deal_type,
        "market": {"city": row.city, "region": row.region, "country_code": row.country_code},
        "effective_at": row.effective_at,
        "href": f"/firm-intelligence/precedent/records/{row.id}",
    }
    if marker:
        payload["citation_marker"] = marker
    return payload


def _firm_record_presentation(
    records: list[dict[str, Any]],
    *,
    title: str,
) -> dict[str, Any]:
    return {
        "kind": "collection",
        "title": title,
        "columns": [
            {"key": "record", "label": "Record"},
            {"key": "family", "label": "Family"},
            {"key": "deal_type", "label": "Deal type"},
            {"key": "asset_class", "label": "Asset class"},
            {"key": "market", "label": "Market"},
        ],
        "rows": [{
            "id": record.get("record_id"),
            "href": record.get("href"),
            "values": {
                "record": record.get("title") or "Firm Intelligence record",
                "family": _human_label(
                    record.get("family") or record.get("record_type"),
                ),
                "deal_type": _human_label(record.get("deal_type")) or "—",
                "asset_class": _human_label(record.get("asset_class")) or "—",
                "market": _market_label(record.get("market") or {}),
            },
        } for record in records[:25]],
        "empty_message": "No Firm Intelligence matched this request.",
    }


def _precedent_presentation(
    precedents: list[dict[str, Any]],
    *,
    title: str,
) -> dict[str, Any]:
    return {
        "kind": "comparison",
        "title": title,
        "columns": [
            {"key": "deal", "label": "Deal"},
            {"key": "decision", "label": "Decision"},
            {"key": "asset_class", "label": "Asset class"},
            {"key": "decided", "label": "Decided"},
            {"key": "comparability", "label": "Comparability", "align": "right"},
        ],
        "rows": [{
            "id": precedent.get("precedent_id"),
            "href": (
                f"/firm-intelligence/precedent/underwriting/{precedent.get('precedent_id')}"
            ),
            "values": {
                "deal": precedent.get("deal_name") or precedent.get("property_name") or "Prior Deal",
                "decision": _human_label(precedent.get("decision")) or "—",
                "asset_class": _human_label(precedent.get("asset_class")) or "—",
                "decided": _json_date(precedent.get("decided_at")),
                "comparability": f"{round(float(precedent.get('comparability_score') or 0) * 100)}%",
            },
        } for precedent in precedents[:25]],
        "empty_message": "No comparable firm precedent is available.",
    }


def _human_label(value: Any) -> str:
    return str(value or "").replace("_", " ").strip().title()


def _market_label(market: dict[str, Any]) -> str:
    return ", ".join(str(value) for value in (
        market.get("city"), market.get("region"), market.get("country_code"),
    ) if value) or "—"


def _json_date(value: Any) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else str(value or "—")


def _build_firm_marker(
    artifact_id: str,
    deal_or_topic: str,
    topic: str,
) -> str:
    """Return a ready-to-paste Firm Intelligence evidence marker."""

    aid = (artifact_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]{4,48}", aid):
        return ""

    def clean(value: str) -> str:
        value = _FIRM_QUALIFIER_BAD.sub(" ", (value or "")).strip()
        return re.sub(r"\s+", " ", value)[:40].strip()

    qualifier = clean(deal_or_topic) or clean(topic) or "firm-prior"
    return f"[FIRM:{aid}:{qualifier}]"


def _precedent(row: DealUnderwritingPrecedentRow, score: float, reasons: list[str]) -> dict[str, Any]:
    return {
        "precedent_id": row.id, "deal_id": row.deal_id,
        "deal_name": row.deal_name, "property_name": row.property_name,
        "deal_type": row.deal_type, "asset_class": row.asset_class,
        "decision": row.decision, "recommendation": row.recommendation,
        "conditions": row.conditions or [], "base_metrics": row.base_metrics or {},
        "comparability_score": score, "match_reasons": reasons,
        "decided_at": row.decided_at,
    }


__all__ = ["FirmIntelligenceTool"]
