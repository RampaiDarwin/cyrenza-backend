"""Human-governed Deal decision actions for the Assistant."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from cyrenza.cre.decision_packages import (
    DecisionPackageConflictError,
    create_decision_package,
)
from cyrenza.cre.firm_policy import (
    evaluate_active_policies,
)
from cyrenza.cre.production import (
    produce_decision_deliverable,
)
from cyrenza.cre.professional_work import resolve_deal_work_projection
from cyrenza.models import (
    DealApprovalCheckpointRow,
    DealDecisionPackageRow,
    DealInvestmentDecisionRow,
    DealRow,
    DealUnderwritingRunRow,
    UserRow,
)
from cyrenza.tools.authorization import (
    ToolAuthorizationRequirement,
    resolve_actor_workspace_role,
)
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class DealDecisionTool(BaseTool):
    """Prepare a package and execute the firm's resolved human authority."""

    @property
    def name(self) -> str:
        return "deal_decision"

    @property
    def description(self) -> str:
        return (
            "Prepare and inspect the active Deal's policy-governed Decision gates "
            "from selected evidence, professional work, and optional approved "
            "Analysis. Checkpoint decisions and final authority are reserved to "
            "authenticated user-facing decision actions."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string", "enum": ["list", "get", "prepare"],
                },
                "package_id": {"type": "string"},
                "underwriting_run_id": {"type": "string"},
                "decision_gate_type": {"type": "string"},
                "supporting_deal_document_ids": {
                    "type": "array", "items": {"type": "string"},
                },
                "supporting_deliverable_ids": {
                    "type": "array", "items": {"type": "string"},
                },
                "recommendation": {"type": "string", "enum": ["approve", "decline", "conditional"]},
                "executive_summary": {"type": "string"},
                "investment_thesis": {"type": "array", "items": {"type": "string"}},
                "key_risks": {"type": "array", "items": {"type": "object"}},
                "conditions": {"type": "array", "items": {"type": "string"}},
                "checkpoints": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        action = str(args.get("action") or "")
        if action in {"list", "get"}:
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "prepare_decision")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        deal = await _active_deal(ctx)
        if deal is None:
            return ToolResult.error("An active Deal is required.", code=ErrorCode.VALIDATION)
        action = str(args.get("action") or "")
        if action in {"decide_checkpoint", "finalize"}:
            return ToolResult.error(
                "Decision authority is reserved to an authenticated user action.",
                code=ErrorCode.PERMISSION,
            )
        if action == "list":
            rows = list((await ctx.db.scalars(select(DealDecisionPackageRow).where(
                DealDecisionPackageRow.deal_id == deal.id,
            ).order_by(DealDecisionPackageRow.created_at.desc()).limit(100))).all())
            return ToolResult.success({"packages": [_package(row) for row in rows]})
        if action == "prepare":
            work = (
                await resolve_deal_work_projection(
                    ctx.db,
                    deal=deal,
                    professional_work_id=ctx.professional_work_id,
                )
                if ctx.professional_work_id
                else None
            )
            if ctx.professional_work_id and (
                work is None or work.status in {"completed", "cancelled"}
            ):
                return ToolResult.error(
                    "The active Deal instruction cannot receive decision materials.",
                    code=ErrorCode.VALIDATION,
                )
            run = None
            run_id = str(args.get("underwriting_run_id") or "").strip()
            if run_id:
                # The analysis may have been reviewed through an authenticated
                # HTTP action while this Assistant session remained open.
                # Always re-read the authoritative row instead of trusting a
                # potentially stale identity-map instance.
                run = await ctx.db.scalar(
                    select(DealUnderwritingRunRow)
                    .where(DealUnderwritingRunRow.id == run_id)
                    .execution_options(populate_existing=True)
                )
                if run is None or run.tenant_id != ctx.tenant_id or run.deal_id != deal.id:
                    return ToolResult.error("Approved Deal analysis not found.", code=ErrorCode.NOT_FOUND)
                existing = await ctx.db.scalar(select(DealDecisionPackageRow).where(
                    DealDecisionPackageRow.tenant_id == ctx.tenant_id,
                    DealDecisionPackageRow.deal_id == deal.id,
                    DealDecisionPackageRow.underwriting_run_id == run.id,
                    DealDecisionPackageRow.decision_gate_type
                    == str(args.get("decision_gate_type") or "final"),
                ).order_by(DealDecisionPackageRow.created_at.desc()))
                if existing is not None:
                    return ToolResult.success(
                        await _detail(ctx, existing),
                        preview_text="Existing decision package returned",
                    )
            recommendation = str(args.get("recommendation") or "")
            if recommendation not in {"approve", "decline", "conditional"}:
                return ToolResult.error(
                    "A recommendation of approve, decline, or conditional is required.",
                    code=ErrorCode.VALIDATION,
                )
            checkpoints = list(args.get("checkpoints") or [])
            if len(checkpoints) > 24:
                return ToolResult.error("No more than 24 approval assignments are supported.", code=ErrorCode.VALIDATION)
            if any(not isinstance(item, dict) for item in checkpoints):
                return ToolResult.error(
                    "Every approval checkpoint must be a structured assignment.",
                    code=ErrorCode.VALIDATION,
                )
            for item in checkpoints:
                if not str(item.get("name") or "").strip():
                    return ToolResult.error(
                        "Every approval checkpoint requires a name.",
                        code=ErrorCode.VALIDATION,
                    )
                user_id = str(item.get("assigned_user_id") or "")
                if not user_id:
                    return ToolResult.error(
                        "Every approval checkpoint must be assigned to a real workspace user.",
                        code=ErrorCode.VALIDATION,
                    )
                user = await ctx.db.get(UserRow, user_id)
                if user is None or user.tenant_id != ctx.tenant_id or user.status != "active":
                    return ToolResult.error("Every checkpoint requires an active workspace user.", code=ErrorCode.VALIDATION)
                try:
                    await resolve_actor_workspace_role(
                        ctx.db, tenant_id=ctx.tenant_id, workspace_id=deal.workspace_id,
                        user_id=user_id, tenant_role="user",
                    )
                except PermissionError:
                    return ToolResult.error("Every checkpoint assignee must belong to the Deal workspace.", code=ErrorCode.VALIDATION)
            payload = {
                "decision_gate_type": str(args.get("decision_gate_type") or "final"),
                "supporting_deal_document_ids": list(
                    args.get("supporting_deal_document_ids") or []
                ),
                "supporting_deliverable_ids": list(
                    args.get("supporting_deliverable_ids") or []
                ),
                "recommendation": recommendation,
                "executive_summary": args.get("executive_summary"),
                "investment_thesis": list(args.get("investment_thesis") or []),
                "key_risks": list(args.get("key_risks") or []),
                "conditions": list(args.get("conditions") or []),
                "checkpoints": checkpoints,
            }
            result = None
            try:
                result = await create_decision_package(
                    ctx.db, deal=deal, underwriting_run=run,
                    user_id=ctx.user_id, payload=payload,
                )
                policy = await evaluate_active_policies(
                    ctx.db, deal=deal, user_id=ctx.user_id, underwriting_run=run,
                    decision_package=result.package, evaluation_phase="decision",
                )
                await produce_decision_deliverable(
                    ctx.db, deal=deal, package=result.package, underwriting_run=run,
                    decision_artifact=result.artifact,
                    underwriting_memo_artifact=result.underwriting_memo_artifact,
                    user_id=ctx.user_id, policy_evaluations=policy,
                    professional_work_id=(work.id if work is not None else None),
                )
                await ctx.db.commit()
                return ToolResult.success(await _detail(ctx, result.package), preview_text="Decision package prepared")
            except (ValueError, DecisionPackageConflictError) as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            # rationale: package production spans rendering, storage, policy, and persistence providers; any unexpected failure must rollback and mark the package recoverably failed
            except Exception as exc:
                await ctx.db.rollback()
                if result is not None:
                    failed_package = await ctx.db.get(
                        DealDecisionPackageRow, result.package.id,
                    )
                    if failed_package is not None:
                        failed_package.status = "generation_failed"
                        failed_package.error = str(exc)[:1000]
                        await ctx.db.commit()
                return ToolResult.error(
                    f"Decision package production failed: {exc}",
                    code=ErrorCode.INTERNAL,
                )

        package = await _package_row(ctx, deal, args.get("package_id"))
        if package is None:
            return ToolResult.error("Decision package not found.", code=ErrorCode.NOT_FOUND)
        if action == "get":
            return ToolResult.success(await _detail(ctx, package))
        return ToolResult.error("Unsupported decision action.", code=ErrorCode.VALIDATION)


async def _active_deal(ctx):
    if not ctx.deal_id:
        return None
    return await ctx.db.scalar(select(DealRow).where(
        DealRow.id == ctx.deal_id, DealRow.tenant_id == ctx.tenant_id,
        DealRow.workspace_id == ctx.workspace_id,
    ))


async def _package_row(ctx, deal, row_id):
    if not row_id:
        return None
    return await ctx.db.scalar(select(DealDecisionPackageRow).where(
        DealDecisionPackageRow.id == str(row_id),
        DealDecisionPackageRow.deal_id == deal.id,
        DealDecisionPackageRow.tenant_id == ctx.tenant_id,
    ))


async def _checkpoints(ctx, package_id):
    return list((await ctx.db.scalars(select(DealApprovalCheckpointRow).where(
        DealApprovalCheckpointRow.decision_package_id == package_id,
    ).order_by(DealApprovalCheckpointRow.sequence))).all())


async def _detail(ctx, package):
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.security.derived_access import require_decision_evidence_access

    references = await require_decision_evidence_access(package=package,
        auth=AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role), session=ctx.db)
    checkpoints = await _checkpoints(ctx, package.id)
    decision = await ctx.db.scalar(select(DealInvestmentDecisionRow).where(
        DealInvestmentDecisionRow.decision_package_id == package.id,
    ))
    return {
        "_authorization_references": sorted(references),
        "package": _package(package), "checkpoints": [_checkpoint(row) for row in checkpoints],
        "decision": _decision(decision) if decision else None,
    }


def _package(row):
    return {
        "package_id": row.id, "deal_id": row.deal_id, "status": row.status,
        "underwriting_run_id": row.underwriting_run_id,
        "decision_gate_type": row.decision_gate_type,
        "supporting_deal_document_ids": row.supporting_deal_document_ids or [],
        "supporting_deliverable_ids": row.supporting_deliverable_ids or [],
        "authority_policy_version_id": row.authority_policy_version_id,
        "authority_rule_id": row.authority_rule_id,
        "authority": row.authority_snapshot or {},
        "recommendation": row.recommendation,
        "executive_summary": row.executive_summary,
        "investment_thesis": row.investment_thesis or [],
        "key_risks": row.key_risks or [], "conditions": row.conditions or [],
        "memo_artifact_id": row.memo_artifact_id,
        "production_deliverable_id": row.production_deliverable_id,
        "production_version_id": row.production_version_id,
    }


def _checkpoint(row):
    return {
        "checkpoint_id": row.id, "sequence": row.sequence, "name": row.name,
        "authority_checkpoint_code": row.authority_checkpoint_code,
        "required_role": row.required_role, "assigned_user_id": row.assigned_user_id,
        "status": row.status, "decision_note": row.decision_note,
        "conditions": row.conditions or [], "decided_by_user_id": row.decided_by_user_id,
    }


def _decision(row):
    return {
        "decision_id": row.id, "decision": row.decision,
        "decision_gate_type": row.decision_gate_type,
        "authority_mode": row.authority_mode,
        "authority_participant_user_ids": row.authority_participant_user_ids or [],
        "recorded_by_user_id": row.recorded_by_user_id,
        "rationale": row.rationale, "conditions": row.conditions or [],
        "decided_by_user_id": row.decided_by_user_id, "decided_at": row.decided_at,
    }


__all__ = ["DealDecisionTool"]
