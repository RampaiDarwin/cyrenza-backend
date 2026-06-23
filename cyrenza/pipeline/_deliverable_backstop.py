"""Deterministic deliverable backstop ("complete the slice").

When the intent classifier says a deliverable is expected and the production gate
already forced a ``create_artifact`` round, but the model STILL shipped prose
instead of calling the tool (a weak / free-tier model ignoring
``tool_choice=create_artifact`` — proven live with gemini-2.5-flash-lite, which
returned 0 output on the forced round), this renders the prose the model DID
produce into the owed deliverable. The turn then ships a document instead of a
chat dump.

No extra LLM call: ``create_artifact`` is invoked in render-only mode on the
accumulated text, so the model's output is preserved and no quota is spent. The
production gate's ``tool_choice`` force is the seatbelt; this is the airbag —
deterministic, model-independent, last resort. Never raises: a backstop failure
must not break the turn.
"""
from __future__ import annotations

from typing import Any

import structlog

logger = structlog.get_logger(__name__)

# Don't manufacture a "document" out of a one-line refusal or thin prose.
_MIN_DELIVERABLE_CHARS = 400


def _derive_title(text: str, agent: Any) -> str:
    """First markdown heading / substantive line, else the agent's display name."""
    for line in text.splitlines():
        s = line.strip().lstrip("#").strip()
        if 8 <= len(s) <= 120:
            return s
    name = (getattr(agent, "name", "") or "Deliverable").strip()
    return name[3:].strip() if name.startswith("Cy ") else name


async def render_owed_deliverable(
    *,
    accumulated_text: str,
    artifact_type: str | None,
    agent: Any,
    auth: Any,
    request: Any,
    db: Any,
    redis: Any,
    conv: Any,
    message_id: str | None,
    registry: Any = None,
) -> dict | None:
    """Render ``accumulated_text`` into the owed deliverable + persist an
    ArtifactRow (via create_artifact in render-only mode).

    Returns ``{"ok": bool, "artifact_id": ..., "format": ...}`` or ``None`` when
    skipped (text too thin / no conversation). Never raises.
    """
    text = (accumulated_text or "").strip()
    if len(text) < _MIN_DELIVERABLE_CHARS:
        logger.info("deliverable_backstop_skipped_thin", chars=len(text))
        return None
    conversation_id = getattr(conv, "id", None)
    if not conversation_id:
        logger.info("deliverable_backstop_skipped_no_conversation")
        return None

    try:
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.create_artifact import CreateArtifactTool

        ctx = ToolContext(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            workspace_id=request.workspace_id,
            db=db,
            redis=redis,
            agent_registry=registry,
            conversation_id=conversation_id,
            message_id=message_id,
            accumulated_text=text,
            agent_name=getattr(agent, "name", "") or "",
            agent_industry=getattr(agent, "industry", "") or "",
            agent_prompt=getattr(agent, "system_prompt", "") or "",
        )
        # Render-only (explicit `content`, no `findings` -> no synthesis LLM call).
        # docx is the universal deliverable document format; the advisor's
        # format suggestion still surfaces on the result for a one-click FE
        # re-render to xlsx/pptx if the content warrants it.
        args: dict[str, Any] = {
            "content": text,
            "format": "docx",
            "title": _derive_title(text, agent),
        }
        if artifact_type:
            args["artifact_type"] = artifact_type

        result = await CreateArtifactTool().execute(args, ctx)
        data = getattr(result, "data", None) or {}
        ok = bool(data) and not getattr(result, "is_error", False)
        logger.warning(
            "deliverable_backstop_rendered",
            ok=ok,
            artifact_type=artifact_type,
            artifact_id=data.get("artifact_id"),
            chars=len(text),
        )
        if not ok:
            return {"ok": False}
        return {
            "ok": True,
            "artifact_id": data.get("artifact_id"),
            "format": data.get("format"),
            "title": data.get("title"),
        }
    # rationale: backstop is best-effort — a render failure must never break the turn
    except Exception as exc:
        logger.error("deliverable_backstop_failed", error=str(exc)[:300])
        return {"ok": False}
