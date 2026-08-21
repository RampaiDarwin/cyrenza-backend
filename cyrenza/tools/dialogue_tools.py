"""One typed boundary for actions that require the user.

The Assistant should continue ordinary professional production without
ceremonial pauses. This tool exists only when Cyrenza needs missing evidence,
a material choice, explicit risk acceptance, or reserved human authority.
"""

from __future__ import annotations

import uuid
from typing import Any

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

        directive = {
            "kind": "request_user_action",
            "choice_id": f"user_action.{uuid.uuid4().hex[:12]}",
            "action_kind": action_kind,
            "reason": reason,
            "prompt_text": prompt[:500],
            "options": options,
            "default_option_id": args.get("default_option_id"),
            "allow_freeform": bool(args.get("allow_freeform", action_kind == "answer")),
            "timeout_seconds": None,
            "required_document_kinds": list(args.get("required_document_kinds") or []),
            "accepted_extensions": list(args.get("accepted_extensions") or []),
            "multiple": bool(args.get("multiple", True)),
            "target": dict(args.get("target") or {}),
        }
        return ToolResult.success({
            DIRECTIVE_KEY: directive,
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
