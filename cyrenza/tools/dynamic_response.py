"""Tier-1 fix — schema-validated tool calls for the Phase H.6
follow-up emission patterns the agent previously declared via inline
markers (``[PLAN:multi_stage:N]``, ``[INCOMPLETE:...]``).

2026-05-11 — the ``emit_audience_variant`` tool was deleted as part
of the audience-variants rip-out (CLAUDE.md principle #1: if it
doesn't run, it doesn't exist). The feature was plumbed end-to-end
but had no composer-side UI affordance to request variants, so it
never fired in production.

Markers are fragile:
  * format drift (forgotten ``[/PLAN]``, indent variation) silently
    fails the parser
  * a user quoting the marker syntax in a chat message can confuse the
    parser if the agent echoes it verbatim
  * the only guardrail is a "format strictly" instruction in the system
    prompt — no schema validation, no compile-time check

Tool calls are the cleaner contract:
  * input shape is enforced by Anthropic's tool-use schema
  * the agent's call lands as a structured event in the stream
  * no parsing, no marker block in the visible response, no
    edge-case format drift

Two tools land follow-up directives onto :class:`ToolContext` for
the persistence layer to consume:

  * ``declare_multi_stage_plan`` — registers stages 1..N. Stage 1 is
    the inline response (already in flight); stages 2..N queue as
    ``multi_stage_followup`` async-work items at finalization time.
  * ``declare_incomplete`` — registers one "I'll deliver this once
    {waiting_on} arrives" promise. Queues as an
    ``incomplete_followup`` async-work item.

The marker parser (``cyrenza.pipeline._response_followups``) is kept
as a backwards-compat fallback — if an older agent (or a fine-tuned
model that hasn't picked up the tool list yet) emits markers, they
still work. New code paths emit via tool calls.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cyrenza.tools.base import BaseTool, ToolContext, ToolResult


# Where the tools stash their accepted inputs on the tool context so
# the finalization layer can read them. The pipeline initialises these
# lists at the start of the turn (via the existing
# ``tool_results_this_turn`` dict) and reads them at persist time.
_PLAN_KEY = "_dynamic_response.plan_stages"
_INCOMPLETE_KEY = "_dynamic_response.incomplete_intents"


@dataclass
class CapturedPlanStage:
    stage_index: int
    eta_seconds: int
    description: str


@dataclass
class CapturedIncomplete:
    waiting_on: str
    eta_seconds: int
    promised_delivery: str


@dataclass
class CapturedFollowups:
    """Phase H tool-call output for the persistence layer.

    The pipeline finalizer reads this from ``ctx.tool_results_this_turn``
    after the agent's turn ends and queues async-work items
    accordingly.
    """
    plan_stages: list[CapturedPlanStage] = field(default_factory=list)
    incomplete_intents: list[CapturedIncomplete] = field(default_factory=list)


def get_captured_followups(ctx: ToolContext) -> CapturedFollowups:
    """Read whatever the dynamic-response tools captured this turn.

    Returns an empty :class:`CapturedFollowups` when no tool calls
    fired (the common case — most turns don't emit follow-ups).
    """
    raw = getattr(ctx, "tool_results_this_turn", {}) or {}
    plan_dicts = raw.get(_PLAN_KEY, []) or []
    incomplete_dicts = raw.get(_INCOMPLETE_KEY, []) or []

    plan_stages: list[CapturedPlanStage] = []
    seen_indices: set[int] = set()
    for d in plan_dicts:
        idx = int(d.get("stage_index", 0) or 0)
        if idx < 1 or idx in seen_indices:
            continue
        seen_indices.add(idx)
        plan_stages.append(CapturedPlanStage(
            stage_index=idx,
            eta_seconds=int(d.get("eta_seconds", 0) or 0),
            description=str(d.get("description") or "")[:600],
        ))
    plan_stages.sort(key=lambda s: s.stage_index)

    incompletes: list[CapturedIncomplete] = []
    for d in incomplete_dicts:
        waiting_on = str(d.get("waiting_on") or "").strip()
        if not waiting_on:
            continue
        incompletes.append(CapturedIncomplete(
            waiting_on=waiting_on,
            eta_seconds=int(d.get("eta_seconds", 0) or 0),
            promised_delivery=str(d.get("promised_delivery") or "")[:600],
        ))

    return CapturedFollowups(
        plan_stages=plan_stages,
        incomplete_intents=incompletes,
    )


# =============================================================================
# Tool 1 — declare_multi_stage_plan
# =============================================================================


class DeclareMultiStagePlanTool(BaseTool):
    # Silent — control-flow signal. The multi-stage commitment shows
    # up in the FE as a structured plan block in the response, not
    # as a tool chip.
    user_visible: bool = False

    """Register a plan to deliver this response in N stages over time.

    Stage 1 is your inline response (already in flight on this turn).
    Stages 2..N queue as async follow-ons that land as threaded
    messages under this response. Use this when the work genuinely
    breaks into discrete handoffs over time (e.g. inline analysis now
    + draft-once-data-arrives later + final review when ready).

    Do NOT call when one well-shaped response covers the work.
    """

    @property
    def name(self) -> str:
        return "declare_multi_stage_plan"

    @property
    def description(self) -> str:
        return (
            "Register a multi-stage delivery plan for this response. "
            "Call ONCE per turn. Stage 1 is your inline response; "
            "stages 2..N queue as threaded follow-ons."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "stages": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 5,
                    "items": {
                        "type": "object",
                        "properties": {
                            "stage_index": {
                                "type": "integer",
                                "minimum": 1,
                                "description": (
                                    "1-based stage position. Stage 1 is "
                                    "the inline response; 2..N follow-on."
                                ),
                            },
                            "eta_seconds": {
                                "type": "integer",
                                "minimum": 0,
                                "description": (
                                    "Seconds from now when this stage "
                                    "should be delivered. 0 = ASAP."
                                ),
                            },
                            "description": {
                                "type": "string",
                                "minLength": 1,
                                "maxLength": 600,
                                "description": (
                                    "Short description of what this stage "
                                    "will deliver."
                                ),
                            },
                        },
                        "required": [
                            "stage_index", "eta_seconds", "description",
                        ],
                    },
                },
            },
            "required": ["stages"],
        }

    async def execute(
        self, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        stages = args.get("stages") or []
        bucket = ctx.tool_results_this_turn.setdefault(_PLAN_KEY, [])
        for s in stages:
            if not isinstance(s, dict):
                continue
            bucket.append({
                "stage_index": int(s.get("stage_index", 0) or 0),
                "eta_seconds": int(s.get("eta_seconds", 0) or 0),
                "description": str(s.get("description") or "")[:600],
            })
        return ToolResult(
            data={
                "stages_registered": len(stages),
                "info": (
                    "Plan registered. Now write your inline Stage 1 "
                    "response. Stages 2..N will queue when this turn "
                    "finalizes."
                ),
            },
        )


# =============================================================================
# Tool 2 — declare_incomplete
# =============================================================================


class DeclareIncompleteTool(BaseTool):
    # Silent — control-flow signal. Surfaces in the FE as an
    # "awaiting data" badge on the response, not as a chip.
    user_visible: bool = False

    """Register an "I'll deliver more once {data} arrives" commitment.

    Use when you can give a partial answer now but the complete answer
    requires data you don't yet have (e.g. a connector sync that's in
    flight, a delegation that's still running, a deadline that hasn't
    closed). The system queues a follow-on that delivers when the
    waited-on event happens.

    Do NOT call when the answer is complete or when the missing data
    is something the user should provide (ask them instead).
    """

    @property
    def name(self) -> str:
        return "declare_incomplete"

    @property
    def description(self) -> str:
        return (
            "Register a follow-on commitment: 'I'll return with the rest "
            "once {waiting_on} lands.' Queues an async follow-on."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "waiting_on": {
                    "type": "string",
                    "minLength": 1,
                    "description": (
                        "What event releases the follow-on. Format: "
                        "``connector:<type>[:<resource>]`` (e.g. "
                        "``connector:clio:court_filings`` — only fires "
                        "when a Clio sync touches court_filings; "
                        "``connector:clio`` — any Clio sync; "
                        "``connector:*`` — any connector sync)."
                    ),
                },
                "eta_seconds": {
                    "type": "integer",
                    "minimum": 0,
                    "description": (
                        "Best-guess seconds until the waited-on event. "
                        "Used as the initial defer; the actual release "
                        "fires on the real event."
                    ),
                },
                "promised_delivery": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 600,
                    "description": (
                        "One sentence describing what the follow-on will "
                        "deliver. Goes into the parent message's status "
                        "badge and the daily brief if the follow-on "
                        "doesn't come through."
                    ),
                },
            },
            "required": ["waiting_on", "eta_seconds", "promised_delivery"],
        }

    async def execute(
        self, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        bucket = ctx.tool_results_this_turn.setdefault(_INCOMPLETE_KEY, [])
        bucket.append({
            "waiting_on": str(args.get("waiting_on") or "").strip(),
            "eta_seconds": int(args.get("eta_seconds", 0) or 0),
            "promised_delivery": (
                str(args.get("promised_delivery") or "")[:600]
            ),
        })
        return ToolResult(
            data={
                "info": (
                    "Incomplete-followup registered. Continue your "
                    "inline response with the partial answer; the "
                    "system will deliver the follow-on when "
                    f"{args.get('waiting_on')!r} fires."
                ),
            },
        )


# 2026-05-11 — EmitAudienceVariantTool removed. The feature was
# plumbed end-to-end (tool, marker parser, persistence, FE
# AudienceChip) but had no composer-side entry point. Per
# CLAUDE.md principle #1 ("if it doesn't run, it doesn't exist"),
# dormant features are deleted not maintained.


__all__ = [
    "DeclareMultiStagePlanTool",
    "DeclareIncompleteTool",
    "CapturedFollowups",
    "CapturedPlanStage",
    "CapturedIncomplete",
    "get_captured_followups",
]
