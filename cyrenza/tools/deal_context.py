"""One Assistant capability for bringing, finding and understanding a Deal."""

from __future__ import annotations

from typing import Any

from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
from cyrenza.tools.deal_intake import DealIntakeTool
from cyrenza.tools.deal_workspace import DealStateTool


class DealContextTool(BaseTool):
    """Work with durable commercial context without exposing intake/state CRUD."""

    _intake = DealIntakeTool()
    _state = DealStateTool()

    @property
    def name(self) -> str:
        return "deal_context"

    @property
    def description(self) -> str:
        return (
            "Bring an existing commercial Deal to Cyrenza, find one or several Deals, "
            "or understand the active Deal. Supply the professional instruction and known "
            "context. Cyrenza retains the matter; it does not create or manage the real-world "
            "transaction. Never invent identifiers."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "instruction": {"type": "string", "minLength": 1},
                "query": {"type": "string"},
                "deal_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 2,
                    "maxItems": 8,
                },
                "intake_id": {"type": "string"},
                "vault_file_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 500,
                },
                "context": {
                    "type": "object",
                    "description": "Known commercial identity, subject, parties and transaction facts.",
                    "additionalProperties": True,
                },
                "filters": {
                    "type": "object",
                    "properties": {
                        "deal_type": {"type": "string"},
                        "status": {
                            "type": "string",
                            "enum": ["active", "on_hold", "completed", "archived"],
                        },
                        "critical_from": {"type": "string", "format": "date"},
                        "critical_to": {"type": "string", "format": "date"},
                        "needs_attention": {"type": "boolean"},
                    },
                    "additionalProperties": False,
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
            },
            "required": ["instruction"],
            "additionalProperties": False,
        }

    def authorization_requirement(self, args: dict[str, Any]):
        mutates = bool(args.get("intake_id") or args.get("vault_file_ids") or args.get("context"))
        return ToolAuthorizationRequirement(
            "editor" if mutates else "viewer",
            "edit" if mutates else "read",
            allow_shared_read=not mutates,
        )

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        deal_ids = list(args.get("deal_ids") or [])
        if deal_ids:
            return await self._state.safe_execute(
                {"action": "compare", "deal_ids": deal_ids},
                ctx,
            )

        file_ids = list(
            dict.fromkeys([*ctx.vault_file_ids, *list(args.get("vault_file_ids") or [])])
        )
        context = dict(args.get("context") or {})
        intake_id = str(args.get("intake_id") or "").strip()
        if intake_id:
            if file_ids:
                attached = await self._intake.safe_execute(
                    {
                        "action": "add_files",
                        "intake_id": intake_id,
                        "vault_file_ids": file_ids,
                    },
                    ctx,
                )
                if attached.is_error:
                    return attached
            if context:
                return await self._intake.safe_execute(
                    {"action": "prepare", "intake_id": intake_id, "proposal": context},
                    ctx,
                )
            return await self._intake.safe_execute(
                {"action": "get", "intake_id": intake_id},
                ctx,
            )

        if file_ids or context:
            received = await self._intake.safe_execute(
                {
                    "action": "create",
                    "evidence_mode": "local" if file_ids else "none",
                    "vault_file_ids": file_ids,
                    "proposal": context,
                },
                ctx,
            )
            if received.is_error:
                return received
            new_intake_id = str(received.data["intake"]["intake_id"])
            return await self._intake.safe_execute(
                {
                    "action": "prepare",
                    "intake_id": new_intake_id,
                    "proposal": context,
                },
                ctx,
            )

        query = str(args.get("query") or "").strip()
        if query:
            return await self._state.safe_execute(
                {
                    "action": "resolve",
                    "query": query,
                    "limit": int(args.get("limit") or 20),
                },
                ctx,
            )
        if ctx.deal_id:
            return await self._state.safe_execute({"action": "status"}, ctx)
        return await self._state.safe_execute(
            {
                "action": "list",
                **dict(args.get("filters") or {}),
                "limit": int(args.get("limit") or 20),
            },
            ctx,
        )


__all__ = ["DealContextTool"]
