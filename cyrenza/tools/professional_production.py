"""Governed professional work-product production for the Assistant."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from cyrenza.cre.production import (
    ProductionConflictError,
    complete_evaluation,
    create_deliverable,
    create_deliverable_version,
    create_evaluation,
    create_finding,
)
from cyrenza.cre.tabular import build_tabular_output_context
from cyrenza.cre.tabular_outputs import build_tabular_document, rendered_document_basis
from cyrenza.cre.work_authority import (
    WorkAuthorityConflictError,
    create_work_output,
    serialize_work_output,
)
from cyrenza.models import (
    ArtifactProvenanceRow,
    ArtifactRow,
    DealProductionDeliverableRow,
    DealRow,
    DeliverableEvaluationRow,
    EvaluationFindingRow,
    ProductionDeliverableVersionRow,
    ProfessionalWorkRow,
    TabularTableRow,
)
from cyrenza.tools.artifact_synthesis.templates import all_artifact_types
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult
from cyrenza.tools.create_artifact import CreateArtifactTool


class IncompleteTabularBasisError(ValueError):
    """The requested document cannot be made current with this table basis."""


def _tabular_artifact_request(
    *,
    deliverable: DealProductionDeliverableRow,
    contexts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a source-bearing XLSX request from accepted Tabular schedules."""
    registered_types = set(all_artifact_types())
    subject_defaults = {
        "lease": "lease_abstract",
        "tenant": "rent_roll_analysis",
        "unit": "rent_roll_analysis",
        "lender": "cre_debt_placement",
        "draw": "construction_draw_analysis",
        "performance_period": "asset_management_report",
    }
    requested_type = deliverable.deliverable_type
    if requested_type not in registered_types:
        requested_type = (
            subject_defaults.get(str(contexts[0].get("row_subject_type") or ""), "analysis")
            if len(contexts) == 1
            else "analysis"
        )

    sheets: list[dict[str, Any]] = []
    evidence_rows: list[list[Any]] = []
    findings_tables: list[dict[str, Any]] = []
    used_names = {"evidence", "cover", "sources"}

    def literal(value: Any) -> Any:
        # This output contains accepted values, never model-authored formulas.
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False, allow_nan=False)
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    for context in contexts:
        columns = list(context.get("columns") or [])
        headers = ["Subject", *[literal(str(column.get("label") or column.get("key") or "Value")) for column in columns]]
        rows = [
            [
                literal(row.get("label")),
                *[literal(dict(row.get("values") or {}).get(str(column.get("key") or ""))) for column in columns],
            ]
            for row in list(context.get("rows") or [])
        ]
        base_name = re.sub(r"[\\/*?:\[\]\x00-\x1f]", " ", str(context.get("title") or "")).strip(" '") or "Schedule"
        sheet_name = base_name[:31]
        suffix_index = 1
        while sheet_name.casefold() in used_names:
            suffix = f" ({suffix_index})"
            sheet_name = base_name[:31 - len(suffix)] + suffix
            suffix_index += 1
        used_names.add(sheet_name.casefold())
        sheets.append({"sheet_name": sheet_name, "headers": headers, "rows": rows, "totals_row": False, "preserve_types": True})
        findings_tables.append({"title": context.get("title"), "headers": headers, "rows": rows})
        for row in list(context.get("rows") or []):
            for column_key, sources in dict(row.get("sources") or {}).items():
                for source in list(sources or []):
                    locator = dict(source.get("source_locator") or {})
                    evidence_rows.append(
                        [
                            context.get("title"),
                            row.get("label"),
                            column_key,
                            source.get("filename") or source.get("source_id"),
                            source.get("page_number") if source.get("page_number") is not None else locator.get("page"),
                            source.get("sheet_name") or locator.get("sheet"),
                            source.get("cell_range") or locator.get("cell_range"),
                            source.get("quoted_text"),
                            locator.get("evidence_support_status"),
                            source.get("source_hash"),
                        ]
                    )
    if evidence_rows:
        sheets.append(
            {
                "sheet_name": "Evidence",
                "totals_row": False,
                "preserve_types": True,
                "headers": [
                    "Schedule",
                    "Subject",
                    "Column",
                    "Source",
                    "Page",
                    "Sheet",
                    "Cell",
                    "Quoted evidence",
                    "Support",
                    "Source hash",
                ],
                "rows": [[literal(value) for value in row] for row in evidence_rows],
            }
        )
    return {
        "title": deliverable.title,
        "format": "xlsx",
        "artifact_type": requested_type,
        "audience": "internal_peer",
        "domain": "commercial_real_estate",
        # Use the renderer directly: accepted schedules must not be rewritten
        # by artifact synthesis while retaining an authoritative source snapshot.
        "sections": [{"title": "Accepted schedules", "content": "The attached schedules retain their accepted values and evidence."}],
        "narrative": (
            "Accepted source-connected Tabular schedules produced for the governed "
            "professional assignment. Human acceptance and Deal authority remain separate."
        ),
        "findings": {"tables": findings_tables},
        "table_data": {"sheets": sheets, "cover_sheet": False},
    }


class _ProfessionalProductionOperations(BaseTool):
    """Produce standalone working material or a governed Deal output."""

    @property
    def name(self) -> str:
        return "professional_production"

    @property
    def description(self) -> str:
        return (
            "Produce standalone conversation working material, or create and inspect a "
            "governed professional CRE deliverable for the active Deal. Use "
            "produce_working_material only when the user has not asked to connect the "
            "document to a Deal. Governed production captures the exact source snapshot, "
            "version and automated artifact evaluation. Human review, findings "
            "resolution, promotion and acceptance are reserved to authorized people "
            "outside the Assistant."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list",
                        "get",
                        "create",
                        "produce",
                        "produce_working_material",
                        "produce_work_output",
                    ],
                },
                "deliverable_id": {"type": "string"},
                "deliverable_type": {"type": "string"},
                "title": {"type": "string"},
                "scope": {"type": "object"},
                "exclusions": {"type": "array", "items": {"type": "string"}},
                "responsibility_boundary": {"type": "object"},
                "acceptance_requirements": {"type": "array", "items": {"type": "string"}},
                "source_cutoff_at": {"type": "string"},
                "due_at": {"type": "string"},
                "responsible_user_id": {"type": "string"},
                "artifact": CreateArtifactTool().parameters,
                "output_context": {"type": "object"},
                "tabular_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "tabular_output": {
                    "type": "object",
                    "description": "Produce a source-connected document directly from accepted schedules, without rewriting their values.",
                    "properties": {
                        "kind": {"type": "string", "enum": ["schedule", "comparison", "issue_register", "recommendation"]},
                        "format": {"type": "string", "enum": ["docx", "pdf"]},
                        "selection": {"type": "object", "description": "Optional Review ID to row_ids/column_keys selection."},
                        "ranking": {"type": "object", "properties": {
                            "tabular_id": {"type": "string"}, "column_key": {"type": "string"},
                        }},
                    },
                },
                "policy_version_ids": {"type": "array", "items": {"type": "string"}},
                "production_metadata": {"type": "object"},
                "change_summary": {"type": "string"},
                "submit_for_review": {"type": "boolean"},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        action = str(args.get("action") or "")
        if action in {"list", "get"}:
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "produce_deliverable")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        try:
            if action == "produce_working_material":
                return await _produce_working_material(args, ctx)
            if action == "produce_work_output":
                return await _produce_authoritative_work_output(args, ctx)
        except IncompleteTabularBasisError as exc:
            return ToolResult.error(str(exc), code="incomplete_basis")

        deal = await _active_deal(ctx)
        if deal is None:
            return ToolResult.error("An active Deal is required.", code=ErrorCode.VALIDATION)
        if action == "list":
            rows = list(
                (
                    await ctx.db.scalars(
                        select(DealProductionDeliverableRow)
                        .where(
                            DealProductionDeliverableRow.deal_id == deal.id,
                        )
                        .order_by(DealProductionDeliverableRow.updated_at.desc())
                        .limit(100)
                    )
                ).all()
            )
            from fastapi import HTTPException

            visible = []
            for candidate in rows:
                try:
                    await _deliverable_row(ctx, deal, candidate.id)
                except HTTPException as exc:
                    if exc.status_code not in {403, 404}:
                        raise
                else:
                    visible.append(candidate)
            return ToolResult.success(
                {
                    "count": len(visible),
                    "deliverables": [_deliverable(row) for row in visible],
                }
            )
        if action == "create":
            try:
                row = await create_deliverable(
                    ctx.db,
                    deal=deal,
                    user_id=ctx.user_id,
                    deliverable_type=str(args.get("deliverable_type") or ""),
                    title=str(args.get("title") or ""),
                    scope=dict(args.get("scope") or {}),
                    exclusions=list(args.get("exclusions") or []),
                    responsibility_boundary=dict(args.get("responsibility_boundary") or {}),
                    acceptance_requirements=list(args.get("acceptance_requirements") or []) or None,
                    source_cutoff_at=_datetime(args.get("source_cutoff_at")),
                    due_at=_datetime(args.get("due_at")),
                    responsible_user_id=args.get("responsible_user_id"),
                    # The authority record is an internal consequence of the
                    # explicit production instruction.  The model never
                    # creates, selects or carries its identifier.
                    professional_work_id=ctx.professional_work_id,
                )
                await ctx.db.commit()
                return ToolResult.success(
                    _deliverable(row),
                    preview_text=f"Production opened: {row.title}",
                )
            except ValueError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

        deliverable_id = str(
            args.get("deliverable_id") or (ctx.active_component_id if ctx.active_surface == "deliverable" else "") or ""
        )
        deliverable = await _deliverable_row(ctx, deal, deliverable_id)
        if deliverable is None:
            return ToolResult.error("Production deliverable not found.", code=ErrorCode.NOT_FOUND)
        if action == "get":
            return ToolResult.success(await _detail(ctx, deliverable))
        if action == "produce":
            artifact_args = dict(args.get("artifact") or {})
            output_context = dict(args.get("output_context") or {})
            has_explicit_output_context = bool(output_context)
            tabular_contexts = []
            tabular_document = None
            for tabular_id in list(args.get("tabular_ids") or []):
                review = await ctx.db.scalar(
                    select(TabularTableRow).where(
                        TabularTableRow.id == str(tabular_id),
                        TabularTableRow.tenant_id == deal.tenant_id,
                        TabularTableRow.deal_id == deal.id,
                    )
                )
                if review is None:
                    return ToolResult.error(
                        "A selected Tabular Review was not found in the active Deal.",
                        code=ErrorCode.NOT_FOUND,
                    )
                tabular_context = await build_tabular_output_context(ctx.db, review)
                if not tabular_context["production_ready"]:
                    return ToolResult.error(
                        f"{review.title} is not an accepted, exception-free schedule.",
                        code=ErrorCode.VALIDATION,
                    )
                tabular_contexts.append(tabular_context)
            if tabular_contexts:
                output_context = {
                    **output_context,
                    "tabular_schedules": tabular_contexts,
                }
                if args.get("tabular_output"):
                    if artifact_args:
                        return ToolResult.error("Choose a governed Tabular output or an explicit artifact, not both.", code=ErrorCode.VALIDATION)
                    try:
                        tabular_document = build_tabular_document(
                            tabular_contexts, title=deliverable.title, options=dict(args["tabular_output"]),
                        )
                    except ValueError as exc:
                        return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
                    artifact_args = tabular_document["artifact"]
                    output_context["tabular_document"] = tabular_document["manifest"]
                elif not artifact_args and not has_explicit_output_context:
                    artifact_args = _tabular_artifact_request(
                        deliverable=deliverable,
                        contexts=tabular_contexts,
                    )
            elif args.get("tabular_output"):
                return ToolResult.error("A Tabular output requires accepted tabular_ids.", code=ErrorCode.VALIDATION)
            if not artifact_args and not output_context:
                return ToolResult.error(
                    "produce requires a rendered artifact or a structured output_context.",
                    code=ErrorCode.VALIDATION,
                )
            artifact = None
            rendered_data: dict[str, Any] = {}
            if artifact_args:
                artifact_args.setdefault("title", deliverable.title)
                artifact_args.setdefault("artifact_type", deliverable.deliverable_type)
                rendered = await CreateArtifactTool().safe_execute(artifact_args, ctx)
                if rendered.is_error:
                    return rendered
                rendered_data = dict(rendered.data or {})
                artifact_id = str((rendered.data or {}).get("artifact_id") or "")
                artifact = await ctx.db.get(ArtifactRow, artifact_id)
                if artifact is None:
                    return ToolResult.error("Rendered artifact was not persisted.", code=ErrorCode.INTERNAL)
            try:
                # Rendering can outlive a correction or returned schedule.
                # Recheck the captured sources before attaching a governed version.
                for captured in tabular_contexts:
                    current_review = await ctx.db.get(
                        TabularTableRow, captured["tabular_id"], populate_existing=True,
                    )
                    if current_review is None:
                        raise ProductionConflictError("A selected schedule was removed during production")
                    current_snapshot = await build_tabular_output_context(ctx.db, current_review)
                    if (
                        not current_snapshot["production_ready"]
                        or current_snapshot["tabular_version"] != captured["tabular_version"]
                    ):
                        raise ProductionConflictError("A selected schedule changed during production; review it before redelivery")
                if artifact is not None and tabular_document is not None:
                    await _retain_tabular_claims(ctx, artifact, tabular_document["manifest"])
                version = await create_deliverable_version(
                    ctx.db,
                    deliverable=deliverable,
                    user_id=ctx.user_id,
                    artifact=artifact,
                    output_context=output_context,
                    policy_version_ids=list(args.get("policy_version_ids") or []),
                    production_metadata={
                        **dict(args.get("production_metadata") or {}),
                        "tabular_tables": [
                            {
                                "tabular_id": item["tabular_id"],
                                "tabular_version": item["tabular_version"],
                            }
                            for item in tabular_contexts
                        ],
                    },
                    change_summary=args.get("change_summary"),
                    produced_by="cyrenza",
                )
                evaluation = await _record_artifact_evaluation(
                    ctx,
                    version=version,
                    review=dict(rendered_data.get("review") or {}),
                )
                if artifact is not None:
                    artifact.metadata_ = {
                        **dict(artifact.metadata_ or {}),
                        "material_state": "authoritative_deal_work",
                        "authoritative_deal_work": True,
                        "deliverable_id": deliverable.id,
                    }
                await ctx.db.commit()
                return ToolResult.success(
                    {
                        **rendered_data,
                        "deliverable": _deliverable(deliverable),
                        "version": _version(version),
                        "artifact_id": version.artifact_id,
                        "material_state": "authoritative_deal_work",
                        "automated_evaluation": _evaluation(evaluation),
                    },
                    preview_text=f"Produced governed version {version.version}: {deliverable.title}",
                )
            except (ValueError, ProductionConflictError) as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)

        return ToolResult.error("Unsupported production action.", code=ErrorCode.VALIDATION)


async def _retain_tabular_claims(ctx: ToolContext, artifact: ArtifactRow, manifest: dict[str, Any]) -> None:
    """Expose exact cell claims through the existing artifact evidence API."""
    artifact.metadata_ = {**dict(artifact.metadata_ or {}), "tabular_document": manifest}
    ordinal = 0
    for claim in manifest["claims"]:
        for source in claim["sources"]:
            ordinal += 1
            marker_id = hashlib.sha256(f"{claim['claim_id']}:{ordinal}".encode()).hexdigest()
            locator = dict(source.get("source_locator") or {})
            file_id = source.get("vault_file_id") or locator.get("vault_file_id")
            ctx.db.add(ArtifactProvenanceRow(
                artifact_id=artifact.id, tenant_id=ctx.tenant_id, marker_id=marker_id,
                source_type="vault" if file_id else str(source.get("source_type") or "fact"),
                source_file_id=file_id,
                page=source.get("page_number", locator.get("page")), quoted_text=source.get("quoted_text"),
                ordinal=ordinal, resolution_status="resolved" if file_id else "validation_skipped",
                provenance_detail={"claim_id": claim["claim_id"], "reference": claim["reference"],
                                   "kind": claim["kind"], "tabular_id": claim["tabular_id"],
                                   "tabular_version": claim["tabular_version"], "cell": claim["cell"],
                                   "calculation": claim.get("calculation") or {},
                                   "input_claim_ids": claim.get("input_claim_ids") or [],
                                   "source": source},
            ))


async def _prepare_tabular_draft(args: dict[str, Any], ctx: ToolContext) -> tuple[dict[str, Any] | None, ToolContext]:
    """One current table/evidence basis for both existing draft destinations."""
    if not args.get("tabular_ids"):
        return None, ctx
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.security.derived_access import evidence_references, require_material_access
    from cyrenza.security.tabular_access import require_tabular_access

    auth = AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role)
    contexts = []
    for identifier in dict.fromkeys(args["tabular_ids"]):
        access = await require_tabular_access(tabular_id=str(identifier), auth=auth, session=ctx.db)
        if access.review.workspace_id != ctx.workspace_id:
            raise ValueError("The selected table is outside this workspace.")
        current_turn_tables = {item.get("tabular_id") for item in ctx.tool_results_this_turn.get("tabular", [])}
        if identifier in current_turn_tables:
            # The existing worker owns execution. The requesting output waits
            # for its prerequisites instead of asking the model to poll or
            # substitute unverified values. Failure is still an explicit stop.
            from cyrenza.cre.tabular import wait_for_tabular_completion

            access = await wait_for_tabular_completion(session=ctx.db, tabular_id=str(identifier), auth=auth)
        snapshot = await build_tabular_output_context(ctx.db, access.review)
        await require_material_access(references=evidence_references(snapshot), auth=auth, session=ctx.db)
        if snapshot['exceptions']:
            row_names = {row['row_id']: row['label'] for row in snapshot['rows']}
            column_names = {column['column_id']: column['label'] for column in snapshot['columns']}
            attention = [' — '.join(str(value) for value in (
                row_names.get(issue.get('row_id')), column_names.get(issue.get('column_id')),
                issue.get('message') or issue.get('type'),
            ) if value) for issue in snapshot['exceptions'][:8]]
            columns = {column['column_id']: column for column in snapshot['columns']}
            rows = {row['row_id']: row for row in snapshot['rows']}
            missing_inputs = [issue for issue in snapshot['exceptions']
                if issue.get('type') == 'missing_required_value'
                and (column := columns.get(issue.get('column_id'), {})).get('mode') != 'deterministic_calculation'
                and (rows.get(issue.get('row_id'), {}).get('cells', {}).get(column.get('key'), {})).get('execution_status') == 'completed']
            if missing_inputs:
                names = [' — '.join(str(value) for value in (row_names.get(issue.get('row_id')),
                    column_names.get(issue.get('column_id'))) if value) for issue in missing_inputs[:8]]
                raise IncompleteTabularBasisError('Required method inputs are not established: ' + '; '.join(names)
                    + '. Preserve supported work and ask for these exact inputs; do not substitute another option or zero.')
            if any(issue.get('type') in {'queued', 'running', 'failed'} for issue in snapshot['exceptions']):
                # An invalid extraction/provider result is not proof that the
                # client omitted evidence. Keep the same bounded repair path;
                # no result can be produced until the engine checks pass.
                raise ValueError('The selected table has unfinished or failed execution: '
                    + '; '.join(attention) + '. Inspect the affected questions and repair only '
                    'their failed/currently stale results from authorized evidence. Do not rerun '
                    'successful current inputs, invent missing values or call the assignment complete.')
            raise IncompleteTabularBasisError('The comparison is not ready for a document: ' + '; '.join(attention))
        contexts.append(snapshot)
    artifact_args = args["artifact"]
    ranking = dict(artifact_args.get("tabular_ranking") or {})
    if ranking:
        ranked = next((context for context in contexts if context["tabular_id"] == ranking["tabular_id"]), None)
        if ranked is not None:
            criterion = ranking["column_key"]
            exact = [column for column in ranked["columns"] if column["key"] == criterion]
            candidates = exact or [column for column in ranked["columns"] if column["label"].casefold() == criterion.casefold()]
            if len(candidates) != 1:
                raise ValueError("The recommendation criterion is missing or ambiguous in the selected table")
            ranking["column_key"] = candidates[0]["key"]
    document = build_tabular_document(
        contexts, title=str(artifact_args["title"]),
        options={"format":artifact_args.get("format", "docx"), **(
            {"kind":"recommendation", "ranking":ranking}
            if ranking else {})}, working_draft=True,
    )
    document["contexts"] = contexts
    # Bind the first renderer commit, not just the later claim-sidecar write.
    # These identities use the existing private input-inheritance path.
    references = set(evidence_references(contexts))
    rendering_ctx = replace(ctx,
        vault_file_ids=tuple(sorted(set(ctx.vault_file_ids) | {identifier for kind, identifier in references if kind == "vault"})),
        tool_results_this_turn={**ctx.tool_results_this_turn, "tabular":[
            *ctx.tool_results_this_turn.get("tabular", []),
            *[{"tabular_id":snapshot["tabular_id"]} for snapshot in contexts],
        ]},
    )
    return document, rendering_ctx


async def _finish_tabular_draft(ctx: ToolContext, artifact: ArtifactRow, document: dict[str, Any] | None) -> ToolResult | None:
    """Retain the rendered basis, then reject changes that occurred during rendering."""
    if document is None:
        return None
    from fastapi import HTTPException

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.security.derived_access import evidence_references, require_material_access

    await _retain_tabular_claims(ctx, artifact, document["manifest"])
    auth = AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role)
    try:
        for captured in document["contexts"]:
            await require_material_access(references=evidence_references(captured), auth=auth, session=ctx.db)
            review = await ctx.db.get(TabularTableRow, captured["tabular_id"], populate_existing=True)
            if review is None:
                raise ValueError("A selected table was removed during document production.")
            current = await build_tabular_output_context(ctx.db, review)
            if current["exceptions"] or current["basis_fingerprint"] != captured["basis_fingerprint"]:
                raise ValueError("The selected table or its sources changed during document production.")
    except (ValueError, HTTPException) as exc:
        artifact.metadata_ = {**dict(artifact.metadata_ or {}), "is_stale":True,
                              "stale_reason":"The document's source basis changed during production."}
        await ctx.db.commit()
        return ToolResult.error("The selected evidence is no longer available." if isinstance(exc, HTTPException) else str(exc),
                                code=ErrorCode.PERMISSION if isinstance(exc, HTTPException) else ErrorCode.CONFLICT)
    return None


async def _produce_working_material(
    args: dict[str, Any],
    ctx: ToolContext,
) -> ToolResult:
    """Render a draft without silently creating authoritative Deal state."""
    artifact_args = dict(args.get("artifact") or {})
    if not artifact_args:
        return ToolResult.error("produce_working_material requires an artifact specification.", code=ErrorCode.VALIDATION)
    if not ctx.conversation_id:
        return ToolResult.error("Conversation context is required for working material.", code=ErrorCode.VALIDATION)
    tabular_document, rendering_ctx = await _prepare_tabular_draft(args, ctx)
    if tabular_document:
        artifact_args = tabular_document["artifact"]

    # A conversation may have an active Deal for contextual reading. Standalone
    # working material must still remain outside authoritative Deal state until
    # the user explicitly promotes it through the authenticated endpoint.
    working_ctx = replace(
        rendering_ctx,
        deal_id=None,
        professional_work_id=None,
        active_surface=None,
        active_component_id=None,
    )
    rendered = await CreateArtifactTool().safe_execute(artifact_args, working_ctx)
    if rendered.is_error:
        return rendered

    artifact_id = str((rendered.data or {}).get("artifact_id") or "")
    artifact = await ctx.db.get(ArtifactRow, artifact_id)
    if artifact is None:
        return ToolResult.error(
            "Working material was rendered but not persisted.",
            code=ErrorCode.INTERNAL,
        )
    artifact.deal_id = None
    artifact.metadata_ = {
        **dict(artifact.metadata_ or {}),
        "material_state": "conversation_working_material",
        "authoritative_deal_work": False,
        "created_by_capability": "professional_production",
        "created_at": datetime.now(UTC).isoformat(),
    }
    changed = await _finish_tabular_draft(ctx, artifact, tabular_document)
    if changed is not None:
        return changed
    result_data = {**dict(rendered.data or {}), "material_state":"conversation_working_material", "deal_id":None,
        'version': artifact.version, 'binary_content_hash': (artifact.metadata_ or {}).get('content_sha256')}
    if tabular_document:
        result_data['document_basis'] = rendered_document_basis(tabular_document['manifest'])
    receipt = args.get("_execution_receipt")
    if isinstance(receipt, dict) and receipt.get("tool_use_id") == ctx._tool_use_id and ctx._tool_use_id:
        from cyrenza.auth.middleware import AuthContext
        from cyrenza.pipeline.stream_execution import continuation_basis

        await ctx.db.flush()
        try:
            basis = await continuation_basis(
                session=ctx.db,
                auth=AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role),
                tool_calls=[{"artifact":{"artifact_id":artifact_id}}],
            )
        except ValueError:
            basis = None  # A non-resumable draft can still complete normally.
        if basis is not None:
            artifact.metadata_ = {**dict(artifact.metadata_ or {}), "assistant_effect_receipt": {
                **receipt, "conversation_id":ctx.conversation_id, "message_id":ctx.message_id,
                "result":result_data, "basis":basis,
            }}
    await ctx.db.commit()
    return ToolResult.success(
        result_data,
        preview_text=f"Draft created: {artifact.title}",
    )


async def _produce_authoritative_work_output(
    args: dict[str, Any],
    ctx: ToolContext,
) -> ToolResult:
    """Render an output inside already-authorized Work, with or without a Deal."""

    artifact_args = dict(args.get("artifact") or {})
    if not artifact_args:
        return ToolResult.error(
            "produce_work_output requires an artifact specification.",
            code=ErrorCode.VALIDATION,
        )
    work_id = str(ctx.professional_work_id or "")
    work = await ctx.db.scalar(select(ProfessionalWorkRow).where(
        ProfessionalWorkRow.id == work_id,
        ProfessionalWorkRow.tenant_id == ctx.tenant_id,
        ProfessionalWorkRow.workspace_id == ctx.workspace_id,
    ))
    if work is None:
        return ToolResult.error(
            "This output is not connected to an active governed instruction.",
            code=ErrorCode.VALIDATION,
        )
    tabular_document, rendering_ctx = await _prepare_tabular_draft(args, ctx)
    if tabular_document:
        artifact_args = tabular_document["artifact"]
    output_ctx = replace(
        rendering_ctx,
        deal_id=work.deal_context_id,
        professional_work_id=work.id,
    )
    rendered = await CreateArtifactTool().safe_execute(artifact_args, output_ctx)
    if rendered.is_error:
        return rendered
    artifact_id = str((rendered.data or {}).get("artifact_id") or "")
    artifact = await ctx.db.get(ArtifactRow, artifact_id)
    if artifact is None:
        return ToolResult.error(
            "Professional output was rendered but not persisted.",
            code=ErrorCode.INTERNAL,
        )
    changed = await _finish_tabular_draft(ctx, artifact, tabular_document)
    if changed is not None:
        return changed
    try:
        output = await create_work_output(
            ctx.db,
            work=work,
            artifact=artifact,
            user_id=ctx.user_id,
            produced_by="cyrenza",
            production_metadata={
                **dict(args.get("production_metadata") or {}),
                "renderer_review": dict((rendered.data or {}).get("review") or {}),
            },
            submit_for_review=bool(args.get("submit_for_review", False)),
        )
        await ctx.db.commit()
    except (ValueError, WorkAuthorityConflictError) as exc:
        await ctx.db.rollback()
        return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
    return ToolResult.success(
        {
            **dict(rendered.data or {}),
            "material_state": "authoritative_professional_work",
            'version': artifact.version, 'binary_content_hash': (artifact.metadata_ or {}).get('content_sha256'),
            **({'document_basis': rendered_document_basis(tabular_document['manifest'])} if tabular_document else {}),
            "deal_id": work.deal_context_id,
            "output": serialize_work_output(output),
        },
        preview_text=f"Professional output produced: {artifact.title}",
    )


async def _active_deal(ctx: ToolContext):
    if not ctx.deal_id:
        return None
    return await ctx.db.scalar(
        select(DealRow).where(
            DealRow.id == ctx.deal_id,
            DealRow.tenant_id == ctx.tenant_id,
            DealRow.workspace_id == ctx.workspace_id,
        )
    )


async def _deliverable_row(ctx, deal, row_id):
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.security.derived_access import require_deliverable_evidence_access

    row = await ctx.db.scalar(
        select(DealProductionDeliverableRow).where(
            DealProductionDeliverableRow.id == row_id,
            DealProductionDeliverableRow.deal_id == deal.id,
            DealProductionDeliverableRow.tenant_id == ctx.tenant_id,
        )
    )
    if row is not None:
        await require_deliverable_evidence_access(deliverable=row,
            auth=AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role), session=ctx.db)
    return row


async def _record_artifact_evaluation(
    ctx: ToolContext,
    *,
    version: ProductionDeliverableVersionRow,
    review: dict[str, Any],
) -> DeliverableEvaluationRow:
    """Persist the renderer's quality verdict without giving the model evaluator powers."""
    review_status = str(review.get("status") or "not_reviewed")
    status = {
        "passed": "passed",
        "failed": "failed",
        "not_reviewed": "not_evaluated",
    }.get(review_status, "not_evaluated")
    evaluation = await create_evaluation(
        ctx.db,
        version=version,
        evaluation_type="cre_structure",
        evaluator_type="artifact_reviewer",
        evaluator_id=str(review.get("reviewed_by") or "") or None,
        user_id=ctx.user_id,
    )
    issues = [item for item in (review.get("issues") or []) if isinstance(item, dict)]
    for issue in issues:
        reviewer_severity = str(issue.get("severity") or "minor").lower()
        severity = "t2" if reviewer_severity in {"major", "blocking"} else "t1"
        description = str(issue.get("description") or "Artifact review finding").strip()
        await create_finding(
            ctx.db,
            version=version,
            evaluation=evaluation,
            user_id=ctx.user_id,
            payload={
                "severity": severity,
                "category": "deliverable_quality",
                "title": str(issue.get("code") or description)[:200],
                "description": description,
                "affected_object_type": "artifact",
                "affected_object_id": version.artifact_id,
                "affected_path": str(issue.get("location") or "") or None,
                "source_links": {},
                "economic_impact": {},
                "detected_by": "cyrenza_artifact_reviewer",
                "root_cause": None,
                "preventability": str(issue.get("suggested_fix") or "") or None,
            },
        )
    summary = {
        "passed": "Automated artifact review passed.",
        "failed": "Automated artifact review found matters requiring professional review.",
        "not_evaluated": "Automated artifact review was unavailable or not applicable.",
    }[status]
    return await complete_evaluation(
        ctx.db,
        evaluation=evaluation,
        status=status,
        summary=summary,
        metrics={
            "review_status": review_status,
            "reviewer_issue_count": len(issues),
            "retry_count": int(review.get("retry_count") or 0),
        },
    )


async def _detail(ctx, deliverable):
    versions = list(
        (
            await ctx.db.scalars(
                select(ProductionDeliverableVersionRow)
                .where(
                    ProductionDeliverableVersionRow.deliverable_id == deliverable.id,
                )
                .order_by(ProductionDeliverableVersionRow.version.desc())
            )
        ).all()
    )
    version_ids = [row.id for row in versions]
    evaluations = []
    findings = []
    if version_ids:
        evaluations = list(
            (
                await ctx.db.scalars(
                    select(DeliverableEvaluationRow)
                    .where(
                        DeliverableEvaluationRow.deliverable_version_id.in_(version_ids),
                    )
                    .order_by(DeliverableEvaluationRow.created_at)
                )
            ).all()
        )
        findings = list(
            (
                await ctx.db.scalars(
                    select(EvaluationFindingRow)
                    .where(
                        EvaluationFindingRow.deliverable_version_id.in_(version_ids),
                    )
                    .order_by(EvaluationFindingRow.created_at)
                )
            ).all()
        )
    return {
        "deliverable": _deliverable(deliverable),
        "versions": [_version(row) for row in versions],
        "evaluations": [_evaluation(row) for row in evaluations],
        "findings": [_finding(row) for row in findings],
    }


def _deliverable(row):
    return {
        "deliverable_id": row.id,
        "deal_id": row.deal_id,
        "deliverable_type": row.deliverable_type,
        "title": row.title,
        "status": row.status,
        "scope": row.scope or {},
        "exclusions": row.exclusions or [],
        "responsibility_boundary": row.responsibility_boundary or {},
        "acceptance_requirements": row.acceptance_requirements or [],
        "responsible_user_id": row.responsible_user_id,
    }


def _version(row):
    return {
        "version_id": row.id,
        "version": row.version,
        "status": row.status,
        "artifact_id": row.artifact_id,
        "source_snapshot": row.source_snapshot or {},
        "policy_version_ids": row.policy_version_ids or [],
        "change_summary": row.change_summary,
    }


def _evaluation(row):
    return {
        "evaluation_id": row.id,
        "evaluation_type": row.evaluation_type,
        "evaluator_type": row.evaluator_type,
        "status": row.status,
        "summary": row.summary,
        "metrics": row.metrics or {},
    }


def _finding(row):
    return {
        "finding_id": row.id,
        "severity": row.severity,
        "category": row.category,
        "status": row.status,
        "title": row.title,
        "description": row.description,
        "source_links": row.source_links or {},
        "economic_impact": row.economic_impact or {},
        "resolution": row.resolution,
    }


def _datetime(value):
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


class ProfessionalProductionTool(BaseTool):
    """Produce or return the requested document without production-record CRUD."""

    _operations = _ProfessionalProductionOperations()

    @property
    def name(self) -> str:
        return "professional_production"

    @property
    def description(self) -> str:
        return (
            "Produce a professional CRE document, workbook or presentation from the "
            "current authorized evidence and established results. Cyrenza saves "
            "the requested output automatically; producing it does not send, approve "
            "or commit the client's commercial decision. New production requires "
            "instruction, title and format. To return an existing saved "
            "document, supply only instruction and its exact document_id from context. "
            "That read does not regenerate, change or send the document. For a "
            "table-based recommendation, use ranking to select its established "
            "criterion. With tabular_ids, the document is rendered from verified "
            "table claims and comparisons; free-form findings are not included. "
            "Use the returned document_basis to describe what was actually written, "
            "not what an earlier request or draft proposed."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        from copy import deepcopy

        findings_schema = deepcopy(CreateArtifactTool().parameters['properties']['findings'])
        findings_schema['additionalProperties'] = False
        findings_schema['description'] = 'For non-Tabular document production only. With tabular_ids, verified table claims determine the rendered content; these proposed findings are not rendered.'
        return {
            "type": "object",
            "properties": {
                "instruction": {"type": "string", "minLength": 1},
                "document_id": {
                    "type": "string", "minLength": 1, "maxLength": 128,
                    "description": "Exact artifact_id of an authorized saved document. Use with instruction only to return the same file, not create a copy or change its contents.",
                },
                "title": {"type": "string", "minLength": 1},
                "format": {
                    "type": "string",
                    "enum": ["docx", "pdf", "pptx", "xlsx", "csv", "markdown"],
                },
                "document_type": {
                    "type": "string",
                    "enum": all_artifact_types(),
                },
                "findings": findings_schema,
                "table_data": {
                    "type": "object",
                    "description": "Structured rows used only when the requested output is tabular.",
                    "additionalProperties": True,
                },
                "tabular_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "ranking": {
                    "type":"object",
                    "description":"For a criterion-based recommendation, select the established table and question key. Its currency/unit and preference must already be established. The document computes the winner and explicitly limits the recommendation to that criterion; it does not approve financing.",
                    "properties":{"tabular_id":{"type":"string"},"column_key":{"type":"string"}},
                    "required":["tabular_id","column_key"],"additionalProperties":False,
                },
            },
            "required": ["instruction"],
            "additionalProperties": False,
        }

    def _validate_inputs(self, args: dict[str, Any]) -> str | None:
        error = super()._validate_inputs(args)
        if error:
            return error
        # Provider tool schemas cannot express top-level alternatives. Enforce
        # the two valid requests here: a read must not silently ignore attempted
        # edits or fall through to production, and production still needs a title
        # and format.
        if "document_id" in args:
            if set(args) - {"instruction", "document_id"}:
                return "Returning a saved document accepts only instruction and document_id. Request changes separately."
        else:
            for field in ("title", "format"):
                if field not in args:
                    return f"Missing required parameter: '{field}'"
        return None

    def authorization_requirement(self, args: dict[str, Any]):
        if "document_id" in args:
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "produce_deliverable")

    async def _saved_document(self, document_id: str, ctx: ToolContext) -> ToolResult:
        from urllib.parse import quote

        from fastapi import HTTPException

        from cyrenza.auth.middleware import AuthContext
        from cyrenza.collections import require_collection
        from cyrenza.models import ConversationRow
        from cyrenza.security.derived_access import (
            require_artifact_evidence_access,
            require_conversation_evidence_access,
        )
        from cyrenza.vault.safename import sanitize_filename

        actor = AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role)
        try:
            row = await require_artifact_evidence_access(artifact_id=document_id, auth=actor, session=ctx.db)
            origin = await ctx.db.get(ConversationRow, row.conversation_id) if row.conversation_id else None
            if (origin is None or origin.workspace_id != ctx.workspace_id
                    or origin.status not in {"active", "archived"}):
                raise HTTPException(404, "Document not available")
            if ctx.collection_id:
                await require_collection(ctx.collection_id, auth=actor, session=ctx.db,
                                         workspace_id=ctx.workspace_id)
                if origin.collection_id != ctx.collection_id:
                    raise HTTPException(404, "Document not available")
            await require_conversation_evidence_access(conversation=origin, auth=actor, session=ctx.db)
        except HTTPException as exc:
            if exc.status_code not in {403, 404, 409}:
                raise
            return ToolResult.error("The saved document is not available in this authorized context.", code=ErrorCode.NOT_FOUND)
        return ToolResult.success({
            "artifact_id": row.id, "title": row.title, "format": row.format,
            "filename": sanitize_filename(f"{row.title}.{row.format}"), "size_bytes": row.size_bytes,
            "download_url": f"/v1/artifacts/{quote(row.id, safe='')}/download",
            "artifact_type": row.artifact_type, "version": row.version,
            'binary_content_hash': (row.metadata_ or {}).get('content_sha256'),
            "stale": bool((row.metadata_ or {}).get("is_stale")) or not row.is_latest,
            "material_state": "existing_result_reference", "effects": [],
            'document_basis': rendered_document_basis((row.metadata_ or {}).get('tabular_document') or {}),
            "_authorization_references": [["artifact", row.id]],
            "scope_note": "Existing saved file, not new production. Its contents have not been read by this action; an outdated result is not a current conclusion.",
        })

    def _artifact(self, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        artifact: dict[str, Any] = {
            "title": str(args["title"]),
            "format": str(args["format"]),
            "artifact_type": str(args.get("document_type") or "analysis"),
            "domain": "commercial_real_estate",
            "audience": "internal_peer",
            "narrative": str(ctx.accumulated_text or args["instruction"]),
        }
        if args.get("findings"):
            artifact["findings"] = dict(args["findings"])
        if args.get("table_data"):
            artifact["table_data"] = dict(args["table_data"])
        if args.get("ranking"):
            artifact["tabular_ranking"] = dict(args["ranking"])
        return artifact

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        if "document_id" in args:
            return await self._saved_document(args["document_id"], ctx)
        artifact = self._artifact(args, ctx)
        if args.get("ranking"):
            args = {**args, "tabular_ids": list(dict.fromkeys([*args.get("tabular_ids", []), args["ranking"]["tabular_id"]]))}
        if not args.get("tabular_ids"):
            # A retry cannot erase the table basis by simply omitting IDs.
            # Use only tables actually returned in this instruction, never
            # unrelated historical work from the conversation or Deal.
            identifiers = [result.get("tabular_id") for result in ctx.tool_results_this_turn.get("tabular", [])]
            if any(identifiers):
                args = {**args, "tabular_ids": list(dict.fromkeys(value for value in identifiers if value))}
        if args.get("tabular_ids") and (args.get("findings") or {}).get("recommendations") and not args.get("ranking"):
            from cyrenza.cre.tabular_terms import requests_option_ranking

            if ctx.user_instruction and not requests_option_ranking(ctx.user_instruction):
                return ToolResult.error(
                    "The requested output is a sourced comparison, not an option-ranking recommendation. "
                    "Omit findings.recommendations and ranking; report supported matches, differences "
                    "and limitations. Follow-up actions are not a criterion-based winning option.",
                    code=ErrorCode.VALIDATION, effect_not_started=True)
            # An incomplete current table outranks a repairable ranking-argument
            # error. Check it first so the Assistant asks for missing evidence
            # instead of repeatedly changing output instructions.
            try:
                prepared, _ = await _prepare_tabular_draft(
                    {"artifact": artifact, "tabular_ids": args["tabular_ids"]}, ctx,
                )
            except IncompleteTabularBasisError as exc:
                return ToolResult.error(str(exc), code="incomplete_basis")
            objectives = [{"tabular_id": context["tabular_id"], "column_key": key}
                          for context in (prepared or {}).get("contexts", [])
                          for key in (context.get("rankings") or {})]
            if len(objectives) != 1:
                return ToolResult.error(
                    "The supplied recommendation is not in the table's verified document basis. "
                    "Select one established ranking criterion with ranking.tabular_id and ranking.column_key. "
                    "Do not omit the table or present a comparison-only document as a completed recommendation.",
                    code=ErrorCode.VALIDATION, effect_not_started=True)
            # The professional has already established one objective in this
            # table. Production uses its exact verified criterion, never the
            # model's proposed winner, arithmetic or free-form recommendation.
            artifact["tabular_ranking"] = objectives[0]
        if ctx.professional_work_id:
            return await self._operations.safe_execute(
                {
                    "action": "produce_work_output",
                    "artifact": artifact,
                    "tabular_ids": list(args.get("tabular_ids") or []),
                    "submit_for_review": False,
                },
                ctx,
            )

        # Deal context supplies evidence; it does not impose a transaction or
        # deliverable-acceptance lifecycle on an ordinary document instruction.
        # Existing explicitly governed records retain their separate path above.
        return await self._operations.safe_execute(
            {"action": "produce_working_material", "artifact": artifact,
             "tabular_ids": list(args.get("tabular_ids") or []),
             "_execution_receipt": {"tool_use_id": ctx._tool_use_id,
                "request_hash": hashlib.sha256(json.dumps(args, sort_keys=True).encode()).hexdigest()}},
            ctx,
        )


ProfessionalProductionOperations = _ProfessionalProductionOperations


__all__ = [
    "ProfessionalProductionOperations",
    "ProfessionalProductionTool",
]
