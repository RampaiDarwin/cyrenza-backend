"""Watcher engine — per-minute tick (Tranche 9 9B).

Called by the scheduler. One pass:

1. Load every ``active=True`` watcher.
2. For each, dispatch to its per-type handler. Handler returns a
   list of :class:`FiringPayload` (0 or more fire events).
3. For each firing, insert a :class:`WatcherFiringRow`, optionally
   invoke the bound workflow, dispatch notifications.
4. Update the watcher's ``last_checked_at`` / ``last_fired_at``.

Handlers are stateless. State lives on the watcher row
(``last_state_hash``, ``last_fired_at``). This keeps the engine
idempotent — running the tick twice in quick succession doesn't
double-fire.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import AgentWatcherRow, WatcherFiringRow

logger = structlog.get_logger(__name__)


@dataclass
class FiringPayload:
    """One intent-to-fire produced by a per-type handler."""
    message: str
    severity: str = "normal"               # low | normal | high
    result_payload: dict[str, Any] = None   # type: ignore[assignment]
    new_state_hash: str | None = None

    def __post_init__(self):
        if self.result_payload is None:
            self.result_payload = {}


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------


async def _dispatch_watcher(
    watcher: AgentWatcherRow, *, db: AsyncSession,
) -> list[FiringPayload]:
    """Call the per-type handler. Never raises — handler errors log
    and return empty."""
    try:
        if watcher.watcher_type == "topic_change":
            from cyrenza.watchers.topic_change import check_topic_change
            return await check_topic_change(watcher, db=db)
        if watcher.watcher_type == "deadline":
            from cyrenza.watchers.deadline import check_deadline
            return await check_deadline(watcher, db=db)
        if watcher.watcher_type == "market_data":
            from cyrenza.watchers.market_data import check_market_data
            return await check_market_data(watcher, db=db)
        if watcher.watcher_type == "document_event":
            # Document events are push-driven (connector sync hook) not
            # pull-driven; the engine tick is a no-op for them.
            return []
        logger.warning(
            "watcher_unknown_type", watcher_id=watcher.id,
            watcher_type=watcher.watcher_type,
        )
        return []
    # rationale: watcher tick is best-effort; one watcher's failure must not stop the others
    except Exception as e:
        logger.warning(
            "watcher_handler_failed",
            watcher_id=watcher.id,
            watcher_type=watcher.watcher_type,
            error=str(e)[:200],
        )
        return []


# ---------------------------------------------------------------------------
# Firing persistence + notification
# ---------------------------------------------------------------------------


async def _persist_firing(
    watcher: AgentWatcherRow, payload: FiringPayload,
    *, db: AsyncSession,
) -> WatcherFiringRow:
    row = WatcherFiringRow(
        id=str(uuid.uuid4()),
        tenant_id=watcher.tenant_id,
        watcher_id=watcher.id,
        user_id=watcher.user_id,
        message=payload.message[:1000],
        severity=(payload.severity or "normal")[:16],
        result_payload=dict(payload.result_payload or {}),
    )
    db.add(row)
    await db.flush()

    # Metric — one tick per firing.
    try:
        from cyrenza.observability.metrics import record_watcher_fired
        record_watcher_fired(
            tenant_id=watcher.tenant_id,
            watcher_type=watcher.watcher_type,
            severity=row.severity,
        )
    # rationale: watcher tick is best-effort; one watcher's failure must not stop the others
    except Exception:
        pass

    return row


async def _dispatch_notifications(
    watcher: AgentWatcherRow, firing: WatcherFiringRow,
    *, db: AsyncSession,
) -> None:
    """Hand off to the notification layer. Fire-and-forget."""
    try:
        from cyrenza.watchers.notification import dispatch_firing_notifications
        await dispatch_firing_notifications(watcher, firing, db=db)
    # rationale: watcher tick is best-effort; one watcher's failure must not stop the others
    except Exception as e:
        logger.debug(
            "watcher_notification_failed",
            watcher_id=watcher.id, error=str(e)[:200],
        )


async def _invoke_bound_workflow(
    watcher: AgentWatcherRow, firing: WatcherFiringRow,
    *, db: AsyncSession,
) -> str | None:
    """If the watcher's config binds a workflow, record the intent on
    the firing payload so the FE can offer "Run this workflow now".

    Tranche 9 persists the binding (``workflow_id`` + ``workflow_params``)
    on the firing payload. The actual async execution path — spawn a
    background worker, record a ``WorkflowRunRow`` with
    ``trigger_type='watcher'`` — is Tranche 10 work. For now, the FE
    calls the existing ``POST /v1/workflows/{id}/run`` endpoint with
    the firing's workflow_params.
    """
    cfg = watcher.config or {}
    workflow_id = cfg.get("workflow_id")
    if not workflow_id:
        return None
    payload = dict(firing.result_payload or {})
    payload["workflow_id"] = workflow_id
    payload["workflow_params"] = cfg.get("workflow_params") or {}
    payload["workflow_run_pending"] = True
    try:
        await db.execute(
            update(WatcherFiringRow)
            .where(WatcherFiringRow.id == firing.id)
            .values(result_payload=payload)
        )
    # rationale: watcher tick is best-effort; one watcher's failure must not stop the others
    except Exception as e:
        logger.debug(
            "watcher_firing_payload_update_failed",
            watcher_id=watcher.id, error=str(e)[:200],
        )
    return None


# ---------------------------------------------------------------------------
# Tick driver
# ---------------------------------------------------------------------------


async def run_tick() -> None:
    """One engine tick. Walks every active watcher and fires any that
    should fire. Designed to be cheap at small N; the tick runs every
    60s so individual handlers must keep their own TTL / cooldown."""
    from cyrenza.db import _session_factory
    if _session_factory is None:
        return

    async with _session_factory() as db:
        stmt = select(AgentWatcherRow).where(AgentWatcherRow.active.is_(True))
        rows = list((await db.execute(stmt)).scalars().all())
        if not rows:
            return

        fired = 0
        now = datetime.now(timezone.utc)
        # PR3.D3 — per-handler timeout. A hung handler (e.g. provider
        # client without an inner timeout) used to block the whole tick;
        # at scale a single hang could starve every other watcher and
        # stack ticks. Bound via settings; default 10s.
        from cyrenza.config import get_settings
        _watcher_timeout = float(
            getattr(get_settings(), "watcher_handler_timeout_seconds", 10) or 10
        )
        for w in rows:
            if not _should_check(w, now):
                continue
            try:
                firings = await asyncio.wait_for(
                    _dispatch_watcher(w, db=db),
                    timeout=_watcher_timeout,
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "watcher_handler_timeout",
                    watcher_id=w.id, kind=w.kind,
                    timeout_seconds=_watcher_timeout,
                )
                try:
                    from cyrenza.observability.metrics import (
                        record_watcher_handler_timeout,
                    )
                    record_watcher_handler_timeout(kind=w.kind or "unknown")
                # rationale: metric tick best-effort; never block the watcher tick
                except Exception:
                    pass
                firings = []
            # rationale: watcher tick is best-effort; one watcher's failure must not stop the others
            except Exception as e:
                logger.warning(
                    "watcher_dispatch_failed",
                    watcher_id=w.id, error=str(e)[:200],
                )
                firings = []

            # Always bump last_checked_at, even when no firing.
            await db.execute(
                update(AgentWatcherRow)
                .where(AgentWatcherRow.id == w.id)
                .values(last_checked_at=now)
            )

            for payload in firings:
                firing = await _persist_firing(w, payload, db=db)
                await _invoke_bound_workflow(w, firing, db=db)
                await _dispatch_notifications(w, firing, db=db)

                # Phase H Week 6 — fire async-work trigger for the
                # matter this watcher is scoped to. Watchers store
                # entity_type / entity_id on `config` (the
                # discriminated-union watcher config carries it for
                # matter-scoped watchers like document_event with a
                # matter filter). Hook drops silently when the watcher
                # isn't matter-scoped.
                try:
                    from cyrenza.matters.event_hooks import (
                        maybe_enqueue_for_watcher_firing,
                    )
                    _cfg = w.config or {}
                    await maybe_enqueue_for_watcher_firing(
                        tenant_id=w.tenant_id,
                        entity_type=_cfg.get("entity_type"),
                        entity_id=_cfg.get("entity_id"),
                        watcher_id=w.id,
                        firing_id=firing.id,
                        db=db,
                    )
                # rationale: phase H trigger is best-effort — never crash the watcher loop
                except Exception as _ph_err:
                    logger.debug(
                        "phase_h_watcher_trigger_failed",
                        watcher_id=w.id,
                        error=str(_ph_err)[:200],
                    )

                fired += 1

                # Update watcher bookkeeping once per fire.
                updates: dict[str, Any] = {
                    "last_fired_at": now,
                    "fire_count": (w.fire_count or 0) + 1,
                }
                if payload.new_state_hash is not None:
                    updates["last_state_hash"] = payload.new_state_hash
                await db.execute(
                    update(AgentWatcherRow)
                    .where(AgentWatcherRow.id == w.id)
                    .values(**updates)
                )
                # Re-read so subsequent updates in this loop see the increment.
                w.fire_count = (w.fire_count or 0) + 1

        await db.commit()
        if fired:
            logger.info("watcher_tick_complete", fired=fired, checked=len(rows))


def _should_check(w: AgentWatcherRow, now: datetime) -> bool:
    """Throttle handler invocation. Cron-scheduled watchers only check
    when the cron is due; unscheduled watchers check every tick up to
    a per-type floor (implemented by the handler's own TTL)."""
    cron = (w.schedule_cron or "").strip()
    if not cron:
        # No cron → check every tick (handlers apply TTL).
        return True
    last = w.last_checked_at
    if last is None:
        return True
    try:
        from croniter import croniter
        cr = croniter(cron, last.replace(tzinfo=None))
        next_due = cr.get_next(datetime).replace(tzinfo=timezone.utc)
    # rationale: watcher tick is best-effort; one watcher's failure must not stop the others
    except Exception:
        # Unparseable cron — check every tick so the user sees firings.
        return True
    return now >= next_due


# Explicit push entry point for document_event watchers. Called by
# connector sync code after a meaningful event.
async def push_document_event(
    *, tenant_id: str, connector: str, event: str,
    payload: dict[str, Any], db: AsyncSession,
) -> int:
    """Resolve every document_event watcher matching (connector,
    event, filter_match) and fire each once. Returns fire count."""
    stmt = select(AgentWatcherRow).where(and_(
        AgentWatcherRow.tenant_id == tenant_id,
        AgentWatcherRow.watcher_type == "document_event",
        AgentWatcherRow.active.is_(True),
    ))
    rows = list((await db.execute(stmt)).scalars().all())
    fired = 0
    now = datetime.now(timezone.utc)
    for w in rows:
        cfg = w.config or {}
        if cfg.get("connector") != connector or cfg.get("event") != event:
            continue
        filter_match = cfg.get("filter_match") or {}
        if not _filter_matches(filter_match, payload):
            continue

        firing_payload = FiringPayload(
            message=f"{connector}:{event} event matched for '{w.label}'",
            severity=cfg.get("notification_level", "normal"),
            result_payload={"connector": connector, "event": event, "payload": payload},
        )
        firing = await _persist_firing(w, firing_payload, db=db)
        await _invoke_bound_workflow(w, firing, db=db)
        await _dispatch_notifications(w, firing, db=db)
        await db.execute(
            update(AgentWatcherRow)
            .where(AgentWatcherRow.id == w.id)
            .values(
                last_fired_at=now,
                fire_count=(w.fire_count or 0) + 1,
            )
        )
        fired += 1
    await db.commit()
    return fired


def _filter_matches(filter_match: dict[str, Any], payload: dict[str, Any]) -> bool:
    """Simple AND filter — every key in filter_match must equal the
    corresponding key in payload. Empty filter matches everything."""
    if not filter_match:
        return True
    for k, v in filter_match.items():
        if payload.get(k) != v:
            return False
    return True
