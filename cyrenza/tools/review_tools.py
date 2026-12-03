"""Narrow Assistant capabilities over the internal Deal review implementation."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from typing import Any

from sqlalchemy import false, or_, select

from cyrenza.cre.professional_work import resolve_deal_work_projection
from cyrenza.models import (
    ConversationRow,
    ProfessionalWorkRow,
    TabularCellRow,
    TabularColumnRow,
    TabularSubjectRow,
    TabularTableRow,
)
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult
from cyrenza.tools.tabular import TabularTool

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


class _TabularOperationsTool(_ReviewSurface):
    """Produce saved flexible reviews without granting professional approval."""

    actions = TABULAR_ACTIONS

    @property
    def name(self) -> str:
        return "tabular_operations"

    @property
    def description(self) -> str:
        return (
            "Plan, create and revise source-connected CRE tables from New instruction or an "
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
        """Persist the authority required by an explicit Tabular instruction.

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
        if action in {"add_source", "sync_evidence", "add_row"}:
            effective_args, evidence_error = await self._admit_instruction_files(
                args=effective_args,
                ctx=effective_ctx,
            )
            if evidence_error:
                return evidence_error
            # Admission and row binding are one effect. A locked row or invalid
            # replacement must not leave newly admitted evidence committed while
            # returning a failed instruction. The owning operation commits on
            # success; release all its pending writes on any rejected outcome.
            try:
                result = await self._implementation.execute(effective_args, effective_ctx)
            except BaseException:
                await effective_ctx.db.rollback()
                raise
            if result.is_error:
                await effective_ctx.db.rollback()
            return result
        return await self._implementation.execute(effective_args, effective_ctx)


def _tabular_key(label: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", label.casefold()).strip("_")
    return key[:80] or "question"


def _source_confirmed_missing_terms(grid: dict[str, Any], required_column_ids: set[str]) -> list[str]:
    """Name required terms the current source explicitly leaves unresolved."""
    rows = {
        str(row.get("row_id")): str(row.get("label") or "Subject")
        for row in grid.get("rows") or []
    }
    columns = {
        str(column.get("column_id")): str(column.get("label") or "Term")
        for column in grid.get("columns") or []
    }
    collective = {str(column.get('column_id')) for column in grid.get('columns') or []
                  if column.get('required') == 'at_least_one'}
    established = {str(cell.get('column_id')) for cell in grid.get('cells') or []
        if cell.get('value') is not None and cell.get('execution_status') == 'completed'
        and not cell.get('is_stale') and not cell.get('error') and cell.get('review_status') != 'rejected'}
    required_column_ids = required_column_ids - (collective & established)
    missing: list[str] = []
    for cell in grid.get("cells") or []:
        if (str(cell.get("column_id")) not in required_column_ids
                or cell.get("value") is not None
                or cell.get("execution_status") != "completed"
                or cell.get("is_stale")):
            continue
        for source in cell.get("provenance_sources") or []:
            if not isinstance(source, dict):
                continue
            locator = source.get("source_locator")
            if not isinstance(locator, dict):
                locator = {}
            if (source.get("evidence_support_method") != "explicit_unresolved_term"
                    and locator.get("evidence_support_method") != "explicit_unresolved_term"):
                continue
            quote = str(source.get("quoted_text") or "").strip()
            if quote:
                missing.append(f"{rows.get(str(cell.get('row_id')), 'Subject')} — "
                               f"{columns.get(str(cell.get('column_id')), 'Term')}: {quote[:180]}")
                break
        if len(missing) >= 4:
            break
    return missing


def _question_column(question: dict[str, Any]) -> dict[str, Any]:
    label = str(question.get("label") or "").strip()
    instruction = str(question.get("instruction") or "").strip()
    if not label or not instruction:
        raise ValueError("Every Tabular question requires a label and instruction")
    method = str(question.get("method") or "source_fact")
    from cyrenza.cre.tabular_terms import question_value_types

    types = question_value_types(label) if method == 'source_fact' else frozenset()
    if types and question.get('answer_type', 'text') not in types:
        raise ValueError('This question names a typed term in the CRE evidence contract. Use answer_type '
                         + ', '.join(sorted(types)) + '; retain original wording and qualifiers in source quotations. '
                         'An unestablished or ambiguous value remains unknown, never a guessed or untyped substitute.')
    mode = {
        "source_fact": "extraction",
        "interpretation": "analysis",
        "classification": "classification",
        "calculation": "deterministic_calculation",
    }.get(method)
    if mode is None:
        raise ValueError("Unsupported Tabular question method")
    inputs = list(question.get("uses") or [])
    if any(not isinstance(value, str) and type(value) is not int for value in inputs):
        raise ValueError("Use exact integer conversion factors; express fractions through divide questions, never rounded decimal factors. Financial rates belong in source or assumption questions.")
    dependencies = list(dict.fromkeys(_tabular_key(value) for value in inputs if isinstance(value, str)))
    calculation: dict[str, Any] = {}
    if mode == "deterministic_calculation":
        operation = str(question.get("calculation") or "").strip()
        if not operation or not dependencies:
            raise ValueError(
                "A calculated Tabular question requires a deterministic calculation and its input questions",
            )
        if (operation == "subtract" and len(inputs) == 2
                and all(isinstance(value, str) for value in inputs)
                and _tabular_key(inputs[0]) == _tabular_key(inputs[1])):
            raise ValueError("Subtracting the same input from itself cannot compare subjects. "
                             "Use distinct source-specific questions within one subject, or the returned "
                             "verified_comparisons for differences between subjects.")
        calculation = {
            "operation": operation,
            "operands": [{"column_key": _tabular_key(value)} if isinstance(value, str) else {"constant": value}
                         for value in inputs],
        }
    return {
        "key": _tabular_key(label),
        "label": label,
        "instruction": instruction,
        "data_type": str(question.get("answer_type") or "text"),
        "mode": mode,
        "format_config": {
            **{key: question[field] for field, key in
               (("currency", "currency"), ("unit", "unit"), ("preference", "ranking")) if question.get(field)},
        },
        "dependency_column_keys": dependencies,
        "calculation": calculation,
        "conditions": [],
    }


async def _unsupported_thresholds(questions: list[dict[str, Any]], ctx: ToolContext) -> bool:
    """A model-selected numeric threshold is not a professional assumption.

    Source-question operands retain the ordinary evidence checks. Literal
    materiality thresholds need the current instruction or applicable active
    firm guidance, not the model's rewritten tool instruction or prior chats.
    """
    requested = {Decimal(question["uses"][1]) for question in questions
                 if question.get("calculation") == "absolute_gte"
                 and len(question.get("uses") or []) == 2
                 and type(question["uses"][1]) is int}
    if not requested:
        return False
    if not ctx.user_instruction.strip():
        return True
    allowed: set[Decimal] = set()
    number = r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\w.])"
    label = r"\b(?:materiality|threshold)\b"
    for clause in re.split(r"[;\n]|[.!?](?:\s+|$)", ctx.user_instruction):
        if re.search(r"\b(?:not|no|never|without|omit|exclude|don['’]t)\b[^;\n]{0,40}" + label, clause, re.I):
            continue
        if re.search(label + r"[^;\n]{0,24}\b(?:is not|must not|should not|isn['’]t)\b", clause, re.I):
            continue
        for pattern in (label + r"[^\d;\n]{0,40}(" + number + ")",
                        "(" + number + r")[^\d;\n]{0,32}" + label):
            for match in re.finditer(pattern, clause, re.I):
                allowed.add(Decimal(match.group(1).replace(",", "")))
    if requested <= allowed:
        return False
    from cyrenza.pipeline.context import _fetch_firm_intelligence_context

    guidance = await _fetch_firm_intelligence_context(
        tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
        query=ctx.user_instruction, deal_id=ctx.deal_id, db=ctx.db,
    )
    for fragment in guidance.fragments:
        if fragment.provenance.source_type != "firm_standard":
            continue
        for requirement in json.loads(fragment.content).get("requirements") or []:
            if requirement.get("applies_to_instruction") is False:
                continue
            threshold = requirement.get("threshold") or {}
            value = threshold.get("value")
            if threshold.get("operator") == "gte" and type(value) in {int, float}:
                allowed.add(Decimal(str(value)))
    return not requested <= allowed


def _requests_cell_repair(instruction: str) -> bool:
    return bool(re.match(r'^(?:please\s+)?(?:retry|repair|rerun|recover)\b', instruction.strip(), re.IGNORECASE))


class TabularAssistantTool(BaseTool):
    """Apply one professional instruction to one source-connected table.

    The model describes the questions and subjects in professional language.
    Private Tabular operations own row, column, cell, execution and evidence
    mechanics; those operations are never registered as Assistant tools.
    """

    _operations = _TabularOperationsTool()

    def _validate_inputs(self, args: dict[str, Any]) -> str | None:
        error = super()._validate_inputs(args)
        if error:
            return error
        from cyrenza.cre.tabular import validate_column_definition

        errors = []
        for question in args.get("questions") or []:
            try:
                column = _question_column(question)
                validate_column_definition(mode=column["mode"], data_type=column["data_type"],
                    instruction=column["instruction"], dependencies=column["dependency_column_keys"],
                    calculation=column["calculation"], conditions=column["conditions"])
            except ValueError as exc:
                errors.append(f"{question.get('label', 'Question')}: {exc}")
        return '; '.join(errors[:8]) if errors else None

    @property
    def name(self) -> str:
        return "tabular"

    @property
    def description(self) -> str:
        return (
            "Create, inspect or change one source-connected CRE table from the "
            "professional's instruction. State the professional questions and subjects; "
            "do not plan row, column, cell, source-sync or execution operations. New "
            "evidence is evaluated through the established questions automatically. "
            "To repair failed or stale results, give a retry/repair instruction for the existing table; "
            "do not change its questions merely to restart execution. "
            "Do not add unrequested materiality tests or invent financial thresholds. "
            "When the instruction or applicable firm guidance supplies an absolute "
            "materiality threshold, use absolute_gte with [Variance, supplied threshold] "
            "and boolean answer_type, not a model classification."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        from cyrenza.cre.tabular import _CALCULATION_OPERATIONS, TABULAR_DATA_TYPES

        return {
            "type": "object",
            "properties": {
                "instruction": {
                    "type": "string",
                    "description": "The professional outcome to establish or change in Tabular.",
                    "minLength": 1,
                },
                "tabular_id": {
                    "type": "string",
                    "description": "Existing table when the instruction continues prior Tabular work.",
                },
                "vault_file_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 500,
                },
                "questions": {
                    "type": "array",
                    "description": "Each question is answered independently from ONE subject's evidence. Never ask a per-subject question to compare other rows: between-subject numeric/date comparisons are returned automatically as verified_comparisons. For an existing table, send only additions or actual revisions; unmentioned questions remain. Do not resupply unchanged questions to repair partial execution.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "instruction": {"type": "string"},
                            "method": {
                                "type": "string",
                                "description": "Read, interpret or classify this subject's evidence only, or calculate from this subject's input questions. Cross-subject comparison is not a per-row finding or classification question.",
                                "enum": [
                                    "source_fact",
                                    "interpretation",
                                    "classification",
                                    "calculation",
                                ],
                            },
                            "answer_type": {
                                "type": "string",
                                "enum": sorted(TABULAR_DATA_TYPES - {'finding', 'json'}),
                                "description": "Use date for a single calendar date; area with an explicit unit for a single square-foot/metre quantity; money with currency for amounts. Preserve approximation wording in the source quotation, not by turning a single quantity/date into text. Use text for parties, addresses, period ranges or genuinely non-singular quantities; never collapse an ambiguous range into one number.",
                            },
                            "currency": {"type":"string", "pattern":"^[A-Z]{3}$", "description":"Currency established from evidence or explicit instruction for monetary questions."},
                            "unit": {"type":"string", "maxLength":80},
                            "preference": {"type":"string", "enum":["higher","lower"], "description":"Only when the professional supplied a comparison objective. Marks its ranking direction, not approval."},
                            "calculation": {
                                "type": "string",
                                "enum": sorted(_CALCULATION_OPERATIONS),
                                "description": "One deterministic method. For interest-only monthly payments use interest_only_payment with [Principal, Annual rate]. For full-term interest use interest_only_total_interest with [Principal, Annual rate, Term in months]. These methods include the annual-to-monthly conversion. Add fees separately. multiply alone does not calculate a monthly payment from an annual rate. Never replace a calculation with interpretation.",
                            },
                            "uses": {
                                "type": "array",
                                "description": "Ordered input question labels within the SAME subject, or exact integer conversion factors (for example [Annual interest, 12] with divide). Never approximate a fraction such as 1/12 using 0.083333. Financial amounts/rates must reference source or assumption questions. Calculated questions may depend on earlier calculated questions. Differences BETWEEN subjects are returned as verified_comparisons when complete; do not create per-subject difference questions to compare two offers.",
                                "items": {"anyOf": [{"type": "string"}, {"type": "integer"}]},
                            },
                        },
                        "required": ["label", "instruction"],
                        "additionalProperties": False,
                    },
                },
                "subjects": {
                    "type": "array",
                    "description": "Named CRE subjects to add, or existing subjects whose exact supporting source_file_ids are being supplemented. Existing labels retain their row identity; new evidence is not a new subject merely because it is a new file.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "subject_id": {"type": ["string", "null"]},
                            "source_file_ids": {
                                "type": "array", "items": {"type": "string"},
                                "description": "Exact authorized files supporting this named subject. Required for a source-backed subject; never infer a file from list order.",
                            },
                        },
                        "required": ["label"],
                        "additionalProperties": False,
                    },
                },
                "remove_questions": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "remove_subjects": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "output": {
                    "type": "string",
                    "enum": ["table", "xlsx"],
                    "default": "table",
                },
            },
            "required": ["instruction"],
            "additionalProperties": False,
        }

    def authorization_requirement(self, args: dict[str, Any]):
        mutates = bool(
            _requests_cell_repair(str(args.get('instruction') or ''))
            or
            not args.get("tabular_id")
            or args.get("vault_file_ids")
            or args.get("questions")
            or args.get("subjects")
            or args.get("remove_questions")
            or args.get("remove_subjects")
        )
        return ToolAuthorizationRequirement(
            "editor" if mutates else "viewer",
            "review" if mutates else "read",
        )

    async def _call(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
    ) -> ToolResult:
        return await self._operations.safe_execute(args, ctx)

    async def _synchronize_method_requirements(self, tabular_id: str, ctx: ToolContext):
        """The engine, not the model, owns prerequisites for promised methods."""
        columns = list((await ctx.db.scalars(select(TabularColumnRow).where(
            TabularColumnRow.tabular_id == tabular_id))).all())
        by_id = {column.id: column for column in columns}
        required = {column.id for column in columns if column.mode == 'deterministic_calculation'
                    or (column.format_config or {}).get('ranking') in {'higher', 'lower'}}
        pending = list(required)
        while pending:
            for dependency in by_id[pending.pop()].dependency_column_ids or []:
                if dependency not in by_id:
                    return False, ToolResult.error('A required method has an unresolved input question.', code=ErrorCode.VALIDATION)
                if dependency not in required:
                    required.add(dependency)
                    pending.append(dependency)
        changed = False
        for column in columns:
            config = dict(column.format_config or {})
            config.pop('required_scope', None)
            if column.is_required == (column.id in required) and config == (column.format_config or {}):
                continue
            table = await ctx.db.get(TabularTableRow, tabular_id, populate_existing=True)
            if table is None:
                return changed, ToolResult.error("Tabular result not found", code=ErrorCode.NOT_FOUND)
            result = await self._call({'action': 'update_column', 'tabular_id': tabular_id,
                'column_id': column.id, 'expected_version': table.version,
                'column': {'is_required': column.id in required, 'format_config': config}}, ctx)
            if result.is_error:
                return changed, result
            changed = True
        return changed, None

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        instruction = str(args.get("instruction") or "").strip()
        from cyrenza.cre.tabular_terms import requests_option_ranking

        if (any(question.get('preference') for question in args.get('questions') or [])
                and (ctx.user_instruction or ctx.enforce_authorization)
                and not requests_option_ranking(ctx.user_instruction)):
            return ToolResult.error(
                "The professional requested a comparison, not a preferred or winning option. "
                "Omit preference; preserve the sourced quantities, differences and limitations. "
                "A model-rewritten instruction cannot authorize a ranking.",
                code=ErrorCode.VALIDATION, effect_not_started=True)
        if await _unsupported_thresholds(list(args.get("questions") or []), ctx):
            return ToolResult.error(
                "A proposed numeric materiality threshold has no basis in the current professional "
                "instruction or applicable active firm guidance. Omit the unrequested test; "
                "if evidence establishes a required threshold, reference its source question. "
                "Do not invent a threshold or ask for one merely to complete a narrower comparison.",
                code=ErrorCode.VALIDATION,
            )
        tabular_id = str(
            args.get("tabular_id")
            or (ctx.active_component_id if ctx.active_surface == "tabular" else "")
            or ""
        )
        file_ids = list(
            dict.fromkeys([*ctx.vault_file_ids, *list(args.get("vault_file_ids") or []),
                           *(file_id for subject in args.get("subjects") or [] for file_id in subject.get("source_file_ids") or [])])
        )
        if file_ids and any(not subject.get("source_file_ids") for subject in args.get("subjects") or []):
            return ToolResult.error(
                "Each named subject needs its supporting source_file_ids. Identify the files from the evidence, "
                "or omit subjects to compare each supplied document. Do not create unbound named rows.",
                code=ErrorCode.VALIDATION,
            )
        effective_ctx = replace(ctx, vault_file_ids=tuple(file_ids))
        requested_questions = [_question_column(dict(question)) for question in args.get('questions') or []]

        created_now = False
        if not tabular_id:
            planned = await self._call(
                {"action": "plan", "purpose": instruction},
                effective_ctx,
            )
            if planned.is_error:
                return planned
            planned_columns = list(planned.data.get("columns") or [])
            # Explicit questions replace the starting recipe. Appending both
            # silently duplicated the same professional terms under new names.
            columns = requested_questions or planned_columns
            rows = [
                {
                    "record_key": f"assistant:{_tabular_key(str(subject['label']))}",
                    "label": str(subject["label"]),
                    "subject_type": str(planned.data["row_subject_type"]),
                    "subject_id": subject.get("subject_id"),
                    "source_file_ids": list(subject.get("source_file_ids") or []),
                }
                for subject in list(args.get("subjects") or [])
            ]
            created = await self._call(
                {
                    "action": "create",
                    "title": str(planned.data["title"]),
                    "purpose": instruction,
                    "instructions": instruction,
                    "row_subject_type": str(planned.data["row_subject_type"]),
                    "source_strategy": "work_evidence",
                    "columns": columns,
                    "rows": rows,
                },
                effective_ctx,
            )
            if created.is_error:
                return created
            tabular_id = str(created.data["tabular_id"])
            created_now = True

        authorized = await self._call(
            {"action": "get_grid", "tabular_id": tabular_id},
            effective_ctx,
        )
        if authorized.is_error:
            return authorized

        # A second model round cannot repair a source-stated unknown by
        # adding questions or rerunning the same evidence. Join the existing
        # worker, then return the precise missing term before any mutation.
        prior_table_this_turn = not created_now and any(
            item.get("tabular_id") == tabular_id
            for item in ctx.tool_results_this_turn.get("tabular", [])
            if isinstance(item, dict)
        )
        if prior_table_this_turn:
            from cyrenza.models import ProfessionalWorkEvidenceRow

            table = await ctx.db.get(TabularTableRow, tabular_id)
            admitted = set((await ctx.db.scalars(select(ProfessionalWorkEvidenceRow.vault_file_id).where(
                ProfessionalWorkEvidenceRow.professional_work_id == table.professional_work_id,
            ))).all()) if table is not None else set()
            if not any(identifier not in admitted for identifier in file_ids):
                from cyrenza.auth.middleware import AuthContext
                from cyrenza.cre.tabular import wait_for_tabular_completion

                await wait_for_tabular_completion(session=ctx.db, tabular_id=tabular_id,
                    auth=AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role))
                authorized = await self._call({"action": "get_grid", "tabular_id": tabular_id}, effective_ctx)
                if authorized.is_error:
                    return authorized
                required_ids = set((await ctx.db.scalars(select(TabularColumnRow.id).where(
                    TabularColumnRow.tabular_id == tabular_id,
                    TabularColumnRow.is_required.is_(True),
                ))).all())
                missing = _source_confirmed_missing_terms(authorized.data, required_ids)
                if missing:
                    return ToolResult.error(
                        "The source explicitly leaves required information unconfirmed: "
                        + "; ".join(missing)
                        + ". Preserve the available comparison; ask for confirmed evidence before a final ranking or document.",
                        code="incomplete_basis",
                    )

        changed = created_now
        # Determine new input versions before adding subjects: row creation
        # admits its files too, but that must not bypass existing row revision.
        if file_ids and not created_now:
            from cyrenza.models import ProfessionalWorkEvidenceRow

            table = await ctx.db.get(TabularTableRow, tabular_id)
            admitted = set((await ctx.db.scalars(select(ProfessionalWorkEvidenceRow.vault_file_id).where(
                ProfessionalWorkEvidenceRow.professional_work_id == table.professional_work_id,
            ))).all()) if table is not None else set()
            new_file_ids = [identifier for identifier in file_ids if identifier not in admitted]
        else:
            new_file_ids = []
        removal_keys = {_tabular_key(str(label)) for label in args.get("remove_questions") or []}
        if removal_keys:
            from cyrenza.cre.tabular import order_columns_by_dependencies

            all_columns = list((await ctx.db.scalars(select(TabularColumnRow).where(
                TabularColumnRow.tabular_id == tabular_id))).all())
            removal_ids = {column.id for column in all_columns if column.key in removal_keys}
            if any(set(column.dependency_column_ids or []) & removal_ids
                   for column in all_columns if column.id not in removal_ids):
                return ToolResult.error('The removal would leave another question without its inputs. Include the dependent questions or revise them first.', code=ErrorCode.VALIDATION)
            removal_order = [column for column in reversed(order_columns_by_dependencies(all_columns)) if column.id in removal_ids]
        else:
            removal_order = []
        for removed_column in removal_order:
            removed = await self._call(
                {"action": "delete_column", "tabular_id": tabular_id, "column_id": removed_column.id},
                effective_ctx,
            )
            if removed.is_error:
                return removed
            changed = True

        for definition in ([] if created_now else requested_questions):
            column = await ctx.db.scalar(
                select(TabularColumnRow).where(
                    TabularColumnRow.tabular_id == tabular_id,
                    TabularColumnRow.key == definition["key"],
                )
            )
            if column is None:
                result = await self._call(
                    {"action": "add_column", "tabular_id": tabular_id, "column": definition},
                    effective_ctx,
                )
            else:
                table = await ctx.db.get(TabularTableRow, tabular_id)
                previous_version = table.version if table is not None else 0
                result = await self._call(
                    {
                        "action": "update_column",
                        "tabular_id": tabular_id,
                        "column_id": column.id,
                        "expected_version": table.version if table is not None else 0,
                        "column": {
                            key: value
                            for key, value in definition.items()
                            if key != "key"
                        },
                    },
                    effective_ctx,
                )
            if result.is_error:
                return result
            changed = changed or column is None or (table is not None and table.version != previous_version)

        for label in list(args.get("remove_subjects") or []):
            row = await ctx.db.scalar(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.tabular_id == tabular_id,
                    TabularSubjectRow.label == str(label),
                )
            )
            if row is None:
                continue
            removed = await self._call(
                {"action": "delete_row", "tabular_id": tabular_id, "row_id": row.id},
                effective_ctx,
            )
            if removed.is_error:
                return removed
            changed = True

        table = await ctx.db.get(TabularTableRow, tabular_id)
        for subject in list(args.get("subjects") or []):
            label = str(subject["label"])
            existing = await ctx.db.scalar(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.tabular_id == tabular_id,
                    TabularSubjectRow.label == label,
                )
            )
            if existing is not None:
                # A correction from another native host has its own evidence
                # lineage. The Assistant's explicit existing-subject mapping
                # must bind that material to the same row, not silently drop
                # the mapping and let generic file sync create another subject.
                subject_files = list(dict.fromkeys(subject.get("source_file_ids") or []))
                if subject_files:
                    from cyrenza.cre.tabular_structure import _require_editable_review, bind_work_evidence
                    from cyrenza.cre.work_authority import admit_evidence, get_authorized_work

                    if table is None:
                        return ToolResult.error("The table is no longer available.", code=ErrorCode.NOT_FOUND)
                    try:
                        work = await get_authorized_work(ctx.db, work_id=table.professional_work_id,
                            tenant_id=ctx.tenant_id, user_id=ctx.user_id, caller_role=ctx.tenant_role)
                        await _require_editable_review(ctx.db, work=work, review=table)
                        evidence = [await admit_evidence(ctx.db, work=work, user_id=ctx.user_id,
                            caller_role=ctx.tenant_role, vault_file_id=file_id, role="supporting",
                            reason="Evidence supplied for the existing Tabular subject") for file_id in subject_files]
                        added_sources = await bind_work_evidence(ctx.db, work=work, review=table,
                            row=existing, evidence_ids=[item.id for item in evidence], user_id=ctx.user_id)
                    except (ValueError, PermissionError) as exc:
                        await ctx.db.rollback()
                        return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
                    except BaseException:
                        await ctx.db.rollback()
                        raise
                    changed = changed or bool(added_sources)
                continue
            if (table is not None and table.row_subject_type in {"document", "loan_proposal", "lender", "bid", "report"}
                    and not subject.get("subject_id") and len(subject.get("source_file_ids") or []) == 1):
                from cyrenza.cre.tabular_structure import bound_work_evidence_ids
                from cyrenza.models import ProfessionalWorkEvidenceRow

                source_files = {identifier: file_id for identifier, file_id in (await ctx.db.execute(select(ProfessionalWorkEvidenceRow.id,
                    ProfessionalWorkEvidenceRow.vault_file_id).where(
                        ProfessionalWorkEvidenceRow.professional_work_id == table.professional_work_id))).all()}
                candidates = (await ctx.db.scalars(select(TabularSubjectRow).where(
                    TabularSubjectRow.tabular_id == table.id))).all()
                matching = [row for row in candidates if {
                    source_files.get(identifier) for identifier in bound_work_evidence_ids(row=row, review=table)
                } == set(subject["source_file_ids"])]
                if len(matching) == 1:
                    # "Beta Bank Proposal" does not become another offer merely
                    # because the Assistant renamed the same single-source subject.
                    # Several subjects sharing a workbook are never merged here.
                    continue
            added = await self._call(
                {
                    "action": "add_row",
                    "tabular_id": tabular_id,
                    "row": {
                        "record_key": f"assistant:{_tabular_key(label)}",
                        "label": label,
                        "subject_type": table.row_subject_type if table is not None else "custom",
                        "subject_id": subject.get("subject_id"),
                        "source_file_ids": list(subject.get("source_file_ids") or []),
                    },
                },
                effective_ctx,
            )
            if added.is_error:
                return added
            changed = True

        if new_file_ids:
            synced = await self._call(
                {
                    "action": "sync_evidence",
                    "tabular_id": tabular_id,
                    "vault_file_ids": new_file_ids,
                },
                effective_ctx,
            )
            if synced.is_error:
                return synced
            changed = True

        if created_now or requested_questions or removal_keys:
            requirements_changed, requirement_error = await self._synchronize_method_requirements(tabular_id, effective_ctx)
            if requirement_error:
                return requirement_error
            changed = changed or requirements_changed

        execution: dict[str, Any] | None = None
        needed_column_ids = list((await ctx.db.scalars(select(TabularColumnRow.id).outerjoin(
            TabularCellRow, TabularCellRow.column_id == TabularColumnRow.id,
        ).where(
            TabularColumnRow.tabular_id == tabular_id, TabularColumnRow.mode != "manual",
            or_(TabularCellRow.id.is_(None), TabularCellRow.is_stale.is_(True),
                TabularCellRow.execution_status.not_in(("completed", "not_applicable"))),
        ).distinct())).all())
        has_row = await ctx.db.scalar(select(TabularSubjectRow.id).where(TabularSubjectRow.tabular_id == tabular_id).limit(1))
        repair_cells = list((await ctx.db.scalars(select(TabularCellRow).join(
            TabularColumnRow, TabularColumnRow.id == TabularCellRow.column_id).where(
            TabularCellRow.tabular_id == tabular_id,
            TabularColumnRow.mode != 'manual', TabularCellRow.is_locked.is_(False),
            or_(TabularCellRow.is_stale.is_(True),
                TabularCellRow.execution_status == 'failed' if _requests_cell_repair(instruction) else false()),
        ))).all()) if not changed and (ctx._tool_use_id or _requests_cell_repair(instruction)) else []
        if (changed or repair_cells) and needed_column_ids and has_row:
            table = await ctx.db.get(TabularTableRow, tabular_id, populate_existing=True)
            if table is None:
                return ToolResult.error("The table is no longer available.", code=ErrorCode.NOT_FOUND)
            retry_scope = {}
            key = f"assistant:{ctx.message_id or sha256(instruction.encode()).hexdigest()}:{table.version}"
            if repair_cells:
                if not ctx._tool_use_id:
                    return ToolResult.error('A durable capability action identity is required for a retry.', code=ErrorCode.VALIDATION)
                retry_scope = {'cell_ids': [cell.id for cell in repair_cells],
                    'row_ids': list(dict.fromkeys(cell.row_id for cell in repair_cells))}
                key += ':repair:' + sha256(ctx._tool_use_id.encode()).hexdigest()[:16]
            executed = await self._call(
                {
                    "action": "run",
                    "tabular_id": tabular_id,
                    "column_ids": needed_column_ids,
                    "idempotency_key": key,
                    **retry_scope,
                },
                effective_ctx,
            )
            if executed.is_error:
                return executed
            execution = {
                "run_id": executed.data.get("run_id"),
                "status": executed.data.get("status"),
                "durable": True,
                "completion_mode": "automatic",
                "user_action_required_to_finish": False,
            }

        if not changed and execution is None:
            # Reading a table from the Assistant while its worker is active
            # waits for that worker. Repeated model polling wastes tool rounds
            # and can exhaust the assignment before its prerequisites finish.
            from cyrenza.auth.middleware import AuthContext
            from cyrenza.cre.tabular import wait_for_tabular_completion

            await wait_for_tabular_completion(session=ctx.db, tabular_id=tabular_id,
                auth=AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role))

        final_action = "export_ready" if args.get("output") == "xlsx" else "get_grid"
        result = await self._call(
            {"action": final_action, "tabular_id": tabular_id},
            effective_ctx,
        )
        if result.is_error or execution is None:
            return result
        continuing = execution["status"] in {"queued", "running"}
        presentation = result.presentation
        if continuing and presentation:
            # Link to the live table, never persist the old grid as the result
            # of an update which has not finished yet.
            presentation = {
                key: value for key, value in presentation.items()
                if key in {"kind", "title", "reference", "presentation_id"}
            }
            presentation["kind"] = "resource"
            presentation["summary"] = "Open the table to see the current result."
        data = {**result.data, "execution": execution}
        if continuing:
            # A queued revision has not established new cell results. Returning
            # the preceding values privately as well as publicly bound restart
            # to superseded sources, even though the model projection hid them.
            # Keep the structure and canonical identity; the live grid/worker
            # retains and updates its values through the existing result path.
            data = {**data, "cells": [], "previous_values_omitted": True,
                    "current_result_available": False}
        return ToolResult.success(
            data,
            preview_text=(
                "Tabular work is continuing durably"
                if continuing
                else result.preview_text
            ),
            presentation=presentation,
        )


TabularOperationsTool = _TabularOperationsTool


__all__ = ["TabularAssistantTool", "TabularOperationsTool"]
