"""Deadline watcher handler (Tranche 9 9B).

Fires at N days before ``config.target_date``. Each ``alert_days``
entry fires AT MOST ONCE (tracked via the watcher's
``last_state_hash``, which carries the last-alerted day).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog
from dateutil import parser as date_parser
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import AgentWatcherRow
from cyrenza.watchers.engine import FiringPayload

logger = structlog.get_logger(__name__)


async def check_deadline(
    watcher: AgentWatcherRow, *, db: AsyncSession,
) -> list[FiringPayload]:
    cfg = watcher.config or {}
    target_raw = cfg.get("target_date")
    if not target_raw:
        return []
    try:
        target = _parse_datetime(target_raw)
    # rationale: watcher evaluation best-effort; one watcher's failure must not stop the tick
    except Exception:
        return []

    # Ascending so we fire the SMALLEST unfired d first (at
    # days_remaining=0, the 1-day alert fires, not the 14-day).
    alert_days = sorted(
        {int(d) for d in (cfg.get("alert_days") or [14, 7, 1]) if int(d) > 0},
    )
    if not alert_days:
        return []

    now = datetime.now(timezone.utc)
    days_remaining = int((target - now).total_seconds() // 86400)

    # Past-due handling: fire once ON/AFTER the target, severity high.
    already_fired = _parse_last_fired_days(watcher.last_state_hash)
    firings: list[FiringPayload] = []

    if days_remaining < 0 and "past_due" not in already_fired:
        firings.append(_build_firing(
            watcher=watcher, days_remaining=days_remaining,
            severity="high", marker="past_due",
        ))

    for d in alert_days:
        # Window: the first tick where days_remaining <= d and we
        # haven't fired for this alert yet.
        if days_remaining <= d and str(d) not in already_fired and days_remaining >= 0:
            firings.append(_build_firing(
                watcher=watcher, days_remaining=days_remaining,
                severity="high" if d <= 1 else "normal",
                marker=str(d),
            ))
            # Only fire the CLOSEST alert_day per tick; we'll hit the
            # next one on the next tick that crosses the threshold.
            break

    return firings


def _build_firing(
    *, watcher: AgentWatcherRow, days_remaining: int,
    severity: str, marker: str,
) -> FiringPayload:
    cfg = watcher.config or {}
    description = cfg.get("description") or watcher.label
    source_file_id = cfg.get("source_file_id")

    if marker == "past_due":
        msg = f"DEADLINE PASSED: {description} (target {cfg.get('target_date')})"
    elif days_remaining == 0:
        msg = f"DEADLINE TODAY: {description}"
    else:
        msg = (
            f"Deadline in {days_remaining} day"
            f"{'s' if days_remaining != 1 else ''}: {description}"
        )

    already = _parse_last_fired_days(watcher.last_state_hash) | {marker}
    return FiringPayload(
        message=msg,
        severity=severity,
        result_payload={
            "days_remaining": days_remaining,
            "target_date": cfg.get("target_date"),
            "source_file_id": source_file_id,
            "fired_marker": marker,
        },
        new_state_hash=",".join(sorted(already)),
    )


def _parse_last_fired_days(last_state_hash: str | None) -> set[str]:
    """``last_state_hash`` is a comma-separated list of markers we've
    already fired for. E.g. ``"14,7"`` means 14-day + 7-day alerts
    have fired; the 1-day is next."""
    if not last_state_hash:
        return set()
    return {x.strip() for x in last_state_hash.split(",") if x.strip()}


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    parsed = date_parser.parse(str(value))
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
