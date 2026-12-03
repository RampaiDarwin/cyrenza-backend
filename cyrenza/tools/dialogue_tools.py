"""One typed boundary for actions that require the user.

The Assistant should continue ordinary professional production without
ceremonial pauses. This tool exists only when Cyrenza needs missing evidence,
a material choice, explicit risk acceptance, or reserved human authority.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select, update

from cyrenza.models import DealIntakeRow, UserActionRequestRow
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

DIRECTIVE_KEY = "_dialogue_directive"


class RequestUserActionTool(BaseTool):
    """Emit one durable frontend affordance instead of five dialogue tools."""

    user_visible = False

    @property
    def name(self) -> str:
        return "request_user_action"

    @property
    def description(self) -> str:
        return (
            "Request a user action only when progress requires missing evidence, "
            "a material professional choice, explicit risk acceptance, or a human "
            "approval reserved by Deal capabilities. Supports a typed answer, "
            "choice, confirmation, upload, or approval action. End the turn after "
            "calling it. Do not use it for routine status narration or ceremonial "
            "checkpoints."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action_kind": {
                    "type": "string",
                    "enum": ["answer", "choice", "confirmation", "upload", "approval"],
                },
                "reason": {
                    "type": "string",
                    "enum": [
                        "missing_evidence", "material_choice", "accepted_risk",
                        "reserved_authority", "clarification",
                    ],
                },
                "prompt": {"type": "string", "maxLength": 500},
                "options": {
                    "type": "array", "maxItems": 12,
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "label": {"type": "string"},
                            "description": {"type": "string"},
                        },
                        "required": ["id", "label"],
                    },
                },
                "default_option_id": {"type": "string"},
                "allow_freeform": {"type": "boolean"},
                "required_document_kinds": {
                    "type": "array", "items": {"type": "string"}, "maxItems": 20,
                },
                "accepted_extensions": {
                    "type": "array", "items": {"type": "string"}, "maxItems": 30,
                },
                "multiple": {"type": "boolean"},
                "target": {
                    "type": "object",
                    "properties": {
                        "object_type": {"type": "string"},
                        "object_id": {"type": "string"},
                        "capability": {"type": "string"},
                        "proposal_version": {"type": "integer", "minimum": 0},
                    },
                },
            },
            "required": ["action_kind", "reason", "prompt"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        if str(args.get("action_kind") or "") == "upload":
            return ToolAuthorizationRequirement("editor", "manage_evidence")
        return ToolAuthorizationRequirement("viewer", "read")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action_kind = str(args.get("action_kind") or "")
        reason = str(args.get("reason") or "")
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            return ToolResult.error("prompt is required.", code=ErrorCode.VALIDATION)

        options = _normalise_options(list(args.get("options") or []))
        if action_kind == "upload" and not options:
            options = [{
                "id": "evidence_attached",
                "label": "Evidence attached",
                "description": "Continue with the uploaded evidence.",
            }]
        if action_kind in {"choice", "confirmation", "approval"} and not options:
            if action_kind == "confirmation":
                options = [
                    {"id": "confirm", "label": "Confirm", "description": ""},
                    {"id": "cancel", "label": "Cancel", "description": ""},
                ]
            else:
                return ToolResult.error(
                    f"options are required for {action_kind}.",
                    code=ErrorCode.VALIDATION,
                )

        if not ctx.conversation_id:
            return ToolResult.error(
                "A durable conversation is required before requesting user action.",
                code=ErrorCode.VALIDATION,
            )

        target = dict(args.get("target") or {})
        if target.get("capability") == "confirm_deal_context":
            if (
                action_kind != "confirmation"
                or reason != "reserved_authority"
                or target.get("object_type") != "deal_intake"
            ):
                return ToolResult.error(
                    "Bringing a Deal into Cyrenza requires a reserved confirmation action.",
                    code=ErrorCode.VALIDATION,
                )
            intake = await ctx.db.scalar(select(DealIntakeRow).where(
                DealIntakeRow.id == str(target.get("object_id") or ""),
                DealIntakeRow.tenant_id == ctx.tenant_id,
                DealIntakeRow.workspace_id == ctx.workspace_id,
                DealIntakeRow.conversation_id == ctx.conversation_id,
                DealIntakeRow.created_by_user_id == ctx.user_id,
            ))
            if intake is None:
                return ToolResult.error(
                    "The Deal proposal does not belong to this conversation.",
                    code=ErrorCode.NOT_FOUND,
                )
            if intake.status != "ready_for_confirmation":
                return ToolResult.error(
                    "The Deal proposal is not ready for confirmation.",
                    code=ErrorCode.VALIDATION,
                )
            supplied_version = target.get("proposal_version")
            if supplied_version is not None and int(supplied_version) != int(intake.proposal_version):
                return ToolResult.error(
                    "The Deal proposal changed before confirmation was requested.",
                    code=ErrorCode.VALIDATION,
                )
            target["proposal_version"] = int(intake.proposal_version)
            options = [
                {"id": "confirm", "label": "Bring Deal to Cyrenza", "description": ""},
                {"id": "cancel", "label": "Cancel", "description": ""},
            ]

        allow_freeform = bool(
            args.get(
                "allow_freeform",
                action_kind in {"answer", "upload"},
            )
        )
        await ctx.db.execute(
            update(UserActionRequestRow)
            .where(
                UserActionRequestRow.tenant_id == ctx.tenant_id,
                UserActionRequestRow.workspace_id == ctx.workspace_id,
                UserActionRequestRow.conversation_id == ctx.conversation_id,
                UserActionRequestRow.status == "pending",
            )
            .values(status="superseded")
        )
        request_row = UserActionRequestRow(
            tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id,
            conversation_id=ctx.conversation_id,
            message_id=ctx.message_id,
            deal_id=ctx.deal_id,
            authority_work_id=ctx.professional_work_id,
            action_kind=action_kind,
            reason=reason,
            prompt_text=prompt[:500],
            options=options,
            default_option_id=args.get("default_option_id"),
            allow_freeform=allow_freeform,
            request_payload={
                "required_document_kinds": list(
                    args.get("required_document_kinds") or []
                ),
                "accepted_extensions": list(
                    args.get("accepted_extensions") or []
                ),
                "multiple": bool(args.get("multiple", True)),
            },
            target=target,
            status="pending",
            requested_by_user_id=ctx.user_id,
        )
        ctx.db.add(request_row)
        await ctx.db.commit()

        directive = {
            "kind": "request_user_action",
            "choice_id": request_row.id,
            "action_kind": action_kind,
            "reason": reason,
            "prompt_text": prompt[:500],
            "options": options,
            "default_option_id": args.get("default_option_id"),
            "allow_freeform": allow_freeform,
            "timeout_seconds": None,
            "required_document_kinds": list(args.get("required_document_kinds") or []),
            "accepted_extensions": list(args.get("accepted_extensions") or []),
            "multiple": bool(args.get("multiple", True)),
            "target": target,
        }
        return ToolResult.success({
            DIRECTIVE_KEY: directive,
            "user_action_request_id": request_row.id,
            "status": request_row.status,
            "action_kind": action_kind,
            "reason": reason,
        })


def _normalise_options(options: list[Any]) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in options:
        if not isinstance(raw, dict):
            continue
        option_id = str(raw.get("id") or "").strip()
        label = str(raw.get("label") or "").strip()
        if not option_id or not label or option_id in seen:
            continue
        seen.add(option_id)
        result.append({
            "id": option_id,
            "label": label[:120],
            "description": str(raw.get("description") or "")[:300],
        })
    return result


__all__ = ["DIRECTIVE_KEY", "RequestUserActionTool"]
