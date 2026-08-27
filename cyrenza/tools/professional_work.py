"""First-class bounded professional work for the Cyrenza Assistant."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select

from cyrenza.cre.professional_work import (
    ProfessionalWorkConflictError,
    ProfessionalWorkNotFoundError,
    create_professional_work,
    list_work_components,
    list_work_subjects,
    serialize_component,
    serialize_subject,
    update_professional_work,
)
from cyrenza.cre.taxonomy import (
    PROFESSIONAL_ASSIGNMENT_SURFACES,
    PROFESSIONAL_WORK_SUBJECT_TYPES,
)
from cyrenza.models import DealProfessionalWorkRow, DealRow
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class ProfessionalWorkTool(BaseTool):
    """Scope the assignment before its evidence, analysis or outputs are made."""

    @property
    def name(self) -> str:
        return "professional_work"

    @property
    def description(self) -> str:
        return (
            "Create, inspect and advance the active Deal's bounded professional "
            "instruction. Call create before starting any multi-step CRE assignment, "
            "then pass the returned professional_work_id to review, analysis and "
            "production tools. Submission for review is not professional approval. "
            "The Assistant cannot complete, cancel or accept work."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list", "get", "create", "update", "start",
                        "submit_review", "evaluate", "evaluation_summary",
                    ],
                },
                "professional_work_id": {"type": "string"},
                "assignment_type": {
                    "type": "string",
                    "enum": sorted(PROFESSIONAL_ASSIGNMENT_SURFACES),
                },
                "subject_type": {
                    "type": "string",
                    "enum": list(PROFESSIONAL_WORK_SUBJECT_TYPES),
                },
                "title": {"type": "string"},
                "purpose": {"type": "string"},
                "instructions": {"type": ["string", "null"]},
                "scope": {"type": "object"},
                "exclusions": {"type": "array", "items": {"type": "string"}},
                "expected_outputs": {"type": "array", "items": {"type": "string"}},
                "subjects": {
                    "type": "array",
                    "description": (
                        "Explicit Property, lease or document subjects. Omit "
                        "when subject_type is deal because the active Deal is "
                        "already the complete authoritative subject."
                    ),
                    "items": {
                        "type": "object",
                        "properties": {
                            "subject_type": {
                                "type": "string",
                                "enum": ["property", "lease", "document"],
                            },
                            "subject_id": {"type": "string"},
                            "role": {"type": "string"},
                        },
                        "required": ["subject_type", "subject_id"],
                    },
                },
                "source_cutoff_at": {"type": ["string", "null"]},
                "due_at": {"type": ["string", "null"]},
                "attention_reason": {"type": ["string", "null"]},
                "next_action": {"type": ["string", "null"]},
                "expected_version": {"type": "integer", "minimum": 1},
                "change_summary": {"type": "string"},
                "status": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        if str(args.get("action") or "") in {
            "list", "get", "evaluate", "evaluation_summary",
        }:
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "edit")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        deal = await _active_deal(ctx)
        if deal is None:
            return ToolResult.error(
                "An active Deal is required for professional work.",
                code=ErrorCode.VALIDATION,
            )
        action = str(args.get("action") or "")
        if action == "evaluation_summary":
            from cyrenza.cre.assignment_evaluation import assignment_completion_report

            return ToolResult.success(await assignment_completion_report(
                ctx.db,
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                deal_id=deal.id,
                assignment_type=(
                    str(args.get("assignment_type"))
                    if args.get("assignment_type") else None
                ),
            ))
        if action == "list":
            limit = min(max(int(args.get("limit") or 50), 1), 100)
            stmt = select(DealProfessionalWorkRow).where(
                DealProfessionalWorkRow.deal_id == deal.id,
                DealProfessionalWorkRow.tenant_id == ctx.tenant_id,
            )
            if args.get("status"):
                stmt = stmt.where(
                    DealProfessionalWorkRow.status == str(args["status"])
                )
            rows = list((await ctx.db.scalars(
                stmt.order_by(DealProfessionalWorkRow.updated_at.desc()).limit(limit)
            )).all())
            return ToolResult.success({
                "deal_id": deal.id,
                "count": len(rows),
                "professional_work": [_work(row) for row in rows],
            })
        if action == "create":
            try:
                requested_assignment_type = str(args.get("assignment_type") or "")
                requested_subject_type = str(args.get("subject_type") or "")
                requested_title = str(args.get("title") or "").strip()
                requested_subjects = (
                    []
                    if requested_subject_type == "deal"
                    else list(args.get("subjects") or [])
                )
                for previous in ctx.tool_results_this_turn.get(
                    "professional_work", []
                ):
                    if not isinstance(previous, dict):
                        continue
                    if (
                        previous.get("deal_id") != deal.id
                        or previous.get("assignment_type")
                        != requested_assignment_type
                        or previous.get("subject_type") != requested_subject_type
                        or str(previous.get("title") or "").strip()
                        != requested_title
                    ):
                        continue
                    existing_id = str(
                        previous.get("professional_work_id") or ""
                    )
                    existing = await ctx.db.scalar(
                        select(DealProfessionalWorkRow).where(
                            DealProfessionalWorkRow.id == existing_id,
                            DealProfessionalWorkRow.deal_id == deal.id,
                            DealProfessionalWorkRow.tenant_id == ctx.tenant_id,
                            DealProfessionalWorkRow.workspace_id
                            == ctx.workspace_id,
                        )
                    )
                    if existing is not None:
                        return ToolResult.success(
                            await _detail(ctx, existing),
                            preview_text=(
                                f"Professional work already scoped: "
                                f"{existing.title}"
                            ),
                        )
                created_work = await create_professional_work(
                    ctx.db,
                    deal=deal,
                    user_id=ctx.user_id,
                    assignment_type=requested_assignment_type,
                    subject_type=requested_subject_type,
                    title=requested_title,
                    purpose=str(args.get("purpose") or ""),
                    instructions=args.get("instructions"),
                    scope=dict(args.get("scope") or {}),
                    exclusions=list(args.get("exclusions") or []),
                    expected_outputs=list(args.get("expected_outputs") or []),
                    subjects=requested_subjects,
                    source_cutoff_at=_datetime(args.get("source_cutoff_at")),
                    due_at=_datetime(args.get("due_at")),
                    owner_user_id=ctx.user_id,
                    attention_reason=args.get("attention_reason"),
                    next_action=args.get("next_action"),
                )
                await ctx.db.commit()
                return ToolResult.success(
                    await _detail(ctx, created_work),
                    preview_text=f"Professional work scoped: {created_work.title}",
                )
            except (ValueError, ProfessionalWorkNotFoundError) as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

        row = await _work_row(ctx, deal, args)
        if row is None:
            return ToolResult.error(
                "Professional work not found in the active Deal.",
                code=ErrorCode.NOT_FOUND,
            )
        if action == "get":
            return ToolResult.success(await _detail(ctx, row))
        if action == "evaluate":
            from cyrenza.cre.assignment_evaluation import (
                evaluate_professional_assignment,
            )

            return ToolResult.success({
                "evaluation": await evaluate_professional_assignment(
                    ctx.db, work=row,
                ),
            })
        if action in {"update", "start", "submit_review"}:
            try:
                if action == "update":
                    changes: dict[str, Any] = {
                        key: args[key]
                        for key in (
                            "title", "purpose", "instructions", "scope",
                            "exclusions", "expected_outputs", "attention_reason",
                            "next_action", "subjects",
                        )
                        if key in args
                    }
                    if "source_cutoff_at" in args:
                        changes["source_cutoff_at"] = _datetime(
                            args.get("source_cutoff_at")
                        )
                    if "due_at" in args:
                        changes["due_at"] = _datetime(args.get("due_at"))
                else:
                    changes = {
                        "status": "in_progress" if action == "start" else "in_review"
                    }
                expected_version = int(args.get("expected_version") or row.version)
                summary = str(args.get("change_summary") or "").strip()
                if not summary:
                    summary = {
                        "update": "Professional work scope updated",
                        "start": "Professional work started",
                        "submit_review": "Professional work submitted for review",
                    }[action]
                row = await update_professional_work(
                    ctx.db,
                    work=row,
                    deal=deal,
                    user_id=ctx.user_id,
                    changes=changes,
                    expected_version=expected_version,
                    change_summary=summary,
                )
                await ctx.db.commit()
                return ToolResult.success(
                    await _detail(ctx, row),
                    preview_text=f"Professional work {row.status.replace('_', ' ')}",
                )
            except (ValueError, ProfessionalWorkConflictError, ProfessionalWorkNotFoundError) as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        if action in {"complete", "cancel", "approve", "accept"}:
            return ToolResult.error(
                "Completion, cancellation and acceptance are reserved user actions.",
                code=ErrorCode.PERMISSION,
            )
        return ToolResult.error(
            "Unsupported professional work action.", code=ErrorCode.VALIDATION,
        )


async def _active_deal(ctx: ToolContext) -> DealRow | None:
    if not ctx.deal_id:
        return None
    return await ctx.db.scalar(select(DealRow).where(
        DealRow.id == ctx.deal_id,
        DealRow.tenant_id == ctx.tenant_id,
        DealRow.workspace_id == ctx.workspace_id,
    ))


async def _work_row(
    ctx: ToolContext, deal: DealRow, args: dict[str, Any],
) -> DealProfessionalWorkRow | None:
    row_id = str(
        args.get("professional_work_id") or ctx.professional_work_id or ""
    )
    if not row_id:
        return None
    return await ctx.db.scalar(select(DealProfessionalWorkRow).where(
        DealProfessionalWorkRow.id == row_id,
        DealProfessionalWorkRow.deal_id == deal.id,
        DealProfessionalWorkRow.tenant_id == ctx.tenant_id,
        DealProfessionalWorkRow.workspace_id == ctx.workspace_id,
    ))


async def _detail(ctx: ToolContext, row: DealProfessionalWorkRow) -> dict[str, Any]:
    subjects = await list_work_subjects(ctx.db, work=row)
    components = await list_work_components(ctx.db, work=row)
    return {
        **_work(row),
        "subjects": [serialize_subject(item) for item in subjects],
        "components": [serialize_component(item) for item in components],
    }


def _work(row: DealProfessionalWorkRow) -> dict[str, Any]:
    return {
        "professional_work_id": row.id,
        "deal_id": row.deal_id,
        "assignment_type": row.assignment_type,
        "natural_surface": PROFESSIONAL_ASSIGNMENT_SURFACES[row.assignment_type],
        "subject_type": row.subject_type,
        "title": row.title,
        "purpose": row.purpose,
        "instructions": row.instructions,
        "status": row.status,
        "scope": row.scope or {},
        "exclusions": row.exclusions or [],
        "expected_outputs": row.expected_outputs or [],
        "source_cutoff_at": row.source_cutoff_at,
        "due_at": row.due_at,
        "owner_user_id": row.owner_user_id,
        "reviewer_user_id": row.reviewer_user_id,
        "attention_reason": row.attention_reason,
        "next_action": row.next_action,
        "version": row.version,
    }


def _datetime(value: Any) -> datetime | None:
    if value in {None, ""}:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


__all__ = ["ProfessionalWorkTool"]
