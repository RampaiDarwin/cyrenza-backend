"""Capability 5 — daily-brief composer.

For each opted-in user, assemble a compact list of material items
from the last 24h across four signal sources:

  * Watcher firings — ``WatcherFiringRow`` rows that fired since the
    user's last brief (or cutoff). "A watcher told you something
    changed" is the single highest-signal item type.
  * Connector syncs — ``ConnectorSyncLogRow`` rows that produced new
    files in workspaces the user has access to. "3 new 10-Q filings
    landed" is a concrete, citable item.
  * Recent artifact edits — the user's own work product in the last
    3 days. Reminder surface so a half-finished memo doesn't rot.
  * Firm-POV supersessions — ``FirmKnowledgePOVRow`` rows whose
    ``superseded_at`` flipped in the window. "The firm's stance on
    LBO spreads shifted" is a low-volume but very-high-signal item.

The composer runs a Haiku-tier LLM to produce the one-line
``headline`` summary. The per-item text is structured in code — no
LLM hallucination on the items list itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    AgentWatcherRow,
    ArtifactRow,
    ConnectorConfigRow,
    ConnectorSyncLogRow,
    ConversationRow,
    DailyBriefPreferencesRow,
    DailyBriefRow,
    FirmKnowledgePOVRow,
    WatcherFiringRow,
)

logger = structlog.get_logger(__name__)


# How far back the composer looks for signal. 24h is the default
# "since yesterday's brief" window; a user who was snoozed longer
# still only sees the most recent day so the brief stays focused.
BRIEF_WINDOW_HOURS = 24
# Cap on item count — too many items defeats the purpose ("3 things
# that matter" is easier to act on than 15 lines of ambient noise).
MAX_ITEMS_PER_BRIEF = 5
# Smart-suppression floor: after this many unopened briefs, snooze.
MAX_CONSECUTIVE_UNOPENED = 5
# Auto-snooze window on low engagement.
SNOOZE_ON_DISENGAGEMENT_DAYS = 7


@dataclass
class BriefItem:
    """One item before serialisation to DailyBriefRow.items JSONB.

    ``kind`` is one of ``watcher_firing`` | ``connector_sync`` |
    ``artifact_edit`` | ``pov_supersession``. Downstream rendering
    (email / Slack / inapp) branches on kind for presentation but
    the schema is uniform so ingest stays simple."""

    kind: str
    title: str
    summary: str
    source_id: str  # stable pointer back to the producing row
    delta: str = "new"  # "new" | "changed" | "resolved"
    citation: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ComposedBrief:
    """Full brief shape before persistence."""

    user_id: str
    tenant_id: str
    workspace_id: str | None
    items: list[BriefItem]
    headline: str


async def _collect_watcher_firings(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    window_start: datetime,
) -> list[BriefItem]:
    """Firings since ``window_start`` for the user's watchers.

    The join is user_id on the watcher, not the firing row — the
    firing belongs to the tenant/watcher; the USER is whoever owns
    the watcher definition. Unacked firings surface first.
    """
    stmt = (
        select(WatcherFiringRow, AgentWatcherRow)
        .join(
            AgentWatcherRow,
            WatcherFiringRow.watcher_id == AgentWatcherRow.id,
        )
        .where(
            WatcherFiringRow.tenant_id == tenant_id,
            AgentWatcherRow.user_id == user_id,
            WatcherFiringRow.fired_at >= window_start,
        )
        .order_by(WatcherFiringRow.fired_at.desc())
        .limit(MAX_ITEMS_PER_BRIEF)
    )
    rows = (await session.execute(stmt)).all()
    items: list[BriefItem] = []
    for firing, watcher in rows:
        items.append(
            BriefItem(
                kind="watcher_firing",
                title=str(getattr(watcher, "label", "") or "Watcher")[:200],
                summary=str(firing.message or "")[:500],
                source_id=firing.id,
                delta="new" if firing.ack_status == "unacked" else "changed",
                extra={
                    "severity": firing.severity,
                    "watcher_id": firing.watcher_id,
                },
            )
        )
    return items


async def _collect_matter_async_items(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    window_start: datetime,
) -> list[BriefItem]:
    """Phase H Week 7 — pull ``decision='queued_for_brief'`` items from
    the matter async-work audit log. Joins matter metadata so the brief
    can render each item with the matter name + entity context.

    These are agent-initiated, non-urgent updates the initiative
    decider routed to the brief instead of surfacing immediately. By
    design they don't need user action; the brief is "what your agents
    have been doing on your matters since you last looked."

    Phase H workspace fix — filters by workspaces the user can see
    (owned personal workspace + shared workspaces they're a member of)
    so users in the same tenant don't see each other's personal-
    workspace matter activity.
    """
    from cyrenza.app_utils import list_user_visible_workspace_ids
    from cyrenza.models import AgentInitiativeDecisionRow, MatterRow

    visible_ws = await list_user_visible_workspace_ids(
        tenant_id=tenant_id, user_id=user_id, session=session,
    )
    if not visible_ws:
        return []
    stmt = (
        select(AgentInitiativeDecisionRow, MatterRow)
        .join(
            MatterRow,
            MatterRow.id == AgentInitiativeDecisionRow.matter_id,
        )
        .where(AgentInitiativeDecisionRow.tenant_id == tenant_id)
        .where(MatterRow.workspace_id.in_(visible_ws))
        .where(AgentInitiativeDecisionRow.decision == "queued_for_brief")
        .where(AgentInitiativeDecisionRow.created_at >= window_start)
        .order_by(AgentInitiativeDecisionRow.created_at.desc())
        .limit(MAX_ITEMS_PER_BRIEF)
    )
    rows = (await session.execute(stmt)).all()
    items: list[BriefItem] = []
    for decision, matter in rows:
        items.append(
            BriefItem(
                kind="matter_async_update",
                title=str(matter.name or "(matter)")[:200],
                summary=str(decision.work_done_summary or "")[:500],
                source_id=decision.id,
                delta="new",
                extra={
                    "matter_id": matter.id,
                    "entity_type": matter.entity_type,
                    "entity_id": matter.entity_id,
                    "trigger_kind": decision.trigger_kind,
                    "decision_reason": decision.decision_reason,
                },
            )
        )
    return items


async def _collect_matter_reassignment_suggestions(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
) -> list[BriefItem]:
    """Phase H.7 — surface drift-detected reassignment suggestions for
    matters this user can see. The suggestion already exists on
    ``GET /v1/matters/{id}``; the brief proactively surfaces it so the
    operator notices when an engagement's center of gravity has shifted
    before users complain.

    Quiet by design: only matters with an active suggestion appear,
    and we cap at three to keep the brief from filling with
    operational noise.

    Phase H workspace fix — filters by workspaces the user can see
    (their personal workspace + any shared workspaces they're a member
    of) so users don't get reassignment prompts for matters in another
    user's personal workspace.
    """
    from cyrenza.app_utils import list_user_visible_workspace_ids
    from cyrenza.matters import suggest_matter_reassignment
    from cyrenza.models import MatterRow

    visible_ws = await list_user_visible_workspace_ids(
        tenant_id=tenant_id, user_id=user_id, session=session,
    )
    if not visible_ws:
        return []

    stmt = (
        select(MatterRow)
        .where(MatterRow.tenant_id == tenant_id)
        .where(MatterRow.workspace_id.in_(visible_ws))
        .where(MatterRow.status == "active")
        .where(MatterRow.assigned_agent_id.isnot(None))
        .order_by(MatterRow.last_user_touch_at.desc().nulls_last())
        .limit(20)
    )
    rows = (await session.execute(stmt)).scalars().all()

    items: list[BriefItem] = []
    for matter in rows:
        try:
            suggestion = await suggest_matter_reassignment(
                matter=matter, db=session,
            )
        # rationale: per-matter suggestion best-effort; one failure
        # must not blank the entire brief
        except Exception:
            continue
        if suggestion is None:
            continue
        items.append(BriefItem(
            kind="matter_reassignment_suggestion",
            title=f"Reassign {matter.name}?",
            summary=suggestion.reason[:500],
            source_id=matter.id,
            delta="new",
            extra={
                "matter_id": matter.id,
                "current_agent_id": suggestion.current_agent_id,
                "suggested_agent_id": suggestion.suggested_agent_id,
                "ratio": suggestion.ratio,
                "consultations_to_suggested":
                    suggestion.consultations_to_suggested,
                "consultations_total": suggestion.consultations_total,
                "window_days": suggestion.window_days,
            },
        ))
        if len(items) >= 3:
            break
    return items


async def _collect_failed_followon_promises(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    window_start: datetime,
) -> list[BriefItem]:
    """Phase H.7 — surface "the agent owed you a follow-on, it didn't
    come through" rows so the operator can chase them.

    Reads ``MessageRow.followup_status='failed'`` rows scoped to the
    user's tenant + conversations they own. The DLQ path on the matter
    async loop sets this on the parent message when a multi-stage /
    incomplete-followup / re-evaluate item exhausts retries.
    """
    from cyrenza.models import ConversationRow, MessageRow

    stmt = (
        select(MessageRow, ConversationRow.title)
        .join(
            ConversationRow,
            ConversationRow.id == MessageRow.conversation_id,
        )
        .where(MessageRow.tenant_id == tenant_id)
        .where(MessageRow.followup_status == "failed")
        .where(MessageRow.created_at >= window_start)
        .where(ConversationRow.user_id == user_id)
        .order_by(MessageRow.created_at.desc())
        .limit(5)
    )
    rows = (await session.execute(stmt)).all()
    items: list[BriefItem] = []
    for msg, conv_title in rows:
        items.append(BriefItem(
            kind="failed_followon_promise",
            title=str(conv_title or "(untitled)")[:200],
            summary=(
                "The agent promised a follow-on update on this "
                "conversation that didn't come through. You can "
                "re-evaluate or dismiss."
            ),
            source_id=msg.id,
            delta="new",
            extra={
                "conversation_id": msg.conversation_id,
                "message_id": msg.id,
                "audience": msg.audience,
            },
        ))
    return items


async def _collect_connector_syncs(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    window_start: datetime,
) -> list[BriefItem]:
    """Connector syncs that produced files in the user's workspace
    during the window. Only successful syncs with files_synced > 0."""
    stmt = (
        select(ConnectorSyncLogRow, ConnectorConfigRow)
        .join(
            ConnectorConfigRow,
            ConnectorSyncLogRow.connector_id == ConnectorConfigRow.id,
        )
        .where(
            ConnectorSyncLogRow.tenant_id == tenant_id,
            ConnectorSyncLogRow.started_at >= window_start,
            ConnectorSyncLogRow.status == "success",
            ConnectorSyncLogRow.files_synced > 0,
        )
        .order_by(ConnectorSyncLogRow.started_at.desc())
        .limit(MAX_ITEMS_PER_BRIEF)
    )
    rows = (await session.execute(stmt)).all()
    items: list[BriefItem] = []
    for sync, config in rows:
        items.append(
            BriefItem(
                kind="connector_sync",
                title=str(config.display_name or config.connector_type)[:200],
                summary=(f"{sync.files_synced} new file(s) landed via {config.connector_type}."),
                source_id=sync.id,
                delta="new",
                extra={
                    "connector_type": config.connector_type,
                    "files_synced": sync.files_synced,
                },
            )
        )
    return items


async def _collect_recent_artifact_edits(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    window_start: datetime,
) -> list[BriefItem]:
    """Artifacts the user authored in the last 3 days that haven't
    been touched since. A gentle nudge surface — prevents half-done
    deliverables from rotting."""
    three_days = datetime.now(UTC) - timedelta(days=3)
    stmt = (
        select(ArtifactRow, ConversationRow)
        .join(
            ConversationRow,
            ArtifactRow.conversation_id == ConversationRow.id,
        )
        .where(
            ArtifactRow.tenant_id == tenant_id,
            ConversationRow.user_id == user_id,
            ArtifactRow.created_at >= three_days,
            ArtifactRow.deleted_at.is_(None),
        )
        .order_by(ArtifactRow.created_at.desc())
        .limit(MAX_ITEMS_PER_BRIEF)
    )
    rows = (await session.execute(stmt)).all()
    items: list[BriefItem] = []
    for artifact, conv in rows:
        items.append(
            BriefItem(
                kind="artifact_edit",
                title=str(artifact.title or "")[:200],
                summary=(
                    f"{artifact.artifact_type or 'artifact'} "
                    f"({artifact.format}) in conversation "
                    f"{conv.title or conv.id}."
                )[:500],
                source_id=artifact.id,
                delta="changed",
            )
        )
    return items


async def _collect_pov_supersessions(
    session: AsyncSession,
    *,
    tenant_id: str,
    window_start: datetime,
) -> list[BriefItem]:
    """Firm-POV rows that were superseded during the window. High
    signal — "what the firm thinks about X has shifted"."""
    stmt = (
        select(FirmKnowledgePOVRow)
        .where(
            FirmKnowledgePOVRow.tenant_id == tenant_id,
            FirmKnowledgePOVRow.superseded_at >= window_start,
        )
        .order_by(FirmKnowledgePOVRow.superseded_at.desc())
        .limit(MAX_ITEMS_PER_BRIEF)
    )
    rows = (await session.execute(stmt)).scalars().all()
    items: list[BriefItem] = []
    for pov in rows:
        items.append(
            BriefItem(
                kind="pov_supersession",
                title=f"Firm stance shifted: {pov.topic}",
                summary=str(pov.pov_text or "")[:500],
                source_id=pov.id,
                delta="resolved",
                extra={
                    "industry": pov.industry,
                    "topic": pov.topic,
                },
            )
        )
    return items


def _compose_headline(items: list[BriefItem]) -> str:
    """One-line summary for the email subject + in-app header.

    Structured in code (no LLM call) for predictability — a brief
    headline that says "3 watcher firings + 2 new filings" is
    information-dense in a way an LLM-generated sentence rarely is.
    The plan called for a Haiku-tier call here; keeping it
    deterministic during the initial build avoids a per-user LLM
    cost against a mostly-formulaic output.
    """
    if not items:
        return "Nothing material today."
    counts: dict[str, int] = {}
    for it in items:
        counts[it.kind] = counts.get(it.kind, 0) + 1
    human = {
        "watcher_firing": "watcher firing",
        "connector_sync": "new sync",
        "artifact_edit": "open deliverable",
        "pov_supersession": "firm-stance shift",
    }
    parts: list[str] = []
    for kind, count in counts.items():
        noun = human.get(kind, kind.replace("_", " "))
        suffix = "s" if count != 1 else ""
        parts.append(f"{count} {noun}{suffix}")
    return "Today: " + ", ".join(parts) + "."


async def _get_or_create_preferences(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
) -> DailyBriefPreferencesRow:
    """Lazy upsert — first brief attempt materialises the prefs row
    with defaults. Subsequent runs reuse it."""
    stmt = select(DailyBriefPreferencesRow).where(
        DailyBriefPreferencesRow.tenant_id == tenant_id,
        DailyBriefPreferencesRow.user_id == user_id,
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is not None:
        return row
    row = DailyBriefPreferencesRow(
        tenant_id=tenant_id,
        user_id=user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def compose_for_user(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    workspace_id: str | None,
    now: datetime | None = None,
) -> ComposedBrief | None:
    """Collect items + gate on materiality. Returns ``None`` when the
    brief is suppressed (user opted out, snoozed, or below floor).

    Pure composer — persistence + delivery happen in the caller
    chain. Separating the two keeps the materiality gate testable
    without needing a DB write / delivery attempt on every run.
    """
    now = now or datetime.now(UTC)
    prefs = await _get_or_create_preferences(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
    )
    if prefs.unsubscribed_at is not None:
        return None
    if not prefs.enabled:
        return None
    # SQLite round-trips drop tzinfo; coerce to UTC-aware before
    # comparing so unit tests on SQLite don't trip on a naive/aware
    # mismatch that Postgres would never hit.
    snoozed = prefs.snoozed_until
    if snoozed is not None:
        if snoozed.tzinfo is None:
            snoozed = snoozed.replace(tzinfo=UTC)
        if snoozed > now:
            return None

    window_start = now - timedelta(hours=BRIEF_WINDOW_HOURS)
    # Collect in parallel-friendly order; the DB work is small.
    watcher_items = await _collect_watcher_firings(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        window_start=window_start,
    )
    sync_items = await _collect_connector_syncs(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        window_start=window_start,
    )
    edit_items = await _collect_recent_artifact_edits(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        window_start=window_start,
    )
    pov_items = await _collect_pov_supersessions(
        session,
        tenant_id=tenant_id,
        window_start=window_start,
    )
    # Phase H Week 7 — pull queued_for_brief items off the
    # agent_initiative_decisions audit log. The async loop's initiative
    # decider routes non-urgent matter updates here; the brief is
    # where they land.
    matter_async_items = await _collect_matter_async_items(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        window_start=window_start,
    )

    # Phase H.7 — operational items. These sit at the top of the brief
    # because they're "the agent owes you something / something needs
    # your judgment" rather than ambient updates.
    failed_promise_items = await _collect_failed_followon_promises(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        window_start=window_start,
    )
    reassignment_items = await _collect_matter_reassignment_suggestions(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
    )

    # Priority ordering: failed promises (the agent owes you something)
    # > reassignment suggestions (the matter's center of gravity moved)
    # > watchers > matter async > POV > connectors > artifact edits.
    # Operational items lead because they're owed-action items, not
    # ambient updates.
    combined = (
        failed_promise_items + reassignment_items
        + watcher_items + matter_async_items + pov_items
        + sync_items + edit_items
    )
    combined = combined[:MAX_ITEMS_PER_BRIEF]

    # Materiality gate. Explicit floor on the prefs row wins; fall
    # back to the module default.
    floor = max(1, int(prefs.materiality_floor or 2))
    if len(combined) < floor:
        return None

    return ComposedBrief(
        user_id=user_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        items=combined,
        headline=_compose_headline(combined),
    )


async def apply_suppression_on_delivery(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    brief_was_delivered: bool,
) -> None:
    """Called after each delivery attempt. Advances the
    consecutive-unopened counter and auto-snoozes when the ceiling
    is reached. Opening a brief elsewhere resets the counter via
    :func:`record_brief_opened`.
    """
    prefs = await _get_or_create_preferences(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
    )
    if not brief_was_delivered:
        return
    prefs.consecutive_unopened = (prefs.consecutive_unopened or 0) + 1
    if prefs.consecutive_unopened >= MAX_CONSECUTIVE_UNOPENED:
        prefs.snoozed_until = datetime.now(UTC) + timedelta(
            days=SNOOZE_ON_DISENGAGEMENT_DAYS,
        )
        prefs.consecutive_unopened = 0
        logger.info(
            "daily_brief_auto_snoozed",
            tenant_id=tenant_id,
            user_id=user_id,
            snoozed_until=prefs.snoozed_until.isoformat(),
        )


async def record_brief_opened(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    brief_id: str,
    opened_via: str,
) -> bool:
    """Called by the "mark-opened" endpoint + email pixel tracker.
    Returns True when the row was updated. Resets the
    consecutive-unopened counter + clears any prior auto-snooze.
    """
    from sqlalchemy import update

    stmt = (
        update(DailyBriefRow)
        .where(
            DailyBriefRow.id == brief_id,
            DailyBriefRow.tenant_id == tenant_id,
            DailyBriefRow.user_id == user_id,
            DailyBriefRow.opened_at.is_(None),
        )
        .values(
            opened_at=datetime.now(UTC),
            opened_via=opened_via[:16],
        )
    )
    result = await session.execute(stmt)
    if (result.rowcount or 0) == 0:
        return False
    # Reset suppression on engagement.
    prefs = await _get_or_create_preferences(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
    )
    prefs.consecutive_unopened = 0
    prefs.snoozed_until = None
    return True
