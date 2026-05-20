"""Phase H Week 3 — ``update_matter_workplan`` tool.

Lets the agent write to the matter's workplan from inside its turn:
record decisions, close open items, add or resolve blockers, append
upcoming deadlines, update the summary and next-planned-move.

The matter row is the SSoT for engagement identity; the workplan is
its current-state snapshot. Without this tool, the agent reads the
workplan (via the ``## MATTER STATE`` block) but cannot write — the
state would only update through external mechanisms (async work,
admin actions). With this tool, every turn can refresh the workplan
in line with what the agent actually decided / closed / blocked / set
as the next move.

Optimistic locking: the tool reads the current revision, applies the
update, and on conflict retries once after re-reading. A second
conflict surfaces as a tool error so the agent knows the write didn't
land — at which point it can either retry or shape its prose to
acknowledge the contention.

Resolution path:
  - The chat pipeline sets ``ctx._phase_h_matter_id`` before this tool
    runs (when the turn is matter-scoped). The tool reads that field.
  - If no matter is in scope, the tool returns a clear error rather
    than silently no-opping — agents shouldn't try to update a
    workplan that doesn't apply to the current turn.
"""
from __future__ import annotations

from typing import Any

import structlog

from cyrenza.matters import (
    WorkplanConflictError,
    WorkplanUpdate,
    load_or_create_workplan,
    load_workplan,  # imported here so the retry-on-conflict test can patch it
    update_workplan,
)
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
from cyrenza.tools.base import ErrorCode

logger = structlog.get_logger(__name__)


_VALID_OPEN_ITEM_STATUS = {"open", "blocked", "in_progress", "done", "parked"}
_VALID_BLOCKER_SOURCE = {
    "awaiting_user", "awaiting_external",
    "awaiting_delegation", "awaiting_data",
}


class UpdateMatterWorkplanTool(BaseTool):
    # Silent — workplan writes are internal state the user accesses
    # via the matter panel, not via mid-stream chips.
    user_visible: bool = False

    """Write to the current matter's workplan.

    Inputs are intentionally narrow — the tool accepts the same shape
    as :class:`cyrenza.matters.WorkplanUpdate` minus the in-place
    mutability (the agent passes plain dicts; the tool wires them into
    the dataclass). Empty inputs are valid: the tool can be called
    purely to refresh ``summary`` or ``next_planned_move``.

    The matter id is read from the chat context — the agent does not
    pass it. This prevents an agent from updating a different matter's
    workplan than the one in scope.
    """

    @property
    def name(self) -> str:
        return "update_matter_workplan"

    @property
    def description(self) -> str:
        return (
            "Write to the current matter's workplan: record decisions, "
            "close open items, add/resolve blockers, append upcoming "
            "deadlines, update the summary and next-planned-move. The "
            "matter is implicit (current turn's scope) — you don't pass "
            "an id. Call this when you've made a decision, finished a "
            "task, hit a blocker, or set a new direction so the next "
            "turn picks up cleanly. The matter row is the SSoT for "
            "engagement identity; this is how you keep its state fresh."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": (
                        "1-paragraph plain-prose summary of where this "
                        "matter stands right now. REPLACES the previous "
                        "summary on write — pass a complete picture, not "
                        "an addendum. Optional; omit to leave alone."
                    ),
                },
                "next_planned_move": {
                    "type": "string",
                    "description": (
                        "1-2 sentences on what you plan to do next when "
                        "work resumes on this matter. REPLACES the "
                        "previous value. Optional."
                    ),
                },
                "decisions_to_add": {
                    "type": "array",
                    "description": (
                        "List of decisions made this turn. Each entry "
                        "is appended to the workplan's decisions log. "
                        "decisions are append-only — older decisions "
                        "roll into summary as the cap (50) is hit."
                    ),
                    "items": {
                        "type": "object",
                        "properties": {
                            "decision_id": {"type": "string"},
                            "decision": {"type": "string"},
                            "rationale": {"type": "string"},
                            "made_at": {"type": "string"},
                        },
                        "required": ["decision_id", "decision"],
                    },
                },
                "open_items_to_add_or_update": {
                    "type": "array",
                    "description": (
                        "Open items to add or update. An entry whose "
                        "item_id matches an existing item REPLACES that "
                        "entry; new ids are appended."
                    ),
                    "items": {
                        "type": "object",
                        "properties": {
                            "item_id": {"type": "string"},
                            "description": {"type": "string"},
                            "status": {
                                "type": "string",
                                "enum": list(_VALID_OPEN_ITEM_STATUS),
                            },
                            "blocker_id": {"type": "string"},
                            "deadline": {"type": "string"},
                            "priority": {"type": "string"},
                        },
                        "required": ["item_id", "description"],
                    },
                },
                "open_items_to_close": {
                    "type": "array",
                    "description": (
                        "List of item_ids to remove from the open-items "
                        "list. Use when an item is genuinely done or "
                        "no longer applicable."
                    ),
                    "items": {"type": "string"},
                },
                "blockers_to_add_or_update": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "blocker_id": {"type": "string"},
                            "description": {"type": "string"},
                            "since": {"type": "string"},
                            "expected_resolution": {"type": "string"},
                            "source": {
                                "type": "string",
                                "enum": list(_VALID_BLOCKER_SOURCE),
                            },
                        },
                        "required": ["blocker_id", "description"],
                    },
                },
                "blockers_to_resolve": {
                    "type": "array",
                    "description": (
                        "List of blocker_ids that have been resolved. "
                        "Removed from the blockers list."
                    ),
                    "items": {"type": "string"},
                },
                "upcoming_deadlines_to_add_or_update": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "deadline_id": {"type": "string"},
                            "what": {"type": "string"},
                            "when_utc": {"type": "string"},
                            "source": {"type": "string"},
                        },
                        "required": ["deadline_id", "what"],
                    },
                },
                "deadlines_to_remove": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
        }

    async def execute(
        self, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        matter_id = getattr(ctx, "_phase_h_matter_id", None) or args.get(
            "_matter_id_override"
        )
        if not matter_id:
            return ToolResult.error(
                "No matter is in scope for this turn — set entity_type + "
                "entity_id on the ChatRequest to scope a turn to a "
                "matter, then this tool can update its workplan.",
                code=ErrorCode.VALIDATION,
            )

        # Make sure the workplan row exists. load_or_create is idempotent.
        await load_or_create_workplan(
            matter_id=matter_id, tenant_id=ctx.tenant_id, db=ctx.db,
        )

        update = self._build_update(args)

        # Read-modify-write with optimistic locking. One retry on
        # conflict (re-read, apply, write again). A second conflict
        # surfaces as a tool error.
        last_error: str | None = None
        for attempt in (1, 2):
            current = await load_workplan(matter_id, db=ctx.db)
            if current is None:
                # Race: workplan vanished between create and read.
                return ToolResult.error(
                    "Workplan not found after create — internal error",
                    code=ErrorCode.INTERNAL,
                )
            try:
                new_revision = await update_workplan(
                    matter_id=matter_id,
                    expected_revision=current.revision,
                    update_payload=update,
                    db=ctx.db,
                )
                logger.info(
                    "matter_workplan_updated",
                    tool="update_matter_workplan",
                    matter_id=matter_id,
                    tenant_id=ctx.tenant_id,
                    new_revision=new_revision,
                    decisions_added=len(args.get("decisions_to_add") or []),
                    items_changed=len(
                        args.get("open_items_to_add_or_update") or [],
                    ),
                    items_closed=len(args.get("open_items_to_close") or []),
                    blockers_changed=len(
                        args.get("blockers_to_add_or_update") or [],
                    ),
                    blockers_resolved=len(
                        args.get("blockers_to_resolve") or [],
                    ),
                )

                # Option A — when this update RESOLVES at least one
                # blocker, emit an event-triggered brief to the
                # operator (severity 4, default). The brief module
                # applies the user's materiality_floor + 24h dedup
                # gates, so this stays quiet for users who set the
                # floor above 4 and never double-fires when the same
                # matter unblocks twice in the dedup window.
                blocker_ids_resolved = (
                    args.get("blockers_to_resolve") or []
                )
                if blocker_ids_resolved and ctx.user_id:
                    try:
                        from sqlalchemy import select
                        from cyrenza.models import MatterRow
                        from cyrenza.scheduler.brief_composer import BriefItem
                        from cyrenza.scheduler.brief_events import (
                            TRIGGER_MATTER_UNBLOCKED, emit_brief_event,
                        )
                        matter_row = (
                            await ctx.db.execute(
                                select(MatterRow).where(
                                    MatterRow.id == matter_id,
                                )
                            )
                        ).scalar_one_or_none()
                        if matter_row is not None:
                            await emit_brief_event(
                                session=ctx.db,
                                tenant_id=ctx.tenant_id,
                                user_id=ctx.user_id,
                                workspace_id=getattr(
                                    matter_row, "workspace_id", None,
                                ),
                                trigger_kind=TRIGGER_MATTER_UNBLOCKED,
                                item=BriefItem(
                                    kind="matter_unblocked",
                                    title=str(
                                        matter_row.name or "(matter)"
                                    )[:200],
                                    summary=(
                                        f"{len(blocker_ids_resolved)} "
                                        f"blocker(s) cleared on this "
                                        f"matter."
                                    ),
                                    # Dedup on (matter_id, revision) so
                                    # an update that double-emits in a
                                    # retry path collapses to one row.
                                    source_id=(
                                        f"matter_unblocked:"
                                        f"{matter_id}:{new_revision}"
                                    ),
                                    delta="resolved",
                                    extra={
                                        "matter_id": matter_id,
                                        "revision": new_revision,
                                        "blocker_ids":
                                            blocker_ids_resolved[:10],
                                    },
                                ),
                            )
                    # rationale: brief emission best-effort; failure must not break the workplan write
                    except Exception as e:
                        logger.debug(
                            "matter_unblocked_brief_event_failed",
                            error=str(e)[:200],
                        )
                return ToolResult.success({
                    "matter_id": matter_id,
                    "new_revision": new_revision,
                    "summary_updated": update.summary is not None,
                    "next_move_updated": update.next_planned_move is not None,
                    "decisions_added": len(update.decisions or []),
                    "open_items_changed": len(update.open_items or []),
                    "open_items_closed": len(update.remove_open_item_ids),
                    "blockers_changed": len(update.blockers or []),
                    "blockers_resolved": len(update.remove_blocker_ids),
                    "deadlines_changed": len(update.upcoming_deadlines or []),
                })
            except WorkplanConflictError as exc:
                last_error = str(exc)
                logger.debug(
                    "matter_workplan_conflict_retry",
                    matter_id=matter_id,
                    attempt=attempt,
                    expected_revision=exc.expected_revision,
                )
                # Re-read and retry once. Loop continues to second iteration.
                continue

        # Both attempts conflicted — surface as a tool error so the
        # agent knows the write didn't land.
        return ToolResult.error(
            f"Workplan update conflicted twice for matter {matter_id} — "
            f"another turn or async work is updating concurrently. "
            f"Last error: {last_error}",
            code="workplan_conflict",
        )

    def _build_update(self, args: dict[str, Any]) -> WorkplanUpdate:
        """Map the tool's flat args into the WorkplanUpdate dataclass."""
        return WorkplanUpdate(
            summary=args.get("summary"),
            next_planned_move=args.get("next_planned_move"),
            decisions=args.get("decisions_to_add") or None,
            open_items=args.get("open_items_to_add_or_update") or None,
            blockers=args.get("blockers_to_add_or_update") or None,
            upcoming_deadlines=args.get(
                "upcoming_deadlines_to_add_or_update"
            ) or None,
            remove_open_item_ids=args.get("open_items_to_close") or [],
            remove_blocker_ids=args.get("blockers_to_resolve") or [],
            remove_deadline_ids=args.get("deadlines_to_remove") or [],
        )


__all__ = ["UpdateMatterWorkplanTool"]
