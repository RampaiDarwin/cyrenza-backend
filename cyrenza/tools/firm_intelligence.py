"""Structured Firm Intelligence for Assistant use."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import or_, select

from cyrenza.app_utils import list_user_visible_workspace_ids
from cyrenza.cre.firm_policy import (
    FirmPolicyConflictError,
    decide_policy_exception,
    evaluate_active_policies,
    request_policy_exception,
)
from cyrenza.cre.precedents import rank_comparable_precedents
from cyrenza.models import (
    DealDecisionPackageRow,
    DealPolicyEvaluationRow,
    DealPolicyExceptionRow,
    DealRow,
    DealUnderwritingPrecedentRow,
    DealUnderwritingRunRow,
    FirmIntelligenceRecordRow,
    FirmPolicyRuleRow,
    FirmPolicySetRow,
    FirmPolicyVersionRow,
    PropertyRow,
    WorkspaceRow,
)
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

FAMILIES = {
    "firm_playbook": {"assumption", "benchmark", "criteria"},
    "precedents": {"decision", "risk", "relationship"},
    "outcomes": {"outcome"},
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
            "Search the firm's structured CRE playbook, precedents and actual "
            "outcomes across every workspace the user may see, or rank comparable "
            "precedents for the active Deal. Also inspect and deterministically apply "
            "the active Deal's versioned Firm Policy, request an exception, or decide "
            "an assigned policy exception with reserved human authority. Use this "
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
                        "request_policy_exception", "decide_policy_exception",
                    ],
                },
                "record_id": {"type": "string"},
                "family": {
                    "type": "string", "enum": ["firm_playbook", "precedents", "outcomes"],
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
                "policy_exception_id": {"type": "string"},
                "rationale": {"type": "string"},
                "exception_decision": {
                    "type": "string", "enum": ["approved", "declined"],
                },
                "note": {"type": "string"},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        action = str(args.get("action") or "")
        if action == "decide_policy_exception":
            return ToolAuthorizationRequirement("admin", "manage_firm_policy")
        if action in {"evaluate_policy", "request_policy_exception"}:
            return ToolAuthorizationRequirement("editor", "review")
        return ToolAuthorizationRequirement("viewer", "read")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        workspace_ids = await _visible_workspaces(ctx)
        action = str(args.get("action") or "")
        if action in {
            "list_policy_sets", "get_policy_version", "evaluate_policy",
            "request_policy_exception", "decide_policy_exception",
        }:
            return await _policy_action(action, args, ctx)
        if action == "get":
            row = await ctx.db.get(FirmIntelligenceRecordRow, str(args.get("record_id") or ""))
            if row is None or row.tenant_id != ctx.tenant_id or row.workspace_id not in workspace_ids:
                return ToolResult.error("Firm Intelligence record not found.", code=ErrorCode.NOT_FOUND)
            return ToolResult.success({"record": _record(row)})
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
            }, preview_text=f"{len(ranked)} comparable firm precedents")
        if action == "search":
            query = select(FirmIntelligenceRecordRow).where(
                FirmIntelligenceRecordRow.tenant_id == ctx.tenant_id,
                FirmIntelligenceRecordRow.workspace_id.in_(workspace_ids or ["-"]),
            )
            family = str(args.get("family") or "")
            selected = set(str(item) for item in args.get("record_types") or [])
            if family:
                selected = selected.intersection(FAMILIES[family]) if selected else FAMILIES[family]
            if selected:
                query = query.where(FirmIntelligenceRecordRow.record_type.in_(selected))
            if args.get("asset_class"):
                query = query.where(FirmIntelligenceRecordRow.asset_class == args["asset_class"])
            if args.get("deal_type"):
                query = query.where(FirmIntelligenceRecordRow.deal_type == args["deal_type"])
            if args.get("decision"):
                query = query.where(
                    FirmIntelligenceRecordRow.content["decision"].as_string() == args["decision"],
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
            rows = list((await ctx.db.scalars(
                query.order_by(
                    FirmIntelligenceRecordRow.effective_at.desc().nullslast(),
                    FirmIntelligenceRecordRow.created_at.desc(),
                ).limit(min(int(args.get("limit") or 25), 100))
            )).all())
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
            return ToolResult.success({
                "count": len(rows),
                "records": [_record(row) for row in rows],
                "prior_artifact_count": len(prior_artifacts),
                "prior_artifacts": prior_artifacts,
                "verification_query": search_text or None,
                "verification_complete": bool(search_text),
            }, preview_text=(
                f"{len(rows)} Firm Intelligence records · "
                f"{len(prior_artifacts)} prior deliverables"
            ))
        return ToolResult.error("Unsupported Firm Intelligence action.", code=ErrorCode.VALIDATION)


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
                FirmPolicySetRow.workspace_id == ctx.workspace_id,
            ).order_by(FirmPolicySetRow.name)
        )).all())
        versions = list((await ctx.db.scalars(
            select(FirmPolicyVersionRow).where(
                FirmPolicyVersionRow.tenant_id == ctx.tenant_id,
                FirmPolicyVersionRow.workspace_id == ctx.workspace_id,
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
        version = await _workspace_row(
            ctx, FirmPolicyVersionRow, args.get("policy_version_id"),
        )
        if version is None:
            return ToolResult.error("Firm Policy version not found.", code=ErrorCode.NOT_FOUND)
        policy_set = await _workspace_row(ctx, FirmPolicySetRow, version.policy_set_id)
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
            rule = await _workspace_row(ctx, FirmPolicyRuleRow, args.get("policy_rule_id"))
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

        if action == "decide_policy_exception":
            row = await _deal_row(
                ctx, deal, DealPolicyExceptionRow, args.get("policy_exception_id"),
            )
            if row is None or row.policy_evaluation_id != evaluation.id:
                return ToolResult.error("Firm Policy exception not found.", code=ErrorCode.NOT_FOUND)
            decision = str(args.get("exception_decision") or "")
            note = str(args.get("note") or "").strip()
            if decision not in {"approved", "declined"} or len(note) < 3:
                return ToolResult.error(
                    "A decision and professional decision note are required.",
                    code=ErrorCode.VALIDATION,
                )
            await decide_policy_exception(
                ctx.db,
                exception=row,
                evaluation=evaluation,
                user_id=ctx.user_id,
                decision=decision,
                note=note,
            )
            await ctx.db.commit()
            return ToolResult.success({
                "exception": _policy_exception(row),
                "evaluation": _policy_evaluation(evaluation),
            }, preview_text=f"Firm Policy exception {decision}")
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
    if ctx.tenant_role in {"owner", "admin", "super_admin"}:
        return list((await ctx.db.scalars(
            select(WorkspaceRow.id).where(WorkspaceRow.tenant_id == ctx.tenant_id)
        )).all())
    return await list_user_visible_workspace_ids(
        tenant_id=ctx.tenant_id, user_id=ctx.user_id, session=ctx.db,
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
    payload = {
        "record_id": row.id, "workspace_id": row.workspace_id,
        "deal_id": row.deal_id, "record_type": row.record_type,
        "title": row.title, "summary": row.summary, "content": row.content or {},
        "source_links": source_links, "tags": row.tags or [],
        "asset_class": row.asset_class, "deal_type": row.deal_type,
        "market": {"city": row.city, "region": row.region, "country_code": row.country_code},
        "effective_at": row.effective_at,
    }
    if marker:
        payload["citation_marker"] = marker
    return payload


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
