"""Assistant operations for one source-connected Tabular engine."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from cyrenza.app_utils import list_firm_workspace_ids
from cyrenza.cre.native_tables import (
    NativeReviewTableConflictError,
    NativeReviewTableNotFoundError,
    fetch_native_rows,
    load_native_row,
    review_native_row,
    sync_native_document_review_status,
)
from cyrenza.cre.professional_work import (
    ProfessionalWorkConflictError,
    attach_component,
    create_professional_work,
    require_mutable_tabular_work,
    resolve_deal_work_projection,
    transition_professional_work,
)
from cyrenza.cre.review_schemas import review_schema
from cyrenza.cre.tables import (
    CreTableTargetNotFoundError,
    fetch_table_rows,
    load_table_row,
    mark_row_reviewed,
    sync_document_review_status,
)
from cyrenza.cre.tabular import (
    attach_review_context_source,
    build_tabular_output_context,
    compose_review_rows,
    execute_run,
    fail_run,
    promote_cell,
    record_activity,
    utcnow,
    validate_column_definition,
)
from cyrenza.models import (
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealReviewTableRow,
    DealRow,
    DealUnderwritingPrecedentRow,
    DealVarianceRow,
    FirmIntelligenceRecordRow,
    FirmTabularTemplateRow,
    ProfessionalWorkRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    TabularCellRow,
    TabularColumnRow,
    TabularCommentRow,
    TabularRunRow,
    TabularSubjectRow,
    TabularSubjectSourceRow,
    TabularTableRow,
    VaultFileRow,
)
from cyrenza.tools.authorization import resolve_actor_workspace_role
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class TabularTool(BaseTool):
    """Operate saved reviews without making conversational state authoritative."""

    user_visible = True

    def authorization_requirement(self, args: dict[str, Any]):
        from cyrenza.tools.authorization import ToolAuthorizationRequirement

        action = str(args.get("action") or "")
        if action in {
            "review_schema",
            "get_table",
            "list_variances",
            "list_diligence",
            "list",
            "plan",
            "summarize",
            "get_grid",
            "propose_promotion",
            "list_templates",
            "export_ready",
            "output_context",
        }:
            return ToolAuthorizationRequirement("viewer", "read")
        if action == "update_diligence" and args.get("status") == "accepted_risk":
            return ToolAuthorizationRequirement("admin", "review")
        if action == "save_template":
            return ToolAuthorizationRequirement("admin", "manage_firm_templates")
        return ToolAuthorizationRequirement("editor", "review")

    @property
    def name(self) -> str:
        return "deal_review"

    @property
    def description(self) -> str:
        return (
            "Operate source-connected professional schedules for explicit Professional "
            "Work or the active CRE Deal. Inspect Deal-specific CRE review schemas "
            "where a Deal exists, govern "
            "review status, reconcile conflicting evidence, maintain the diligence "
            "register, and create or update saved Tabular tables. Work can exist without "
            "a fabricated Deal; Deal identifiers must never be invented. A Work item or "
            "Deal can have several "
            "Reviews. Rows represent CRE evidence or subjects and columns represent "
            "typed extraction, analysis, classification, manual input, conditional "
            "work, or deterministic calculation. Custom "
            "results remain work product until a verified, locked cell is deliberately "
            "promoted through the professional review flow."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "review_schema",
                        "get_table",
                        "review_rows",
                        "list_variances",
                        "resolve_variance",
                        "list_diligence",
                        "create_diligence",
                        "update_diligence",
                        "list",
                        "plan",
                        "create",
                        "add_column",
                        "update_column",
                        "delete_column",
                        "add_row",
                        "update_row",
                        "delete_row",
                        "add_source",
                        "remove_source",
                        "sync_evidence",
                        "run",
                        "compose",
                        "summarize",
                        "get_grid",
                        "update_cell",
                        "review_cells",
                        "add_comment",
                        "resolve_comment",
                        "propose_promotion",
                        "promote",
                        "list_templates",
                        "save_template",
                        "export_ready",
                        "output_context",
                        "attach_context",
                        "sync_diligence",
                    ],
                },
                "tabular_id": {"type": "string"},
                "table_name": {"type": "string"},
                "status": {"type": ["string", "null"]},
                "materiality": {"type": ["string", "null"]},
                "category": {"type": ["string", "null"]},
                "severity": {"type": ["string", "null"]},
                "query": {"type": ["string", "null"]},
                "sort": {"type": "string"},
                "order": {"type": "string", "enum": ["asc", "desc"]},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500},
                "variance_id": {"type": "string"},
                "issue_id": {"type": "string"},
                "description": {"type": "string"},
                "impact": {"type": ["string", "null"]},
                "recommendation": {"type": ["string", "null"]},
                "resolution": {"type": ["string", "null"]},
                "evidence": {"type": "array", "items": {"type": "object"}},
                "owner_user_id": {"type": ["string", "null"]},
                "due_date": {"type": ["string", "null"], "format": "date"},
                "title": {"type": "string"},
                "purpose": {"type": "string"},
                "row_subject_type": {"type": "string"},
                "deal_type": {"type": ["string", "null"]},
                "asset_class": {"type": ["string", "null"]},
                "instructions": {"type": "string"},
                "source_strategy": {
                    "type": "string",
                    "enum": [
                        "selected",
                        "all_deal_documents",
                        "row_grouped",
                        "work_evidence",
                        "assistant_composed",
                    ],
                },
                "source_document_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "column": {
                    "type": "object",
                    "description": (
                        "Typed column definition. For canonical CRE facts, set "
                        "format_config.evidence_contract={canonical_key, optional scope_type/scope_id, "
                        "currency, unit, as_of}. The system reads admitted effective fields and exact sources; "
                        "interpret missing evidence through document_intelligence first. "
                        "Do not use analysis mode to bypass an unresolved source fact."
                    ),
                },
                "columns": {"type": "array", "items": {"type": "object"}},
                "row": {"type": "object"},
                "rows": {"type": "array", "items": {"type": "object"}},
                "work_evidence_id": {"type": "string"},
                "work_evidence_ids": {"type": "array", "items": {"type": "string"}},
                "row_id": {"type": "string"},
                "deal_document_id": {"type": "string"},
                "source_id": {"type": "string"},
                "source_role": {"type": "string"},
                "source_locator": {"type": "object"},
                "column_ids": {"type": "array", "items": {"type": "string"}},
                "row_ids": {"type": "array", "items": {"type": "string"}},
                "idempotency_key": {"type": "string"},
                "cell_id": {"type": "string"},
                "canonical_key": {"type": "string"},
                "expected_revision": {"type": "integer", "minimum": 0},
                "expected_version": {"type": "integer", "minimum": 1},
                "value": {},
                "display_value": {"type": "string"},
                "reason": {"type": "string"},
                "review_status": {"type": "string"},
                "validation_status": {
                    "type": "string",
                    "enum": ["pending", "passed", "requires_review"],
                },
                "is_locked": {"type": "boolean"},
                "flag": {"type": ["string", "null"]},
                "assigned_user_id": {"type": ["string", "null"]},
                "cell_ids": {"type": "array", "items": {"type": "string"}},
                "bulk_action": {
                    "type": "string",
                    "enum": ["review", "verify", "reject", "lock", "unlock", "assign", "flag", "clear_flag"],
                },
                "comment_id": {"type": "string"},
                "comment": {"type": "string"},
                "column_id": {"type": "string"},
                "scope_type": {"type": "string"},
                "scope_id": {"type": ["string", "null"]},
                "data_type": {"type": "string"},
                "unit": {"type": ["string", "null"]},
                "currency": {"type": ["string", "null"]},
                "template_name": {"type": "string"},
                "context_source_type": {
                    "type": "string",
                    "enum": [
                        "vault",
                        "firm_intelligence",
                        "deal",
                        "property",
                        "precedent",
                        "performance_learning",
                        "web",
                        "costar",
                    ],
                },
                "context_source_id": {"type": "string"},
                "context_query": {"type": ["string", "null"]},
                "context_row_id": {"type": ["string", "null"]},
            },
            "required": ["action"],
        }

    async def _active_deal(self, ctx: ToolContext) -> DealRow | None:
        if not ctx.deal_id:
            return None
        return await ctx.db.scalar(
            select(DealRow).where(
                DealRow.id == ctx.deal_id,
                DealRow.tenant_id == ctx.tenant_id,
                DealRow.workspace_id == ctx.workspace_id,
            )
        )

    async def _review(
        self,
        ctx: ToolContext,
        deal: DealRow,
        tabular_id: str,
    ) -> TabularTableRow | None:
        return await ctx.db.scalar(
            select(TabularTableRow).where(
                TabularTableRow.id == tabular_id,
                TabularTableRow.deal_id == deal.id,
                TabularTableRow.tenant_id == ctx.tenant_id,
            )
        )

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        deal = await self._active_deal(ctx)
        # The authority record is internal, but it provides the one execution
        # path for every table. Deal context must never select a second
        # Tabular implementation.
        if ctx.professional_work_id:
            return await self._execute_work_schedule(args, ctx, action)
        if deal is None:
            return ToolResult.error(
                "No active Deal is attached to this conversation.",
                code=ErrorCode.VALIDATION,
            )
        if action == "plan":
            from cyrenza.cre.tabular_planner import plan_tabular

            property_row = await ctx.db.get(PropertyRow, deal.property_id) if deal.property_id else None
            try:
                plan = plan_tabular(
                    objective=str(args.get("purpose") or args.get("instructions") or args.get("title") or ""),
                    deal_type=deal.deal_type,
                    asset_class=property_row.asset_class if property_row else None,
                    row_subject_type=(str(args.get("row_subject_type")) if args.get("row_subject_type") else None),
                    requested_columns=list(args.get("columns") or []) or None,
                )
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "deal_id": deal.id,
                    "title": plan.title,
                    "objective": plan.objective,
                    "deal_type": plan.deal_type,
                    "asset_class": plan.asset_class,
                    "plan_kind": plan.plan_kind,
                    "row_subject_type": plan.row_subject_type,
                    "columns": plan.columns,
                    "rationale": plan.rationale,
                },
                preview_text=f"Planned {plan.title}",
            )
        if action == "review_schema":
            property_row = await ctx.db.get(PropertyRow, deal.property_id) if deal.property_id else None
            return ToolResult.success(
                {
                    "deal_id": deal.id,
                    **review_schema(
                        property_row.asset_class if property_row else None,
                        deal.deal_type,
                    ),
                }
            )

        if action == "get_table":
            return await self._get_cre_table(args, ctx, deal)

        if action == "review_rows":
            return await self._review_cre_rows(args, ctx, deal)

        if action == "list_variances":
            return await self._list_variances(args, ctx, deal)

        if action == "resolve_variance":
            return await self._resolve_variance(args, ctx, deal)

        if action == "list_diligence":
            return await self._list_diligence(args, ctx, deal)

        if action == "create_diligence":
            return await self._create_diligence(args, ctx, deal)

        if action == "update_diligence":
            return await self._update_diligence(args, ctx, deal)

        if action == "list":
            reviews = list(
                (
                    await ctx.db.scalars(
                        select(TabularTableRow)
                        .where(
                            TabularTableRow.deal_id == deal.id,
                            TabularTableRow.status != "archived",
                        )
                        .order_by(TabularTableRow.updated_at.desc())
                    )
                ).all()
            )
            return ToolResult.success(
                {
                    "deal_id": deal.id,
                    "reviews": [
                        {
                            "tabular_id": item.id,
                            "title": item.title,
                            "purpose": item.purpose,
                            "row_subject_type": item.row_subject_type,
                            "status": item.status,
                            "version": item.version,
                        }
                        for item in reviews
                    ],
                },
                preview_text=f"{len(reviews)} saved Tabular tables",
            )

        if action == "sync_diligence":
            from cyrenza.cre.diligence import sync_material_variance_issues

            changed = await sync_material_variance_issues(
                ctx.db,
                deal=deal,
                created_by_user_id=ctx.user_id,
                professional_work_id=ctx.professional_work_id,
            )
            await ctx.db.commit()
            return ToolResult.success(
                {"deal_id": deal.id, "changed": changed},
                preview_text=f"Diligence register synchronized: {changed} changes",
            )

        if action == "create":
            title = str(args.get("title") or "").strip()
            row_type = str(args.get("row_subject_type") or "").strip()
            if not title or not row_type:
                return ToolResult.error(
                    "title and row_subject_type are required.",
                    code=ErrorCode.VALIDATION,
                )
            work = None
            if ctx.professional_work_id:
                work = await resolve_deal_work_projection(
                    ctx.db,
                    deal=deal,
                    professional_work_id=ctx.professional_work_id,
                )
                if (
                    work is None
                    or work.tenant_id != ctx.tenant_id
                    or work.deal_context_id != deal.id
                    or work.status in {"completed", "cancelled"}
                ):
                    return ToolResult.error(
                        "The active professional work cannot receive this review.",
                        code=ErrorCode.VALIDATION,
                    )
            source_strategy = str(
                args.get("source_strategy") or ("selected" if row_type == "custom" else "row_grouped")
            )
            if source_strategy not in {"selected", "all_deal_documents", "row_grouped"}:
                return ToolResult.error(
                    "Unsupported Tabular source strategy.",
                    code=ErrorCode.VALIDATION,
                )
            if work is None:
                assignment_type = {
                    "lease": "lease_review",
                    "tenant": "lease_review",
                    "financial_line": "operating_statement_review",
                    "period": "operating_statement_review",
                    "lender": "lender_comparison",
                    "bid": "bid_comparison",
                    "draw": "draw_review",
                }.get(row_type, "structured_evidence_review")
                work = await create_professional_work(
                    ctx.db,
                    deal=deal,
                    user_id=ctx.user_id,
                    assignment_type=assignment_type,
                    subject_type="deal",
                    title=title,
                    purpose=str(args.get("purpose") or f"Review {title} against the governed Deal evidence."),
                    instructions=args.get("instructions"),
                    expected_outputs=["saved_tabular_review"],
                    owner_user_id=ctx.user_id,
                )
            created_review = TabularTableRow(
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                deal_id=deal.id,
                professional_work_id=work.id,
                title=title,
                purpose=args.get("purpose"),
                table_kind="flexible",
                row_subject_type=row_type,
                instructions=args.get("instructions"),
                source_strategy=source_strategy,
                owner_user_id=ctx.user_id,
                created_by_user_id=ctx.user_id,
            )
            ctx.db.add(created_review)
            await ctx.db.flush()
            authority_work = await ctx.db.get(ProfessionalWorkRow, work.id)
            if authority_work is None:
                await ctx.db.rollback()
                return ToolResult.error(
                    "The Tabular work authority could not be established.",
                    code=ErrorCode.VALIDATION,
                )
            planned_columns = list(args.get("columns") or [])
            if planned_columns:
                from cyrenza.cre.tabular_structure import add_work_schedule_columns

                try:
                    await add_work_schedule_columns(
                        ctx.db,
                        work=authority_work,
                        review=created_review,
                        user_id=ctx.user_id,
                        definitions=[dict(definition) for definition in planned_columns],
                    )
                except ValueError as exc:
                    await ctx.db.rollback()
                    return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            await attach_component(
                ctx.db,
                work=work,
                component_type="tabular",
                component_id=created_review.id,
                role="primary",
                user_id=ctx.user_id,
            )
            await transition_professional_work(
                ctx.db,
                work=work,
                deal=deal,
                user_id=ctx.user_id,
                status="in_progress",
                change_summary="Tabular table opened",
            )
            record_activity(
                ctx.db,
                created_review,
                activity_type="review_created",
                actor_user_id=ctx.user_id,
                target_type="review",
                target_id=created_review.id,
                summary=f"Created Tabular table: {created_review.title}",
                metadata={"created_via": "assistant"},
            )
            composition = None
            if source_strategy != "selected":
                composition = await compose_review_rows(
                    ctx.db,
                    created_review,
                    user_id=ctx.user_id,
                    source_document_ids=list(args.get("source_document_ids") or []) or None,
                )
                from cyrenza.cre.tabular_structure import admit_deal_review_sources

                await admit_deal_review_sources(
                    ctx.db,
                    work=authority_work,
                    review=created_review,
                    user_id=ctx.user_id,
                    caller_role=ctx.tenant_role,
                )
            columns = list(
                (
                    await ctx.db.scalars(
                        select(TabularColumnRow)
                        .where(
                            TabularColumnRow.tabular_id == created_review.id,
                        )
                        .order_by(TabularColumnRow.position)
                    )
                ).all()
            )
            rows = list(
                (
                    await ctx.db.scalars(
                        select(TabularSubjectRow)
                        .where(
                            TabularSubjectRow.tabular_id == created_review.id,
                        )
                        .order_by(TabularSubjectRow.position)
                    )
                ).all()
            )
            cells = list(
                (
                    await ctx.db.scalars(
                        select(TabularCellRow).where(
                            TabularCellRow.tabular_id == created_review.id,
                        )
                    )
                ).all()
            )
            await ctx.db.commit()
            return ToolResult.success(
                {
                    "deal_id": deal.id,
                    "tabular_id": created_review.id,
                    "professional_work_id": work.id,
                    "title": created_review.title,
                    "status": created_review.status,
                    "composition": composition.__dict__ if composition else None,
                },
                preview_text=f"Created Tabular table: {created_review.title}",
                presentation=_tabular_presentation(
                    work=authority_work,
                    review=created_review,
                    columns=columns,
                    rows=rows,
                    cells=cells,
                ),
            )

        tabular_id = str(
            args.get("tabular_id") or (ctx.active_component_id if ctx.active_surface == "tabular" else "") or ""
        )
        review = await self._review(ctx, deal, tabular_id)
        if review is None:
            return ToolResult.error("Tabular table not found.", code=ErrorCode.NOT_FOUND)
        if action in {
            "compose",
            "attach_context",
            "update_cell",
            "review_cells",
            "add_column",
            "update_column",
            "delete_column",
            "add_row",
            "update_row",
            "delete_row",
            "add_source",
            "remove_source",
            "run",
        }:
            try:
                await require_mutable_tabular_work(ctx.db, review=review)
            except ProfessionalWorkConflictError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

        if action == "compose":
            try:
                composition = await compose_review_rows(
                    ctx.db,
                    review,
                    user_id=ctx.user_id,
                    source_document_ids=list(args.get("source_document_ids") or []) or None,
                )
                from cyrenza.cre.tabular_structure import admit_deal_review_sources

                authority_work = await ctx.db.get(
                    ProfessionalWorkRow,
                    review.professional_work_id,
                )
                if authority_work is None:
                    raise ValueError("The Tabular work authority could not be resolved")
                await admit_deal_review_sources(
                    ctx.db,
                    work=authority_work,
                    review=review,
                    user_id=ctx.user_id,
                    caller_role=ctx.tenant_role,
                )
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            await ctx.db.commit()
            return ToolResult.success(
                {
                    "tabular_id": review.id,
                    **composition.__dict__,
                },
                preview_text=f"Composed {composition.created_rows} Tabular subjects",
            )

        if action == "get_grid":
            authority_work = await ctx.db.get(ProfessionalWorkRow, review.professional_work_id)
            if authority_work is None:
                return ToolResult.error(
                    "The Tabular work authority could not be resolved.",
                    code=ErrorCode.PERMISSION,
                )
            columns = list(
                (
                    await ctx.db.scalars(
                        select(TabularColumnRow)
                        .where(
                            TabularColumnRow.tabular_id == review.id,
                        )
                        .order_by(TabularColumnRow.position)
                    )
                ).all()
            )
            rows = list(
                (
                    await ctx.db.scalars(
                        select(TabularSubjectRow)
                        .where(
                            TabularSubjectRow.tabular_id == review.id,
                        )
                        .order_by(TabularSubjectRow.position)
                        .limit(500)
                    )
                ).all()
            )
            cells = list(
                (
                    await ctx.db.scalars(
                        select(TabularCellRow).where(
                            TabularCellRow.tabular_id == review.id,
                        )
                    )
                ).all()
            )
            return ToolResult.success(
                {
                    "tabular_id": review.id,
                    "columns": [_column_payload(row) for row in columns],
                    "rows": [_row_payload(row) for row in rows],
                    "cells": [_cell_payload(row) for row in cells],
                },
                presentation=_tabular_presentation(
                    work=authority_work,
                    review=review,
                    columns=columns,
                    rows=rows,
                    cells=cells,
                ),
            )

        if action == "output_context":
            output_context = await build_tabular_output_context(ctx.db, review)
            return ToolResult.success(
                output_context,
                preview_text=(
                    f"Production-ready schedule: {review.title}"
                    if output_context["production_ready"]
                    else f"Schedule has {len(output_context['exceptions'])} matter(s) to resolve"
                ),
            )

        if action == "attach_context":
            try:
                attached = await _attach_verified_context(args, ctx, deal, review)
            except (ValueError, PermissionError) as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            await ctx.db.commit()
            return ToolResult.success(
                {
                    "tabular_id": review.id,
                    "attached_sources": attached,
                },
                preview_text=f"Attached {len(attached)} verified context source(s)",
            )

        if action == "update_cell":
            from cyrenza.cre.tabular_structure import update_work_schedule_cell

            authority_work = await ctx.db.get(ProfessionalWorkRow, review.professional_work_id)
            if (
                authority_work is None
                or authority_work.tenant_id != ctx.tenant_id
                or authority_work.workspace_id != ctx.workspace_id
                or authority_work.deal_context_id != deal.id
            ):
                return ToolResult.error(
                    "The Tabular work authority could not be resolved.",
                    code=ErrorCode.PERMISSION,
                )
            cell = await ctx.db.scalar(
                select(TabularCellRow)
                .where(
                    TabularCellRow.id == str(args.get("cell_id") or ""),
                    TabularCellRow.tabular_id == review.id,
                )
                .with_for_update()
            )
            if cell is None:
                return ToolResult.error("Tabular cell not found.", code=ErrorCode.NOT_FOUND)
            if "assigned_user_id" in args and args.get("assigned_user_id"):
                if not await _is_workspace_user(ctx, args["assigned_user_id"]):
                    return ToolResult.error(
                        "Assignee must belong to the Deal workspace.",
                        code=ErrorCode.VALIDATION,
                    )
            fields = {
                "value",
                "display_value",
                "review_status",
                "is_locked",
                "flag",
                "assigned_user_id",
            }.intersection(args)
            changes = {key: args[key] for key in fields.union({"reason"}) if key in args}
            expected_revision = args.get("expected_revision")
            changes["expected_revision"] = int(
                expected_revision if expected_revision is not None else cell.revision_number
            )
            try:
                cell = await update_work_schedule_cell(
                    ctx.db,
                    work=authority_work,
                    review=review,
                    cell_id=cell.id,
                    user_id=ctx.user_id,
                    changes=changes,
                    fields_set=fields,
                )
                await ctx.db.commit()
            except LookupError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.NOT_FOUND)
            except (ValueError, ProfessionalWorkConflictError) as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(_cell_payload(cell), preview_text="Tabular cell updated")

        if action == "review_cells":
            cell_ids = list(dict.fromkeys(args.get("cell_ids") or []))
            cells = list(
                (
                    await ctx.db.scalars(
                        select(TabularCellRow).where(
                            TabularCellRow.tabular_id == review.id,
                            TabularCellRow.id.in_(cell_ids or ["-"]),
                        )
                    )
                ).all()
            )
            if len(cells) != len(cell_ids):
                return ToolResult.error("Every cell must belong to this Review.", code=ErrorCode.VALIDATION)
            bulk_action = str(args.get("bulk_action") or "")
            if (
                bulk_action == "assign"
                and args.get("assigned_user_id")
                and not await _is_workspace_user(ctx, args["assigned_user_id"])
            ):
                return ToolResult.error("Assignee must belong to the Deal workspace.", code=ErrorCode.VALIDATION)
            if bulk_action not in {
                "review",
                "verify",
                "reject",
                "lock",
                "unlock",
                "assign",
                "flag",
                "clear_flag",
            }:
                return ToolResult.error("Unsupported cell review action.", code=ErrorCode.VALIDATION)
            if bulk_action == "verify" and any(
                cell.review_status != "reviewed" or cell.reviewed_by_user_id == ctx.user_id for cell in cells
            ):
                return ToolResult.error(
                    "Verification requires every cell to have been reviewed by a different reviewer.",
                    code=ErrorCode.VALIDATION,
                )
            if bulk_action == "lock" and any(cell.review_status != "verified" for cell in cells):
                return ToolResult.error(
                    "Only verified cells can be locked.",
                    code=ErrorCode.VALIDATION,
                )
            for cell in cells:
                if bulk_action == "review":
                    cell.review_status = "reviewed"
                    cell.reviewed_by_user_id = ctx.user_id
                    cell.reviewed_at = utcnow()
                elif bulk_action == "verify":
                    cell.review_status = "verified"
                    cell.verified_by_user_id = ctx.user_id
                    cell.verified_at = utcnow()
                elif bulk_action == "reject":
                    cell.review_status = "rejected"
                    cell.reviewed_by_user_id = ctx.user_id
                    cell.reviewed_at = utcnow()
                elif bulk_action == "lock":
                    cell.is_locked = True
                elif bulk_action == "unlock":
                    cell.is_locked = False
                elif bulk_action == "assign":
                    cell.assigned_user_id = args.get("assigned_user_id")
                elif bulk_action == "flag":
                    cell.flag = args.get("flag") or "attention"
                elif bulk_action == "clear_flag":
                    cell.flag = None
            record_activity(
                ctx.db,
                review,
                activity_type=f"cells_{bulk_action}",
                actor_user_id=ctx.user_id,
                target_type="review",
                target_id=review.id,
                summary=f"Applied {bulk_action} to {len(cells)} cells",
                metadata={"cell_ids": cell_ids, "note": args.get("reason")},
            )
            await ctx.db.commit()
            return ToolResult.success({"updated": len(cells), "action": bulk_action})

        if action == "add_comment":
            body = str(args.get("comment") or "").strip()
            if not body:
                return ToolResult.error("Comment text is required.", code=ErrorCode.VALIDATION)
            target_ids = (
                (TabularSubjectRow.id, TabularSubjectRow.tabular_id, args.get("row_id")),
                (TabularColumnRow.id, TabularColumnRow.tabular_id, args.get("column_id")),
                (TabularCellRow.id, TabularCellRow.tabular_id, args.get("cell_id")),
            )
            for identifier_column, review_column, identifier in target_ids:
                if (
                    identifier
                    and await ctx.db.scalar(
                        select(identifier_column).where(
                            identifier_column == identifier,
                            review_column == review.id,
                        )
                    )
                    is None
                ):
                    return ToolResult.error("Comment target does not belong to this Review.", code=ErrorCode.VALIDATION)
            created_comment = TabularCommentRow(
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                deal_id=deal.id,
                tabular_id=review.id,
                row_id=args.get("row_id"),
                column_id=args.get("column_id"),
                cell_id=args.get("cell_id"),
                body=body,
                created_by_user_id=ctx.user_id,
            )
            ctx.db.add(created_comment)
            await ctx.db.commit()
            return ToolResult.success(_comment_payload(created_comment))

        if action == "resolve_comment":
            resolved_comment = await ctx.db.scalar(
                select(TabularCommentRow).where(
                    TabularCommentRow.id == str(args.get("comment_id") or ""),
                    TabularCommentRow.tabular_id == review.id,
                )
            )
            if resolved_comment is None:
                return ToolResult.error("Tabular comment not found.", code=ErrorCode.NOT_FOUND)
            resolved_comment.status = "resolved"
            resolved_comment.resolved_by_user_id = ctx.user_id
            resolved_comment.resolved_at = utcnow()
            await ctx.db.commit()
            return ToolResult.success(_comment_payload(resolved_comment))

        if action == "promote":
            cell = await ctx.db.scalar(
                select(TabularCellRow).where(
                    TabularCellRow.id == str(args.get("cell_id") or ""),
                    TabularCellRow.tabular_id == review.id,
                )
            )
            if cell is None:
                return ToolResult.error("Tabular cell not found.", code=ErrorCode.NOT_FOUND)
            try:
                field = await promote_cell(
                    ctx.db,
                    cell,
                    canonical_key=str(args.get("canonical_key") or ""),
                    scope_type=str(args.get("scope_type") or "deal"),
                    scope_id=args.get("scope_id"),
                    data_type=str(args.get("data_type") or "text"),
                    unit=args.get("unit"),
                    currency=args.get("currency"),
                    user_id=ctx.user_id,
                )
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            record_activity(
                ctx.db,
                review,
                activity_type="cell_promoted",
                actor_user_id=ctx.user_id,
                target_type="cell",
                target_id=cell.id,
                summary=f"Promoted verified value to {field.canonical_key}",
                metadata={"extracted_field_id": field.id},
            )
            await ctx.db.commit()
            return ToolResult.success(
                {
                    "cell_id": cell.id,
                    "extracted_field_id": field.id,
                    "canonical_key": field.canonical_key,
                    "promoted": True,
                }
            )

        if action == "list_templates":
            templates = list(
                (
                    await ctx.db.scalars(
                        select(FirmTabularTemplateRow)
                        .where(
                            FirmTabularTemplateRow.tenant_id == ctx.tenant_id,
                            FirmTabularTemplateRow.workspace_id == ctx.workspace_id,
                            FirmTabularTemplateRow.is_active.is_(True),
                        )
                        .order_by(FirmTabularTemplateRow.name)
                    )
                ).all()
            )
            return ToolResult.success({"templates": [_template_payload(row) for row in templates]})

        if action == "save_template":
            name = str(args.get("template_name") or review.title).strip()
            columns = list(
                (
                    await ctx.db.scalars(
                        select(TabularColumnRow)
                        .where(
                            TabularColumnRow.tabular_id == review.id,
                        )
                        .order_by(TabularColumnRow.position)
                    )
                ).all()
            )
            key_by_id = {row.id: row.key for row in columns}
            definitions = []
            for row in columns:
                definitions.append(
                    {
                        "key": row.key,
                        "label": row.label,
                        "instruction": row.instruction,
                        "data_type": row.data_type,
                        "mode": row.mode,
                        "is_required": row.is_required,
                        "format_config": row.format_config or {},
                        "dependency_column_keys": [key_by_id[item] for item in row.dependency_column_ids or []],
                        "calculation": _replace_column_ids(row.calculation or {}, key_by_id),
                        "conditions": _replace_column_ids(row.conditions or [], key_by_id),
                    }
                )
            version = (
                int(
                    (
                        await ctx.db.scalar(
                            select(
                                func.coalesce(
                                    func.max(FirmTabularTemplateRow.version),
                                    0,
                                )
                            ).where(
                                FirmTabularTemplateRow.workspace_id == ctx.workspace_id,
                                FirmTabularTemplateRow.name == name,
                            )
                        )
                    )
                    or 0
                )
                + 1
            )
            template = FirmTabularTemplateRow(
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                name=name,
                purpose=review.purpose,
                row_subject_type=review.row_subject_type,
                instructions=review.instructions,
                source_strategy=review.source_strategy,
                column_definitions=definitions,
                version=version,
                created_by_user_id=ctx.user_id,
            )
            ctx.db.add(template)
            await ctx.db.commit()
            return ToolResult.success(_template_payload(template), preview_text=f"Saved firm template: {name}")

        if action == "export_ready":
            cells = list(
                (
                    await ctx.db.scalars(
                        select(TabularCellRow).where(
                            TabularCellRow.tabular_id == review.id,
                        )
                    )
                ).all()
            )
            return ToolResult.success(
                {
                    "tabular_id": review.id,
                    "export_path": f"/api/backend/v1/deals/{deal.id}/tabular-reviews/{review.id}/export",
                    "ready": bool(cells) and not any(cell.execution_status in {"queued", "running"} for cell in cells),
                    "includes": [
                        "displayed values",
                        "corrections",
                        "review state",
                        "source references",
                        "comments",
                        "review metadata",
                    ],
                }
            )

        if action in {"update_column", "delete_column", "update_row", "delete_row"}:
            from cyrenza.cre.tabular_structure import (
                delete_work_schedule_column,
                delete_work_schedule_row,
                update_work_schedule_column,
                update_work_schedule_row,
            )

            authority_work = await ctx.db.get(ProfessionalWorkRow, review.professional_work_id)
            if (
                authority_work is None
                or authority_work.tenant_id != ctx.tenant_id
                or authority_work.workspace_id != ctx.workspace_id
                or authority_work.deal_context_id != deal.id
            ):
                return ToolResult.error(
                    "The Tabular work authority could not be resolved.",
                    code=ErrorCode.PERMISSION,
                )
            try:
                if action == "update_column":
                    definition = dict(args.get("column") or {})
                    definition["expected_version"] = int(
                        args.get("expected_version") or definition.get("expected_version") or 0
                    )
                    column = await update_work_schedule_column(
                        ctx.db,
                        work=authority_work,
                        review=review,
                        column_id=str(args.get("column_id") or ""),
                        user_id=ctx.user_id,
                        changes=definition,
                    )
                    await ctx.db.commit()
                    return ToolResult.success(
                        {
                            "professional_work_id": authority_work.id,
                            "tabular_id": review.id,
                            "column": _column_payload(column),
                        },
                        preview_text=f"Updated {column.label}",
                    )
                if action == "delete_column":
                    await delete_work_schedule_column(
                        ctx.db,
                        work=authority_work,
                        review=review,
                        column_id=str(args.get("column_id") or ""),
                        user_id=ctx.user_id,
                    )
                    await ctx.db.commit()
                    return ToolResult.success(
                        {
                            "professional_work_id": authority_work.id,
                            "tabular_id": review.id,
                            "deleted_column_id": str(args.get("column_id") or ""),
                        },
                        preview_text="Deleted Tabular column",
                    )
                if action == "update_row":
                    definition = dict(args.get("row") or {})
                    definition["expected_version"] = int(
                        args.get("expected_version") or definition.get("expected_version") or 0
                    )
                    updated_row = await update_work_schedule_row(
                        ctx.db,
                        work=authority_work,
                        review=review,
                        row_id=str(args.get("row_id") or ""),
                        user_id=ctx.user_id,
                        changes=definition,
                    )
                    await ctx.db.commit()
                    return ToolResult.success(
                        {
                            "professional_work_id": authority_work.id,
                            "tabular_id": review.id,
                            "row": _row_payload(updated_row),
                        },
                        preview_text=f"Updated {updated_row.label}",
                    )
                await delete_work_schedule_row(
                    ctx.db,
                    work=authority_work,
                    review=review,
                    row_id=str(args.get("row_id") or ""),
                    user_id=ctx.user_id,
                )
                await ctx.db.commit()
                return ToolResult.success(
                    {
                        "professional_work_id": authority_work.id,
                        "tabular_id": review.id,
                        "deleted_row_id": str(args.get("row_id") or ""),
                    },
                    preview_text="Deleted Tabular row",
                )
            except LookupError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.NOT_FOUND)
            except (ValueError, ProfessionalWorkConflictError) as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

        if action == "add_column":
            from cyrenza.cre.tabular_structure import add_work_schedule_column

            authority_work = await ctx.db.get(ProfessionalWorkRow, review.professional_work_id)
            if (
                authority_work is None
                or authority_work.tenant_id != ctx.tenant_id
                or authority_work.workspace_id != ctx.workspace_id
                or authority_work.deal_context_id != deal.id
            ):
                return ToolResult.error(
                    "The Tabular work authority could not be resolved.",
                    code=ErrorCode.PERMISSION,
                )
            definition = dict(args.get("column") or {})
            if not definition.get("key") or not definition.get("label"):
                return ToolResult.error("Column key and label are required.", code=ErrorCode.VALIDATION)
            definition.setdefault("data_type", "text")
            definition.setdefault("format_config", {})
            definition.setdefault("dependency_column_ids", [])
            definition.setdefault("dependency_column_keys", [])
            definition.setdefault("calculation", {})
            definition.setdefault("conditions", [])
            definition.setdefault("is_required", False)
            try:
                column = await add_work_schedule_column(
                    ctx.db,
                    work=authority_work,
                    review=review,
                    user_id=ctx.user_id,
                    definition=definition,
                )
                await ctx.db.commit()
            except (ValueError, ProfessionalWorkConflictError) as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": authority_work.id,
                    "tabular_id": review.id,
                    "column_id": column.id,
                    "key": column.key,
                    "mode": column.mode,
                },
                preview_text=f"Added Tabular column: {column.label}",
            )

        if action == "add_row":
            from cyrenza.cre.tabular_structure import add_deal_schedule_row

            authority_work = await ctx.db.get(ProfessionalWorkRow, review.professional_work_id)
            if (
                authority_work is None
                or authority_work.tenant_id != ctx.tenant_id
                or authority_work.workspace_id != ctx.workspace_id
                or authority_work.deal_context_id != deal.id
            ):
                return ToolResult.error(
                    "The Tabular work authority could not be resolved.",
                    code=ErrorCode.PERMISSION,
                )
            definition = dict(args.get("row") or {})
            label = str(definition.get("label") or "").strip()
            record_key = str(definition.get("record_key") or "").strip()
            document_ids = list(definition.get("source_document_ids") or [])
            if not label or not record_key:
                return ToolResult.error("Row label and record_key are required.", code=ErrorCode.VALIDATION)
            documents = list(
                (
                    await ctx.db.scalars(
                        select(DealDocumentRow).where(
                            DealDocumentRow.deal_id == deal.id,
                            DealDocumentRow.id.in_(document_ids or ["-"]),
                        )
                    )
                ).all()
            )
            if len(documents) != len(set(document_ids)):
                return ToolResult.error(
                    "Every selected source must belong to the active Deal.",
                    code=ErrorCode.VALIDATION,
                )
            try:
                subject_row = await add_deal_schedule_row(
                    ctx.db,
                    work=authority_work,
                    review=review,
                    user_id=ctx.user_id,
                    caller_role=ctx.tenant_role,
                    definition={**definition, "label": label, "record_key": record_key},
                    documents=documents,
                )
                await ctx.db.commit()
            except (ValueError, ProfessionalWorkConflictError) as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": authority_work.id,
                    "tabular_id": review.id,
                    "row_id": subject_row.id,
                    "source_count": len(documents),
                },
                preview_text=f"Added Tabular row: {subject_row.label}",
            )

        if action == "add_source":
            from cyrenza.cre.tabular_structure import bind_deal_schedule_source

            authority_work = await ctx.db.get(ProfessionalWorkRow, review.professional_work_id)
            if (
                authority_work is None
                or authority_work.tenant_id != ctx.tenant_id
                or authority_work.workspace_id != ctx.workspace_id
                or authority_work.deal_context_id != deal.id
            ):
                return ToolResult.error(
                    "The Tabular work authority could not be resolved.",
                    code=ErrorCode.PERMISSION,
                )
            row_id = str(args.get("row_id") or "")
            document_id = str(args.get("deal_document_id") or "")
            source_row = await ctx.db.scalar(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.id == row_id,
                    TabularSubjectRow.tabular_id == review.id,
                )
            )
            source_document = await ctx.db.scalar(
                select(DealDocumentRow).where(
                    DealDocumentRow.id == document_id,
                    DealDocumentRow.deal_id == deal.id,
                )
            )
            if source_row is None or source_document is None:
                return ToolResult.error(
                    "The selected row and source must belong to the active Deal Review.",
                    code=ErrorCode.VALIDATION,
                )
            existing_source = await ctx.db.scalar(
                select(TabularSubjectSourceRow.id).where(
                    TabularSubjectSourceRow.row_id == source_row.id,
                    TabularSubjectSourceRow.deal_document_id == source_document.id,
                )
            )
            if existing_source is not None:
                return ToolResult.error(
                    "That Deal source is already linked to the row.",
                    code=ErrorCode.VALIDATION,
                )
            try:
                source, evidence = await bind_deal_schedule_source(
                    ctx.db,
                    work=authority_work,
                    review=review,
                    row=source_row,
                    document=source_document,
                    user_id=ctx.user_id,
                    caller_role=ctx.tenant_role,
                    source_role=str(args.get("source_role") or "reference"),
                    source_locator=dict(args.get("source_locator") or {}),
                )
                await ctx.db.commit()
            except IntegrityError:
                await ctx.db.rollback()
                return ToolResult.error(
                    "That Deal source is already linked to the row.",
                    code=ErrorCode.VALIDATION,
                )
            except (ValueError, ProfessionalWorkConflictError) as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": authority_work.id,
                    "tabular_id": review.id,
                    "row_id": source_row.id,
                    "source_id": source.id,
                    "deal_document_id": source_document.id,
                    "work_evidence_id": evidence.id,
                },
                preview_text=f"Linked evidence to {source_row.label}",
            )

        if action == "remove_source":
            from cyrenza.cre.tabular_structure import unbind_deal_schedule_source

            authority_work = await ctx.db.get(ProfessionalWorkRow, review.professional_work_id)
            row = await ctx.db.scalar(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.id == str(args.get("row_id") or ""),
                    TabularSubjectRow.tabular_id == review.id,
                )
            )
            source_link = await ctx.db.scalar(
                select(TabularSubjectSourceRow).where(
                    TabularSubjectSourceRow.id == str(args.get("source_id") or ""),
                    TabularSubjectSourceRow.tabular_id == review.id,
                    TabularSubjectSourceRow.row_id == str(args.get("row_id") or ""),
                )
            )
            if authority_work is None:
                return ToolResult.error(
                    "The Tabular work authority could not be resolved.",
                    code=ErrorCode.PERMISSION,
                )
            if row is None or source_link is None:
                return ToolResult.error("Tabular row source not found.", code=ErrorCode.NOT_FOUND)
            try:
                await unbind_deal_schedule_source(
                    ctx.db,
                    work=authority_work,
                    review=review,
                    row=row,
                    source=source_link,
                    user_id=ctx.user_id,
                )
                await ctx.db.commit()
            except (ValueError, ProfessionalWorkConflictError) as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": authority_work.id,
                    "tabular_id": review.id,
                    "row_id": row.id,
                    "removed_source_id": source_link.id,
                },
                preview_text=f"Removed evidence from {row.label}",
            )

        if action == "run":
            idempotency_key = str(args.get("idempotency_key") or uuid.uuid4())
            existing = await ctx.db.scalar(
                select(TabularRunRow).where(
                    TabularRunRow.tabular_id == review.id,
                    TabularRunRow.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                run = existing
                if run.status != "queued":
                    return ToolResult.success(
                        {
                            "tabular_id": review.id,
                            "run_id": run.id,
                            "status": run.status,
                            "completed_cells": run.completed_cells,
                            "failed_cells": run.failed_cells,
                            "skipped_cells": run.skipped_cells,
                        },
                        preview_text=f"Tabular run {run.status}",
                    )
            else:
                columns = list(
                    (
                        await ctx.db.scalars(
                            select(TabularColumnRow).where(
                                TabularColumnRow.tabular_id == review.id,
                            )
                        )
                    ).all()
                )
                rows = list(
                    (
                        await ctx.db.scalars(
                            select(TabularSubjectRow).where(
                                TabularSubjectRow.tabular_id == review.id,
                            )
                        )
                    ).all()
                )
                selected_columns = set(args.get("column_ids") or [item.id for item in columns])
                selected_rows = set(args.get("row_ids") or [item.id for item in rows])
                executable = [item.id for item in columns if item.id in selected_columns and item.mode != "manual"]
                if not executable or not selected_rows:
                    return ToolResult.error(
                        "The Review needs executable columns and rows.",
                        code=ErrorCode.VALIDATION,
                    )
                run = TabularRunRow(
                    tenant_id=ctx.tenant_id,
                    workspace_id=ctx.workspace_id,
                    deal_id=deal.id,
                    tabular_id=review.id,
                    idempotency_key=idempotency_key,
                    target_column_ids=executable,
                    target_row_ids=list(selected_rows),
                    total_cells=len(executable) * len(selected_rows),
                    created_by_user_id=ctx.user_id,
                )
                ctx.db.add(run)
                await ctx.db.commit()
            await ctx.emit_progress(
                phase="tabular_execution",
                percent=0,
                message=f"Running {review.title}",
            )

            async def stream_run_event(
                event_type: str,
                payload: dict[str, Any],
            ) -> None:
                total = max(1, int(payload.get("total_cells") or run.total_cells or 1))
                processed = int(payload.get("completed_cells") or 0) + int(payload.get("failed_cells") or 0)
                percent = 100.0 if event_type == "run_completed" else (processed / total) * 100
                messages = {
                    "run_started": f"Preparing {total} cells",
                    "cell_completed": f"Established {processed} of {total} cells",
                    "cell_failed": f"Processed {processed} of {total} cells; an exception needs attention",
                    "run_cancelled": "Tabular execution cancelled",
                    "run_completed": f"{processed} of {total} cells processed",
                }
                await ctx.emit_progress(
                    phase=f"tabular_{event_type}",
                    percent=percent,
                    message=messages.get(event_type, f"Processing {review.title}"),
                )

            try:
                run = await execute_run(
                    ctx.db,
                    run.id,
                    event_callback=stream_run_event,
                )
            # rationale: Assistant tool execution is a provider boundary; convert any
            # unexpected adapter failure into a durable failed run and typed ToolResult.
            except Exception as exc:
                await ctx.db.rollback()
                await fail_run(ctx.db, run.id, exc)
                return ToolResult.error(
                    f"Tabular run failed: {exc}",
                    code=ErrorCode.INTERNAL,
                )
            await ctx.emit_progress(
                phase="tabular_execution",
                percent=100,
                message=f"{run.completed_cells} cells completed",
            )
            authority_work = await ctx.db.get(ProfessionalWorkRow, review.professional_work_id)
            columns = list(
                (
                    await ctx.db.scalars(
                        select(TabularColumnRow)
                        .where(
                            TabularColumnRow.tabular_id == review.id,
                        )
                        .order_by(TabularColumnRow.position)
                    )
                ).all()
            )
            rows = list(
                (
                    await ctx.db.scalars(
                        select(TabularSubjectRow)
                        .where(
                            TabularSubjectRow.tabular_id == review.id,
                        )
                        .order_by(TabularSubjectRow.position)
                    )
                ).all()
            )
            cells = list(
                (
                    await ctx.db.scalars(
                        select(TabularCellRow).where(
                            TabularCellRow.tabular_id == review.id,
                        )
                    )
                ).all()
            )
            return ToolResult.success(
                {
                    "tabular_id": review.id,
                    "run_id": run.id,
                    "status": run.status,
                    "completed_cells": run.completed_cells,
                    "failed_cells": run.failed_cells,
                    "skipped_cells": run.skipped_cells,
                },
                preview_text=f"Tabular run {run.status}",
                presentation=(
                    _tabular_presentation(
                        work=authority_work,
                        review=review,
                        columns=columns,
                        rows=rows,
                        cells=cells,
                    )
                    if authority_work is not None
                    else None
                ),
            )

        cells = list(
            (
                await ctx.db.scalars(
                    select(TabularCellRow).where(
                        TabularCellRow.tabular_id == review.id,
                    )
                )
            ).all()
        )
        if action == "summarize":
            return ToolResult.success(
                {
                    "tabular_id": review.id,
                    "title": review.title,
                    "status": review.status,
                    "cell_count": len(cells),
                    "completed": sum(item.execution_status == "completed" for item in cells),
                    "failed": sum(item.execution_status == "failed" for item in cells),
                    "stale": sum(item.is_stale for item in cells),
                    "verified": sum(item.review_status == "verified" for item in cells),
                    "flagged": sum(item.flag is not None for item in cells),
                    "values": [
                        {
                            "cell_id": item.id,
                            "row_id": item.row_id,
                            "column_id": item.column_id,
                            "display_value": item.display_value,
                            "review_status": item.review_status,
                        }
                        for item in cells[:200]
                    ],
                },
                preview_text=f"Tabular summary: {review.title}",
            )
        if action == "propose_promotion":
            cell_id = str(args.get("cell_id") or "")
            promotion_cell = next((item for item in cells if item.id == cell_id), None)
            if promotion_cell is None:
                return ToolResult.error("Tabular cell not found.", code=ErrorCode.NOT_FOUND)
            return ToolResult.success(
                {
                    "tabular_id": review.id,
                    "cell_id": promotion_cell.id,
                    "canonical_key": args.get("canonical_key"),
                    "eligible": (promotion_cell.review_status == "verified" and promotion_cell.is_locked),
                    "requirements": {
                        "verified": promotion_cell.review_status == "verified",
                        "locked": promotion_cell.is_locked,
                        "explicit_user_confirmation_required": True,
                    },
                },
                preview_text="Prepared authoritative Deal-value promotion proposal",
            )
        return ToolResult.error("Unsupported Tabular action.", code=ErrorCode.VALIDATION)

    async def _execute_work_schedule(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
        action: str,
    ) -> ToolResult:
        """Use the same Tabular engine when Work has no Deal context."""
        from cyrenza.cre.tabular_structure import (
            add_work_schedule_column,
            add_work_schedule_row,
            bind_work_evidence,
            create_work_schedule,
            delete_work_schedule_column,
            delete_work_schedule_row,
            sync_work_evidence_rows,
            unbind_work_evidence,
            update_work_schedule_cell,
            update_work_schedule_column,
            update_work_schedule_row,
        )
        from cyrenza.cre.work_authority import get_authorized_work

        if not ctx.professional_work_id:
            return ToolResult.error(
                "professional_work_id is required for Tabular work.",
                code=ErrorCode.VALIDATION,
            )
        try:
            work = await get_authorized_work(
                ctx.db,
                work_id=ctx.professional_work_id,
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                caller_role=ctx.tenant_role,
            )
            role = await resolve_actor_workspace_role(
                ctx.db,
                tenant_id=ctx.tenant_id,
                workspace_id=work.workspace_id,
                user_id=ctx.user_id,
                tenant_role=ctx.tenant_role,
            )
        except (ValueError, PermissionError) as exc:
            return ToolResult.error(str(exc), code=ErrorCode.PERMISSION)
        if work.workspace_id != ctx.workspace_id:
            return ToolResult.error("Professional Work is outside the active workspace.", code=ErrorCode.PERMISSION)
        editable = role in {"owner", "admin", "editor"}
        if action == "plan":
            from cyrenza.cre.tabular_planner import plan_tabular

            try:
                plan = plan_tabular(
                    objective=str(args.get("purpose") or args.get("instructions") or args.get("title") or ""),
                    deal_type=(str(args.get("deal_type")) if args.get("deal_type") else None),
                    asset_class=(str(args.get("asset_class")) if args.get("asset_class") else None),
                    row_subject_type=(str(args.get("row_subject_type")) if args.get("row_subject_type") else None),
                    requested_columns=list(args.get("columns") or []) or None,
                    assignment_type=work.assignment_type,
                )
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "title": plan.title,
                    "objective": plan.objective,
                    "plan_kind": plan.plan_kind,
                    "row_subject_type": plan.row_subject_type,
                    "columns": plan.columns,
                    "rationale": plan.rationale,
                },
                preview_text=f"Planned {plan.title}",
            )
        if action == "list":
            reviews = list(
                (
                    await ctx.db.scalars(
                        select(TabularTableRow)
                        .where(
                            TabularTableRow.professional_work_id == work.id,
                            TabularTableRow.status != "archived",
                        )
                        .order_by(TabularTableRow.updated_at.desc())
                    )
                ).all()
            )
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "reviews": [
                        {"tabular_id": row.id, "title": row.title, "status": row.status, "version": row.version}
                        for row in reviews
                    ],
                }
            )
        if action == "create":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            title = str(args.get("title") or "").strip()
            raw_columns = list(args.get("columns") or ([args["column"]] if args.get("column") else []))
            columns: list[dict[str, Any]] = []
            for raw in raw_columns:
                definition = dict(raw)
                try:
                    validate_column_definition(
                        mode=str(definition.get("mode") or ""),
                        data_type=str(definition.get("data_type") or "text"),
                        instruction=definition.get("instruction"),
                        dependencies=list(definition.get("dependency_column_keys") or []),
                        calculation=dict(definition.get("calculation") or {}),
                        conditions=list(definition.get("conditions") or []),
                    )
                except ValueError as exc:
                    return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
                if not definition.get("key") or not definition.get("label"):
                    return ToolResult.error("Every column requires a key and label.", code=ErrorCode.VALIDATION)
                columns.append(
                    {
                        key: definition.get(key)
                        for key in (
                            "key",
                            "label",
                            "instruction",
                            "data_type",
                            "mode",
                            "is_required",
                            "format_config",
                            "dependency_column_keys",
                            "calculation",
                            "conditions",
                        )
                        if key in definition
                    }
                )
            if not title or not columns:
                return ToolResult.error("A title and typed columns are required.", code=ErrorCode.VALIDATION)
            try:
                review = await create_work_schedule(
                    ctx.db,
                    work=work,
                    user_id=ctx.user_id,
                    title=title,
                    columns=columns,
                    purpose=str(args.get("purpose") or "") or None,
                    instructions=str(args.get("instructions") or "") or None,
                    row_subject_type=str(args.get("row_subject_type") or "document"),
                    source_strategy=str(args.get("source_strategy") or "work_evidence"),
                    rows=list(args.get("rows") or ([args["row"]] if args.get("row") else [])),
                )
                if (
                    work.deal_context_id is not None
                    and review.source_strategy
                    in {"all_deal_documents", "row_grouped"}
                ):
                    await compose_review_rows(
                        ctx.db,
                        review,
                        user_id=ctx.user_id,
                        source_document_ids=(
                            list(args.get("source_document_ids") or []) or None
                        ),
                    )
                    from cyrenza.cre.tabular_structure import (
                        admit_deal_review_sources,
                    )

                    await admit_deal_review_sources(
                        ctx.db,
                        work=work,
                        review=review,
                        user_id=ctx.user_id,
                        caller_role=ctx.tenant_role,
                    )
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            presentation_columns = list(
                (
                    await ctx.db.scalars(
                        select(TabularColumnRow)
                        .where(TabularColumnRow.tabular_id == review.id)
                        .order_by(TabularColumnRow.position)
                    )
                ).all()
            )
            presentation_rows = list(
                (
                    await ctx.db.scalars(
                        select(TabularSubjectRow)
                        .where(TabularSubjectRow.tabular_id == review.id)
                        .order_by(TabularSubjectRow.position)
                    )
                ).all()
            )
            presentation_cells = list(
                (
                    await ctx.db.scalars(
                        select(TabularCellRow).where(
                            TabularCellRow.tabular_id == review.id,
                        )
                    )
                ).all()
            )
            await ctx.db.commit()
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "title": review.title,
                    "status": review.status,
                },
                preview_text=f"Created source-connected schedule: {review.title}",
                presentation=_tabular_presentation(
                    work=work,
                    review=review,
                    columns=presentation_columns,
                    rows=presentation_rows,
                    cells=presentation_cells,
                ),
            )
        tabular_id = str(
            args.get("tabular_id") or (ctx.active_component_id if ctx.active_surface == "tabular" else "") or ""
        )
        loaded_review = await ctx.db.scalar(
            select(TabularTableRow).where(
                TabularTableRow.id == tabular_id,
                TabularTableRow.professional_work_id == work.id,
                TabularTableRow.tenant_id == work.tenant_id,
                TabularTableRow.workspace_id == work.workspace_id,
            )
        )
        if loaded_review is None:
            return ToolResult.error("Tabular result not found.", code=ErrorCode.NOT_FOUND)
        review = loaded_review
        if action == "add_column":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            definition = dict(args.get("column") or {})
            if not definition.get("key") or not definition.get("label"):
                return ToolResult.error("A typed column definition is required.", code=ErrorCode.VALIDATION)
            definition.setdefault("data_type", "text")
            definition.setdefault("format_config", {})
            definition.setdefault("dependency_column_ids", [])
            definition.setdefault("calculation", {})
            definition.setdefault("conditions", [])
            definition.setdefault("is_required", False)
            try:
                column = await add_work_schedule_column(
                    ctx.db,
                    work=work,
                    review=review,
                    user_id=ctx.user_id,
                    definition=definition,
                )
                await ctx.db.commit()
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "column": _column_payload(column),
                },
                preview_text=f"Added {column.label}",
                presentation=_tabular_presentation(
                    work=work,
                    review=review,
                    columns=[column],
                    rows=[],
                    cells=[],
                ),
            )
        if action == "update_column":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            definition = dict(args.get("column") or {})
            definition["expected_version"] = int(
                args.get("expected_version") or definition.get("expected_version") or 0
            )
            try:
                column = await update_work_schedule_column(
                    ctx.db,
                    work=work,
                    review=review,
                    column_id=str(args.get("column_id") or ""),
                    user_id=ctx.user_id,
                    changes=definition,
                )
                await ctx.db.commit()
            except LookupError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.NOT_FOUND)
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "column": _column_payload(column),
                },
                preview_text=f"Updated {column.label}",
                presentation=_tabular_presentation(
                    work=work,
                    review=review,
                    columns=[column],
                    rows=[],
                    cells=[],
                ),
            )
        if action == "delete_column":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            column_id = str(args.get("column_id") or "")
            try:
                await delete_work_schedule_column(
                    ctx.db,
                    work=work,
                    review=review,
                    column_id=column_id,
                    user_id=ctx.user_id,
                )
                await ctx.db.commit()
            except LookupError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.NOT_FOUND)
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "deleted_column_id": column_id,
                },
                preview_text="Deleted Tabular column",
            )
        if action == "add_row":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            definition = dict(args.get("row") or {})
            if args.get("work_evidence_ids") and not definition.get("work_evidence_ids"):
                definition["work_evidence_ids"] = list(args["work_evidence_ids"])
            if not definition.get("record_key") or not definition.get("label"):
                return ToolResult.error("A professional row definition is required.", code=ErrorCode.VALIDATION)
            definition.setdefault("subject_type", review.row_subject_type)
            try:
                row = await add_work_schedule_row(
                    ctx.db,
                    work=work,
                    review=review,
                    user_id=ctx.user_id,
                    definition=definition,
                )
                await ctx.db.commit()
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "row": _row_payload(row),
                },
                preview_text=f"Added {row.label}",
                presentation=_tabular_presentation(
                    work=work,
                    review=review,
                    columns=[],
                    rows=[row],
                    cells=[],
                ),
            )
        if action == "update_row":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            definition = dict(args.get("row") or {})
            definition["expected_version"] = int(
                args.get("expected_version") or definition.get("expected_version") or 0
            )
            if definition.get("assigned_user_id") and not await _is_workspace_user(ctx, definition["assigned_user_id"]):
                return ToolResult.error("Assignee must belong to the workspace.", code=ErrorCode.VALIDATION)
            try:
                row = await update_work_schedule_row(
                    ctx.db,
                    work=work,
                    review=review,
                    row_id=str(args.get("row_id") or ""),
                    user_id=ctx.user_id,
                    changes=definition,
                )
                await ctx.db.commit()
            except LookupError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.NOT_FOUND)
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "row": _row_payload(row),
                },
                preview_text=f"Updated {row.label}",
                presentation=_tabular_presentation(
                    work=work,
                    review=review,
                    columns=[],
                    rows=[row],
                    cells=[],
                ),
            )
        if action == "delete_row":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            row_id = str(args.get("row_id") or "")
            try:
                await delete_work_schedule_row(
                    ctx.db,
                    work=work,
                    review=review,
                    row_id=row_id,
                    user_id=ctx.user_id,
                )
                await ctx.db.commit()
            except LookupError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.NOT_FOUND)
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "deleted_row_id": row_id,
                },
                preview_text="Deleted Tabular row",
            )
        if action == "add_source":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            added_row = await ctx.db.scalar(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.id == str(args.get("row_id") or ""),
                    TabularSubjectRow.tabular_id == review.id,
                )
            )
            if added_row is None:
                return ToolResult.error("Tabular row not found.", code=ErrorCode.NOT_FOUND)
            evidence_id = str(args.get("work_evidence_id") or "")
            if not evidence_id:
                return ToolResult.error("An admitted Work evidence ID is required.", code=ErrorCode.VALIDATION)
            try:
                added = await bind_work_evidence(
                    ctx.db,
                    work=work,
                    review=review,
                    row=added_row,
                    evidence_ids=[evidence_id],
                    user_id=ctx.user_id,
                )
                await ctx.db.commit()
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "row_id": added_row.id,
                    "work_evidence_id": evidence_id,
                    "attached": bool(added),
                },
                preview_text=(f"Added evidence to {added_row.label}" if added else "Evidence already attached"),
                presentation=_tabular_presentation(
                    work=work,
                    review=review,
                    columns=[],
                    rows=[added_row],
                    cells=[],
                ),
            )
        if action == "remove_source":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            removed_row = await ctx.db.scalar(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.id == str(args.get("row_id") or ""),
                    TabularSubjectRow.tabular_id == review.id,
                )
            )
            if removed_row is None:
                return ToolResult.error("Tabular row not found.", code=ErrorCode.NOT_FOUND)
            evidence_id = str(args.get("work_evidence_id") or "")
            if not evidence_id:
                return ToolResult.error(
                    "An admitted Work evidence ID is required.",
                    code=ErrorCode.VALIDATION,
                )
            try:
                await unbind_work_evidence(
                    ctx.db,
                    work=work,
                    review=review,
                    row=removed_row,
                    evidence_id=evidence_id,
                    user_id=ctx.user_id,
                )
                await ctx.db.commit()
            except ValueError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "row_id": row.id,
                    "removed_work_evidence_id": evidence_id,
                },
                preview_text=f"Removed evidence from {row.label}",
            )
        if action == "sync_evidence":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            try:
                rows = await sync_work_evidence_rows(
                    ctx.db,
                    work=work,
                    review=review,
                    user_id=ctx.user_id,
                )
                await ctx.db.commit()
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "created_rows": [_row_payload(row) for row in rows],
                },
                preview_text=f"Added {len(rows)} new evidence row(s)",
                presentation=_tabular_presentation(
                    work=work,
                    review=review,
                    columns=[],
                    rows=rows,
                    cells=[],
                ),
            )
        if action == "attach_context":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            try:
                attached = await _attach_verified_context(
                    args,
                    ctx,
                    None,
                    review,
                )
                await ctx.db.commit()
            except PermissionError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.PERMISSION)
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "attached_sources": attached,
                },
                preview_text=f"Attached {len(attached)} verified context source(s)",
            )
        if action == "update_cell":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            if args.get("assigned_user_id") and not await _is_workspace_user(ctx, args["assigned_user_id"]):
                return ToolResult.error("Assignee must belong to the workspace.", code=ErrorCode.VALIDATION)
            fields_set: set[str] = {
                key
                for key in (
                    "value",
                    "display_value",
                    "review_status",
                    "is_locked",
                    "flag",
                    "assigned_user_id",
                    "reason",
                    "expected_revision",
                )
                if key in args
            }
            changes: dict[str, Any] = {key: args.get(key) for key in fields_set}
            if "expected_revision" not in changes:
                changes["expected_revision"] = 0
            try:
                cell = await update_work_schedule_cell(
                    ctx.db,
                    work=work,
                    review=review,
                    cell_id=str(args.get("cell_id") or ""),
                    user_id=ctx.user_id,
                    changes=changes,
                    fields_set=fields_set,
                )
                await ctx.db.commit()
            except LookupError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.NOT_FOUND)
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "cell": _cell_payload(cell),
                },
                preview_text="Updated Tabular cell",
                presentation=_tabular_presentation(
                    work=work,
                    review=review,
                    columns=[],
                    rows=[],
                    cells=[cell],
                ),
            )
        if action in {"get_grid", "summarize"}:
            grid_columns = list(
                (
                    await ctx.db.scalars(
                        select(TabularColumnRow)
                        .where(TabularColumnRow.tabular_id == review.id)
                        .order_by(TabularColumnRow.position)
                    )
                ).all()
            )
            grid_rows = list(
                (
                    await ctx.db.scalars(
                        select(TabularSubjectRow)
                        .where(TabularSubjectRow.tabular_id == review.id)
                        .order_by(TabularSubjectRow.position)
                    )
                ).all()
            )
            grid_cells = list(
                (await ctx.db.scalars(select(TabularCellRow).where(TabularCellRow.tabular_id == review.id))).all()
            )
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "columns": [_column_payload(item) for item in grid_columns],
                    "rows": [_row_payload(item) for item in grid_rows],
                    "cells": [_cell_payload(item) for item in grid_cells],
                },
                presentation=_tabular_presentation(
                    work=work,
                    review=review,
                    columns=grid_columns,
                    rows=grid_rows,
                    cells=grid_cells,
                ),
            )
        if action == "output_context":
            return ToolResult.success(await build_tabular_output_context(ctx.db, review))
        if action == "export_ready":
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "export_path": f"/api/backend/v1/professional-work/{work.id}/tabular-reviews/{review.id}/export",
                    "ready": review.status == "accepted",
                }
            )
        if action == "run":
            if not editable:
                return ToolResult.error("Editor access is required.", code=ErrorCode.PERMISSION)
            try:
                await require_mutable_tabular_work(ctx.db, review=review)
            except ProfessionalWorkConflictError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            run_columns = list(
                (await ctx.db.scalars(select(TabularColumnRow).where(TabularColumnRow.tabular_id == review.id))).all()
            )
            run_rows = list(
                (await ctx.db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == review.id))).all()
            )
            executable = [column.id for column in run_columns if column.mode != "manual"]
            if not executable or not run_rows:
                return ToolResult.error("The schedule needs executable columns and rows.", code=ErrorCode.VALIDATION)
            key = str(args.get("idempotency_key") or uuid.uuid4())
            run = await ctx.db.scalar(
                select(TabularRunRow).where(
                    TabularRunRow.tabular_id == review.id,
                    TabularRunRow.idempotency_key == key,
                )
            )
            if run is None:
                run = TabularRunRow(
                    tenant_id=work.tenant_id,
                    workspace_id=work.workspace_id,
                    deal_id=work.deal_context_id,
                    tabular_id=review.id,
                    idempotency_key=key,
                    target_column_ids=executable,
                    target_row_ids=[row.id for row in run_rows],
                    total_cells=len(executable) * len(run_rows),
                    created_by_user_id=ctx.user_id,
                )
                ctx.db.add(run)
                await ctx.db.commit()
            await ctx.emit_progress(
                phase="tabular_execution",
                percent=0,
                message=f"Running {review.title}",
            )

            if run is None:
                return ToolResult.error("Tabular run could not be created.", code=ErrorCode.INTERNAL)
            run_row = run

            async def stream_run_event(
                event_type: str,
                payload: dict[str, Any],
            ) -> None:
                total = max(1, int(payload.get("total_cells") or run_row.total_cells or 1))
                processed = int(payload.get("completed_cells") or 0) + int(payload.get("failed_cells") or 0)
                percent = 100.0 if event_type == "run_completed" else (processed / total) * 100
                messages = {
                    "run_started": f"Preparing {total} cells",
                    "cell_completed": f"Established {processed} of {total} cells",
                    "cell_failed": (f"Processed {processed} of {total} cells; an exception needs attention"),
                    "run_cancelled": "Tabular execution cancelled",
                    "run_completed": f"{processed} of {total} cells processed",
                }
                await ctx.emit_progress(
                    phase=f"tabular_{event_type}",
                    percent=percent,
                    message=messages.get(event_type, f"Processing {review.title}"),
                )

            try:
                run = await execute_run(
                    ctx.db,
                    run.id,
                    event_callback=stream_run_event,
                )
            # rationale: Tabular execution crosses model, storage and parser
            # adapters; convert any unexpected adapter failure into durable
            # failed-run state and a typed assistant result.
            except Exception as exc:
                await ctx.db.rollback()
                await fail_run(ctx.db, run.id, exc)
                return ToolResult.error(f"Schedule run failed: {exc}", code=ErrorCode.INTERNAL)
            await ctx.emit_progress(
                phase="tabular_execution",
                percent=100,
                message=f"{run.completed_cells} cells completed",
            )
            return ToolResult.success(
                {
                    "professional_work_id": work.id,
                    "tabular_id": review.id,
                    "run_id": run.id,
                    "status": run.status,
                    "completed_cells": run.completed_cells,
                    "failed_cells": run.failed_cells,
                }
            )
        return ToolResult.error(
            "This action requires a supported Tabular instruction.",
            code=ErrorCode.VALIDATION,
        )

    async def _get_cre_table(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
        deal: DealRow,
    ) -> ToolResult:
        table_name = str(args.get("table_name") or "").strip()
        available = await _available_table_names(ctx, deal)
        if table_name not in available:
            return ToolResult.error(
                "That CRE schedule is not available for this Deal type and asset class.",
                code=ErrorCode.VALIDATION,
            )
        offset, limit = _page(args)
        order = str(args.get("order") or "asc")
        query = str(args.get("query") or "").strip() or None
        review_status = str(args.get("status") or "").strip() or None
        validation_status = str(args.get("validation_status") or "").strip() or None
        document_id = str(args.get("deal_document_id") or "").strip() or None
        core_name = _CORE_TABLES.get(table_name)
        try:
            if core_name:
                sort = str(args.get("sort") or _CORE_DEFAULT_SORT[core_name])
                total, rows = await fetch_table_rows(
                    ctx.db,
                    tenant_id=ctx.tenant_id,
                    deal_id=deal.id,
                    table_name=core_name,
                    deal_document_id=document_id,
                    review_status=review_status,
                    validation_status=validation_status,
                    q=query,
                    sort=sort,
                    order=order,
                    offset=offset,
                    limit=limit,
                )
                payloads = [_core_row_payload(row) for row in rows]
            else:
                sort = str(args.get("sort") or "record_key")
                total, rows = await fetch_native_rows(
                    ctx.db,
                    deal=deal,
                    table_name=table_name,
                    deal_document_id=document_id,
                    review_status=review_status,
                    validation_status=validation_status,
                    q=query,
                    sort=sort,
                    order=order,
                    offset=offset,
                    limit=limit,
                )
                payloads = [_native_row_payload(row) for row in rows]
        except (
            KeyError,
            CreTableTargetNotFoundError,
            NativeReviewTableConflictError,
            NativeReviewTableNotFoundError,
        ) as exc:
            return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        return ToolResult.success(
            {
                "deal_id": deal.id,
                "table_name": table_name,
                "total": total,
                "offset": offset,
                "limit": limit,
                "has_more": offset + len(payloads) < total,
                "rows": payloads,
            },
            preview_text=f"{len(payloads)} of {total} {table_name} rows",
        )

    async def _review_cre_rows(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
        deal: DealRow,
    ) -> ToolResult:
        table_name = str(args.get("table_name") or "").strip()
        status = str(args.get("review_status") or args.get("status") or "").strip()
        row_ids = list(dict.fromkeys(args.get("row_ids") or []))
        if table_name not in await _available_table_names(ctx, deal):
            return ToolResult.error(
                "That CRE schedule is not available for this Deal.",
                code=ErrorCode.VALIDATION,
            )
        if status not in {"approved", "rejected"} or not row_ids:
            return ToolResult.error(
                "review_rows requires row_ids and review_status approved or rejected.",
                code=ErrorCode.VALIDATION,
            )
        core_name = _CORE_TABLES.get(table_name)
        rows: list[Any] = []
        try:
            for row_id in row_ids:
                if core_name:
                    row = await load_table_row(
                        ctx.db,
                        tenant_id=ctx.tenant_id,
                        deal_id=deal.id,
                        table_name=core_name,
                        row_id=str(row_id),
                    )
                    mark_row_reviewed(
                        row,
                        user_id=ctx.user_id,
                        review_status=status,
                        table_name=core_name,
                    )
                else:
                    row = await load_native_row(
                        ctx.db,
                        deal=deal,
                        table_name=table_name,
                        row_id=str(row_id),
                    )
                    review_native_row(
                        row,
                        table_name=table_name,
                        review_status=status,
                        values=None,
                        user_id=ctx.user_id,
                    )
                rows.append(row)
            await ctx.db.flush()
            document_ids = {row.deal_document_id for row in rows if row.deal_document_id}
            for document_id in document_ids:
                if core_name:
                    await sync_document_review_status(
                        ctx.db,
                        tenant_id=ctx.tenant_id,
                        table_name=core_name,
                        deal_document_id=document_id,
                    )
                else:
                    await sync_native_document_review_status(
                        ctx.db,
                        tenant_id=ctx.tenant_id,
                        deal_document_id=document_id,
                    )
        except (
            CreTableTargetNotFoundError,
            NativeReviewTableConflictError,
            NativeReviewTableNotFoundError,
            ValueError,
        ) as exc:
            await ctx.db.rollback()
            return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        await ctx.db.commit()
        return ToolResult.success(
            {
                "deal_id": deal.id,
                "table_name": table_name,
                "review_status": status,
                "row_count": len(rows),
            },
            preview_text=f"{len(rows)} {table_name} rows {status}",
        )

    async def _list_variances(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
        deal: DealRow,
    ) -> ToolResult:
        offset, limit = _page(args)
        stmt = select(DealVarianceRow).where(
            DealVarianceRow.tenant_id == ctx.tenant_id,
            DealVarianceRow.deal_id == deal.id,
        )
        status = args.get("status", "open")
        if status:
            stmt = stmt.where(DealVarianceRow.status == str(status))
        if args.get("materiality"):
            stmt = stmt.where(DealVarianceRow.materiality == str(args["materiality"]))
        if args.get("category"):
            stmt = stmt.where(DealVarianceRow.category == str(args["category"]))
        if args.get("query"):
            search = f"%{str(args['query']).strip()}%"
            stmt = stmt.where(
                or_(
                    DealVarianceRow.canonical_key.ilike(search),
                    DealVarianceRow.left_label.ilike(search),
                    DealVarianceRow.right_label.ilike(search),
                    DealVarianceRow.resolution.ilike(search),
                )
            )
        total = int(
            await ctx.db.scalar(
                select(func.count()).select_from(stmt.order_by(None).subquery()),
            )
            or 0
        )
        rows = list(
            (await ctx.db.scalars(stmt.order_by(DealVarianceRow.created_at.desc()).offset(offset).limit(limit))).all()
        )
        return ToolResult.success(
            {
                "deal_id": deal.id,
                "total": total,
                "offset": offset,
                "limit": limit,
                "has_more": offset + len(rows) < total,
                "variances": [_variance_payload(row) for row in rows],
            }
        )

    async def _resolve_variance(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
        deal: DealRow,
    ) -> ToolResult:
        variance_id = str(args.get("variance_id") or "")
        status = str(args.get("status") or "")
        resolution = str(args.get("resolution") or args.get("reason") or "").strip()
        if status not in {"resolved", "dismissed"} or not resolution:
            return ToolResult.error(
                "status resolved or dismissed and a resolution are required.",
                code=ErrorCode.VALIDATION,
            )
        row = await ctx.db.scalar(
            select(DealVarianceRow).where(
                DealVarianceRow.id == variance_id,
                DealVarianceRow.tenant_id == ctx.tenant_id,
                DealVarianceRow.deal_id == deal.id,
            )
        )
        if row is None:
            return ToolResult.error("Deal variance not found.", code=ErrorCode.NOT_FOUND)
        row.status = status
        row.resolution = resolution
        row.resolved_by_user_id = ctx.user_id
        row.resolved_at = datetime.now(UTC)
        from cyrenza.cre.diligence import sync_material_variance_issues

        await sync_material_variance_issues(
            ctx.db,
            deal=deal,
            created_by_user_id=ctx.user_id,
            professional_work_id=ctx.professional_work_id,
        )
        await ctx.db.commit()
        await ctx.db.refresh(row)
        return ToolResult.success(
            {"variance": _variance_payload(row)},
            preview_text=f"Variance {status}",
        )

    async def _list_diligence(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
        deal: DealRow,
    ) -> ToolResult:
        offset, limit = _page(args)
        stmt = select(DealDiligenceIssueRow).where(
            DealDiligenceIssueRow.tenant_id == ctx.tenant_id,
            DealDiligenceIssueRow.deal_id == deal.id,
        )
        for field_name in ("status", "severity", "category", "owner_user_id"):
            if args.get(field_name):
                stmt = stmt.where(
                    getattr(DealDiligenceIssueRow, field_name) == str(args[field_name]),
                )
        if args.get("query"):
            search = f"%{str(args['query']).strip()}%"
            stmt = stmt.where(
                or_(
                    DealDiligenceIssueRow.title.ilike(search),
                    DealDiligenceIssueRow.description.ilike(search),
                    DealDiligenceIssueRow.impact.ilike(search),
                    DealDiligenceIssueRow.recommendation.ilike(search),
                )
            )
        total = int(
            await ctx.db.scalar(
                select(func.count()).select_from(stmt.order_by(None).subquery()),
            )
            or 0
        )
        rows = list(
            (
                await ctx.db.scalars(
                    stmt.order_by(
                        DealDiligenceIssueRow.status,
                        DealDiligenceIssueRow.created_at.desc(),
                    )
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        return ToolResult.success(
            {
                "deal_id": deal.id,
                "total": total,
                "offset": offset,
                "limit": limit,
                "has_more": offset + len(rows) < total,
                "issues": [_issue_payload(row) for row in rows],
            }
        )

    async def _create_diligence(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
        deal: DealRow,
    ) -> ToolResult:
        title = str(args.get("title") or "").strip()
        description = str(args.get("description") or "").strip()
        category = str(args.get("category") or "")
        severity = str(args.get("severity") or "")
        if not title or not description or category not in _ISSUE_CATEGORIES or severity not in _ISSUE_SEVERITIES:
            return ToolResult.error(
                "title, description, a CRE diligence category, and severity are required.",
                code=ErrorCode.VALIDATION,
            )
        owner_id = args.get("owner_user_id")
        if owner_id and not await _is_workspace_user(ctx, str(owner_id)):
            return ToolResult.error(
                "Issue owner must belong to the Deal workspace.",
                code=ErrorCode.VALIDATION,
            )
        try:
            due_date = _parse_date(args.get("due_date"))
        except ValueError as exc:
            return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        from cyrenza.cre.professional_work import ensure_deal_production_work

        work = await ensure_deal_production_work(
            ctx.db,
            deal=deal,
            user_id=ctx.user_id,
            professional_work_id=ctx.professional_work_id,
            assignment_type="diligence_review",
            title=title,
            purpose=description,
            expected_outputs=["material diligence findings"],
        )
        issue = DealDiligenceIssueRow(
            tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id,
            professional_work_id=work.id,
            deal_id=deal.id,
            title=title,
            category=category,
            severity=severity,
            description=description,
            impact=args.get("impact"),
            recommendation=args.get("recommendation"),
            evidence=list(args.get("evidence") or []),
            owner_user_id=owner_id,
            due_date=due_date,
            created_by_user_id=ctx.user_id,
        )
        ctx.db.add(issue)
        await ctx.db.flush()
        await attach_component(
            ctx.db,
            work=work,
            component_type="diligence_issue",
            component_id=issue.id,
            role="finding",
            user_id=ctx.user_id,
        )
        await ctx.db.commit()
        return ToolResult.success(
            {"issue": _issue_payload(issue)},
            preview_text=f"Diligence issue created: {title}",
        )

    async def _update_diligence(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
        deal: DealRow,
    ) -> ToolResult:
        issue = await ctx.db.scalar(
            select(DealDiligenceIssueRow).where(
                DealDiligenceIssueRow.id == str(args.get("issue_id") or ""),
                DealDiligenceIssueRow.tenant_id == ctx.tenant_id,
                DealDiligenceIssueRow.deal_id == deal.id,
            )
        )
        if issue is None:
            return ToolResult.error("Diligence issue not found.", code=ErrorCode.NOT_FOUND)
        changes = {
            key: args[key]
            for key in (
                "title",
                "severity",
                "status",
                "description",
                "impact",
                "recommendation",
                "evidence",
                "owner_user_id",
                "due_date",
                "resolution",
            )
            if key in args
        }
        if "severity" in changes and changes["severity"] not in _ISSUE_SEVERITIES:
            return ToolResult.error("Unsupported issue severity.", code=ErrorCode.VALIDATION)
        if "status" in changes and changes["status"] not in _ISSUE_STATUSES:
            return ToolResult.error("Unsupported issue status.", code=ErrorCode.VALIDATION)
        if changes.get("owner_user_id") and not await _is_workspace_user(
            ctx,
            str(changes["owner_user_id"]),
        ):
            return ToolResult.error(
                "Issue owner must belong to the Deal workspace.",
                code=ErrorCode.VALIDATION,
            )
        try:
            if "due_date" in changes:
                changes["due_date"] = _parse_date(changes["due_date"])
        except ValueError as exc:
            return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        status = str(changes.get("status") or issue.status)
        resolution = str(changes.get("resolution") or issue.resolution or "").strip()
        if status in _CLOSED_ISSUE_STATUSES and not resolution:
            return ToolResult.error(
                "A resolution is required to close a diligence issue.",
                code=ErrorCode.VALIDATION,
            )
        for field_name, value in changes.items():
            setattr(issue, field_name, value)
        if status in _CLOSED_ISSUE_STATUSES:
            issue.resolution = resolution
            issue.resolved_by_user_id = ctx.user_id
            issue.resolved_at = datetime.now(UTC)
        elif "status" in changes:
            issue.resolution = None
            issue.resolved_by_user_id = None
            issue.resolved_at = None
        await ctx.db.commit()
        await ctx.db.refresh(issue)
        return ToolResult.success(
            {"issue": _issue_payload(issue)},
            preview_text=f"Diligence issue {issue.status}",
        )


async def _is_workspace_user(ctx: ToolContext, user_id: str) -> bool:
    try:
        await resolve_actor_workspace_role(
            ctx.db,
            tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id,
            user_id=str(user_id),
            tenant_role="user",
        )
        return True
    except PermissionError:
        return False


async def _attach_verified_context(
    args: dict[str, Any],
    ctx: ToolContext,
    deal: DealRow | None,
    review: TabularTableRow,
) -> list[dict[str, Any]]:
    """Resolve an Assistant reference into server-owned Tabular context.

    The model supplies identifiers, never excerpts. Every payload below is
    reloaded from an authorized system of record or from a source returned by
    another governed tool during this turn.
    """
    source_type = str(args.get("context_source_type") or "").strip()
    source_id = str(args.get("context_source_id") or "").strip()
    row_id = str(args.get("context_row_id") or "").strip() or None
    query = str(args.get("context_query") or "").strip()
    if not source_type or not source_id:
        raise ValueError("context_source_type and context_source_id are required")

    resolved: list[dict[str, Any]] = []
    firm_workspace_ids: list[str] | None = None

    async def governed_firm_workspace_ids() -> list[str]:
        nonlocal firm_workspace_ids
        if firm_workspace_ids is None:
            firm_workspace_ids = await list_firm_workspace_ids(
                tenant_id=ctx.tenant_id,
                session=ctx.db,
            )
        return firm_workspace_ids

    if source_type == "vault":
        from cyrenza.cre.document_structure import citable_nodes, create_or_replace_structure
        from cyrenza.tools.vault_fetch_chunks import VaultFetchChunksTool
        from cyrenza.vault.acl import apply_vault_acl_with_walls
        from cyrenza.vault.queries import is_row_user_visible

        stmt, allowed = await apply_vault_acl_with_walls(
            select(VaultFileRow).where(VaultFileRow.id == source_id),
            ctx,
            ctx.db,
            entity_type="deal" if deal is not None else None,
            entity_id=deal.id if deal is not None else None,
        )
        vault_file = (await ctx.db.execute(stmt)).scalar_one_or_none()
        if vault_file is None or not allowed(vault_file) or not is_row_user_visible(vault_file):
            raise PermissionError("Vault source is unavailable to this user")
        if vault_file.status != "ready":
            raise ValueError("Vault source processing must finish before Tabular execution")
        if query and vault_file.is_indexed:
            result = await VaultFetchChunksTool().safe_execute(
                {
                    "file_id": vault_file.id,
                    "query": query,
                    "top_k": 20,
                },
                ctx,
            )
            if result.is_error:
                raise ValueError(result.error_message or "Vault context retrieval failed")
            for chunk in list(result.data.get("chunks") or []):
                chunk_id = str(chunk.get("chunk_id") or "")
                excerpt = str(chunk.get("content") or chunk.get("text") or "").strip()
                if not chunk_id or not excerpt:
                    continue
                resolved.append(
                    {
                        "source_type": "vault",
                        "source_id": f"{vault_file.id}:{chunk_id}",
                        "label": vault_file.filename,
                        "excerpt": excerpt,
                        "citation_marker": (f"[PROV:{chunk_id}:{vault_file.id}:{int(chunk.get('page') or 0)}]"),
                        "detail": {
                            "file_id": vault_file.id,
                            "chunk_id": chunk_id,
                            "page": int(chunk.get("page") or 0),
                            "section_path": chunk.get("section_path"),
                            "content_hash": vault_file.content_hash,
                            "query": query,
                            "coverage": "query_scoped",
                        },
                    }
                )
            if not resolved:
                raise ValueError("No relevant indexed Vault passages were found")
        else:
            _, canonical = await create_or_replace_structure(ctx.db, file_row=vault_file)
            nodes = citable_nodes(canonical)
            if canonical.status != "complete" or not nodes:
                raise ValueError("Vault source has incomplete structural coverage; no partial working set was attached")
            for node in nodes:
                resolved.append(
                    {
                        "source_type": "vault",
                        "source_id": f"{vault_file.id}:node:{node['node_id']}",
                        "label": vault_file.filename,
                        "excerpt": node["content"],
                        # Canonical nodes are not vector chunk IDs. Preserve their
                        # exact locator instead of inventing a PROV marker.
                        "citation_marker": None,
                        "detail": {
                            **dict(node.get("locator") or {}),
                            "file_id": vault_file.id,
                            "node_id": node["node_id"],
                            "node_hash": node.get("source_hash"),
                            "content_hash": canonical.source_hash,
                            "coverage": "whole_file",
                        },
                    }
                )

    elif source_type == "firm_intelligence":
        visible_workspace_ids = await governed_firm_workspace_ids()
        record = await ctx.db.scalar(
            select(FirmIntelligenceRecordRow).where(
                FirmIntelligenceRecordRow.id == source_id,
                FirmIntelligenceRecordRow.tenant_id == ctx.tenant_id,
                FirmIntelligenceRecordRow.workspace_id.in_(visible_workspace_ids or ["-"]),
            )
        )
        if record is None:
            raise ValueError("Governed Firm Intelligence record not found in this firm")
        resolved.append(
            {
                "source_type": source_type,
                "source_id": record.id,
                "label": record.title,
                "excerpt": json.dumps(
                    {
                        "title": record.title,
                        "summary": record.summary,
                        "content": record.content or {},
                        "record_type": record.record_type,
                        "effective_at": record.effective_at,
                    },
                    default=str,
                    ensure_ascii=False,
                ),
                "citation_marker": None,
                "detail": {"record_type": record.record_type, "record_updated_at": record.updated_at.isoformat()},
            }
        )

    elif source_type == "deal":
        source_deal = await ctx.db.scalar(
            select(DealRow).where(
                DealRow.id == source_id,
                DealRow.tenant_id == ctx.tenant_id,
                DealRow.workspace_id == ctx.workspace_id,
            )
        )
        if source_deal is None:
            raise ValueError("Deal context source not found in this workspace")
        resolved.append(
            {
                "source_type": source_type,
                "source_id": source_deal.id,
                "label": source_deal.name,
                "excerpt": json.dumps(
                    {
                        "name": source_deal.name,
                        "deal_type": source_deal.deal_type,
                        "stage": source_deal.stage,
                        "currency": source_deal.currency,
                        "property_id": source_deal.property_id,
                        "status": source_deal.status,
                    },
                    default=str,
                    ensure_ascii=False,
                ),
                "citation_marker": None,
                "detail": {
                    "workspace_id": source_deal.workspace_id,
                    "record_updated_at": source_deal.updated_at.isoformat(),
                },
            }
        )

    elif source_type == "property":
        property_row = await ctx.db.scalar(
            select(PropertyRow).where(
                PropertyRow.id == source_id,
                PropertyRow.tenant_id == ctx.tenant_id,
                PropertyRow.workspace_id == ctx.workspace_id,
            )
        )
        if property_row is None:
            raise ValueError("Property context source not found in this workspace")
        resolved.append(
            {
                "source_type": source_type,
                "source_id": property_row.id,
                "label": property_row.name,
                "excerpt": json.dumps(
                    {
                        "name": property_row.name,
                        "asset_class": property_row.asset_class,
                        "address_line_1": property_row.address_line_1,
                        "address_line_2": property_row.address_line_2,
                        "city": property_row.city,
                        "region": property_row.region,
                        "country_code": property_row.country_code,
                        "currency": property_row.currency,
                    },
                    default=str,
                    ensure_ascii=False,
                ),
                "citation_marker": None,
                "detail": {
                    "workspace_id": property_row.workspace_id,
                    "record_updated_at": property_row.updated_at.isoformat(),
                },
            }
        )

    elif source_type == "precedent":
        visible_workspace_ids = await governed_firm_workspace_ids()
        precedent = await ctx.db.scalar(
            select(DealUnderwritingPrecedentRow).where(
                DealUnderwritingPrecedentRow.id == source_id,
                DealUnderwritingPrecedentRow.tenant_id == ctx.tenant_id,
                DealUnderwritingPrecedentRow.workspace_id.in_(visible_workspace_ids or ["-"]),
            )
        )
        if precedent is None:
            raise ValueError("Governed Deal Precedent not found in this firm")
        resolved.append(
            {
                "source_type": source_type,
                "source_id": precedent.id,
                "label": precedent.deal_name,
                "excerpt": json.dumps(
                    {
                        "deal_name": precedent.deal_name,
                        "deal_type": precedent.deal_type,
                        "property_name": precedent.property_name,
                        "asset_class": precedent.asset_class,
                        "recommendation": precedent.recommendation,
                        "decision": precedent.decision,
                        "rationale": precedent.rationale,
                        "conditions": precedent.conditions,
                        "key_risks": precedent.key_risks,
                        "base_metrics": precedent.base_metrics,
                        "downside_metrics": precedent.downside_metrics,
                        "decided_at": precedent.decided_at,
                    },
                    default=str,
                    ensure_ascii=False,
                ),
                "citation_marker": None,
                "detail": {"deal_id": precedent.deal_id},
            }
        )

    elif source_type == "performance_learning":
        visible_workspace_ids = await governed_firm_workspace_ids()
        period = await ctx.db.scalar(
            select(PropertyPerformancePeriodRow).where(
                PropertyPerformancePeriodRow.id == source_id,
                PropertyPerformancePeriodRow.tenant_id == ctx.tenant_id,
                PropertyPerformancePeriodRow.workspace_id.in_(visible_workspace_ids or ["-"]),
                PropertyPerformancePeriodRow.status == "approved",
            )
        )
        if period is None:
            raise ValueError("Approved Performance Learning period not found")
        resolved.append(
            {
                "source_type": source_type,
                "source_id": period.id,
                "label": f"Performance {period.period_start} to {period.period_end}",
                "excerpt": json.dumps(
                    {
                        "property_id": period.property_id,
                        "period_start": period.period_start,
                        "period_end": period.period_end,
                        "period_type": period.period_type,
                        "actual_metrics": period.actual_metrics,
                        "budget_metrics": period.budget_metrics,
                        "business_plan_metrics": period.business_plan_metrics,
                        "rent_roll_summary": period.rent_roll_summary,
                        "debt_snapshot": period.debt_snapshot,
                        "valuation_snapshot": period.valuation_snapshot,
                    },
                    default=str,
                    ensure_ascii=False,
                ),
                "citation_marker": None,
                "detail": {"property_id": period.property_id, "record_updated_at": period.updated_at.isoformat()},
            }
        )

    elif source_type in {"web", "costar"}:
        matches = []
        for item in ctx.tool_results_this_turn.get("market_data", []):
            if source_type == "web" and str(item.get("url_hash") or "") == source_id:
                matches.append(item)
            if source_type == "costar" and str(item.get("resource_id") or "") == source_id:
                matches.append(item)
        if not matches:
            raise ValueError(f"{source_type.title()} context must come from a verified market-data result in this turn")
        item = matches[0]
        if source_type == "web":
            from cyrenza.tools.web_fetch import WebFetchTool

            fetched = await WebFetchTool().safe_execute(
                {
                    "url": item.get("url"),
                    "max_chars": 50_000,
                },
                ctx,
            )
            if fetched.is_error:
                raise ValueError(fetched.error_message or "Web source could not be read")
            excerpt = str(fetched.data.get("text") or "").strip()
            if not excerpt:
                raise ValueError("Web source returned no readable content")
            resolved.append(
                {
                    "source_type": "web",
                    "source_id": source_id,
                    "label": str(item.get("title") or item.get("url") or source_id),
                    "excerpt": excerpt,
                    "citation_marker": (str(fetched.data.get("citation_marker") or "") or None),
                    "detail": {
                        "url": item.get("url"),
                        "domain": item.get("domain"),
                        "published_at": item.get("published_at"),
                        "retrieved_via": "market_data",
                    },
                }
            )
        else:
            excerpt = str(item.get("snippet") or "").strip()
            if not excerpt:
                raise ValueError("CoStar result contained no usable source excerpt")
            resolved.append(
                {
                    "source_type": "costar",
                    "source_id": source_id,
                    "label": str(item.get("display_name") or source_id),
                    "excerpt": excerpt,
                    "citation_marker": str(item.get("citation") or "") or None,
                    "detail": {
                        "qualifier": item.get("qualifier"),
                        "url": item.get("url"),
                        "retrieved_via": "market_data",
                    },
                }
            )
    else:
        raise ValueError("Unsupported Tabular context source type")

    existing_ids = {(source.get("source_type"), source.get("source_id")) for source in review.context_sources or []}
    new_count = sum((source["source_type"], source["source_id"]) not in existing_ids for source in resolved)
    if len(review.context_sources or []) + new_count > 500 or any(
        len(source["excerpt"]) > 50_000 for source in resolved
    ):
        raise ValueError("The complete source exceeds the context budget; narrow the evidence scope explicitly")
    attached = []
    for item in resolved:
        attached.append(
            await attach_review_context_source(
                ctx.db,
                review,
                user_id=ctx.user_id,
                row_id=row_id,
                **item,
            )
        )
    if deal is not None:
        await compose_review_rows(ctx.db, review, user_id=ctx.user_id)
    return attached


def _column_payload(row: TabularColumnRow) -> dict[str, Any]:
    return {
        "column_id": row.id,
        "key": row.key,
        "label": row.label,
        "mode": row.mode,
        "data_type": row.data_type,
        "position": row.position,
        "instruction": row.instruction,
        "dependency_column_ids": row.dependency_column_ids or [],
    }


def _tabular_presentation(
    *,
    work,
    review,
    columns: list[Any],
    rows: list[Any],
    cells: list[Any],
) -> dict[str, Any]:
    """Small durable Assistant projection; the canonical grid stays server-owned."""
    normalized_columns = []
    for column in columns[:12]:
        key = str(column.get("key") if isinstance(column, dict) else column.key)
        label = str(column.get("label") if isinstance(column, dict) else column.label)
        normalized_columns.append({"key": key, "label": label})
    if not normalized_columns:
        normalized_columns = [{"key": "subject", "label": "Subject"}]
    cell_by_position = {
        (str(cell.row_id), str(cell.column_id)): (cell.display_value if cell.display_value is not None else cell.value)
        for cell in cells
    }
    normalized_rows = []
    for row in rows[:50]:
        values: dict[str, Any]
        if len(normalized_columns) == 1 and normalized_columns[0]["key"] == "subject":
            values = {"subject": str(row.label)}
        else:
            values = {}
            for column, projected in zip(columns[:12], normalized_columns, strict=False):
                column_id = str(column.get("id") if isinstance(column, dict) else column.id)
                values[projected["key"]] = cell_by_position.get((str(row.id), column_id))
        normalized_rows.append({"id": str(row.id), "values": values})
    return {
        "kind": "schedule",
        "title": str(review.title),
        "summary": str(review.purpose or "Source-connected CRE work"),
        "columns": normalized_columns,
        "rows": normalized_rows,
        "reference": {
            "kind": "tabular",
            "id": str(review.id),
            "title": str(review.title),
            "href": f"/tabular/{review.id}",
        },
        "presentation_id": f"tabular:{review.id}:v{review.version}",
    }


def _row_payload(row: TabularSubjectRow) -> dict[str, Any]:
    return {
        "row_id": row.id,
        "record_key": row.record_key,
        "label": row.label,
        "subject_type": row.subject_type,
        "subject_id": row.subject_id,
        "review_status": row.review_status,
        "is_locked": row.is_locked,
        "flag": row.flag,
        "assigned_user_id": row.assigned_user_id,
    }


def _cell_payload(row: TabularCellRow) -> dict[str, Any]:
    return {
        "cell_id": row.id,
        "row_id": row.row_id,
        "column_id": row.column_id,
        "value": row.value,
        "display_value": row.display_value,
        "execution_status": row.execution_status,
        "review_status": row.review_status,
        "confidence": row.confidence,
        "basis": row.basis,
        "error": row.error,
        "is_stale": row.is_stale,
        "is_locked": row.is_locked,
        "flag": row.flag,
        "assigned_user_id": row.assigned_user_id,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "verified_by_user_id": row.verified_by_user_id,
        "revision_number": row.revision_number,
        "promoted_field_id": row.promoted_field_id,
        "provenance_sources": list(row.provenance_sources or []),
    }


def _comment_payload(row: TabularCommentRow) -> dict[str, Any]:
    return {
        "comment_id": row.id,
        "row_id": row.row_id,
        "column_id": row.column_id,
        "cell_id": row.cell_id,
        "body": row.body,
        "status": row.status,
        "created_by_user_id": row.created_by_user_id,
        "resolved_by_user_id": row.resolved_by_user_id,
        "resolved_at": row.resolved_at,
    }


def _template_payload(row: FirmTabularTemplateRow) -> dict[str, Any]:
    return {
        "template_id": row.id,
        "name": row.name,
        "purpose": row.purpose,
        "row_subject_type": row.row_subject_type,
        "instructions": row.instructions,
        "source_strategy": row.source_strategy,
        "columns": row.column_definitions or [],
        "version": row.version,
    }


def _replace_column_ids(value: Any, key_by_id: dict[str, str]) -> Any:
    if isinstance(value, list):
        return [_replace_column_ids(item, key_by_id) for item in value]
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            output_key = "column_key" if key == "column_id" else key
            if key == "column_id" and isinstance(item, str):
                result[output_key] = key_by_id.get(item, item)
            else:
                result[output_key] = _replace_column_ids(item, key_by_id)
        return result
    return value


_CORE_TABLES = {
    "rent-roll": "rent_roll",
    "operating-statement": "operating_statement",
    "leases": "lease",
}
_CORE_DEFAULT_SORT = {
    "rent_roll": "tenant_name",
    "operating_statement": "line_item",
    "lease": "tenant_name",
}
_ISSUE_CATEGORIES = {
    "lease",
    "title",
    "environmental",
    "physical",
    "financial",
    "tenant_credit",
    "zoning",
    "tax",
    "insurance",
    "legal",
    "data_reconciliation",
    "other",
}
_ISSUE_SEVERITIES = {"critical", "high", "medium", "low"}
_ISSUE_STATUSES = {
    "open",
    "in_review",
    "resolved",
    "dismissed",
    "accepted_risk",
}
_CLOSED_ISSUE_STATUSES = {"resolved", "dismissed", "accepted_risk"}


async def _available_table_names(ctx: ToolContext, deal: DealRow) -> set[str]:
    property_row = await ctx.db.get(PropertyRow, deal.property_id) if deal.property_id else None
    schema = review_schema(
        property_row.asset_class if property_row else None,
        deal.deal_type,
    )
    return {str(view["id"]) for view in schema.get("views", []) if view.get("kind") == "table"}


def _page(args: dict[str, Any]) -> tuple[int, int]:
    try:
        offset = max(0, int(args.get("offset", 0)))
        limit = min(500, max(1, int(args.get("limit", 100))))
    except (TypeError, ValueError):
        return 0, 100
    return offset, limit


def _core_row_payload(row: Any) -> dict[str, Any]:
    structural = {
        "id",
        "tenant_id",
        "deal_id",
        "deal_document_id",
        "record_key",
        "source_locator",
        "raw_values",
        "confidence",
        "validation_status",
        "validation_findings",
        "review_status",
        "reviewed_by_user_id",
        "reviewed_at",
        "created_at",
        "updated_at",
    }
    values = {
        column.name: getattr(
            row,
            column.name if column.name != "metadata" else "metadata_",
        )
        for column in row.__table__.columns
        if column.name not in structural
    }
    return {
        "row_id": row.id,
        "deal_document_id": row.deal_document_id,
        "record_key": row.record_key,
        "values": values,
        "source_locator": row.source_locator or {},
        "raw_values": row.raw_values or {},
        "confidence": row.confidence,
        "validation_status": row.validation_status,
        "validation_findings": row.validation_findings or [],
        "review_status": row.review_status,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "reviewed_at": row.reviewed_at,
        "updated_at": row.updated_at,
    }


def _native_row_payload(row: DealReviewTableRow) -> dict[str, Any]:
    return {
        "row_id": row.id,
        "deal_document_id": row.deal_document_id,
        "record_key": row.record_key,
        "values": row.values or {},
        "source_locator": row.source_locator or {},
        "raw_values": row.raw_values or {},
        "confidence": row.confidence,
        "validation_status": row.validation_status,
        "validation_findings": row.validation_findings or [],
        "review_status": row.review_status,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "reviewed_at": row.reviewed_at,
        "updated_at": row.updated_at,
    }


def _variance_payload(row: DealVarianceRow) -> dict[str, Any]:
    return {
        "variance_id": row.id,
        "source_document_id": row.source_document_id,
        "category": row.category,
        "canonical_key": row.canonical_key,
        "left": {"label": row.left_label, "value": row.left_value},
        "right": {"label": row.right_label, "value": row.right_value},
        "difference_amount": row.difference_amount,
        "difference_percent": row.difference_percent,
        "financial_impact": row.financial_impact,
        "currency": row.currency,
        "materiality": row.materiality,
        "status": row.status,
        "resolution": row.resolution,
        "resolved_by_user_id": row.resolved_by_user_id,
        "resolved_at": row.resolved_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _issue_payload(row: DealDiligenceIssueRow) -> dict[str, Any]:
    return {
        "issue_id": row.id,
        "source_variance_id": row.source_variance_id,
        "title": row.title,
        "category": row.category,
        "severity": row.severity,
        "status": row.status,
        "description": row.description,
        "impact": row.impact,
        "recommendation": row.recommendation,
        "evidence": row.evidence or [],
        "owner_user_id": row.owner_user_id,
        "due_date": row.due_date,
        "resolution": row.resolution,
        "resolved_by_user_id": row.resolved_by_user_id,
        "resolved_at": row.resolved_at,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _parse_date(value: Any) -> date | None:
    if value in {None, ""}:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValueError("due_date must be an ISO date (YYYY-MM-DD).") from exc


__all__ = ["TabularTool"]
