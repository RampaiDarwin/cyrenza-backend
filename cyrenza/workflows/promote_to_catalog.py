"""Phase G8 — conversation-to-catalog-workflow promotion.

Given a successful (user, assistant) message pair from a real
conversation, infer a candidate catalog workflow and emit it as a
YAML blob the admin can review, edit, and commit.

What gets inferred from the source turn:

  * **agent_id** — the conversation's pinned agent_id
  * **intent** — the user's message text (verbatim)
  * **procedure** — drafted from the assistant's tool_calls sequence
    (e.g., "1. Use document_extract on X. 2. Run firm_knowledge_check
    on Y. 3. Generate a DOCX with...")
  * **golden_examples[0]** — the (user input, assistant output) pair
  * **input_shape** — vault_file_ids and vault_folder_ids the user
    attached to their message
  * **catalog.required_inputs** — one entry per attached vault item
    (vault_file → vault_file input; vault_folder → vault_folder input)
  * **catalog.deliverable_type** — looked up from the artifact format
    of any artifact emitted in the turn (docx → memo,
    pdf+redline=markup → markup_document, xlsx → extraction, etc.)
  * **catalog.vertical** — looked up from the agent's industry
  * **catalog.estimated_duration_seconds** — pulled from
    ``ConversationRow.duration_ms`` if recorded, else default 180

What the admin must supply:

  * **workflow_id** — slug-shaped catalog id
  * **name** — display name
  * **description** — substantive description (≥200 chars per lint)
  * **practice_area** — intra-vertical bucket
  * **jurisdictions** — list (default ["us"])
  * **house_rules** — tuned per-firm guidance (the prompt-tuning
    discipline can't be auto-inferred without prior firm_knowledge
    data; the admin's single biggest authoring task)

The endpoint returns the candidate as YAML so the admin can paste it
into a new file under ``cyrenza/agents/catalog/<vertical>/<practice>/``,
edit, run the lint, and ship.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    ArtifactRow,
    ConversationRow,
    MessageRow,
)


# ---------------------------------------------------------------------------
# Type-system surface
# ---------------------------------------------------------------------------


@dataclass
class PromotionInputs:
    """Admin-supplied catalog metadata. Required because they cannot
    be inferred reliably from the conversation alone."""
    workflow_id: str
    name: str
    description: str
    practice_area: str
    deliverable_type: str
    jurisdictions: list[str] = field(default_factory=lambda: ["us"])
    estimated_duration_seconds: int | None = None
    auto_inferred_house_rules: str = ""


@dataclass
class PromotionInference:
    """What the inference layer extracted from the source turn —
    surfaced to the admin alongside the candidate YAML so they can
    override anything that looks wrong."""
    agent_id: str
    backing_industry: str | None
    suggested_vertical: str | None
    procedure_step_count: int
    procedure_text_chars: int
    artifact_format: str | None
    suggested_deliverable_type: str | None
    vault_file_count: int
    vault_folder_count: int
    duration_seconds: int | None
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Inference helpers
# ---------------------------------------------------------------------------


# Industry → vertical mapping — for catalog YAMLs the directory layout
# uses the same names. Keep aligned with CatalogBlock.vertical pattern.
_INDUSTRY_TO_VERTICAL = {
    "legal": "legal",
    "finance": "finance",
    "insurance": "insurance",
    "commercial_real_estate": "commercial_real_estate",
    "residential_real_estate": "residential_real_estate",
    "consulting": "consulting",
    "marketing": "marketing",
    "business": "business",
}


# Artifact format → catalog deliverable_type mapping. The mapping is a
# best-guess starting point — the admin is expected to override when the
# turn produced something atypical for the format (e.g., a DOCX that's
# really a markup document not a memo).
_FORMAT_TO_DELIVERABLE_TYPE = {
    "docx": "memo",
    "pdf": "memo",
    "pptx": "memo",
    "xlsx": "extraction",
    "csv": "extraction",
    "md": "memo",
    "html": "memo",
}


def infer_deliverable_type(artifact: ArtifactRow | None) -> str | None:
    """Map an artifact's format to a catalog deliverable_type.

    Returns None if no artifact was produced — the admin must then pick
    a deliverable type that matches the procedure's actual output.
    """
    if artifact is None:
        return None
    fmt = (artifact.format or "").lower().strip()
    return _FORMAT_TO_DELIVERABLE_TYPE.get(fmt)


def infer_vertical(agent_industry: str | None) -> str | None:
    if not agent_industry:
        return None
    return _INDUSTRY_TO_VERTICAL.get(agent_industry)


def draft_procedure_from_tool_calls(tool_calls: list[dict] | None) -> str:
    """Synthesize a draft procedure block from the assistant turn's
    tool-call sequence.

    Each tool call becomes one numbered procedure step. The step
    summarises the tool used + a short paraphrase of its inputs (when
    inputs are simple primitives or short strings — long inputs are
    elided).

    Empty tool_calls → empty procedure (the admin sees a warning;
    catalog procedures are weak without explicit tool sequencing).
    """
    if not tool_calls:
        return ""

    lines: list[str] = []
    seen_summaries: set[str] = set()
    for i, call in enumerate(tool_calls, start=1):
        if not isinstance(call, dict):
            continue
        name = call.get("name") or call.get("tool") or "unknown_tool"
        args = call.get("input") or call.get("args") or {}
        summary = _summarise_tool_args(args)
        # Dedupe identical adjacent calls (same name + same summary) —
        # often happens when the loop fired multiple fetches.
        key = f"{name}|{summary}"
        if key in seen_summaries:
            continue
        seen_summaries.add(key)
        if summary:
            lines.append(f"{i}. Run {name} {summary}.")
        else:
            lines.append(f"{i}. Run {name}.")

    if not lines:
        return ""

    # Renumber after dedupe.
    renumbered = [
        f"{i + 1}. {line.split('. ', 1)[1]}"
        for i, line in enumerate(lines)
    ]
    header = (
        "Run this exact procedure end-to-end. Steps are inferred from "
        "the source conversation; the admin should review and tighten "
        "each step's prose before shipping.\n\n"
    )
    return header + "\n".join(renumbered)


def _summarise_tool_args(args: dict[str, Any]) -> str:
    """One-line summary of tool inputs for procedure prose. Truncates
    long values; ignores keys with no useful surface text."""
    if not isinstance(args, dict) or not args:
        return ""
    parts: list[str] = []
    for k, v in args.items():
        if isinstance(v, str):
            cleaned = v.strip()
            if not cleaned:
                continue
            if len(cleaned) > 60:
                cleaned = cleaned[:60] + "…"
            parts.append(f"{k}={cleaned!r}")
        elif isinstance(v, (int, float, bool)):
            parts.append(f"{k}={v!r}")
        # Skip nested objects / lists — too noisy for prose.
        if len(parts) >= 2:
            break
    if not parts:
        return ""
    return f"with {', '.join(parts)}"


def infer_required_inputs_from_attachments(
    attachments: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Map vault attachments on the source user message to candidate
    catalog required_inputs.

    Each vault_file_id becomes a required vault_file input;
    each vault_folder_id becomes a required vault_folder input.
    Inline files become vault_file inputs (the admin will reword the
    label to match the procedure's actual expected input).
    """
    if not attachments:
        return []
    out: list[dict[str, Any]] = []
    for i, _vf in enumerate(attachments.get("vault_file_ids") or [], start=1):
        out.append({
            "id": f"input_file_{i}",
            "label": f"Input file #{i} (admin: rename to match procedure)",
            "type": "vault_file",
            "required": True,
            "accepts": ["pdf", "docx"],
            "auto_detect": False,
            "description": "",
        })
    for i, _vd in enumerate(attachments.get("vault_folder_ids") or [], start=1):
        out.append({
            "id": f"input_folder_{i}",
            "label": f"Input folder #{i} (admin: rename to match procedure)",
            "type": "vault_folder",
            "required": True,
            "auto_detect": False,
            "description": "",
        })
    for i, f in enumerate(attachments.get("inline_files") or [], start=1):
        if not isinstance(f, dict):
            continue
        out.append({
            "id": f"inline_file_{i}",
            "label": f.get("filename") or f"Inline file #{i}",
            "type": "vault_file",
            "required": True,
            "accepts": ["pdf", "docx"],
            "auto_detect": False,
            "description": "",
        })
    return out


# ---------------------------------------------------------------------------
# Promotion entry point
# ---------------------------------------------------------------------------


async def build_candidate_yaml(
    *,
    session: AsyncSession,
    message_id: str,
    inputs: PromotionInputs,
    agent_industry: str | None,
) -> tuple[str, PromotionInference]:
    """Load the source message + its conversation, run inference, and
    return ``(yaml_text, inference_summary)``.

    Caller is responsible for tenant-membership and role checks. This
    function does not enforce auth — that's the router's job.

    Returns a tuple of:
      * yaml_text: the candidate catalog YAML, ready for human review.
      * PromotionInference: structured visibility into what the
        inference engine extracted, so the admin can override.
    """
    warnings: list[str] = []

    # Load the assistant message.
    assistant_msg: MessageRow | None = await session.get(MessageRow, message_id)
    if assistant_msg is None:
        raise ValueError(f"Message {message_id!r} not found")
    if assistant_msg.role != "assistant":
        raise ValueError(
            f"Message {message_id!r} is a {assistant_msg.role!r} message; "
            "promotion requires an assistant message that completed a turn"
        )

    # Load conversation + the preceding user message.
    conv: ConversationRow | None = await session.get(
        ConversationRow, assistant_msg.conversation_id,
    )
    if conv is None:
        raise ValueError(
            f"Conversation {assistant_msg.conversation_id!r} not found",
        )

    # Find the user message that immediately preceded this assistant
    # turn. Use sequence ordering — assistant_msg.sequence - 1 with
    # role='user' is the standard pattern.
    user_msg: MessageRow | None = (
        await session.execute(
            select(MessageRow)
            .where(
                MessageRow.conversation_id == conv.id,
                MessageRow.sequence < assistant_msg.sequence,
                MessageRow.role == "user",
            )
            .order_by(MessageRow.sequence.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if user_msg is None:
        raise ValueError(
            f"No preceding user message found for assistant message "
            f"{message_id!r} — promotion requires a complete turn"
        )

    # Look up the artifact (if any) that this assistant turn produced.
    artifact: ArtifactRow | None = (
        await session.execute(
            select(ArtifactRow)
            .where(ArtifactRow.message_id == assistant_msg.id)
            .limit(1)
        )
    ).scalar_one_or_none()

    # Inference.
    procedure = draft_procedure_from_tool_calls(assistant_msg.tool_calls)
    if not procedure:
        warnings.append(
            "no tool_calls in source turn — procedure block will be "
            "empty; admin must hand-author the procedure before shipping"
        )

    suggested_deliverable = infer_deliverable_type(artifact)
    if suggested_deliverable and inputs.deliverable_type != suggested_deliverable:
        warnings.append(
            f"admin specified deliverable_type={inputs.deliverable_type!r} "
            f"but artifact format suggests {suggested_deliverable!r} — "
            "verify the admin's choice matches the procedure's actual output"
        )

    suggested_vertical = infer_vertical(agent_industry)

    required_inputs = infer_required_inputs_from_attachments(
        user_msg.attachments,
    )
    if not required_inputs:
        warnings.append(
            "no vault attachments on source user message — "
            "candidate has no required_inputs; admin must add the "
            "procedure's expected inputs by hand"
        )

    duration = None
    # ConversationRow doesn't carry a duration field today; if the
    # source ran via a workflow, duration_ms lives on WorkflowRunRow,
    # which is one join away. Skip that lookup for now to keep the
    # promotion endpoint cheap; admin sets the duration directly.

    # Build the candidate YAML.
    catalog_block = {
        "vertical": suggested_vertical or "legal",  # admin overrides
        "practice_area": inputs.practice_area,
        "deliverable_type": inputs.deliverable_type,
        "jurisdictions": inputs.jurisdictions,
        "description": inputs.description,
        "estimated_duration_seconds": inputs.estimated_duration_seconds or 180,
        "required_inputs": required_inputs,
    }

    spec_block: dict[str, Any] = {
        "agent_id": conv.agent_id or "",
        "intent": user_msg.content,
        "procedure": procedure,
        "house_rules": inputs.auto_inferred_house_rules,
    }
    # Pin model override only if the assistant turn ran on a non-default model.
    if assistant_msg.model:
        spec_block["model_override"] = assistant_msg.model

    candidate = {
        "workflow_id": inputs.workflow_id,
        "name": inputs.name,
        "catalog": catalog_block,
        "spec": spec_block,
    }

    yaml_text = (
        f"# Auto-generated catalog candidate from message_id={message_id}.\n"
        f"# Review every field, especially procedure block and house_rules.\n"
        f"# Admin authoring checklist:\n"
        f"#   1. Tighten procedure prose (the auto-draft is a starting point).\n"
        f"#   2. Add house_rules — at least 100 chars of firm guidance.\n"
        f"#   3. Ensure description is ≥200 chars (G7 lint).\n"
        f"#   4. Verify required_inputs ids + labels match real procedure.\n"
        f"#   5. Verify catalog.vertical matches the directory you save to.\n"
        f"#   6. Run pytest tests/test_catalog_quality_lint.py before commit.\n\n"
    ) + yaml.safe_dump(
        candidate,
        sort_keys=False,
        default_flow_style=False,
        width=80,
    )

    inference = PromotionInference(
        agent_id=conv.agent_id or "",
        backing_industry=agent_industry,
        suggested_vertical=suggested_vertical,
        procedure_step_count=procedure.count("\n") if procedure else 0,
        procedure_text_chars=len(procedure),
        artifact_format=(artifact.format if artifact else None),
        suggested_deliverable_type=suggested_deliverable,
        vault_file_count=sum(
            1 for ri in required_inputs if ri["type"] == "vault_file"
        ),
        vault_folder_count=sum(
            1 for ri in required_inputs if ri["type"] == "vault_folder"
        ),
        duration_seconds=duration,
        warnings=warnings,
    )

    return yaml_text, inference
