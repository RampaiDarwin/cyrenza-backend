"""Event-triggered brief emission (Option A).

Replaces the legacy daily 06:00 UTC sweep (``run_global_daily_brief``)
with an event-driven path. Each material event in the system produces
ONE brief with a small item list, gated through the existing user
preferences (unsubscribe / enabled / snooze / materiality_floor),
plus two new gates: per-event severity vs the floor, and a
per-user 24h emission rate cap.

The four trigger kinds — pinned strings so dashboards + admin tools
can filter:

  * ``deadline_imminent``    — matter deadline within 48h (fired by
                                the deadline watcher; this module
                                receives the ``WatcherFiringRow`` and
                                emits the brief).
  * ``watcher_fired``        — any other watcher firing with
                                ``severity='high'``.
  * ``matter_unblocked``     — a blocker on an active matter was
                                resolved (workplan delta).
  * ``reviewer_blocking``    — the editorial reviewer flagged a
                                ``blocking`` issue on an artifact the
                                user authored.

Severity scale 1-10. Each trigger has a default; callers may override
per call. The user's ``materiality_floor`` (column on
``DailyBriefPreferencesRow``, range 1-10, default 2 from the daily
era) gates the emission. Under event-mode the natural setting is
~5; the FE slider already exposes 1-10 so users can recalibrate.

Idempotency contract: repeated calls with the same ``source_id``
within ``DEDUP_WINDOW_HOURS`` short-circuit to ``skipped="duplicate"``
without writing a new row. Callers do NOT need to dedupe themselves.

Rate cap: a user can receive at most ``MAX_BRIEFS_PER_USER_PER_24H``
event-briefs in any rolling 24h window. The eleventh event in the
same window is logged + dropped with ``skipped="rate_capped"``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import DailyBriefRow, UserRow
from cyrenza.scheduler.brief_composer import (
    BriefItem,
    ComposedBrief,
    _get_or_create_preferences,
    apply_suppression_on_delivery,
)
from cyrenza.scheduler.brief_delivery import deliver

logger = structlog.get_logger(__name__)


# Trigger-kind strings — STABLE. Dashboards filter on these; never
# rename without a migration of historical rows.
TRIGGER_DEADLINE_IMMINENT = "deadline_imminent"
TRIGGER_WATCHER_FIRED = "watcher_fired"
TRIGGER_MATTER_UNBLOCKED = "matter_unblocked"
TRIGGER_REVIEWER_BLOCKING = "reviewer_blocking"

# Default severity per trigger — 1 (trivial) to 10 (urgent). Callers
# may override per call; e.g. a watcher firing might pass severity
# from the firing row itself.
_DEFAULT_SEVERITY: dict[str, int] = {
    TRIGGER_DEADLINE_IMMINENT: 8,
    TRIGGER_WATCHER_FIRED: 7,
    TRIGGER_MATTER_UNBLOCKED: 4,
    TRIGGER_REVIEWER_BLOCKING: 7,
}

# Rolling 24h emission ceiling per user. Three independent throttles
# already exist (unsubscribe, snooze, materiality_floor); this is the
# fourth and protects against a runaway storm (e.g. 50 watcher
# firings in an hour) drowning the user.
MAX_BRIEFS_PER_USER_PER_24H = 5

# Dedup window — within this window, an event with the same
# ``item.source_id`` is NOT re-emitted.
DEDUP_WINDOW_HOURS = 24


@dataclass(frozen=True)
class EmitResult:
    """Outcome of an :func:`emit_brief_event` call.

    Always non-null so callers can branch on outcome without a
    None-check + secondary status read. ``skipped_reason`` is one of:

      * ``unsubscribed`` — user opted out hard
      * ``disabled``     — user toggled briefs off
      * ``snoozed``      — auto-snooze or explicit snooze active
      * ``below_floor``  — severity < user's materiality_floor
      * ``duplicate``    — same source_id seen in the dedup window
      * ``rate_capped``  — user already received MAX briefs in 24h
      * ``None``         — when ``delivered`` is True
    """

    delivered: bool
    skipped_reason: str | None
    brief_id: str | None


async def emit_brief_event(
    *,
    session: AsyncSession,
    tenant_id: str,
    user_id: str,
    workspace_id: str | None,
    trigger_kind: str,
    item: BriefItem,
    severity: int | None = None,
    user_email: str | None = None,
) -> EmitResult:
    """Emit a single event-triggered brief.

    Six gates, in order. The first that hits short-circuits with a
    typed reason; nothing rewrites or back-patches state.

    1. ``unsubscribed_at`` set                 → ``unsubscribed``
    2. ``enabled=False``                       → ``disabled``
    3. ``snoozed_until > now``                 → ``snoozed``
    4. ``severity < materiality_floor``        → ``below_floor``
    5. duplicate (source_id in last 24h)       → ``duplicate``
    6. user already got MAX briefs in 24h      → ``rate_capped``
    7. otherwise                                → delivered

    Best-effort delivery — the row is persisted even if the email or
    Slack channel fails so ops can retry without losing state.
    """
    sev = (
        severity if severity is not None
        else _DEFAULT_SEVERITY.get(trigger_kind, 5)
    )
    prefs = await _get_or_create_preferences(
        session, tenant_id=tenant_id, user_id=user_id,
    )
    if prefs.unsubscribed_at is not None:
        return EmitResult(False, "unsubscribed", None)
    if not prefs.enabled:
        return EmitResult(False, "disabled", None)

    now = datetime.now(UTC)
    snoozed = prefs.snoozed_until
    if snoozed is not None:
        # SQLite drops tzinfo on round-trip; coerce so unit tests on
        # SQLite don't trip on a naive/aware mismatch PG would never hit.
        if snoozed.tzinfo is None:
            snoozed = snoozed.replace(tzinfo=UTC)
        if snoozed > now:
            return EmitResult(False, "snoozed", None)

    floor = max(1, int(prefs.materiality_floor or 1))
    if sev < floor:
        return EmitResult(False, "below_floor", None)

    # Pull recent briefs once — used for both duplicate detection and
    # the rate ceiling. Single round-trip.
    cutoff = now - timedelta(hours=DEDUP_WINDOW_HOURS)
    recent_stmt = (
        select(DailyBriefRow)
        .where(
            DailyBriefRow.tenant_id == tenant_id,
            DailyBriefRow.user_id == user_id,
            DailyBriefRow.generated_at >= cutoff,
        )
    )
    recent_rows = (await session.execute(recent_stmt)).scalars().all()

    # Dedup: same source_id within window → skip silently. Items list
    # is small (<=5) and recent_rows is capped by the rate ceiling at
    # 5, so the loop is at most 25 dict checks.
    for row in recent_rows:
        for it in (row.items or []):
            if isinstance(it, dict) and it.get("source_id") == item.source_id:
                return EmitResult(False, "duplicate", row.id)

    # Rate cap.
    if len(recent_rows) >= MAX_BRIEFS_PER_USER_PER_24H:
        logger.info(
            "brief_event_rate_capped",
            tenant_id=tenant_id, user_id=user_id,
            trigger_kind=trigger_kind,
            recent_count=len(recent_rows),
        )
        return EmitResult(False, "rate_capped", None)

    # Resolve email if not provided. Done lazily so emit calls in a
    # hot path (e.g. matter unblock during a stream) don't pay the
    # join when the user is already known.
    if user_email is None:
        user_email = (
            await session.execute(
                select(UserRow.email).where(UserRow.id == user_id)
            )
        ).scalar_one_or_none()

    composed = ComposedBrief(
        user_id=user_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        items=[item],
        headline=_event_headline(trigger_kind, item),
    )

    row = DailyBriefRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=user_id,
        workspace_id=workspace_id,
        headline=composed.headline,
        items=[
            {
                "kind": item.kind,
                "title": item.title,
                "summary": item.summary,
                "source_id": item.source_id,
                "delta": item.delta,
                "citation": item.citation,
                # ``trigger_kind`` + ``severity`` ride on extra so the
                # FE can render a per-event icon + filter the inbox by
                # kind without the schema changing.
                "extra": {
                    **(item.extra or {}),
                    "trigger_kind": trigger_kind,
                    "severity": sev,
                },
            }
        ],
        delivery_status={},
        generated_at=now,
    )
    session.add(row)
    await session.flush()

    channels = list(prefs.channels or ["email"])
    try:
        status_map = await deliver(
            composed, channels=channels, to_email=user_email, db=session,
        )
        row.delivery_status = status_map
    # rationale: brief delivery best-effort; persist with what we have so ops can retry
    except Exception as e:
        logger.warning(
            "brief_event_delivery_failed",
            tenant_id=tenant_id, user_id=user_id,
            trigger_kind=trigger_kind, error=str(e)[:200],
        )
        row.delivery_status = {"error": "dispatch_exception"}

    await apply_suppression_on_delivery(
        session,
        tenant_id=tenant_id, user_id=user_id, brief_was_delivered=True,
    )

    logger.info(
        "brief_event_emitted",
        tenant_id=tenant_id, user_id=user_id,
        trigger_kind=trigger_kind, severity=sev, brief_id=row.id,
    )
    return EmitResult(True, None, row.id)


def _event_headline(trigger_kind: str, item: BriefItem) -> str:
    """One-line headline derived from trigger kind + item title.

    Deterministic (no LLM call) — the title carries the substance and
    the prefix carries the kind. Matches the legacy composer's
    ``_compose_headline`` style so the FE renders both consistently.
    """
    title = (item.title or "").strip()[:160]
    if trigger_kind == TRIGGER_DEADLINE_IMMINENT:
        return f"Deadline approaching — {title}" if title else "Deadline approaching"
    if trigger_kind == TRIGGER_WATCHER_FIRED:
        return f"Watcher fired — {title}" if title else "Watcher fired"
    if trigger_kind == TRIGGER_MATTER_UNBLOCKED:
        return f"Matter unblocked — {title}" if title else "Matter unblocked"
    if trigger_kind == TRIGGER_REVIEWER_BLOCKING:
        return (
            f"Reviewer flagged a blocking issue — {title}"
            if title else "Reviewer flagged a blocking issue"
        )
    return title or "Cyrenza notice"


__all__ = [
    "EmitResult",
    "MAX_BRIEFS_PER_USER_PER_24H",
    "DEDUP_WINDOW_HOURS",
    "TRIGGER_DEADLINE_IMMINENT",
    "TRIGGER_WATCHER_FIRED",
    "TRIGGER_MATTER_UNBLOCKED",
    "TRIGGER_REVIEWER_BLOCKING",
    "emit_brief_event",
]
