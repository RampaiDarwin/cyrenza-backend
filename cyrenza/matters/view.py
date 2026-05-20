"""Phase H — the MatterView aggregator.

The canonical "everything about this matter" surface. This is the
*single source of truth* read path: callers ask for ``load_matter_view``
and get a structured object with the matter row, its workplan, and
the joined history (memories, artifacts, conversations) that touches
the matter.

The matter is the SSoT for engagement identity. Today, history rows
reference matters via the legacy ``(entity_type, entity_id)`` string
pair; the migration path adds ``matter_id`` foreign keys to those
tables and deprecates the strings. This aggregator reads via the
legacy pair so it works on the existing data, and will be updated to
prefer ``matter_id`` joins as those columns land.

The output is shaped for two consumers:

  1. ``cyrenza/pipeline/prompt.py`` — renders the ``## MATTER STATE``
     block in the system prompt so the agent reads the matter's state
     before answering.
  2. The matter dashboard (FE) — renders a per-matter view of open
     items, recent artifacts, recent conversations, blockers,
     deadlines.

This module is read-only. Writes go through
:func:`cyrenza.matters.workplan.update_workplan`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    ArtifactRow,
    ConversationRow,
    MatterConversationLinkRow,
    MatterRow,
    MatterWorkplanRow,
    MemoryRow,
    VaultFileRow,
)

logger = structlog.get_logger(__name__)


@dataclass
class RecentConversation:
    conversation_id: str
    title: str
    last_touched_at: datetime
    touch_count: int


@dataclass
class RecentArtifact:
    artifact_id: str
    title: str
    format: str
    created_at: datetime


@dataclass
class RecentVaultFile:
    file_id: str
    filename: str
    document_type: str | None
    size_bytes: int
    created_at: datetime


@dataclass
class MatterView:
    """The structured output of :func:`load_matter_view`. Shaped for
    direct consumption by the prompt assembler and the matter
    dashboard."""

    matter: MatterRow
    workplan: MatterWorkplanRow | None
    recent_conversations: list[RecentConversation] = field(default_factory=list)
    recent_artifacts: list[RecentArtifact] = field(default_factory=list)
    recent_vault_files: list[RecentVaultFile] = field(default_factory=list)
    top_memories: list[dict[str, Any]] = field(default_factory=list)
    delegated_work_in_flight: list[dict[str, Any]] = field(default_factory=list)


async def load_matter_view(
    *,
    matter: MatterRow,
    db: AsyncSession,
    max_conversations: int = 5,
    max_artifacts: int = 10,
    max_vault_files: int = 10,
    max_memories: int = 20,
) -> MatterView:
    """Return the full :class:`MatterView` for ``matter``.

    Reads the workplan + history joins via the legacy
    ``(entity_type, entity_id)`` pair on the relevant tables, scoped to
    the matter's tenant. Today this is a fan-out of small queries; once
    ``matter_id`` foreign keys land on memories / vault files / etc.,
    the joins become direct.

    Returns a fully-populated :class:`MatterView` even when individual
    query branches fail — failures degrade silently to empty lists with
    a debug log. The matter row itself is required upstream and is not
    re-loaded here.
    """
    workplan = await _load_workplan(matter.id, db)
    recent_conversations = await _load_recent_conversations(
        matter, db, limit=max_conversations,
    )
    recent_artifacts = await _load_recent_artifacts(
        matter, db, limit=max_artifacts,
    )
    recent_vault_files = await _load_recent_vault_files(
        matter, db, limit=max_vault_files,
    )
    top_memories = await _load_top_memories(matter, db, limit=max_memories)

    # Delegated work in flight — read directly from the workplan's
    # delegated_work field, filtered to entries marked as in-flight.
    in_flight = []
    if workplan and workplan.delegated_work:
        in_flight = [
            d for d in workplan.delegated_work
            if isinstance(d, dict) and d.get("status") in (
                "queued", "claimed", "in_progress",
            )
        ]

    return MatterView(
        matter=matter,
        workplan=workplan,
        recent_conversations=recent_conversations,
        recent_artifacts=recent_artifacts,
        recent_vault_files=recent_vault_files,
        top_memories=top_memories,
        delegated_work_in_flight=in_flight,
    )


async def _load_workplan(
    matter_id: str, db: AsyncSession,
) -> MatterWorkplanRow | None:
    try:
        stmt = (
            select(MatterWorkplanRow)
            .where(MatterWorkplanRow.matter_id == matter_id)
            .limit(1)
        )
        return (await db.execute(stmt)).scalar_one_or_none()
    # rationale: read-only aggregator; failures on optional joins must degrade silently
    except Exception as exc:
        logger.debug(
            "matter_view_workplan_load_failed",
            matter_id=matter_id, error=str(exc)[:200],
        )
        return None


async def _load_recent_conversations(
    matter: MatterRow, db: AsyncSession, *, limit: int,
) -> list[RecentConversation]:
    try:
        stmt = (
            select(
                MatterConversationLinkRow.conversation_id,
                MatterConversationLinkRow.last_touched_at,
                MatterConversationLinkRow.touch_count,
                ConversationRow.title,
            )
            .join(
                ConversationRow,
                ConversationRow.id == MatterConversationLinkRow.conversation_id,
            )
            .where(MatterConversationLinkRow.matter_id == matter.id)
            .where(MatterConversationLinkRow.tenant_id == matter.tenant_id)
            .order_by(MatterConversationLinkRow.last_touched_at.desc())
            .limit(limit)
        )
        rows = (await db.execute(stmt)).all()
        return [
            RecentConversation(
                conversation_id=r[0],
                title=(r[3] or "(untitled)"),
                last_touched_at=r[1],
                touch_count=r[2] or 0,
            )
            for r in rows
        ]
    # rationale: matter helper best-effort; degraded data is acceptable when alternate sources fill the gap
    except Exception as exc:
        logger.debug(
            "matter_view_conversations_load_failed",
            matter_id=matter.id, error=str(exc)[:200],
        )
        return []


async def _load_recent_artifacts(
    matter: MatterRow, db: AsyncSession, *, limit: int,
) -> list[RecentArtifact]:
    try:
        # Artifacts carry entity_type / entity_id today (legacy pair).
        # When ``matter_id`` lands on the artifact row, this becomes a
        # single-column join — but the read shape stays the same.
        stmt = (
            select(
                ArtifactRow.id,
                ArtifactRow.title,
                ArtifactRow.format,
                ArtifactRow.created_at,
            )
            .where(ArtifactRow.tenant_id == matter.tenant_id)
            .where(ArtifactRow.entity_type == matter.entity_type)
            .where(ArtifactRow.entity_id == matter.entity_id)
            .order_by(ArtifactRow.created_at.desc())
            .limit(limit)
        )
        rows = (await db.execute(stmt)).all()
        return [
            RecentArtifact(
                artifact_id=r[0],
                title=r[1] or "(untitled)",
                format=r[2] or "",
                created_at=r[3],
            )
            for r in rows
        ]
    # rationale: matter helper best-effort; degraded data is acceptable when alternate sources fill the gap
    except Exception as exc:
        logger.debug(
            "matter_view_artifacts_load_failed",
            matter_id=matter.id, error=str(exc)[:200],
        )
        return []


async def _load_recent_vault_files(
    matter: MatterRow, db: AsyncSession, *, limit: int,
) -> list[RecentVaultFile]:
    try:
        stmt = (
            select(
                VaultFileRow.id,
                VaultFileRow.filename,
                VaultFileRow.document_type,
                VaultFileRow.size_bytes,
                VaultFileRow.created_at,
            )
            .where(VaultFileRow.tenant_id == matter.tenant_id)
            .where(VaultFileRow.entity_type == matter.entity_type)
            .where(VaultFileRow.entity_id == matter.entity_id)
            .order_by(VaultFileRow.created_at.desc())
            .limit(limit)
        )
        rows = (await db.execute(stmt)).all()
        return [
            RecentVaultFile(
                file_id=r[0],
                filename=r[1] or "(unnamed)",
                document_type=r[2],
                size_bytes=int(r[3] or 0),
                created_at=r[4],
            )
            for r in rows
        ]
    # rationale: matter helper best-effort; degraded data is acceptable when alternate sources fill the gap
    except Exception as exc:
        logger.debug(
            "matter_view_vault_files_load_failed",
            matter_id=matter.id, error=str(exc)[:200],
        )
        return []


async def _load_top_memories(
    matter: MatterRow, db: AsyncSession, *, limit: int,
) -> list[dict[str, Any]]:
    """Top memories scoped to this matter's entity. Sorted by recency
    today; once a relevance score lands, this can re-rank."""
    try:
        stmt = (
            select(MemoryRow)
            .where(MemoryRow.tenant_id == matter.tenant_id)
            .where(MemoryRow.entity_type == matter.entity_type)
            .where(MemoryRow.entity_id == matter.entity_id)
            .order_by(MemoryRow.created_at.desc())
            .limit(limit)
        )
        rows = (await db.execute(stmt)).scalars().all()
        return [
            {
                "memory_id": m.id,
                "memory_type": m.memory_type,
                "content": m.content,
                "created_at": m.created_at,
                "scope": m.scope,
            }
            for m in rows
        ]
    # rationale: matter helper best-effort; degraded data is acceptable when alternate sources fill the gap
    except Exception as exc:
        logger.debug(
            "matter_view_memories_load_failed",
            matter_id=matter.id, error=str(exc)[:200],
        )
        return []


_INDUSTRY_NOUN: dict[str, str] = {
    # Plain English the practitioner uses in their daily work, not a
    # technical term. Legal-tech convention is "matter"; everything else
    # picks the conventional vertical noun. The table stays `matters`
    # because that's our canonical schema name for the unit of dynamic
    # work — but what the agent SEES in its system-prompt block (and
    # what the FE shows the user in the matter dashboard) reflects the
    # vertical's language.
    "legal": "MATTER",
    "finance": "DEAL",
    "insurance": "ENGAGEMENT",
    "commercial_real_estate": "PROPERTY",
    "residential_real_estate": "PROPERTY",
    "consulting": "ENGAGEMENT",
    "marketing": "PROJECT",
    "business": "PROJECT",
}


def _engagement_noun_for(matter: MatterRow) -> str:
    """Return the user-facing noun for this matter, derived from
    workspace context first (when the matter has a workspace tied to a
    vertical) and the entity_type as fallback. The default is MATTER —
    safe for legal-tech and acceptable as a generic fallback."""
    # Caller can override by setting matter.entity_type = 'deal' /
    # 'property' / etc. directly; we honour that first.
    et = (matter.entity_type or "").lower()
    if et == "deal":
        return "DEAL"
    if et == "property":
        return "PROPERTY"
    if et == "engagement":
        return "ENGAGEMENT"
    if et == "project":
        return "PROJECT"
    if et == "client":
        return "CLIENT"
    return "MATTER"


# Tier-1 fix — overall byte cap on the matter state block.
# Per-section caps already exist (top 8 open items, top 5 blockers, top
# 5 deadlines, top 6 memories, top 5 artifacts). On a busy matter those
# combine into 30+ items + summary + next move + decisions, which can
# blow past 3-4K tokens. This cap is the safety net: if the rendered
# block exceeds the threshold, the renderer drops the lowest-value
# sections in order (memories → recent artifacts → decisions tail →
# truncate open-item descriptions). Truncation never silently drops
# blockers or upcoming deadlines — those are the highest-signal lines.
_MATTER_STATE_BLOCK_BYTE_CAP = 2400


def render_matter_state_block(view: MatterView) -> str:
    """Render the ``## <NOUN> STATE`` system-prompt block from a view.

    The noun is industry-adaptive — `MATTER` for legal, `DEAL` for
    finance, `PROPERTY` for real estate, etc. — so the agent's
    operating context reads the way the user's industry actually talks
    about its engagements. The matter row is still the SSoT for
    engagement identity regardless of which noun renders here.

    Returns an empty string when there's no useful state — keeps the
    prompt budget tight. When the rendered block exceeds
    :data:`_MATTER_STATE_BLOCK_BYTE_CAP`, the renderer drops the
    lowest-value sections progressively (memories first, then artifact
    list, then oldest decisions) before returning the trimmed block.
    Blockers and upcoming deadlines are never dropped or truncated —
    they're the load-bearing context.
    """
    matter = view.matter
    workplan = view.workplan
    noun = _engagement_noun_for(matter)

    has_workplan = workplan is not None and (
        workplan.summary
        or workplan.next_planned_move
        or workplan.open_items
        or workplan.blockers
        or workplan.decisions
        or workplan.upcoming_deadlines
    )
    has_history = bool(
        view.recent_conversations
        or view.recent_artifacts
        or view.delegated_work_in_flight
    )
    if not has_workplan and not has_history:
        return ""

    # Sections are rendered into named buckets so the byte-cap logic at
    # the bottom can drop the lowest-value sections cleanly without
    # re-running the renderer.
    header_lines: list[str] = [
        f"\n## {noun} STATE — {matter.name} ({matter.entity_type}: {matter.entity_id})",
    ]

    status_line = (
        f"Status: {matter.status}. "
        f"Workplan revision {workplan.revision if workplan else 0}."
    )
    if matter.last_user_touch_at:
        status_line += (
            f" Last user touch {matter.last_user_touch_at.date().isoformat()}."
        )
    header_lines.append(status_line)

    if workplan and workplan.summary:
        header_lines.append(f"\n{workplan.summary.strip()}")

    if workplan and workplan.next_planned_move:
        header_lines.append(f"\nNext planned move: {workplan.next_planned_move.strip()}")

    open_items_lines: list[str] = []
    blockers_lines: list[str] = []
    decisions_lines: list[str] = []
    deadlines_lines: list[str] = []
    delegated_lines: list[str] = []
    artifacts_lines: list[str] = []
    memories_lines: list[str] = []

    if workplan and workplan.open_items:
        open_items_lines.append(f"\nOpen items ({len(workplan.open_items)}):")
        for item in workplan.open_items[:8]:
            if not isinstance(item, dict):
                continue
            desc = (item.get("description") or "").strip()[:140]
            status = item.get("status") or "open"
            blocker_id = item.get("blocker_id")
            deadline = item.get("deadline")
            extras = []
            if status and status != "open":
                extras.append(status)
            if blocker_id:
                extras.append(f"blocked: {blocker_id}")
            if deadline:
                extras.append(f"deadline {deadline}")
            extras_text = f" [{'; '.join(extras)}]" if extras else ""
            open_items_lines.append(f"  - {desc}{extras_text}")

    if workplan and workplan.blockers:
        blockers_lines.append(f"\nBlockers ({len(workplan.blockers)}):")
        for b in workplan.blockers[:5]:
            if not isinstance(b, dict):
                continue
            desc = (b.get("description") or "").strip()[:140]
            since = b.get("since") or ""
            source = b.get("source") or ""
            extras = " ".join(x for x in [since, source] if x)
            blockers_lines.append(f"  - {desc}" + (f"  ({extras})" if extras else ""))

    if workplan and workplan.decisions:
        recent = workplan.decisions[-5:]
        decisions_lines.append(f"\nRecent decisions ({len(recent)}):")
        for d in recent:
            if not isinstance(d, dict):
                continue
            decision_text = (d.get("decision") or "").strip()[:160]
            rationale = (d.get("rationale") or "").strip()[:160]
            made_at = d.get("made_at") or ""
            head = f"  - {made_at}: " if made_at else "  - "
            decisions_lines.append(head + decision_text)
            if rationale:
                decisions_lines.append(f"      rationale: {rationale}")

    if workplan and workplan.upcoming_deadlines:
        deadlines_lines.append("\nUpcoming deadlines:")
        for dl in workplan.upcoming_deadlines[:5]:
            if not isinstance(dl, dict):
                continue
            what = (dl.get("what") or "").strip()[:120]
            when = dl.get("when_utc") or ""
            deadlines_lines.append(f"  - {what} ({when})")

    if view.delegated_work_in_flight:
        delegated_lines.append("\nDelegated work in flight:")
        for d in view.delegated_work_in_flight[:5]:
            to_agent = d.get("to_agent_id") or "(unknown)"
            sub_q = (d.get("sub_question") or "").strip()[:120]
            started = d.get("started_at") or ""
            delegated_lines.append(f"  - {to_agent}: {sub_q} (started {started})")

    if view.recent_artifacts:
        artifacts_lines.append(
            f"\nRecent artifacts on this matter ({len(view.recent_artifacts)}):"
        )
        for art in view.recent_artifacts[:5]:
            artifacts_lines.append(
                f"  - {art.title} ({art.format})"
                f" — [FIRM:{art.artifact_id}:{matter.entity_id}]"
            )

    # Phase H.6 — render memories scoped to this matter as a distinct
    # section. The view already loads top_memories via _load_top_memories;
    # surfacing them in the prompt makes "things you've told me / corrected
    # me on / decided about this matter" visible to the agent at every
    # turn. Limit to 6 to keep the budget tight.
    if view.top_memories:
        memory_block = _format_memory_lines(view.top_memories[:6])
        if memory_block:
            memories_lines.append(
                "\nWhat I've learned about this matter "
                f"({len(memory_block)}):"
            )
            memories_lines.extend(memory_block)

    footer = (
        f"\nThe {noun.lower()} record is the canonical source of truth for "
        f"this engagement. Read this state before answering; update the "
        f"workplan as you make decisions, close items, or add blockers."
    )

    # Tier-1 fix — assemble with byte-cap awareness. Sections drop in
    # priority order: memories first (least essential), then artifacts,
    # then decisions tail (oldest first, keep newest two at minimum),
    # then delegated-work list. Open items, blockers, and upcoming
    # deadlines are never dropped — they're the load-bearing context.
    return _assemble_with_cap(
        header=header_lines,
        open_items=open_items_lines,
        blockers=blockers_lines,
        deadlines=deadlines_lines,
        delegated=delegated_lines,
        decisions=decisions_lines,
        artifacts=artifacts_lines,
        memories=memories_lines,
        footer=footer,
    )


def _assemble_with_cap(
    *,
    header: list[str],
    open_items: list[str],
    blockers: list[str],
    deadlines: list[str],
    delegated: list[str],
    decisions: list[str],
    artifacts: list[str],
    memories: list[str],
    footer: str,
) -> str:
    """Compose the matter state block, dropping low-priority sections
    when the byte cap would otherwise be exceeded.

    Drop order (lowest-value first):
      1. Memories (matter view already injects them; redundancy with
         memory_context block in the prompt assembly)
      2. Recent artifacts list (artifact metadata; agent can look up)
      3. Decisions older than the most-recent two (history is in audit)
      4. Delegated-work list (in-flight; can be re-checked)
    """
    sections_in_priority = [
        ("memories", memories),
        ("artifacts", artifacts),
        ("delegated", delegated),
        ("decisions", decisions),
    ]
    must_keep = [header, open_items, blockers, deadlines]

    def _build(opts: dict[str, list[str]]) -> str:
        parts: list[str] = []
        parts.extend(header)
        parts.extend(open_items)
        parts.extend(blockers)
        parts.extend(deadlines)
        # Renders dropped sections as empty.
        parts.extend(opts.get("delegated", []))
        parts.extend(opts.get("decisions", []))
        parts.extend(opts.get("artifacts", []))
        parts.extend(opts.get("memories", []))
        parts.append(footer)
        return "\n".join(parts)

    opts = {
        "memories": memories,
        "artifacts": artifacts,
        "delegated": delegated,
        "decisions": decisions,
    }
    rendered = _build(opts)
    if len(rendered) <= _MATTER_STATE_BLOCK_BYTE_CAP:
        return rendered

    # Drop sections in order until we're under the cap.
    for name, _section in sections_in_priority:
        if name == "decisions":
            # Keep the most-recent two decisions even when trimming.
            if len(decisions) > 3:
                opts["decisions"] = decisions[:1] + decisions[-2:]
            else:
                opts["decisions"] = decisions
        else:
            opts[name] = []
        rendered = _build(opts)
        if len(rendered) <= _MATTER_STATE_BLOCK_BYTE_CAP:
            return rendered

    # Last-resort: even with everything dropped, if we're still over,
    # truncate open-item descriptions. Blockers + deadlines stay.
    if len(rendered) > _MATTER_STATE_BLOCK_BYTE_CAP and len(open_items) > 6:
        # Keep header line + first 5 items + truncation marker.
        opts_truncate = dict(opts)
        truncated = open_items[:6] + [
            f"  - … and {len(open_items) - 6} more open items "
            f"(state-block byte cap reached; ask for the full list)."
        ]
        # Replace open_items in the build by re-running with overridden lists.
        parts: list[str] = []
        parts.extend(header)
        parts.extend(truncated)
        parts.extend(blockers)
        parts.extend(deadlines)
        parts.extend(opts_truncate.get("delegated", []))
        parts.extend(opts_truncate.get("decisions", []))
        parts.extend(opts_truncate.get("artifacts", []))
        parts.extend(opts_truncate.get("memories", []))
        parts.append(footer)
        rendered = "\n".join(parts)

    return rendered


def _format_memory_lines(memories: list[dict[str, Any]]) -> list[str]:
    """Phase H.6 — format the matter-scoped memory rows for the
    `## What I've learned about this matter` section.

    Memories are tagged by ``memory_type``:
      * ``user_correction`` — high-priority; render with a bold prefix
        so the agent treats it as a binding correction.
      * ``decision``        — capture of a long-term decision; render
        with an arrow so the agent can spot it as a settled call.
      * ``preference``      — user preference; render with a chevron.
      * everything else     — neutral bullet.
    """
    out: list[str] = []
    for mem in memories:
        if not isinstance(mem, dict):
            continue
        content = (mem.get("content") or "").strip()
        if not content:
            continue
        mtype = (mem.get("memory_type") or "").strip().lower()
        snippet = content[:200]
        if mtype == "user_correction":
            out.append(f"  - **Correction:** {snippet}")
        elif mtype == "decision":
            out.append(f"  - Decision: {snippet}")
        elif mtype == "preference":
            out.append(f"  - Preference: {snippet}")
        else:
            out.append(f"  - {snippet}")
    return out


async def load_pending_surfaces(
    *,
    matter_id: str,
    tenant_id: str,
    db: AsyncSession,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Phase H Week 8 — pending proactive surfaces for this matter
    that the user hasn't acked yet. Returns up to ``limit`` rows, most
    recent first. Empty list when there are none.

    Used by the chat-pipeline drop-in: when a user opens a turn scoped
    to this matter, the pipeline calls this and renders a banner above
    the response listing what the agent has been doing async.
    """
    from cyrenza.models import AgentInitiativeDecisionRow
    stmt = (
        select(AgentInitiativeDecisionRow)
        .where(AgentInitiativeDecisionRow.tenant_id == tenant_id)
        .where(AgentInitiativeDecisionRow.matter_id == matter_id)
        .where(AgentInitiativeDecisionRow.decision == "surfaced_now")
        .where(AgentInitiativeDecisionRow.acked_at.is_(None))
        .order_by(AgentInitiativeDecisionRow.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "decision_id": r.id,
            "trigger_kind": r.trigger_kind,
            "message": r.proactive_message_text,
            "summary": r.work_done_summary,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


def render_pending_surfaces_block(
    surfaces: list[dict[str, Any]],
) -> str:
    """Render unacked proactive surfaces as a system-prompt block.

    The block goes above the ``## MATTER STATE`` block so the agent
    reads "while you were away, here's what I did" before reading the
    full state. Empty input → empty string."""
    if not surfaces:
        return ""

    lines = [
        "\n## WHILE YOU WERE AWAY",
        f"Since the user last touched this matter, "
        f"{len(surfaces)} async update(s) surfaced but have not been "
        f"acknowledged. Open the response with a brief acknowledgement "
        f"of these updates before answering the user's current prompt:",
    ]
    for s in surfaces[:5]:
        when = s.get("created_at", "")[:19]  # YYYY-MM-DDTHH:MM:SS
        msg = (s.get("message") or s.get("summary") or "").strip()
        if not msg:
            continue
        lines.append(f"  - [{when}] {msg[:300]}")
    return "\n".join(lines)


__all__ = [
    "MatterView",
    "RecentArtifact",
    "RecentConversation",
    "RecentVaultFile",
    "load_matter_view",
    "load_pending_surfaces",
    "render_matter_state_block",
    "render_pending_surfaces_block",
]
