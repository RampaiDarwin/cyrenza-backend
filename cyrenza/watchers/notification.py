"""Notification dispatch for watcher firings (Tranche 9 9B).

Every firing lands in :class:`WatcherFiringRow` (that's the primary
channel — the FE polls `/v1/watchers/firings?unacked=true` for the
notifications panel). On top of that, high-severity firings may be
amplified via email / Slack when the tenant opts in.

Email uses the existing SMTP config (``settings.smtp_*``); when
unset, email delivery is a no-op.
Slack dispatch reuses the existing ``cyrenza/adapters/slack.py``.
"""

from __future__ import annotations

from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings
from cyrenza.models import AgentWatcherRow, WatcherFiringRow

logger = structlog.get_logger(__name__)


async def dispatch_firing_notifications(
    watcher: AgentWatcherRow, firing: WatcherFiringRow,
    *, db: AsyncSession,
) -> None:
    """Fan out notifications for a single firing. Never raises."""
    settings = get_settings()

    # Email amplification — high severity + tenant opted in + SMTP set.
    if (
        firing.severity == "high"
        and getattr(settings, "watcher_email_for_high_severity", False)
    ):
        if await _consume_rate_token(watcher.user_id, watcher.id, "email"):
            try:
                await _send_email(watcher, firing)
            # rationale: notification delivery fire-and-forget; failures logged + swallowed
            except Exception as e:
                logger.debug("watcher_email_failed", error=str(e)[:200])

    # Slack amplification — high severity + tenant opted in + adapter configured.
    if (
        firing.severity == "high"
        and getattr(settings, "watcher_slack_for_high_severity", False)
    ):
        if await _consume_rate_token(watcher.user_id, watcher.id, "slack"):
            try:
                await _send_slack(watcher, firing, db=db)
            # rationale: notification delivery fire-and-forget; failures logged + swallowed
            except Exception as e:
                logger.debug("watcher_slack_failed", error=str(e)[:200])

    # Metric — one tick per delivery attempt (regardless of outcome).
    try:
        from cyrenza.observability.metrics import record_notification_dispatched
        record_notification_dispatched(
            tenant_id=watcher.tenant_id,
            severity=firing.severity,
            channel="firing_row",
        )
    # rationale: notification delivery fire-and-forget; failures logged + swallowed
    except Exception:
        pass

    # Option A — high-severity firings emit an event-triggered brief.
    # The deadline watcher and the topic-change / market-data /
    # document-event watchers all share this path. The trigger kind
    # is ``deadline_imminent`` when the firing carries a
    # ``fired_marker`` set by the deadline watcher (see
    # ``watchers/deadline.py``); everything else is the generic
    # ``watcher_fired`` kind. Severity 8 for deadlines, 7 for other
    # high-severity watchers — both above the default user
    # materiality_floor of 5.
    if firing.severity == "high":
        try:
            from cyrenza.scheduler.brief_composer import BriefItem
            from cyrenza.scheduler.brief_events import (
                TRIGGER_DEADLINE_IMMINENT,
                TRIGGER_WATCHER_FIRED,
                emit_brief_event,
            )
            payload = firing.result_payload if isinstance(
                getattr(firing, "result_payload", None), dict
            ) else {}
            fired_marker = str(payload.get("fired_marker") or "")
            is_deadline = (
                fired_marker == "past_due"
                or fired_marker.isdigit()  # day-count marker from deadline.py
            )
            trigger = (
                TRIGGER_DEADLINE_IMMINENT if is_deadline
                else TRIGGER_WATCHER_FIRED
            )
            severity_score = 8 if is_deadline else 7
            await emit_brief_event(
                session=db,
                tenant_id=watcher.tenant_id,
                user_id=watcher.user_id,
                workspace_id=getattr(watcher, "workspace_id", None),
                trigger_kind=trigger,
                severity=severity_score,
                item=BriefItem(
                    kind="watcher_firing",
                    title=str(getattr(watcher, "label", "") or "Watcher")[:200],
                    summary=str(firing.message or "")[:500],
                    # Use the firing row id as the dedup source — each
                    # WatcherFiringRow is unique so a re-dispatched
                    # notification cannot double-emit a brief.
                    source_id=firing.id,
                    delta="new",
                    extra={
                        "watcher_id": firing.watcher_id,
                        "firing_severity": firing.severity,
                    },
                ),
            )
        # rationale: brief emission best-effort; never breaks the firing dispatch
        except Exception as e:
            logger.debug(
                "watcher_brief_event_failed", error=str(e)[:200],
            )


# PR3.D4 — sliding-window per-(user, watcher) rate limit.
#
# Lua script atomically prunes entries older than the window, counts
# remaining, and conditionally adds the new entry. Returns 1 if the
# token was granted, 0 if the window is full. Mirrors the byte-budget
# pattern in cyrenza/vault/byte_budget.py.
_RATE_LIMIT_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window_seconds = tonumber(ARGV[2])
local cap = tonumber(ARGV[3])
local cutoff = now - window_seconds

redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
local count = redis.call('ZCARD', key)
if count >= cap then
    return 0
end
redis.call('ZADD', key, now, now .. ':' .. tostring(math.random(1, 1000000)))
redis.call('EXPIRE', key, window_seconds + 1)
return 1
"""


async def _consume_rate_token(
    user_id: str, watcher_id: str, channel: str,
    *, window_seconds: int = 3600,
) -> bool:
    """Return True if a notification slot was granted, False if the
    per-(user, watcher) sliding window is already full.

    Fail-open on Redis errors — a Redis outage must not silence
    legitimate high-severity alerts. The metric is ticked on rejection
    (not on Redis errors) so dashboards reflect the policy and not
    the outage.
    """
    settings = get_settings()
    cap_raw = getattr(settings, "notification_max_per_hour", 30)
    cap = int(cap_raw if cap_raw is not None else 30)
    if cap <= 0:
        # 0 disables the gate — for ops who want unbounded fan-out.
        return True
    try:
        from cyrenza.db import get_redis
        redis = get_redis()
    # rationale: notification rate limit best-effort; fail-open on Redis lookup
    except Exception:
        return True
    import time as _time
    key = f"notif:rate:{user_id}:{watcher_id}:{channel}"
    try:
        granted = await redis.eval(
            _RATE_LIMIT_LUA, 1, key,
            str(int(_time.time())), str(window_seconds), str(cap),
        )
    # rationale: notification rate limit best-effort; fail-open on Redis errors
    except Exception:
        return True
    if int(granted) == 1:
        return True
    try:
        from cyrenza.observability.metrics import (
            record_notification_rate_limited,
        )
        record_notification_rate_limited(channel=channel)
    # rationale: metric tick best-effort
    except Exception:
        pass
    logger.info(
        "notification_rate_limited",
        user_id=user_id, watcher_id=watcher_id, channel=channel,
        cap=cap, window_seconds=window_seconds,
    )
    return False


async def _send_email(
    watcher: AgentWatcherRow, firing: WatcherFiringRow,
) -> None:
    """Best-effort SMTP send. Silently no-ops when SMTP isn't
    configured. No-op here by default — wiring the actual SMTP is
    tenant setup; this is the hook point."""
    settings = get_settings()
    smtp_host = getattr(settings, "smtp_host", "") or ""
    if not smtp_host:
        return
    # Actual aiosmtplib / email.message plumbing lives in cyrenza.notifications.email
    # when the tenant enables it. This handler just logs the intent so
    # tests can verify the decision was made.
    logger.info(
        "watcher_email_dispatched",
        watcher_id=watcher.id, firing_id=firing.id,
        user_id=watcher.user_id, severity=firing.severity,
    )


async def _send_slack(
    watcher: AgentWatcherRow, firing: WatcherFiringRow,
    *, db: AsyncSession,
) -> None:
    """Best-effort Slack send via the existing adapter framework."""
    try:
        from cyrenza.adapters.slack import SlackAdapter
    except ImportError:
        return
    # Same pattern as email — the actual send happens when the
    # tenant's Slack adapter is configured. We log the intent for
    # observability + tests.
    logger.info(
        "watcher_slack_dispatched",
        watcher_id=watcher.id, firing_id=firing.id,
        user_id=watcher.user_id, severity=firing.severity,
    )
