"""Durable establishment of Deal context for the Assistant."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Any

from sqlalchemy import select

from cyrenza.cre.deal_intake import (
    TERMINAL_INTAKE_STATUSES,
    append_intake_event,
    attach_vault_file,
    begin_intake_preparation,
    intake_file_rows,
    prepare_intake,
    proposal_is_complete,
)
from cyrenza.models import ConnectorConfigRow, DealIntakeRow, VaultFileRow
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class DealIntakeTool(BaseTool):
    """Prepare existing commercial context without conversational shadow state."""

    @property
    def name(self) -> str:
        return "deal_intake"

    @property
    def description(self) -> str:
        return (
            "Establish the durable context for an existing CRE Deal that a professional "
            "has brought to Cyrenza. Add canonical Vault files, identify the commercial "
            "matter, prepare a reviewable context proposal, and inspect only material "
            "attention items before confirmation. This records context for Assistant "
            "work; it does not create or manage the real-world Deal."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "create", "list", "get", "add_files", "browse_source",
                        "import_connected", "prepare",
                    ],
                },
                "intake_id": {"type": "string"},
                "evidence_mode": {
                    "type": "string",
                    "enum": ["none", "local", "connected", "mixed"],
                },
                "proposal": {"type": "object", "additionalProperties": True},
                "vault_file_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 500,
                },
                "source_provider": {"type": "string"},
                "connector_id": {"type": "string"},
                "parent_id": {"type": "string"},
                "query": {"type": "string"},
                "cursor": {"type": "string"},
                "resource_ids": {
                    "type": "array", "items": {"type": "string"}, "maxItems": 100,
                },
                "idempotency_key": {"type": "string"},
                "status": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        if str(args.get("action") or "") in {"list", "get", "browse_source"}:
            return ToolAuthorizationRequirement("viewer", "read")
        return ToolAuthorizationRequirement("editor", "edit")

    async def _load(self, ctx: ToolContext, intake_id: str) -> DealIntakeRow | None:
        return await ctx.db.scalar(select(DealIntakeRow).where(
            DealIntakeRow.id == intake_id,
            DealIntakeRow.tenant_id == ctx.tenant_id,
            DealIntakeRow.workspace_id == ctx.workspace_id,
        ))

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        if action in {"confirm", "cancel"}:
            return ToolResult.error(
                "Confirming or cancelling a Deal intake is reserved to an authenticated user action.",
                code=ErrorCode.PERMISSION,
            )
        if action == "create":
            if not ctx.conversation_id:
                return ToolResult.error(
                    "Bringing a Deal to Cyrenza requires a durable conversation.",
                    code=ErrorCode.VALIDATION,
                )
            idempotency_key = str(args.get("idempotency_key") or "").strip()
            if not idempotency_key:
                idempotency_key = f"assistant-{ctx.conversation_id or ctx.user_id}-{uuid.uuid4().hex[:12]}"
            existing = await ctx.db.scalar(select(DealIntakeRow).where(
                DealIntakeRow.tenant_id == ctx.tenant_id,
                DealIntakeRow.workspace_id == ctx.workspace_id,
                DealIntakeRow.created_by_user_id == ctx.user_id,
                DealIntakeRow.idempotency_key == idempotency_key,
            ))
            if existing is None:
                existing = DealIntakeRow(
                    tenant_id=ctx.tenant_id,
                    workspace_id=ctx.workspace_id,
                    conversation_id=ctx.conversation_id,
                    evidence_mode=str(args.get("evidence_mode") or "none"),
                    proposal=dict(args.get("proposal") or {}),
                    idempotency_key=idempotency_key,
                    created_by_user_id=ctx.user_id,
                )
                ctx.db.add(existing)
                await ctx.db.flush()
                await append_intake_event(
                    ctx.db,
                    intake=existing,
                    event_type="intake_created",
                    payload={
                        "evidence_mode": existing.evidence_mode,
                        "created_via": "assistant",
                    },
                )
            try:
                await self._attach_files(
                    ctx, existing, list(args.get("vault_file_ids") or []),
                    source_provider=str(args.get("source_provider") or "local"),
                )
            except ValueError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            await ctx.db.commit()
            return ToolResult.success(
                await _detail(ctx.db, existing),
                preview_text="Deal context received",
            )
        if action == "list":
            limit = min(max(int(args.get("limit") or 25), 1), 100)
            stmt = select(DealIntakeRow).where(
                DealIntakeRow.tenant_id == ctx.tenant_id,
                DealIntakeRow.workspace_id == ctx.workspace_id,
            )
            if args.get("status"):
                stmt = stmt.where(DealIntakeRow.status == str(args["status"]))
            rows = list((await ctx.db.scalars(
                stmt.order_by(DealIntakeRow.updated_at.desc()).limit(limit)
            )).all())
            return ToolResult.success({
                "count": len(rows),
                "intakes": [_serialize_intake(row) for row in rows],
            })
        if action == "browse_source":
            return await _browse_source(ctx, args)

        intake_id = str(args.get("intake_id") or "").strip()
        if not intake_id:
            return ToolResult.error("intake_id is required.", code=ErrorCode.VALIDATION)
        intake = await self._load(ctx, intake_id)
        if intake is None:
            return ToolResult.error("Deal intake not found.", code=ErrorCode.NOT_FOUND)
        if action == "get":
            return ToolResult.success(await _detail(ctx.db, intake))
        if intake.status in TERMINAL_INTAKE_STATUSES:
            return ToolResult.error(
                f"Deal intake is {intake.status}.", code=ErrorCode.VALIDATION,
            )
        if action == "add_files":
            try:
                await self._attach_files(
                    ctx, intake, list(args.get("vault_file_ids") or []),
                    source_provider=str(args.get("source_provider") or "local"),
                )
            except ValueError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            await ctx.db.commit()
            return ToolResult.success(await _detail(ctx.db, intake))
        if action == "import_connected":
            connector = await _connector(ctx, str(args.get("connector_id") or ""))
            if connector is None:
                return ToolResult.error("Connected source not found.", code=ErrorCode.NOT_FOUND)
            try:
                from cyrenza.cre.connected_intake import start_connected_intake_import

                queued = await start_connected_intake_import(
                    ctx.db,
                    intake=intake,
                    connector=connector,
                    resource_ids=list(args.get("resource_ids") or []),
                    idempotency_key=str(args.get("idempotency_key") or ""),
                    user_id=ctx.user_id,
                )
            except ValueError as exc:
                await ctx.db.rollback()
                return ToolResult.error(str(exc), code=ErrorCode.VALIDATION)
            return ToolResult.success({
                **await _detail(ctx.db, intake),
                "import_queued": queued,
            }, preview_text="Connected Deal evidence is importing")
        if action == "prepare":
            await begin_intake_preparation(ctx.db, intake=intake)
            await ctx.db.commit()
            await prepare_intake(
                ctx.db,
                intake=intake,
                proposal_updates=dict(args.get("proposal") or {}),
                emit_started=False,
            )
            await ctx.db.commit()
            return ToolResult.success(
                await _detail(ctx.db, intake),
                preview_text="Deal context prepared",
            )
        return ToolResult.error("Unsupported Deal context action.", code=ErrorCode.VALIDATION)

    async def _attach_files(
        self,
        ctx: ToolContext,
        intake: DealIntakeRow,
        file_ids: list[str],
        *,
        source_provider: str,
    ) -> None:
        for file_id in dict.fromkeys(str(item) for item in file_ids if item):
            vault_file = await ctx.db.scalar(select(VaultFileRow).where(
                VaultFileRow.id == file_id,
                VaultFileRow.tenant_id == ctx.tenant_id,
                VaultFileRow.workspace_id == ctx.workspace_id,
                VaultFileRow.deleted_at.is_(None),
            ))
            if vault_file is None:
                raise ValueError(f"Vault file not found: {file_id}")
            await attach_vault_file(
                ctx.db,
                intake=intake,
                vault_file=vault_file,
                source_provider=source_provider,
                source_reference=vault_file.id,
                source_path=None,
                metadata={"attached_via": "assistant"},
            )


async def _connector(ctx: ToolContext, connector_id: str) -> ConnectorConfigRow | None:
    if not connector_id:
        return None
    return await ctx.db.scalar(select(ConnectorConfigRow).where(
        ConnectorConfigRow.id == connector_id,
        ConnectorConfigRow.tenant_id == ctx.tenant_id,
        ConnectorConfigRow.workspace_id == ctx.workspace_id,
        ConnectorConfigRow.is_active.is_(True),
    ))


async def _browse_source(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    connector = await _connector(ctx, str(args.get("connector_id") or ""))
    if connector is None:
        return ToolResult.error("Connected source not found.", code=ErrorCode.NOT_FOUND)
    from cyrenza.config import get_settings
    from cyrenza.connectors.base import ConnectorContext
    from cyrenza.connectors.selection import browse_connected_source
    from cyrenza.exceptions import ConnectorError

    connector_ctx = ConnectorContext(
        tenant_id=ctx.tenant_id,
        workspace_id=ctx.workspace_id,
        user_id=ctx.user_id,
        db=ctx.db,
        redis=ctx.redis,
        encryption_key=get_settings().connector_encryption_key,
        connector_id=connector.id,
    )
    try:
        page = await browse_connected_source(
            connector.connector_type,
            connector_ctx,
            parent_id=args.get("parent_id"),
            query=args.get("query"),
            cursor=args.get("cursor"),
            limit=min(max(int(args.get("limit") or 50), 1), 100),
        )
    except ConnectorError as exc:
        return ToolResult.error(str(exc), code=ErrorCode.PROVIDER)
    return ToolResult.success({
        "connector_id": connector.id,
        "connector_type": connector.connector_type,
        "items": [asdict(item) for item in page.items],
        "next_cursor": page.next_cursor,
        "parent_id": page.parent_id,
        "query": page.query,
    })


async def _detail(session, intake: DealIntakeRow) -> dict[str, Any]:
    rows = await intake_file_rows(session, intake.id)
    return {
        "intake": _serialize_intake(intake),
        "files": [{
            "intake_file_id": row.id,
            "vault_file_id": row.vault_file_id,
            "filename": vault_file.filename,
            "document_kind": row.document_kind,
            "is_duplicate": row.is_duplicate,
            "requires_confirmation": row.requires_confirmation,
            "attention_reason": row.attention_reason,
        } for row, vault_file in rows],
    }


def _serialize_intake(row: DealIntakeRow) -> dict[str, Any]:
    proposal = dict(row.proposal or {})
    internal_work = proposal.pop("professional_work", None)
    if isinstance(internal_work, dict):
        proposal["instruction"] = (
            internal_work.get("instructions")
            or internal_work.get("purpose")
            or internal_work.get("title")
        )
    required_questions = _required_questions(row, proposal)
    evidence_summary = dict(row.document_summary or {})
    return {
        "intake_id": row.id,
        "workspace_id": row.workspace_id,
        "conversation_id": row.conversation_id,
        "status": row.status,
        "evidence_mode": row.evidence_mode,
        "proposal": proposal,
        "proposal_version": int(row.proposal_version or 0),
        "evidence_summary": evidence_summary,
        "required_questions": required_questions,
        "can_confirm": proposal_is_complete(proposal) and not required_questions,
        "confirmation_summary": {
            "name": proposal.get("name"),
            "deal_type": proposal.get("deal_type"),
            "subject": (
                proposal.get("property_id")
                or (proposal.get("property") or {}).get("name")
                or proposal.get("subject_label")
            ),
            "stage": proposal.get("stage"),
            "owner_user_id": proposal.get("assigned_user_id"),
            "evidence_count": int(evidence_summary.get("file_count") or 0),
            "instruction": proposal.get("instruction"),
        },
        "document_summary": evidence_summary,
        "attention_items": row.attention_items or [],
        "processing_errors": row.processing_errors or [],
        "confirmed_deal_id": row.confirmed_deal_id,
        "updated_at": row.updated_at,
    }


def _required_questions(
    row: DealIntakeRow,
    proposal: dict[str, Any],
) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    if not proposal.get("deal_type"):
        questions.append({
            "field": "deal_type",
            "reason": "material_choice",
            "prompt": "What kind of CRE transaction or capital matter is this?",
        })
    property_data = dict(proposal.get("property") or {})
    if not (
        proposal.get("property_id")
        or proposal.get("subject_label")
        or (property_data.get("name") and property_data.get("asset_class"))
    ):
        questions.append({
            "field": "subject",
            "reason": "clarification",
            "prompt": "What Property, Property group, requirement or provisional subject does this Deal concern?",
        })
    if proposal.get("headline_amount") is not None and not proposal.get("currency"):
        questions.append({
            "field": "currency",
            "reason": "clarification",
            "prompt": "What currency applies to the proposed headline amount?",
        })
    if proposal.get("duplicate_candidates") and proposal.get("duplicate_resolution") != "create_new":
        questions.append({
            "field": "duplicate_resolution",
            "reason": "material_choice",
            "prompt": "Does this evidence belong to an existing Deal, or should Cyrenza create a separate Deal?",
        })
    for item in list(row.attention_items or []):
        questions.append({
            "field": str(item.get("field") or "property_match"),
            "reason": "material_choice",
            "prompt": str(item.get("reason") or "Resolve this Deal identity question."),
            **({"options": item["candidates"]} if item.get("candidates") else {}),
        })
    return questions


__all__ = ["DealIntakeTool"]
