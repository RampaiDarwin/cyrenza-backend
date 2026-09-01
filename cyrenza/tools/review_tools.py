"""Narrow Assistant surfaces over the internal Deal review implementation."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from typing import Any

from sqlalchemy import select

from cyrenza.cre.professional_work import (
    attach_component,
    resolve_deal_work_projection,
)
from cyrenza.models import (
    ConversationRow,
    ProfessionalWorkRow,
    TabularTableRow,
)
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult
from cyrenza.tools.tabular import TabularTool

EVIDENCE_ACTIONS = (
    "review_schema",
    "get_table",
    "list_variances",
    "list_diligence",
    "create_diligence",
)
TABULAR_ACTIONS = (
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
    "summarize",
    "get_grid",
    "update_cell",
    "export_ready",
    "output_context",
    "attach_context",
)
TABULAR_MUTATIONS = {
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
    "update_cell",
    "attach_context",
}


def _tabular_assignment_type(args: dict[str, Any]) -> str:
    from cyrenza.cre.taxonomy import PROFESSIONAL_ASSIGNMENT_SURFACES

    explicit = str(args.get("assignment_type") or "").strip()
    if explicit:
        if PROFESSIONAL_ASSIGNMENT_SURFACES.get(explicit) != "tabular":
            raise ValueError("The requested assignment type is not Tabular work")
        return explicit
    objective = " ".join(
        str(args.get(key) or "")
        for key in (
            "title",
            "purpose",
            "instructions",
            "row_subject_type",
            "deal_type",
        )
    ).lower()
    for terms, assignment_type in (
        (("lender", "financing proposal", "term sheet"), "lender_comparison"),
        (("bid", "disposition offer"), "bid_comparison"),
        (("draw", "development budget", "cost to complete"), "draw_review"),
        (("rent roll", "tenant schedule"), "rent_roll_review"),
        (("lease", "amendment"), "lease_review"),
        (("operating statement", "actual versus budget", "performance period"), "operating_statement_review"),
        (("reconcile", "reconciliation", "variance"), "reconciliation"),
    ):
        if any(term in objective for term in terms):
            return assignment_type
    return "structured_evidence_review"


def _turn_external_references(ctx: ToolContext) -> list[dict[str, str | None]]:
    references: list[dict[str, str | None]] = []
    seen: set[tuple[str, str]] = set()
    for item in ctx.tool_results_this_turn.get("market_data", []):
        if not isinstance(item, dict):
            continue
        if item.get("provider") == "costar" and item.get("resource_id"):
            source_system = "costar"
            external_id = str(item["resource_id"])
            object_type = "market_record"
        elif item.get("url_hash"):
            source_system = "web"
            external_id = str(item["url_hash"])
            object_type = "research_source"
        else:
            continue
        key = (source_system, external_id)
        if key in seen:
            continue
        seen.add(key)
        references.append(
            {
                "source_system": source_system,
                "object_type": object_type,
                "external_id": external_id,
                "source_url": str(item.get("url") or "") or None,
            }
        )
    return references


class _ReviewSurface(BaseTool):
    actions: tuple[str, ...] = ()
    _implementation = TabularTool()

    @property
    def parameters(self) -> dict[str, Any]:
        schema = deepcopy(self._implementation.parameters)
        schema["properties"]["action"]["enum"] = list(self.actions)
        schema["properties"].pop("work_evidence_id", None)
        schema["properties"].pop("work_evidence_ids", None)
        schema["properties"].pop("source_strategy", None)
        schema["properties"].pop("deal_type", None)
        schema["properties"].pop("asset_class", None)
        schema["properties"]["vault_file_id"] = {"type": "string"}
        schema["properties"]["vault_file_ids"] = {
            "type": "array",
            "items": {"type": "string"},
        }
        return schema

    async def _bound_context(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
        *,
        require_binding: bool,
        tabular_id: str | None = None,
    ) -> tuple[ToolContext | None, ProfessionalWorkRow | None, ToolResult | None]:
        work_id = str(ctx.professional_work_id or "")
        if not work_id and tabular_id:
            review = await ctx.db.scalar(
                select(TabularTableRow).where(
                    TabularTableRow.id == tabular_id,
                    TabularTableRow.tenant_id == ctx.tenant_id,
                    TabularTableRow.workspace_id == ctx.workspace_id,
                )
            )
            work_id = review.professional_work_id if review is not None else ""
        if not work_id:
            if require_binding:
                return (
                    None,
                    None,
                    ToolResult.error(
                        "The requested action is not connected to an active table.",
                        code=ErrorCode.VALIDATION,
                    ),
                )
            return ctx, None, None
        from cyrenza.models import DealRow

        deal = (
            await ctx.db.scalar(
                select(DealRow).where(
                    DealRow.id == ctx.deal_id,
                    DealRow.tenant_id == ctx.tenant_id,
                    DealRow.workspace_id == ctx.workspace_id,
                )
            )
            if ctx.deal_id
            else None
        )
        projection = (
            await resolve_deal_work_projection(
                ctx.db,
                deal=deal,
                professional_work_id=work_id,
            )
            if deal
            else None
        )
        authority_id = projection.id if projection else work_id
        from cyrenza.cre.work_authority import get_authorized_work

        try:
            authority = await get_authorized_work(
                ctx.db,
                work_id=authority_id,
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                caller_role=ctx.tenant_role,
            )
        except (ValueError, PermissionError):
            authority = None
        if authority is None or (require_binding and authority.status in {"accepted", "cancelled"}):
            return (
                None,
                None,
                ToolResult.error(
                    "This assignment cannot receive the requested Tabular action.",
                    code=ErrorCode.VALIDATION,
                ),
            )
        if tabular_id:
            bound_review = await ctx.db.scalar(
                select(TabularTableRow.id).where(
                    TabularTableRow.id == tabular_id,
                    TabularTableRow.professional_work_id == authority.id,
                    TabularTableRow.tenant_id == ctx.tenant_id,
                    TabularTableRow.workspace_id == ctx.workspace_id,
                )
            )
            if bound_review is None:
                return (
                    None,
                    None,
                    ToolResult.error(
                        "The table is not part of this assignment.",
                        code=ErrorCode.VALIDATION,
                    ),
                )
        return (
            replace(
                ctx,
                professional_work_id=authority.id,
            ),
            projection,
            None,
        )


class EvidenceReviewTool(_ReviewSurface):
    """Inspect evidence and create source-linked diligence findings."""

    actions = EVIDENCE_ACTIONS

    @property
    def name(self) -> str:
        return "evidence_review"

    @property
    def description(self) -> str:
        return (
            "Inspect the active Deal's CRE evidence schedules, variances and "
            "diligence register. Cyrenza may create a finding inside explicit "
            "professional work, but cannot approve extracted rows, resolve "
            "variances, close findings or accept risk."
        )

    def authorization_requirement(self, args: dict[str, Any]):
        if str(args.get("action") or "") == "create_diligence":
            return ToolAuthorizationRequirement("editor", "review")
        return ToolAuthorizationRequirement("viewer", "read")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        if action not in self.actions:
            return ToolResult.error(
                "That evidence action is reserved to a professional user.",
                code=ErrorCode.PERMISSION,
            )
        bound_ctx, work, error = await self._bound_context(
            args,
            ctx,
            require_binding=action == "create_diligence",
        )
        if error:
            return error
        result = await self._implementation.execute(args, bound_ctx or ctx)
        if result.is_error or action != "create_diligence" or work is None:
            return result
        issue_id = str(((result.data or {}).get("issue") or {}).get("issue_id") or "")
        if issue_id:
            await attach_component(
                ctx.db,
                work=work,
                component_type="diligence_issue",
                component_id=issue_id,
                role="finding",
                user_id=ctx.user_id,
            )
            await ctx.db.commit()
        return result


class TabularAssistantTool(_ReviewSurface):
    """Produce saved flexible reviews without granting professional approval."""

    actions = TABULAR_ACTIONS

    @property
    def name(self) -> str:
        return "tabular"

    @property
    def description(self) -> str:
        return (
            "Plan, create and revise source-connected CRE tables from Home or an "
            "active Deal. Rows may represent documents or CRE subjects; columns may "
            "extract, analyse, classify or calculate. Cyrenza establishes the internal "
            "assignment boundary automatically for an explicit create instruction, but "
            "never reviews, accepts or exercises professional authority."
        )

    def authorization_requirement(self, args: dict[str, Any]):
        if str(args.get("action") or "") in TABULAR_MUTATIONS:
            return ToolAuthorizationRequirement("editor", "review")
        return ToolAuthorizationRequirement("viewer", "read")

    async def _plan_unbound(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
    ) -> ToolResult:
        from cyrenza.cre.tabular_planner import plan_tabular

        deal_type = str(args["deal_type"]) if args.get("deal_type") else None
        asset_class = str(args["asset_class"]) if args.get("asset_class") else None
        if ctx.deal_id:
            from cyrenza.models import DealRow, PropertyRow

            deal = await ctx.db.scalar(
                select(DealRow).where(
                    DealRow.id == ctx.deal_id,
                    DealRow.tenant_id == ctx.tenant_id,
                    DealRow.workspace_id == ctx.workspace_id,
                )
            )
            if deal is not None:
                deal_type = deal_type or deal.deal_type
                if deal.property_id and not asset_class:
                    property_row = await ctx.db.get(PropertyRow, deal.property_id)
                    if property_row is not None:
                        asset_class = property_row.asset_class

        try:
            plan = plan_tabular(
                objective=str(args.get("purpose") or args.get("instructions") or args.get("title") or ""),
                deal_type=deal_type,
                asset_class=asset_class,
                row_subject_type=(str(args["row_subject_type"]) if args.get("row_subject_type") else None),
                requested_columns=list(args.get("columns") or []) or None,
                assignment_type=(str(args["assignment_type"]) if args.get("assignment_type") else None),
            )
        except ValueError as exc:
            return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        return ToolResult.success(
            {
                "title": plan.title,
                "objective": plan.objective,
                "deal_type": plan.deal_type,
                "asset_class": plan.asset_class,
                "row_subject_type": plan.row_subject_type,
                "columns": plan.columns,
                "rationale": plan.rationale,
            },
            preview_text=f"Planned {plan.title}",
        )

    async def _establish_internal_assignment(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
    ) -> tuple[ToolContext | None, ToolResult | None]:
        """Persist the authority required by an explicit Home Tabular instruction.

        This is not a second user flow. The user's create instruction is the
        authorization to establish editable working material. Acceptance and
        consequential Deal authority remain separate authenticated actions.
        """
        from cyrenza.cre.work_authority import create_work

        title = str(args.get("title") or "").strip()
        purpose = str(args.get("purpose") or args.get("instructions") or title).strip()
        if not title or not purpose:
            return None, ToolResult.error(
                "A title and professional objective are required.",
                code=ErrorCode.VALIDATION,
            )
        try:
            assignment_type = _tabular_assignment_type(args)
        except ValueError as exc:
            return None, ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        origin_material = "|".join(
            (
                ctx.conversation_id or "conversation",
                ctx.message_id or "message",
                title,
                purpose,
            )
        )
        origin_key = "assistant-tabular:" + sha256(origin_material.encode("utf-8")).hexdigest()
        candidates = list(
            (
                await ctx.db.scalars(
                    select(ProfessionalWorkRow)
                    .where(
                        ProfessionalWorkRow.tenant_id == ctx.tenant_id,
                        ProfessionalWorkRow.workspace_id == ctx.workspace_id,
                        ProfessionalWorkRow.created_by_user_id == ctx.user_id,
                        ProfessionalWorkRow.status != "cancelled",
                        ProfessionalWorkRow.title == title,
                    )
                    .order_by(ProfessionalWorkRow.created_at.desc())
                    .limit(25)
                )
            ).all()
        )
        existing = next(
            (item for item in candidates if dict(item.scope or {}).get("assistant_origin_key") == origin_key),
            None,
        )
        if existing is not None:
            return replace(ctx, professional_work_id=existing.id), None

        file_ids = list(dict.fromkeys(ctx.vault_file_ids))
        if ctx.deal_id:
            subjects = [
                {
                    "subject_type": "deal",
                    "subject_id": ctx.deal_id,
                    "role": "primary",
                }
            ]
        else:
            subjects = (
                [
                    {
                        "subject_type": "document",
                        "subject_id": file_id,
                        "role": ("primary" if index == 0 else "supporting"),
                    }
                    for index, file_id in enumerate(file_ids)
                ]
                if file_ids
                else [
                    {
                        "subject_type": "document_set",
                        "subject_id": (f"conversation:{ctx.conversation_id}" if ctx.conversation_id else origin_key),
                        "role": "primary",
                    }
                ]
            )
        evidence = [
            {"vault_file_id": file_id, "role": ("primary" if index == 0 else "supporting")}
            for index, file_id in enumerate(file_ids)
        ]
        external_references = _turn_external_references(ctx)
        try:
            work = await create_work(
                ctx.db,
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                user_id=ctx.user_id,
                assignment_type=assignment_type,
                title=title,
                purpose=purpose,
                instructions=str(args.get("instructions") or "") or None,
                subjects=subjects,
                evidence=evidence,
                external_references=external_references,
                expected_outputs=["source-connected Tabular schedule"],
                responsibility_manifest={
                    "completion_standard": "reviewable_work",
                    "cyrenza_produces": ["source-connected reviewable table"],
                    "client_provides": ["available evidence and approved assumptions"],
                    "client_retains": ["professional judgment", "final authority"],
                },
                scope={
                    "assistant_origin_key": origin_key,
                    "result_form": "tabular",
                },
                deal_context_id=ctx.deal_id,
                caller_role=ctx.tenant_role,
            )
            await ctx.db.commit()
        except (ValueError, PermissionError) as exc:
            await ctx.db.rollback()
            return None, ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        return replace(ctx, professional_work_id=work.id), None

    async def _list_workspace_tables(
        self,
        ctx: ToolContext,
    ) -> ToolResult:
        from cyrenza.cre.work_authority import get_authorized_work

        statement = select(TabularTableRow).where(
            TabularTableRow.tenant_id == ctx.tenant_id,
            TabularTableRow.workspace_id == ctx.workspace_id,
            TabularTableRow.status != "archived",
        )
        if ctx.deal_id:
            statement = statement.where(TabularTableRow.deal_id == ctx.deal_id)
        rows = list((await ctx.db.scalars(statement.order_by(TabularTableRow.updated_at.desc()).limit(100))).all())
        visible: list[TabularTableRow] = []
        for row in rows:
            try:
                await get_authorized_work(
                    ctx.db,
                    work_id=row.professional_work_id,
                    tenant_id=ctx.tenant_id,
                    user_id=ctx.user_id,
                    caller_role=ctx.tenant_role,
                )
            except (ValueError, PermissionError):
                continue
            visible.append(row)
        return ToolResult.success(
            {
                "tables": [
                    {
                        "tabular_id": row.id,
                        "title": row.title,
                        "purpose": row.purpose,
                        "row_subject_type": row.row_subject_type,
                        "status": row.status,
                        "version": row.version,
                    }
                    for row in visible
                ],
            },
            preview_text=f"{len(visible)} Tabular table(s)",
        )

    async def _admit_instruction_files(
        self,
        *,
        args: dict[str, Any],
        ctx: ToolContext,
    ) -> tuple[dict[str, Any], ToolResult | None]:
        from cyrenza.cre.work_authority import admit_evidence, get_authorized_work

        file_ids = list(
            dict.fromkeys(
                [
                    *ctx.vault_file_ids,
                    *list(args.get("vault_file_ids") or []),
                    *([str(args["vault_file_id"])] if args.get("vault_file_id") else []),
                ]
            )
        )
        if not file_ids:
            return args, None
        assert ctx.professional_work_id is not None
        try:
            work = await get_authorized_work(
                ctx.db,
                work_id=ctx.professional_work_id,
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                caller_role=ctx.tenant_role,
            )
            evidence = [
                await admit_evidence(
                    ctx.db,
                    work=work,
                    user_id=ctx.user_id,
                    caller_role=ctx.tenant_role,
                    vault_file_id=file_id,
                    role="supporting",
                    reason="Evidence added through Tabular",
                )
                for file_id in file_ids
            ]
            await ctx.db.commit()
        except (ValueError, PermissionError) as exc:
            await ctx.db.rollback()
            return args, ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
        enriched = dict(args)
        if not enriched.get("work_evidence_id") and len(evidence) == 1:
            enriched["work_evidence_id"] = evidence[0].id
        return enriched, None

    async def _remember_table_context(
        self,
        *,
        ctx: ToolContext,
        tabular_id: str,
    ) -> None:
        if not ctx.conversation_id:
            return
        conversation = await ctx.db.scalar(
            select(ConversationRow).where(
                ConversationRow.id == ctx.conversation_id,
                ConversationRow.tenant_id == ctx.tenant_id,
                ConversationRow.workspace_id == ctx.workspace_id,
                ConversationRow.user_id == ctx.user_id,
            )
        )
        if conversation is None:
            return
        metadata = dict(conversation.metadata_ or {})
        metadata["active_tabular_context"] = {
            "tabular_id": tabular_id,
            "selection": None,
        }
        conversation.metadata_ = metadata
        await ctx.db.commit()

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        if action not in self.actions:
            return ToolResult.error(
                "That Tabular Review action is reserved to a professional user.",
                code=ErrorCode.PERMISSION,
            )
        tabular_id = str(
            args.get("tabular_id") or (ctx.active_component_id if ctx.active_surface == "tabular" else "") or ""
        )
        work_id = str(ctx.professional_work_id or "")
        if action == "plan" and not work_id:
            return await self._plan_unbound(args, ctx)
        if action == "list" and not work_id:
            return await self._list_workspace_tables(ctx)
        if action == "create" and not work_id:
            bound_ctx, creation_error = await self._establish_internal_assignment(
                args,
                ctx,
            )
            if creation_error:
                return creation_error
            assert bound_ctx is not None
            result = await self._implementation.execute(args, bound_ctx)
            if not result.is_error and result.data.get("tabular_id"):
                await self._remember_table_context(
                    ctx=bound_ctx,
                    tabular_id=str(result.data["tabular_id"]),
                )
            return result
        bound_ctx, _, error = await self._bound_context(
            args,
            ctx,
            require_binding=action in TABULAR_MUTATIONS,
            tabular_id=(tabular_id if action != "create" else None),
        )
        if error:
            return error
        effective_ctx = bound_ctx or ctx
        effective_args = dict(args)
        if action in {"add_source", "sync_evidence"}:
            effective_args, evidence_error = await self._admit_instruction_files(
                args=effective_args,
                ctx=effective_ctx,
            )
            if evidence_error:
                return evidence_error
        return await self._implementation.execute(effective_args, effective_ctx)


__all__ = ["EvidenceReviewTool", "TabularAssistantTool"]
