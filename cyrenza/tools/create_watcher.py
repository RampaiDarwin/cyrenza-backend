"""``create_watcher`` — agent-facing watcher-setup tool (Tranche 9 9B).

Lets an agent set up a watcher in response to user intent:

* User: "Let me know when SEC publishes new guidance on ETF share
  classes." → agent calls create_watcher with watcher_type=topic_change.
* User: "Alert me 14 days before the Master Services Agreement
  renews." → agent calls create_watcher with watcher_type=deadline.

Thin wrapper over ``cyrenza/watchers/config.py`` + direct insert so
the agent doesn't need to know the DB schema. All watchers created
via this tool scope to the caller (user + workspace), never
tenant-wide.

Composition with workflows: callers may pass ``workflow_id`` so the
watcher's firing triggers a saved workflow. This is the one-call
pattern — one tool call sets up BOTH "when to fire" (watcher) and
"what to do when it fires" (workflow binding).
"""

from __future__ import annotations

import uuid
from time import perf_counter
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

_VALID_TYPES = ("topic_change", "deadline", "market_data")
_VALID_LEVELS = ("low", "normal", "high")


class CreateWatcherTool(BaseTool):
    # Silent — watcher setup is proactive plumbing. The user feels
    # the effect when the watcher FIRES (notification, daily brief).
    # No chip for the setup itself.
    user_visible: bool = False

    @property
    def name(self) -> str:
        return "create_watcher"

    @property
    def description(self) -> str:
        return (
            "Set up a watcher so the user gets notified when a condition "
            "is met. Use ONLY when the user explicitly asks to be "
            "notified, alerted, reminded, or tracked for something. "
            "Four types:\n"
            "- 'topic_change' — fire when a topic / news changes. "
            "Requires config.query.\n"
            "- 'deadline' — fire at N days before a date. Requires "
            "config.target_date (ISO-8601) and optional "
            "config.alert_days (defaults to [14,7,1]).\n"
            "- 'market_data' — fire when a price/metric crosses a "
            "threshold. Requires config.feed, config.symbol, "
            "config.metric, config.operator, config.threshold.\n"
            "\n"
            "Optionally bind a saved workflow via config.workflow_id "
            "— the watcher will surface a 'Run this workflow' action "
            "in the notification when it fires. "
            "\n"
            "DO NOT USE FOR: document_event watchers (those are set "
            "up by admins via the connector settings UI, not by agents)."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "watcher_type": {
                    "type": "string",
                    "enum": list(_VALID_TYPES),
                    "description": (
                        "One of topic_change / deadline / market_data."
                    ),
                },
                "label": {
                    "type": "string",
                    "description": (
                        "Human-readable name surfaced in the notification "
                        "inbox. 1-200 characters."
                    ),
                },
                "config": {
                    "type": "object",
                    "description": (
                        "Type-specific config. See tool description for "
                        "required fields per watcher_type. "
                        "Optional: workflow_id (saved workflow to run on "
                        "fire), notification_level (low/normal/high)."
                    ),
                },
                "schedule_cron": {
                    "type": "string",
                    "description": (
                        "Optional cron expression (5-field). When "
                        "omitted, the engine checks every minute up to "
                        "the handler's internal TTL. Use to limit "
                        "topic_change polling rate (e.g. '0 */4 * * *' "
                        "= every 4 hours)."
                    ),
                },
            },
            "required": ["watcher_type", "label", "config"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.models import AgentWatcherRow
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            record_invocation,
        )
        from cyrenza.watchers.config import parse_config

        watcher_type = str(args.get("watcher_type") or "").strip()
        label = str(args.get("label") or "").strip()
        config = args.get("config") or {}
        schedule_cron = (args.get("schedule_cron") or "").strip() or None

        if watcher_type not in _VALID_TYPES:
            return ToolResult.error(
                f"watcher_type must be one of {_VALID_TYPES}",
                code=ErrorCode.VALIDATION,
            )
        if not label:
            return ToolResult.error(
                "label is required", code=ErrorCode.VALIDATION,
            )
        if len(label) > 200:
            return ToolResult.error(
                "label must be <= 200 chars",
                code=ErrorCode.VALIDATION,
            )
        if not isinstance(config, dict):
            return ToolResult.error(
                "config must be a JSON object",
                code=ErrorCode.VALIDATION,
            )

        # Clamp notification level to the allowed set even if the
        # model sent something creative.
        lvl = config.get("notification_level")
        if lvl and lvl not in _VALID_LEVELS:
            config["notification_level"] = "normal"

        try:
            validated = parse_config(watcher_type, config)
        # rationale: watcher-setup best-effort; absence of a new watcher is acceptable
        except Exception as e:
            return ToolResult.error(
                f"Invalid watcher config: {str(e)[:300]}",
                code=ErrorCode.VALIDATION,
            )

        start = perf_counter()
        try:
            row = AgentWatcherRow(
                id=str(uuid.uuid4()),
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                workspace_id=ctx.workspace_id,
                agent_id=getattr(ctx, "agent_name", None),
                watcher_type=watcher_type,
                label=label,
                # mode="json" so datetime / enum etc. serialise as
                # strings — the column is JSONB and psycopg2 can't
                # encode raw datetime objects.
                config=validated.model_dump(mode="json"),
                schedule_cron=schedule_cron,
                active=True,
            )
            ctx.db.add(row)
            await ctx.db.flush()
        # rationale: watcher-setup best-effort; absence of a new watcher is acceptable
        except Exception as e:
            await record_invocation(
                ctx=ctx, tool_name="create_watcher",
                input_summary={
                    "watcher_type": watcher_type,
                    "label": label[:120],
                    "has_workflow": bool(config.get("workflow_id")),
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            return ToolResult.error(f"Failed to create watcher: {e}")

        await record_invocation(
            ctx=ctx, tool_name="create_watcher",
            input_summary={
                "watcher_id": row.id,
                "watcher_type": watcher_type,
                "label": label[:120],
                "has_workflow": bool(config.get("workflow_id")),
                "schedule_cron": schedule_cron or None,
            },
            duration_ms=int((perf_counter() - start) * 1000),
            outcome=OUTCOME_OK,
        )
        return ToolResult.success({
            "watcher_id": row.id,
            "watcher_type": watcher_type,
            "label": label,
            "active": True,
            "workflow_bound": bool(config.get("workflow_id")),
        })
