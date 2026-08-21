"""Human-governed Deal decision actions for the Assistant."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from cyrenza.cre.decision_packages import (
    DecisionPackageConflictError,
    create_decision_package,
    finalize_investment_decision,
    record_checkpoint_decision,
    update_package_approval_status,
)
from cyrenza.cre.firm_policy import (
    FirmPolicyConflictError,
    evaluate_active_policies,
    evaluate_pinned_decision_policies,
)
from cyrenza.cre.production import (
    accept_final_decision_deliverable,
    produce_decision_deliverable,
)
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
            "from selected evidence, professional work, and optional approved Analysis; record only the current user's "
            "assigned approval checkpoint, and finalize only with authorized human "
            "authority. Final decisions automatically create firm precedent and "
            "professional-production acceptance records."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string", "enum": ["list", "get", "prepare", "decide_checkpoint", "finalize"],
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
                "checkpoint_id": {"type": "string"},
                "decision": {
                    "type": "string",
                    "enum": ["approved", "declined", "conditional", "abstained", "recused"],
                },
                "note": {"type": "string"},
                "rationale": {"type": "string"},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        action = str(args.get("action") or "")
        if action in {"list", "get"}:
            return ToolAuthorizationRequirement("viewer", "read")
        if action == "finalize":
            # The versioned Decision Authority policy, not a universal Cyrenza
            # workspace-role assumption, determines who may record the decision.
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "prepare_decision")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        deal = await _active_deal(ctx)
        if deal is None:
            return ToolResult.error("An active Deal is required.", code=ErrorCode.VALIDATION)
        action = str(args.get("action") or "")
        if action == "list":
            rows = list((await ctx.db.scalars(select(DealDecisionPackageRow).where(
                DealDecisionPackageRow.deal_id == deal.id,
            ).order_by(DealDecisionPackageRow.created_at.desc()).limit(100))).all())
            return ToolResult.success({"packages": [_package(row) for row in rows]})
        if action == "prepare":
            run = None
            run_id = str(args.get("underwriting_run_id") or "").strip()
            if run_id:
                run = await ctx.db.get(DealUnderwritingRunRow, run_id)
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
        if action == "decide_checkpoint":
            checkpoint = await ctx.db.get(DealApprovalCheckpointRow, str(args.get("checkpoint_id") or ""))
            if checkpoint is None or checkpoint.decision_package_id != package.id or checkpoint.tenant_id != ctx.tenant_id:
                return ToolResult.error("Approval checkpoint not found.", code=ErrorCode.NOT_FOUND)
            checkpoint_decision = str(args.get("decision") or "")
            checkpoint_conditions = list(args.get("conditions") or [])
            if checkpoint_decision not in {
                "approved", "declined", "conditional", "abstained", "recused",
            }:
                return ToolResult.error(
                    "Checkpoint decision is not supported by Decision Authority.",
                    code=ErrorCode.VALIDATION,
                )
            if checkpoint_decision == "conditional" and not checkpoint_conditions:
                return ToolResult.error(
                    "A conditional checkpoint requires at least one condition.",
                    code=ErrorCode.VALIDATION,
                )
            try:
                record_checkpoint_decision(
                    package=package, checkpoint=checkpoint, user_id=ctx.user_id,
                    decision=checkpoint_decision, note=str(args.get("note") or ""),
                    conditions=checkpoint_conditions,
                )
                checkpoints = await _checkpoints(ctx, package.id)
                update_package_approval_status(package, checkpoints)
                await ctx.db.commit()
                return ToolResult.success({
                    "package": _package(package), "checkpoint": _checkpoint(checkpoint),
                }, preview_text=f"Checkpoint {checkpoint.status}")
            except PermissionError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.PERMISSION)
            except DecisionPackageConflictError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        if action == "finalize":
            final_decision = str(args.get("decision") or "")
            rationale = str(args.get("rationale") or "").strip()
            final_conditions = list(args.get("conditions") or [])
            if final_decision not in {"approved", "declined", "conditional"}:
                return ToolResult.error(
                    "Final decision must be approved, declined, or conditional.",
                    code=ErrorCode.VALIDATION,
                )
            if not rationale:
                return ToolResult.error(
                    "A final professional rationale is required.",
                    code=ErrorCode.VALIDATION,
                )
            if final_decision == "conditional" and not final_conditions:
                return ToolResult.error(
                    "A conditional final decision requires conditions.",
                    code=ErrorCode.VALIDATION,
                )
            run = (
                await ctx.db.get(DealUnderwritingRunRow, package.underwriting_run_id)
                if package.underwriting_run_id else None
            )
            try:
                policy = await evaluate_pinned_decision_policies(
                    ctx.db,
                    deal=deal,
                    user_id=ctx.user_id,
                    underwriting_run=run,
                    decision_package=package,
                    deliverable_version_id=package.production_version_id,
                )
            except FirmPolicyConflictError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            blockers = [row for row in policy if row.status != "passed"]
            if blockers:
                return ToolResult.error(
                    "Firm Policy is not satisfied for final decision.", code=ErrorCode.VALIDATION,
                )
            try:
                recorder_workspace_role = await resolve_actor_workspace_role(
                    ctx.db,
                    tenant_id=ctx.tenant_id,
                    workspace_id=deal.workspace_id,
                    user_id=ctx.user_id,
                    tenant_role=ctx.tenant_role,
                )
                decision = await finalize_investment_decision(
                    ctx.db, deal=deal, package=package, user_id=ctx.user_id,
                    recorder_workspace_role=recorder_workspace_role,
                    decision=final_decision,
                    rationale=rationale,
                    conditions=final_conditions,
                )
                await accept_final_decision_deliverable(
                    ctx.db, package=package, user_id=ctx.user_id,
                    role="Investment Authority", rationale=rationale,
                    policy_evaluations=policy,
                )
                await ctx.db.commit()
                return ToolResult.success({
                    "package": _package(package), "decision": _decision(decision),
                }, preview_text=f"Final decision: {decision.decision}")
            except DecisionPackageConflictError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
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
    checkpoints = await _checkpoints(ctx, package.id)
    decision = await ctx.db.scalar(select(DealInvestmentDecisionRow).where(
        DealInvestmentDecisionRow.decision_package_id == package.id,
    ))
    return {
        "package": _package(package), "checkpoints": [_checkpoint(row) for row in checkpoints],
        "decision": _decision(decision) if decision else None,
    }


def _package(row):
    return {
        "package_id": row.id, "status": row.status,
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
