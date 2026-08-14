"""Assistant mutations for the active Deal's durable Tabular Reviews."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from cyrenza.cre.tabular import (
    execute_run,
    fail_run,
    record_activity,
    referenced_columns,
    validate_column_definition,
)
from cyrenza.models import (
    DealDocumentRow,
    DealRow,
    DealTabularCellRow,
    DealTabularColumnRow,
    DealTabularReviewRow,
    DealTabularRowSourceRow,
    DealTabularRunRow,
    DealTabularSubjectRow,
    VaultFileRow,
)
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class TabularReviewTool(BaseTool):
    """Operate saved reviews without making conversational state authoritative."""

    user_visible = True

    @property
    def name(self) -> str:
        return "tabular_review"

    @property
    def description(self) -> str:
        return (
            "Create, configure, run, inspect, or propose promotion from a saved "
            "Tabular Review inside the active CRE Deal. A Deal can have several "
            "Reviews. Rows represent CRE evidence or subjects and columns represent "
            "typed extraction, analysis, classification, manual input, conditional "
            "work, or deterministic calculation. Never invent a Deal ID. Custom "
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
                        "list", "create", "add_column", "add_row", "add_source", "run",
                        "summarize", "propose_promotion",
                    ],
                },
                "review_id": {"type": "string"},
                "title": {"type": "string"},
                "purpose": {"type": "string"},
                "row_subject_type": {"type": "string"},
                "instructions": {"type": "string"},
                "column": {"type": "object"},
                "row": {"type": "object"},
                "row_id": {"type": "string"},
                "deal_document_id": {"type": "string"},
                "source_role": {"type": "string"},
                "source_locator": {"type": "object"},
                "column_ids": {"type": "array", "items": {"type": "string"}},
                "row_ids": {"type": "array", "items": {"type": "string"}},
                "idempotency_key": {"type": "string"},
                "cell_id": {"type": "string"},
                "canonical_key": {"type": "string"},
            },
            "required": ["action"],
        }

    async def _active_deal(self, ctx: ToolContext) -> DealRow | None:
        if not ctx.deal_id:
            return None
        return await ctx.db.scalar(select(DealRow).where(
            DealRow.id == ctx.deal_id,
            DealRow.tenant_id == ctx.tenant_id,
            DealRow.workspace_id == ctx.workspace_id,
        ))

    async def _review(
        self, ctx: ToolContext, deal: DealRow, review_id: str,
    ) -> DealTabularReviewRow | None:
        return await ctx.db.scalar(select(DealTabularReviewRow).where(
            DealTabularReviewRow.id == review_id,
            DealTabularReviewRow.deal_id == deal.id,
            DealTabularReviewRow.tenant_id == ctx.tenant_id,
        ))

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        deal = await self._active_deal(ctx)
        if deal is None:
            return ToolResult.error(
                "No active Deal is attached to this conversation.",
                code=ErrorCode.VALIDATION,
            )
        action = str(args.get("action") or "")
        if action == "list":
            reviews = list((await ctx.db.scalars(select(DealTabularReviewRow).where(
                DealTabularReviewRow.deal_id == deal.id,
                DealTabularReviewRow.status != "archived",
            ).order_by(DealTabularReviewRow.updated_at.desc()))).all())
            return ToolResult.success({
                "deal_id": deal.id,
                "reviews": [{
                    "review_id": item.id, "title": item.title,
                    "purpose": item.purpose, "row_subject_type": item.row_subject_type,
                    "status": item.status, "version": item.version,
                } for item in reviews],
            }, preview_text=f"{len(reviews)} saved Tabular Reviews")

        if action == "create":
            title = str(args.get("title") or "").strip()
            row_type = str(args.get("row_subject_type") or "").strip()
            if not title or not row_type:
                return ToolResult.error(
                    "title and row_subject_type are required.", code=ErrorCode.VALIDATION,
                )
            created_review = DealTabularReviewRow(
                tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                deal_id=deal.id, title=title, purpose=args.get("purpose"),
                review_type="flexible", row_subject_type=row_type,
                instructions=args.get("instructions"), source_strategy="selected",
                owner_user_id=ctx.user_id,
                created_by_user_id=ctx.user_id,
            )
            ctx.db.add(created_review)
            await ctx.db.flush()
            record_activity(
                ctx.db, created_review, activity_type="review_created",
                actor_user_id=ctx.user_id, target_type="review",
                target_id=created_review.id,
                summary=f"Created Tabular Review: {created_review.title}",
                metadata={"created_via": "assistant"},
            )
            await ctx.db.commit()
            return ToolResult.success({
                "deal_id": deal.id, "review_id": created_review.id,
                "title": created_review.title, "status": created_review.status,
            }, preview_text=f"Created Tabular Review: {created_review.title}")

        review_id = str(args.get("review_id") or "")
        review = await self._review(ctx, deal, review_id)
        if review is None:
            return ToolResult.error("Tabular Review not found.", code=ErrorCode.NOT_FOUND)

        if action == "add_column":
            definition = dict(args.get("column") or {})
            try:
                validate_column_definition(
                    mode=str(definition.get("mode") or ""),
                    data_type=str(definition.get("data_type") or "text"),
                    instruction=definition.get("instruction"),
                    dependencies=list(definition.get("dependency_column_ids") or []),
                    calculation=dict(definition.get("calculation") or {}),
                    conditions=list(definition.get("conditions") or []),
                )
            except ValueError as exc:
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            if not definition.get("key") or not definition.get("label"):
                return ToolResult.error("Column key and label are required.", code=ErrorCode.VALIDATION)
            existing_ids = set((await ctx.db.scalars(select(DealTabularColumnRow.id).where(
                DealTabularColumnRow.review_id == review.id,
            ))).all())
            dependencies = set(definition.get("dependency_column_ids") or [])
            references = referenced_columns(
                dict(definition.get("calculation") or {}),
                list(definition.get("conditions") or []), key_name="column_id",
            )
            if not dependencies.issubset(existing_ids) or not references.issubset(dependencies):
                return ToolResult.error(
                    "Every column reference must be a declared dependency in this Review.",
                    code=ErrorCode.VALIDATION,
                )
            if referenced_columns(
                dict(definition.get("calculation") or {}),
                list(definition.get("conditions") or []), key_name="column_key",
            ):
                return ToolResult.error(
                    "Saved Review columns must reference dependency_column_ids.",
                    code=ErrorCode.VALIDATION,
                )
            max_position = await ctx.db.scalar(select(func.coalesce(
                func.max(DealTabularColumnRow.position), -1,
            )).where(DealTabularColumnRow.review_id == review.id))
            column = DealTabularColumnRow(
                tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                deal_id=deal.id, review_id=review.id,
                key=str(definition["key"]), label=str(definition["label"]),
                instruction=definition.get("instruction"),
                data_type=str(definition.get("data_type") or "text"),
                mode=str(definition["mode"]), position=int(max_position or 0) + 1,
                is_required=bool(definition.get("is_required")),
                format_config=dict(definition.get("format_config") or {}),
                dependency_column_ids=list(definition.get("dependency_column_ids") or []),
                calculation=dict(definition.get("calculation") or {}),
                conditions=list(definition.get("conditions") or []),
                created_by_user_id=ctx.user_id,
            )
            ctx.db.add(column)
            await ctx.db.flush()
            rows = list((await ctx.db.scalars(select(DealTabularSubjectRow).where(
                DealTabularSubjectRow.review_id == review.id,
            ))).all())
            for row in rows:
                ctx.db.add(DealTabularCellRow(
                    tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                    deal_id=deal.id, review_id=review.id,
                    row_id=row.id, column_id=column.id,
                ))
            review.status = "configured"
            review.version += 1
            record_activity(
                ctx.db, review, activity_type="column_added",
                actor_user_id=ctx.user_id, target_type="column", target_id=column.id,
                summary=f"Added Tabular column: {column.label}",
                metadata={"created_via": "assistant"},
            )
            await ctx.db.commit()
            return ToolResult.success({
                "review_id": review.id, "column_id": column.id,
                "key": column.key, "mode": column.mode,
            }, preview_text=f"Added Tabular column: {column.label}")

        if action == "add_row":
            definition = dict(args.get("row") or {})
            label = str(definition.get("label") or "").strip()
            record_key = str(definition.get("record_key") or "").strip()
            document_ids = list(definition.get("source_document_ids") or [])
            if not label or not record_key:
                return ToolResult.error("Row label and record_key are required.", code=ErrorCode.VALIDATION)
            documents = list((await ctx.db.scalars(select(DealDocumentRow).where(
                DealDocumentRow.deal_id == deal.id,
                DealDocumentRow.id.in_(document_ids or ["-"]),
            ))).all())
            if len(documents) != len(set(document_ids)):
                return ToolResult.error(
                    "Every selected source must belong to the active Deal.",
                    code=ErrorCode.VALIDATION,
                )
            max_position = await ctx.db.scalar(select(func.coalesce(
                func.max(DealTabularSubjectRow.position), -1,
            )).where(DealTabularSubjectRow.review_id == review.id))
            row = DealTabularSubjectRow(
                tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                deal_id=deal.id, review_id=review.id,
                record_key=record_key, label=label,
                subject_type=review.row_subject_type,
                subject_id=definition.get("subject_id"),
                position=int(max_position) + 1, created_by_user_id=ctx.user_id,
            )
            ctx.db.add(row)
            await ctx.db.flush()
            for position, document in enumerate(documents):
                vault_file = await ctx.db.get(VaultFileRow, document.vault_file_id)
                ctx.db.add(DealTabularRowSourceRow(
                    tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                    deal_id=deal.id, review_id=review.id, row_id=row.id,
                    deal_document_id=document.id,
                    source_role="primary" if position == 0 else "amendment",
                    source_hash=vault_file.content_hash if vault_file else None,
                    position=position,
                ))
            columns = list((await ctx.db.scalars(select(DealTabularColumnRow).where(
                DealTabularColumnRow.review_id == review.id,
            ))).all())
            for column in columns:
                ctx.db.add(DealTabularCellRow(
                    tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                    deal_id=deal.id, review_id=review.id,
                    row_id=row.id, column_id=column.id,
                ))
            review.version += 1
            record_activity(
                ctx.db, review, activity_type="row_added",
                actor_user_id=ctx.user_id, target_type="row", target_id=row.id,
                summary=f"Added Tabular row: {row.label}",
                metadata={"created_via": "assistant", "source_count": len(documents)},
            )
            await ctx.db.commit()
            return ToolResult.success({
                "review_id": review.id, "row_id": row.id,
                "source_count": len(documents),
            }, preview_text=f"Added Tabular row: {row.label}")

        if action == "add_source":
            row_id = str(args.get("row_id") or "")
            document_id = str(args.get("deal_document_id") or "")
            source_row = await ctx.db.scalar(select(DealTabularSubjectRow).where(
                DealTabularSubjectRow.id == row_id,
                DealTabularSubjectRow.review_id == review.id,
            ))
            source_document = await ctx.db.scalar(select(DealDocumentRow).where(
                DealDocumentRow.id == document_id,
                DealDocumentRow.deal_id == deal.id,
            ))
            if source_row is None or source_document is None:
                return ToolResult.error(
                    "The selected row and source must belong to the active Deal Review.",
                    code=ErrorCode.VALIDATION,
                )
            existing_source = await ctx.db.scalar(select(DealTabularRowSourceRow.id).where(
                DealTabularRowSourceRow.row_id == source_row.id,
                DealTabularRowSourceRow.deal_document_id == source_document.id,
            ))
            if existing_source is not None:
                return ToolResult.error(
                    "That Deal source is already linked to the row.",
                    code=ErrorCode.VALIDATION,
                )
            source_position = await ctx.db.scalar(select(func.coalesce(
                func.max(DealTabularRowSourceRow.position), -1,
            )).where(DealTabularRowSourceRow.row_id == source_row.id))
            position = int(source_position if source_position is not None else -1) + 1
            vault_file = await ctx.db.get(VaultFileRow, source_document.vault_file_id)
            source = DealTabularRowSourceRow(
                id=str(uuid.uuid4()),
                tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                deal_id=deal.id, review_id=review.id, row_id=source_row.id,
                deal_document_id=source_document.id,
                source_role=str(args.get("source_role") or "reference"),
                source_locator=dict(args.get("source_locator") or {}),
                source_hash=vault_file.content_hash if vault_file else None,
                position=position,
            )
            ctx.db.add(source)
            cells = list((await ctx.db.scalars(select(DealTabularCellRow).where(
                DealTabularCellRow.row_id == source_row.id,
                DealTabularCellRow.is_locked.is_(False),
            ))).all())
            for cell in cells:
                cell.is_stale = True
                cell.execution_status = "stale"
            review.version += 1
            record_activity(
                ctx.db, review, activity_type="source_added",
                actor_user_id=ctx.user_id, target_type="row_source", target_id=source.id,
                summary=f"Linked Deal evidence to {source_row.label}",
                metadata={
                    "created_via": "assistant",
                    "deal_document_id": source_document.id,
                },
            )
            try:
                await ctx.db.commit()
            except IntegrityError:
                await ctx.db.rollback()
                return ToolResult.error(
                    "That Deal source is already linked to the row.",
                    code=ErrorCode.VALIDATION,
                )
            return ToolResult.success({
                "review_id": review.id, "row_id": source_row.id,
                "source_id": source.id, "deal_document_id": source_document.id,
            }, preview_text=f"Linked evidence to {source_row.label}")

        if action == "run":
            idempotency_key = str(args.get("idempotency_key") or uuid.uuid4())
            existing = await ctx.db.scalar(select(DealTabularRunRow).where(
                DealTabularRunRow.review_id == review.id,
                DealTabularRunRow.idempotency_key == idempotency_key,
            ))
            if existing is not None:
                run = existing
                if run.status != "queued":
                    return ToolResult.success({
                        "review_id": review.id, "run_id": run.id,
                        "status": run.status, "completed_cells": run.completed_cells,
                        "failed_cells": run.failed_cells,
                        "skipped_cells": run.skipped_cells,
                    }, preview_text=f"Tabular run {run.status}")
            else:
                columns = list((await ctx.db.scalars(select(DealTabularColumnRow).where(
                    DealTabularColumnRow.review_id == review.id,
                ))).all())
                rows = list((await ctx.db.scalars(select(DealTabularSubjectRow).where(
                    DealTabularSubjectRow.review_id == review.id,
                ))).all())
                selected_columns = set(args.get("column_ids") or [item.id for item in columns])
                selected_rows = set(args.get("row_ids") or [item.id for item in rows])
                executable = [
                    item.id for item in columns
                    if item.id in selected_columns and item.mode != "manual"
                ]
                if not executable or not selected_rows:
                    return ToolResult.error(
                        "The Review needs executable columns and rows.",
                        code=ErrorCode.VALIDATION,
                    )
                run = DealTabularRunRow(
                    tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                    deal_id=deal.id, review_id=review.id,
                    idempotency_key=idempotency_key,
                    target_column_ids=executable, target_row_ids=list(selected_rows),
                    total_cells=len(executable) * len(selected_rows),
                    created_by_user_id=ctx.user_id,
                )
                ctx.db.add(run)
                await ctx.db.commit()
            await ctx.emit_progress(
                phase="tabular_execution", percent=0,
                message=f"Running {review.title}",
            )
            try:
                run = await execute_run(ctx.db, run.id)
            # rationale: Assistant tool execution is a provider boundary; convert any
            # unexpected adapter failure into a durable failed run and typed ToolResult.
            except Exception as exc:
                await ctx.db.rollback()
                await fail_run(ctx.db, run.id, exc)
                return ToolResult.error(
                    f"Tabular run failed: {exc}", code=ErrorCode.INTERNAL,
                )
            await ctx.emit_progress(
                phase="tabular_execution", percent=100,
                message=f"{run.completed_cells} cells completed",
            )
            return ToolResult.success({
                "review_id": review.id, "run_id": run.id, "status": run.status,
                "completed_cells": run.completed_cells,
                "failed_cells": run.failed_cells, "skipped_cells": run.skipped_cells,
            }, preview_text=f"Tabular run {run.status}")

        cells = list((await ctx.db.scalars(select(DealTabularCellRow).where(
            DealTabularCellRow.review_id == review.id,
        ))).all())
        if action == "summarize":
            return ToolResult.success({
                "review_id": review.id, "title": review.title,
                "status": review.status, "cell_count": len(cells),
                "completed": sum(item.execution_status == "completed" for item in cells),
                "failed": sum(item.execution_status == "failed" for item in cells),
                "stale": sum(item.is_stale for item in cells),
                "verified": sum(item.review_status == "verified" for item in cells),
                "flagged": sum(item.flag is not None for item in cells),
                "values": [{
                    "cell_id": item.id, "row_id": item.row_id,
                    "column_id": item.column_id, "display_value": item.display_value,
                    "review_status": item.review_status,
                } for item in cells[:200]],
            }, preview_text=f"Tabular Review summary: {review.title}")
        if action == "propose_promotion":
            cell_id = str(args.get("cell_id") or "")
            promotion_cell = next((item for item in cells if item.id == cell_id), None)
            if promotion_cell is None:
                return ToolResult.error("Tabular cell not found.", code=ErrorCode.NOT_FOUND)
            return ToolResult.success({
                "review_id": review.id, "cell_id": promotion_cell.id,
                "canonical_key": args.get("canonical_key"),
                "eligible": (
                    promotion_cell.review_status == "verified"
                    and promotion_cell.is_locked
                ),
                "requirements": {
                    "verified": promotion_cell.review_status == "verified",
                    "locked": promotion_cell.is_locked,
                    "explicit_user_confirmation_required": True,
                },
            }, preview_text="Prepared authoritative Deal-value promotion proposal")
        return ToolResult.error("Unsupported Tabular action.", code=ErrorCode.VALIDATION)
