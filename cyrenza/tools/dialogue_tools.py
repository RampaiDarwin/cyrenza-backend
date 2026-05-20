"""Phase D (2026-05-15) — dialogue-control tools.

The audit found that Cyrenza's tool fleet is excellent at information
retrieval and deliverable production but THIN ON DIALOGUE CONTROL:
every back-and-forth between agent and user is mediated by prose
because no tool exists for the model to STRUCTURALLY pause, ask, or
offer. That gap is the difference between "AI that produces work
product" and "AI partner that knows when to stop and check."

These five tools close that gap. Each emits a structured ``choice``
SSE event via the dialogue-bridge hook in
:mod:`cyrenza.pipeline._tool_execution` (added in Phase D). The tool
returns a payload describing the affordance the FE should render; the
pipeline reads ``result.data["_dialogue_directive"]`` and emits the
matching ``choice_event``. The agent's turn ends after one of these
tools fires — the next user message resumes execution with the
chosen ``action_id`` available in conversation history.

Tools defined here:

  * ``ask_user`` — request clarification. The model writes a single
    question and a hint about the expected answer shape (free text,
    yes/no, or one of N options).
  * ``present_options`` — surface a structured A/B/N choice with
    per-option label + description.
  * ``pause_at_checkpoint`` — promote the ``## CHECKPOINT`` markdown
    convention to a tool call. The FE renders a continue / redirect
    / abort affordance.
  * ``propose_next_step`` — convert "Next steps: ..." prose into a
    one-click affordance.
  * ``request_vault_upload`` — surface a structured upload affordance
    so the user doesn't have to leave the conversation to attach a
    missing file.

All five are ``user_visible=False`` — the chip would clutter the
working log alongside the affordance; the affordance IS the surface.
The persisted ``MessageRow.tool_calls`` row still carries the input
so the FE's post-completion render path can re-show the affordance
on conversation reload.
"""

from __future__ import annotations

import uuid
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


# ---------------------------------------------------------------------------
# Shared dialogue-directive payload shape
# ---------------------------------------------------------------------------

# Directive types the pipeline knows how to translate into a choice_event.
DIRECTIVE_KEY = "_dialogue_directive"

DIRECTIVE_ASK = "ask_user"
DIRECTIVE_OPTIONS = "present_options"
DIRECTIVE_CHECKPOINT = "pause_at_checkpoint"
DIRECTIVE_NEXT_STEP = "propose_next_step"
DIRECTIVE_UPLOAD = "request_vault_upload"


def _new_choice_id(prefix: str) -> str:
    return f"{prefix}.{uuid.uuid4().hex[:12]}"


def _build_directive(
    kind: str,
    *,
    prompt_text: str,
    options: list[dict[str, Any]],
    default_option_id: str | None = None,
    allow_freeform: bool = False,
    timeout_seconds: int | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the directive payload the pipeline reads after the
    tool returns. The shape matches the ``choice_event`` factory in
    :mod:`cyrenza.pipeline.events` — pipeline calls that factory
    directly with these fields.
    """
    payload: dict[str, Any] = {
        "kind": kind,
        "choice_id": _new_choice_id(kind),
        "prompt_text": prompt_text[:500],
        "options": options,
        "default_option_id": default_option_id,
        "allow_freeform": bool(allow_freeform),
        "timeout_seconds": timeout_seconds,
    }
    if extra:
        payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# ask_user
# ---------------------------------------------------------------------------


class AskUserTool(BaseTool):
    """Request a single clarifying answer from the user.

    Phase D — replaces the "agent writes a prose question and waits"
    anti-pattern. The model now emits a structured affordance the FE
    renders as a yes/no chip-pair, an N-option button picker, or a
    free-text prompt — whichever ``expected_answer_kind`` it picks.
    """

    user_visible = False

    @property
    def name(self) -> str:
        return "ask_user"

    @property
    def description(self) -> str:
        return (
            "Ask the user a single clarifying question before "
            "proceeding. Use when the request is materially ambiguous "
            "(role / scope / jurisdiction / audience unclear) and "
            "guessing would burn a synthesis pass. NOT for routine "
            "small talk — use plain prose for that. After calling "
            "this tool, END YOUR TURN; the next user message carries "
            "their answer."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": (
                        "The clarifying question, in the agent's voice. "
                        "Single sentence, ≤200 chars."
                    ),
                },
                "expected_answer_kind": {
                    "type": "string",
                    "enum": ["text", "yes_no", "choice"],
                    "description": (
                        "Shape of answer the FE renders for. ``text`` = "
                        "free-text input. ``yes_no`` = binary chip pair. "
                        "``choice`` = N-option button picker (requires "
                        "``options``)."
                    ),
                },
                "options": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "label": {"type": "string"},
                            "description": {"type": "string"},
                        },
                        "required": ["id", "label"],
                    },
                    "description": (
                        "When ``expected_answer_kind=choice``, the list of "
                        "options. Each option has a stable ``id`` (used by "
                        "the next-turn handler), a short ``label`` (what "
                        "the user sees on the button), and optional "
                        "``description`` (one-line context)."
                    ),
                },
            },
            "required": ["question", "expected_answer_kind"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        question = (args.get("question") or "").strip()
        kind = (args.get("expected_answer_kind") or "text").strip().lower()
        options_in = args.get("options") or []

        if not question:
            return ToolResult.error(
                "ask_user.question is required and must be non-empty.",
                code=ErrorCode.VALIDATION,
            )
        if kind not in {"text", "yes_no", "choice"}:
            return ToolResult.error(
                "ask_user.expected_answer_kind must be one of "
                "'text' | 'yes_no' | 'choice'.",
                code=ErrorCode.VALIDATION,
            )

        if kind == "yes_no":
            options: list[dict[str, Any]] = [
                {"id": "yes", "label": "Yes"},
                {"id": "no", "label": "No"},
            ]
            allow_freeform = False
        elif kind == "choice":
            if not options_in or not isinstance(options_in, list):
                return ToolResult.error(
                    "ask_user.options is required when "
                    "expected_answer_kind='choice'.",
                    code=ErrorCode.VALIDATION,
                )
            options = [
                {
                    "id": str(o.get("id") or "").strip(),
                    "label": str(o.get("label") or "").strip(),
                    "description": str(o.get("description") or "").strip(),
                }
                for o in options_in
                if isinstance(o, dict)
            ]
            options = [o for o in options if o["id"] and o["label"]]
            if not options:
                return ToolResult.error(
                    "ask_user.options must contain at least one option "
                    "with a non-empty id and label.",
                    code=ErrorCode.VALIDATION,
                )
            allow_freeform = False
        else:  # text
            options = [
                {"id": "answer", "label": "Type your answer"},
            ]
            allow_freeform = True

        directive = _build_directive(
            DIRECTIVE_ASK,
            prompt_text=question,
            options=options,
            allow_freeform=allow_freeform,
            extra={"expected_answer_kind": kind},
        )
        return ToolResult.success(
            {DIRECTIVE_KEY: directive, "question": question, "kind": kind},
        )


# ---------------------------------------------------------------------------
# present_options
# ---------------------------------------------------------------------------


class PresentOptionsTool(BaseTool):
    """Surface a structured A/B/N choice as button-style affordance.

    Phase D — distinct from ``ask_user(kind='choice')`` in semantics:
    ``ask_user`` is a clarification before the agent can proceed;
    ``present_options`` is a substantive branching decision the agent
    has narrowed and is asking the user to pick from (e.g.
    "draft seller-protective NDA or balanced NDA?").
    """

    user_visible = False

    @property
    def name(self) -> str:
        return "present_options"

    @property
    def description(self) -> str:
        return (
            "Present a structured A/B/N decision the user must make "
            "before the next stage. Each option carries a label + a "
            "one-line body explaining what choosing it means. After "
            "calling this tool, END YOUR TURN; the next user message "
            "carries the picked option's ``action_id``."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": (
                        "The decision framing. One sentence — the user "
                        "should already understand the context."
                    ),
                },
                "options": {
                    "type": "array",
                    "minItems": 2,
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "body": {"type": "string"},
                            "action_id": {"type": "string"},
                        },
                        "required": ["label", "body", "action_id"],
                    },
                },
                "default_action_id": {
                    "type": "string",
                    "description": (
                        "Optional — marks one option as the recommended "
                        "default. The FE highlights it but the user still "
                        "must click."
                    ),
                },
            },
            "required": ["question", "options"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        question = (args.get("question") or "").strip()
        options_in = args.get("options") or []
        default_action_id = (args.get("default_action_id") or "").strip() or None

        if not question:
            return ToolResult.error(
                "present_options.question is required and must be non-empty.",
                code=ErrorCode.VALIDATION,
            )
        if not isinstance(options_in, list) or len(options_in) < 2:
            return ToolResult.error(
                "present_options.options must be a list of at least 2 entries.",
                code=ErrorCode.VALIDATION,
            )
        options: list[dict[str, Any]] = []
        for o in options_in:
            if not isinstance(o, dict):
                continue
            label = str(o.get("label") or "").strip()
            body = str(o.get("body") or "").strip()
            action_id = str(o.get("action_id") or "").strip()
            if not (label and body and action_id):
                continue
            options.append({
                "id": action_id,
                "label": label,
                "description": body,
            })
        if len(options) < 2:
            return ToolResult.error(
                "present_options needs at least 2 well-formed options "
                "(label + body + action_id required on each).",
                code=ErrorCode.VALIDATION,
            )

        directive = _build_directive(
            DIRECTIVE_OPTIONS,
            prompt_text=question,
            options=options,
            default_option_id=default_action_id,
        )
        return ToolResult.success(
            {DIRECTIVE_KEY: directive, "question": question},
        )


# ---------------------------------------------------------------------------
# pause_at_checkpoint
# ---------------------------------------------------------------------------


class PauseAtCheckpointTool(BaseTool):
    """Mid-execution pause for user confirmation.

    Phase D — promotes the ``## CHECKPOINT`` markdown convention to
    a real tool. Pre-Phase-D the agent had to write a heading and
    rely on the pipeline parsing it from the visible text; that was
    a wire-format crime for what is structurally a control-flow
    primitive. The new tool emits a structured affordance the FE
    renders as continue / redirect / abort buttons.
    """

    user_visible = False

    @property
    def name(self) -> str:
        return "pause_at_checkpoint"

    @property
    def description(self) -> str:
        return (
            "Pause execution mid-plan for user confirmation. Use at "
            "checkpoints declared in the proposed plan — after a "
            "data-gathering step, before synthesis, before a write "
            "tool. Always presents a continue / redirect / abort "
            "affordance unless ``options`` overrides. After calling "
            "this tool, END YOUR TURN."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "description": (
                        "Short summary of what was just completed and "
                        "what the user is confirming. 1-2 sentences."
                    ),
                },
                "next_step_preview": {
                    "type": "string",
                    "description": (
                        "What will happen on ``continue``. Tell the user "
                        "what they're approving before they approve it."
                    ),
                },
                "options": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "action_id": {"type": "string"},
                        },
                        "required": ["label", "action_id"],
                    },
                    "description": (
                        "Optional override. Defaults to "
                        "[continue, redirect, abort]."
                    ),
                },
            },
            "required": ["reason", "next_step_preview"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        reason = (args.get("reason") or "").strip()
        next_step = (args.get("next_step_preview") or "").strip()
        options_in = args.get("options") or []

        if not reason:
            return ToolResult.error(
                "pause_at_checkpoint.reason is required.",
                code=ErrorCode.VALIDATION,
            )
        if not next_step:
            return ToolResult.error(
                "pause_at_checkpoint.next_step_preview is required.",
                code=ErrorCode.VALIDATION,
            )

        if options_in and isinstance(options_in, list):
            options = []
            for o in options_in:
                if not isinstance(o, dict):
                    continue
                label = str(o.get("label") or "").strip()
                aid = str(o.get("action_id") or "").strip()
                if label and aid:
                    options.append({"id": aid, "label": label})
            if not options:
                options = _DEFAULT_CHECKPOINT_OPTIONS
        else:
            options = _DEFAULT_CHECKPOINT_OPTIONS

        prompt = f"{reason}\n\nNext step: {next_step}"
        directive = _build_directive(
            DIRECTIVE_CHECKPOINT,
            prompt_text=prompt,
            options=options,
            default_option_id="continue",
            extra={
                "reason": reason,
                "next_step_preview": next_step,
            },
        )
        return ToolResult.success(
            {
                DIRECTIVE_KEY: directive,
                "reason": reason,
                "next_step_preview": next_step,
            },
        )


_DEFAULT_CHECKPOINT_OPTIONS: list[dict[str, Any]] = [
    {"id": "continue", "label": "Continue"},
    {"id": "redirect", "label": "Redirect"},
    {"id": "abort", "label": "Stop"},
]


# ---------------------------------------------------------------------------
# propose_next_step
# ---------------------------------------------------------------------------


class ProposeNextStepTool(BaseTool):
    """Surface a one-click affordance for a proposed next step.

    Phase D — converts "Next steps: …" prose into structured action.
    Easy to miss in conversation; easy to forget when the model is
    running multi-tool turns. A single-option affordance the FE
    renders as a button gives the user a one-click way to commit.
    """

    user_visible = False

    @property
    def name(self) -> str:
        return "propose_next_step"

    @property
    def description(self) -> str:
        return (
            "Propose a single next step the user can approve with one "
            "click. Use at the END of a turn that delivered a unit of "
            "work and has a clear continuation. NOT for offering "
            "branches — use ``present_options`` for A/B/N. After "
            "calling this tool, END YOUR TURN; the next user message "
            "carries the ``action_id`` if they accepted."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "label": {
                    "type": "string",
                    "description": (
                        "Short button label (≤32 chars), e.g. "
                        "\"Draft the term sheet\"."
                    ),
                },
                "body": {
                    "type": "string",
                    "description": (
                        "One-line description of what clicking will do."
                    ),
                },
                "action_id": {
                    "type": "string",
                    "description": (
                        "Stable identifier the agent uses to branch on "
                        "in the next turn (e.g. \"draft_term_sheet\")."
                    ),
                },
                "eta_seconds": {
                    "type": "integer",
                    "description": (
                        "Optional rough estimate of how long the proposed "
                        "step will take, so the FE can show a hint."
                    ),
                },
            },
            "required": ["label", "body", "action_id"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        label = (args.get("label") or "").strip()
        body = (args.get("body") or "").strip()
        action_id = (args.get("action_id") or "").strip()
        eta_seconds = args.get("eta_seconds")

        if not label or not body or not action_id:
            return ToolResult.error(
                "propose_next_step requires label + body + action_id.",
                code=ErrorCode.VALIDATION,
            )
        if eta_seconds is not None:
            try:
                eta_seconds = max(0, int(eta_seconds))
            # rationale: optional field; degrade rather than reject the call
            except Exception:
                eta_seconds = None

        directive = _build_directive(
            DIRECTIVE_NEXT_STEP,
            prompt_text=body,
            options=[{
                "id": action_id, "label": label[:32], "description": body,
            }],
            default_option_id=action_id,
            extra={"eta_seconds": eta_seconds},
        )
        return ToolResult.success(
            {
                DIRECTIVE_KEY: directive,
                "label": label,
                "action_id": action_id,
            },
        )


# ---------------------------------------------------------------------------
# request_vault_upload
# ---------------------------------------------------------------------------


class RequestVaultUploadTool(BaseTool):
    """Surface a structured upload affordance for a missing file.

    Phase D — replaces the "agent writes 'please upload X'" prose
    request with a one-click drag-and-drop affordance. The FE wires
    the upload to the conversation's workspace so the file lands in
    the right vault folder without the user navigating away.
    """

    user_visible = False

    @property
    def name(self) -> str:
        return "request_vault_upload"

    @property
    def description(self) -> str:
        return (
            "Surface a structured file-upload affordance when you need "
            "a document the user hasn't shared. The FE renders a "
            "drag-and-drop target inline. Use ONLY for files the user "
            "is likely to have on hand and that materially gate "
            "progress — don't use as a polite suggestion. After "
            "calling this tool, END YOUR TURN."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "description": (
                        "Why you need this file. One sentence; the FE "
                        "shows it as the upload prompt."
                    ),
                },
                "expected_filetype": {
                    "type": "string",
                    "description": (
                        "Optional content-type or extension hint (e.g. "
                        "``pdf``, ``xlsx``, ``docx/pdf``). The FE may "
                        "filter the file picker; missing hint = any type."
                    ),
                },
            },
            "required": ["reason"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        reason = (args.get("reason") or "").strip()
        expected_filetype = (args.get("expected_filetype") or "").strip() or None

        if not reason:
            return ToolResult.error(
                "request_vault_upload.reason is required.",
                code=ErrorCode.VALIDATION,
            )

        directive = _build_directive(
            DIRECTIVE_UPLOAD,
            prompt_text=reason,
            options=[
                {"id": "upload", "label": "Attach file"},
                {"id": "skip", "label": "Skip for now"},
            ],
            default_option_id="upload",
            extra={"expected_filetype": expected_filetype},
        )
        return ToolResult.success(
            {
                DIRECTIVE_KEY: directive,
                "reason": reason,
                "expected_filetype": expected_filetype,
            },
        )


__all__ = [
    "DIRECTIVE_KEY",
    "DIRECTIVE_ASK",
    "DIRECTIVE_OPTIONS",
    "DIRECTIVE_CHECKPOINT",
    "DIRECTIVE_NEXT_STEP",
    "DIRECTIVE_UPLOAD",
    "AskUserTool",
    "PresentOptionsTool",
    "PauseAtCheckpointTool",
    "ProposeNextStepTool",
    "RequestVaultUploadTool",
]
