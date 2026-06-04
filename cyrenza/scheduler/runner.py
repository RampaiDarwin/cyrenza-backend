"""
Scheduled agent runs — cron-based automated tasks.
Runs as a background loop, checking every 60 seconds for due runs.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import structlog

logger = structlog.get_logger(__name__)


async def scheduler_loop(interval: int = 60) -> None:
    """
    Background task: check for due scheduled runs every `interval` seconds.
    Fires each as a non-streaming pipeline call.
    Also runs daily purges (vault + artifacts) and GDPR purges, and the
    Phase 5 memory jobs: nightly consolidation + weekly profile sync.
    """
    logger.info("scheduler_started", interval=interval)
    last_purge_run = datetime.now(UTC)
    last_consolidation_run = datetime.now(UTC)
    last_profile_sync = datetime.now(UTC)
    # Tranche 8 Loop B — nightly edit-refinement job.
    last_learning_refinement = datetime.now(UTC)
    # Phase 7 vault remediation (B2 / B4 / M5): 15-minute reconciler.
    # Kicks off a long-delay first run so the service has time to finish
    # startup before we start sweeping tables.
    last_vault_reconciler = datetime.now(UTC)
    # Tranche 5 byte-budget ledger sweep — every 5 min. Marks orphan
    # pending reservations as expired and trims the ledger past 24h.
    last_byte_ledger_sweep = datetime.now(UTC)
    # Tranche 4 PR-C concurrent-upload semaphore GC — every 60s.
    last_upload_semaphore_gc = datetime.now(UTC)
    # Tranche 6 tool-invocation audit sweep — every 5 min. Drops rows
    # older than 48h (observability-only, bounded retention).
    last_tool_audit_sweep = datetime.now(UTC)
    # Tranche 9 9A — weekly eval suite (Sundays 2am local). Runs
    # unconditionally — regression signal is worth $40-80/week.
    last_eval_suite = datetime.now(UTC)
    # Tranche 9 9B — watcher engine ticks every 60s.
    last_watcher_tick = datetime.now(UTC)
    # Phase H Week 5 — matter async-work loop ticks every 60s.
    last_phase_h_async_tick = datetime.now(UTC)
    # Phase H Week 6 — daily stale-matter scan + deadline proximity
    # scan. Both run once a day around 02:00 UTC; the actual fire
    # happens on the first scheduler tick on or after the threshold,
    # rather than at exactly 02:00, so we don't depend on a precise
    # cron primitive in the scheduler today.
    last_phase_h_daily_scan = datetime.now(UTC) - timedelta(hours=24)
    # 2026-05-11 — edit-clustering nightly. Initialise 24h in the past so
    # the first scheduler tick fires immediately on boot (catches up any
    # tenant edits accumulated during downtime).
    last_edit_clustering_tick = datetime.now(UTC) - timedelta(hours=24)
    # Phase B1 — failure-rate rollup every 60 min. Runs BEFORE the
    # 5-min tool-audit sweep so no row is lost in the gap.
    last_failure_rollup = datetime.now(UTC)
    # Phase B3 — agent behavioural-drift timers.
    last_agent_baseline_recompute = datetime.now(UTC)
    last_agent_drift_check = datetime.now(UTC)
    # T12.P6 — reviewer-rollup nightly tick.
    last_reviewer_rollup = datetime.now(UTC)
    # PR7 — weekly routing-tuner aggregation (Sundays 04:00 UTC).
    last_routing_tuner = datetime.now(UTC)
    # Capability 2 — weekly learning-effectiveness rollup per
    # (tenant, agent). Runs Mondays 04:30 UTC (after the reviewer
    # rollup's daily 03:00 tick has covered the prior week).
    last_learning_effectiveness = datetime.now(UTC)
    # Capability 3 — weekly firm-POV synthesis. Sundays 05:00 UTC,
    # after the eval suite (02:00) and routing tuner (04:00) so the
    # POV synthesis sees the week's work product.
    last_pov_synthesis = datetime.now(UTC)
    # Capability 5 — daily brief composer. Runs daily 06:00 UTC
    # (simplified from the plan's per-user local time — initial
    # build uses a single UTC sweep; localisation lands next).
    last_daily_brief = datetime.now(UTC)
    # Phase C — nightly agent smoke runner + 115-artifact smoke.
    # Agent smoke runs the 5-prompt ``smoke_test`` subset against
    # every active agent with a dataset. Artifact smoke exercises
    # each registered artifact_type's renderer + integrity gate.
    # Offset so the DB write bursts don't collide.
    last_nightly_agent_smoke = datetime.now(UTC)
    last_nightly_artifact_smoke = datetime.now(UTC)
    # Phase 4 (routing v2) — synthetic LLM provider probes. Each tick
    # sends a 1-token "ping" per registered (provider, model_id) and
    # records the outcome into the Redis health aggregator. Default
    # cadence 300s; 0 disables probing.
    last_llm_probe = datetime.now(UTC)

    while True:
        try:
            await asyncio.sleep(interval)
            await _check_and_run()

            # Daily purges (every 24h)
            now = datetime.now(UTC)
            if (now - last_purge_run).total_seconds() >= 86400:
                await _run_daily_purges()
                last_purge_run = now

            # Phase 5 — nightly memory consolidation (every 24h)
            if (now - last_consolidation_run).total_seconds() >= 86400:
                await _run_memory_consolidation()
                last_consolidation_run = now

            # Phase 5 — weekly user profile sync
            from cyrenza.config import get_settings
            profile_interval = getattr(
                get_settings(), "user_profile_sync_interval_seconds", 7 * 86400,
            )
            if (now - last_profile_sync).total_seconds() >= profile_interval:
                await _run_user_profile_sync()
                last_profile_sync = now

            # Tranche 8 Loop B — nightly edit-refinement (every 24h).
            # Walks tenants with recent workflow edits and writes
            # candidate prompt overrides to tenant_prompt_overrides
            # for admin approval.
            if (now - last_learning_refinement).total_seconds() >= 86400:
                await _run_learning_edit_refinement()
                last_learning_refinement = now

            # Phase 7 vault remediation — every 15 minutes.
            # Sweeps orphan PENDING rows (B2) + expired purge locks (B4).
            # Cheap enough to run frequently; the age gate ensures no
            # in-flight uploads get swept.
            if (now - last_vault_reconciler).total_seconds() >= 900:
                await _run_vault_reconciler()
                last_vault_reconciler = now

            # Tranche 5 byte-budget ledger sweep — every 5 min.
            if (now - last_byte_ledger_sweep).total_seconds() >= 300:
                await _run_byte_ledger_sweep()
                last_byte_ledger_sweep = now

            # Tranche 4 PR-C: concurrent-upload semaphore GC — every 60s.
            if (now - last_upload_semaphore_gc).total_seconds() >= 60:
                try:
                    from cyrenza.routers.vault import gc_idle_upload_semaphores
                    removed = await gc_idle_upload_semaphores()
                    if removed:
                        logger.debug(
                            "upload_semaphore_gc", removed=removed,
                        )
                # rationale: scheduler best-effort — one job's failure must not kill the tick loop
                except Exception as e:
                    logger.warning(
                        "upload_semaphore_gc_failed", error=str(e),
                    )
                last_upload_semaphore_gc = now

            # Phase B1 — failure-rate rollup every 60 min. Must run
            # BEFORE the tool-audit sweep below so no audit row is
            # swept away before it contributes to a daily bucket.
            if (now - last_failure_rollup).total_seconds() >= 3600:
                await _run_failure_rate_rollup()
                last_failure_rollup = now

            # Tranche 6 tool-audit sweep — every 5 min.
            if (now - last_tool_audit_sweep).total_seconds() >= 300:
                await _run_tool_audit_sweep()
                last_tool_audit_sweep = now

            # Tranche 9 9B — watcher engine tick (every 60s).
            if (now - last_watcher_tick).total_seconds() >= 60:
                await _run_watcher_tick()
                last_watcher_tick = now

            # Phase H Week 5 — matter async-work loop tick (every 60s).
            # Claims up to N items from async_work_queue, runs bounded
            # sub-tasks, hands each to the initiative decider, persists
            # the result + audit row. Failures retry with exponential
            # backoff (1m / 5m / 30m); items beyond max_attempts move
            # to status='failed' (DLQ) — visible via the admin
            # /v1/admin/async-work/dlq endpoint.
            if (now - last_phase_h_async_tick).total_seconds() >= 60:
                try:
                    await _run_phase_h_async_tick()
                # rationale: scheduler best-effort — one job's failure must not kill the tick loop
                except Exception as e:
                    logger.warning(
                        "phase_h_async_tick_failed",
                        error=str(e)[:200],
                    )
                last_phase_h_async_tick = now

            # Phase H Week 6 — daily scan: stale-matter check + deadline
            # proximity. Runs once every 24h. Fires `time_based` triggers
            # for matters with last_agent_touch_at < now-7d, and
            # `deadline_proximity` triggers for matters whose workplan
            # has any deadline within 48h.
            if (now - last_phase_h_daily_scan).total_seconds() >= 24 * 3600:
                try:
                    await _run_phase_h_daily_scan()
                # rationale: scheduler best-effort — one job's failure must not kill the tick loop
                except Exception as e:
                    logger.warning(
                        "phase_h_daily_scan_failed",
                        error=str(e)[:200],
                    )
                last_phase_h_daily_scan = now

            # 2026-05-11 — edit-clustering nightly tick. Runs once
            # every 24h per tenant. Pulls recent WorkflowOutputEditRow
            # entries → classifies edits → forms clusters → emits
            # prompt-override candidates. The learning loop only
            # fires when tenants are generating real edits; if a
            # tenant has none, the cluster set is empty and the tick
            # is a no-op.
            if (now - last_edit_clustering_tick).total_seconds() >= 24 * 3600:
                try:
                    await _run_edit_clustering_tick()
                # rationale: scheduler best-effort — one tenant's failure must not kill the tick loop
                except Exception as e:
                    logger.warning(
                        "edit_clustering_tick_failed",
                        error=str(e)[:200],
                    )
                last_edit_clustering_tick = now

            # Remediation Phase 6 (B10) — firm-knowledge ingest drainer
            # (every 60s). Was fire-and-forget ``asyncio.create_task``
            # inside create_artifact; now rows land in a durable queue
            # and this tick drains them with retry + DLQ.
            await _run_firm_knowledge_ingest_drainer()

            # Tier A2 — batch_run recovery drainer (every 60s).
            # Picks up rows stuck in ``processing`` (pod crash) or
            # ``retrying`` (deterministic failure backing off) and
            # resumes them via the orchestrator with per-doc
            # checkpoint replay.
            await _run_batch_run_drainer()

            # Tranche 9 9A — weekly eval suite (Sundays 2am local).
            # Guard: only run when we've crossed into Sunday 02:00 and
            # the last run was more than 6 days ago.
            _now_local = datetime.now()  # naive local
            if (
                _now_local.weekday() == 6      # Sunday
                and _now_local.hour == 2
                and (now - last_eval_suite).total_seconds() >= 6 * 86400
            ):
                await _run_weekly_eval_suite()
                last_eval_suite = now

            # Phase B3 — weekly agent-behaviour baseline recompute
            # (Sundays 01:00 UTC, i.e. BEFORE the weekly eval suite
            # at 02:00 so drift input is fresh). Uses the UTC clock
            # to stay independent of local-time daylight-saving.
            _utc_now = datetime.now(UTC)
            if (
                _utc_now.weekday() == 6        # Sunday UTC
                and _utc_now.hour == 1
                and (now - last_agent_baseline_recompute).total_seconds()
                >= 6 * 86400
            ):
                await _run_agent_baseline_recompute()
                last_agent_baseline_recompute = now

            # PR7 — weekly routing-tuner aggregation (Sundays 04:00
            # UTC). Walks every active tenant, runs the heuristic,
            # writes a RoutingThresholdProposalRow if any deltas
            # trigger. No LLM calls — pure aggregation, cheap.
            if (
                _utc_now.weekday() == 6        # Sunday UTC
                and _utc_now.hour == 4
                and (now - last_routing_tuner).total_seconds() >= 6 * 86400
            ):
                await _run_routing_tuner_aggregation()
                last_routing_tuner = now

            # Capability 2 — weekly learning-effectiveness rollup
            # (Mondays 04:30 UTC). Computes per-(tenant, agent)
            # reviewer_pass_rate / artifact_edit_rate / quality_score
            # / eval_composite + deltas vs prior week so admin
            # dashboards can show the "is the loop working?" trend.
            if (
                _utc_now.weekday() == 0        # Monday UTC
                and _utc_now.hour == 4
                and _utc_now.minute >= 30
                and (now - last_learning_effectiveness).total_seconds() >= 6 * 86400
            ):
                await _run_learning_effectiveness_rollup()
                last_learning_effectiveness = now

            # Capability 3 — weekly firm-POV synthesis (Sundays
            # 05:00 UTC). For every (tenant, industry) with ≥10
            # ingested artifacts in the last 90 days, an expert-
            # tier LLM distils the firm's current stance on a
            # closed topic taxonomy. Drafts only — admin approval
            # gates retrieval-eligibility.
            if (
                _utc_now.weekday() == 6        # Sunday UTC
                and _utc_now.hour == 5
                and (now - last_pov_synthesis).total_seconds() >= 6 * 86400
            ):
                await _run_firm_pov_synthesis()
                last_pov_synthesis = now

            # Capability 5 — DISABLED 2026-05 (Option A).
            # The 06:00 UTC daily sweep was retired in favour of
            # event-triggered emission. Briefs now fire when material
            # events happen (high-severity watcher firing, matter
            # unblocked, reviewer flagged blocking issue) via
            # ``cyrenza.scheduler.brief_events.emit_brief_event`` —
            # see that module for the gate semantics. Three reasons
            # for the change: (1) daily-cadence open rates were a
            # blind shipment; (2) digest fatigue undermined trust in
            # the inbox; (3) Cyrenza's character is pull-not-push,
            # and the daily sweep fought that. The
            # ``run_global_daily_brief`` function remains callable
            # via admin tools for manual sweeps + replay scenarios,
            # but the scheduler no longer triggers it.
            # ``last_daily_brief`` retained but unused (kept for one
            # release cycle so an env-flag rollback is a one-line
            # revert).
            _ = last_daily_brief  # noqa: F841 — retention marker

            # Phase B3 — daily drift check at 02:30 UTC (after the
            # Sunday baseline recompute; every other day the existing
            # baseline is used). The guard is a 24h floor so we
            # don't double-fire if the loop ticks around 02:30.
            if (
                _utc_now.hour == 2
                and _utc_now.minute >= 30
                and (now - last_agent_drift_check).total_seconds() >= 23 * 3600
            ):
                await _run_agent_drift_check()
                last_agent_drift_check = now

            # T12.P6 — nightly reviewer rollup + drift check at 03:00
            # UTC (after the drift pass; weekly windows don't collide
            # with hourly / daily jobs). 24h floor prevents re-firing
            # if the loop ticks around 03:00 twice.
            if (
                _utc_now.hour == 3
                and _utc_now.minute >= 0
                and (now - last_reviewer_rollup).total_seconds() >= 23 * 3600
            ):
                await _run_reviewer_rollup()
                last_reviewer_rollup = now

            # Phase C — nightly agent smoke (5-prompt subset per agent).
            from cyrenza.config import get_settings as _gs_phase_c
            _phase_c_settings = _gs_phase_c()
            _smoke_interval = int(
                getattr(
                    _phase_c_settings, "smoke_tests_interval_seconds", 86400,
                ) or 86400
            )
            if (
                getattr(_phase_c_settings, "smoke_tests_enabled", True)
                and (now - last_nightly_agent_smoke).total_seconds() >= _smoke_interval
            ):
                await _run_nightly_agent_smoke()
                last_nightly_agent_smoke = now

            # Phase C — nightly 115-artifact-type smoke. Offset by 30
            # minutes from the agent smoke so the two don't collide
            # on DB writes.
            if (
                getattr(_phase_c_settings, "smoke_tests_enabled", True)
                and (now - last_nightly_artifact_smoke).total_seconds() >= _smoke_interval
                and (now - last_nightly_agent_smoke).total_seconds() >= 1800
            ):
                await _run_nightly_artifact_smoke()
                last_nightly_artifact_smoke = now

            # Phase 4 (routing v2) — synthetic LLM probes. A zero or
            # negative interval disables probes entirely; the aggregator
            # still learns from real traffic. Default 300s.
            from cyrenza.config import get_settings as _gs_probe
            _probe_interval = int(
                getattr(_gs_probe(), "probe_interval_seconds", 300) or 0
            )
            if (
                _probe_interval > 0
                and (now - last_llm_probe).total_seconds() >= _probe_interval
            ):
                await _run_llm_probe_tick()
                last_llm_probe = now

        except asyncio.CancelledError:
            logger.info("scheduler_stopped")
            break
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.error("scheduler_error", error=str(e))


async def _run_batch_run_drainer() -> None:
    """Tier A2 — drain up to 5 recoverable ``batch_runs`` rows per
    tick. Low cap (5 vs 25 for firm-knowledge) because each row can
    do 100 LLM calls' worth of work; running more than a handful
    per tick would saturate the provider limiter.

    Session-per-tick, commit once, swallow any drainer-level error
    so one tick's bug doesn't kill the scheduler loop.

    The drainer scans ``batch_runs`` across all tenants to find due
    rows — this is cross-tenant by design. Admin bypass is set on
    the session so RLS does not filter the scan to an empty set.
    Per-row processing inside ``drain_batch_runs`` still uses the
    row's ``tenant_id`` via ``OrchestratorContext`` for all queries,
    preserving tenant boundaries at the query level.
    """
    try:
        from cyrenza.db import get_redis, get_session
        from cyrenza.security.rls import set_admin_context
        from cyrenza.tools.batch.worker import drain_batch_runs
        redis = get_redis()
        async for session in get_session():
            try:
                # Cross-tenant scan: needs admin bypass for the discovery query.
                # Per-row processing inside the drainer uses row.tenant_id
                # via OrchestratorContext for all tenant-scoped follow-up queries.
                await set_admin_context(session)
                processed = await drain_batch_runs(
                    session, redis, max_batch=5,
                )
                if processed:
                    await session.commit()
                    logger.debug(
                        "batch_run_drained", processed=processed,
                    )
            finally:
                await session.close()
            break
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning(
            "batch_run_drainer_failed", error=str(e)[:300],
        )


async def _run_firm_knowledge_ingest_drainer() -> None:
    """Remediation Phase 6 (B10) — drain up to 25 due rows from the
    firm-knowledge ingest durable queue per tick. Exceptions at the
    per-row level are already handled inside
    :func:`drain_firm_knowledge_ingest_queue`; the catch here only
    guards against session / DB hand-off bugs."""
    try:
        from cyrenza.db import get_session
        from cyrenza.knowledge.ingest import (
            drain_firm_knowledge_ingest_queue,
        )
        async for session in get_session():
            try:
                processed = await drain_firm_knowledge_ingest_queue(
                    session, max_batch=25,
                )
                if processed:
                    await session.commit()
                    logger.debug(
                        "firm_knowledge_ingest_drained",
                        processed=processed,
                    )
            finally:
                await session.close()
            break
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning(
            "firm_knowledge_ingest_drainer_failed",
            error=str(e)[:300],
        )


async def _run_vault_reconciler() -> None:
    """Phase 7 vault remediation — reconcile orphan rows + expired locks.

    Runs every 15 minutes. Cheap — each sweep is a single indexed delete.
    Uses the same session-factory pattern as ``_run_daily_purges``;
    failures are logged and swallowed so the scheduler loop keeps
    running.

    Phase 7 Tranche 2 additions:
      * Embedding-budget daily reset (H9).
      * Per-tenant orphan-vector sweep (H3).
    """
    from cyrenza.db import _session_factory
    if not _session_factory:
        return

    try:
        async with _session_factory() as session:
            # H9 — zero any tenant whose budget day has rolled over.
            try:
                from cyrenza.rag.budget import reset_daily_budgets
                reset = await reset_daily_budgets(session)
                if reset:
                    logger.info("embedding_budget_reset", tenants=reset)
            # rationale: scheduler best-effort — one job's failure must not kill the tick loop
            except Exception as e:
                logger.warning("embedding_budget_reset_failed", error=str(e))

            # H3 — pull active tenants for the orphan-vector sweep.
            tenant_ids: list[str] = []
            try:
                from sqlalchemy import select

                from cyrenza.models import TenantRow
                result = await session.execute(select(TenantRow.id))
                tenant_ids = [r[0] for r in result.all()]
            # rationale: scheduler best-effort — one job's failure must not kill the tick loop
            except Exception as e:
                logger.warning("reconciler_tenant_list_failed", error=str(e))

            from cyrenza.vault.reconciler import run_reconciler
            await run_reconciler(
                session,
                sweep_vectors_for_tenants=tenant_ids or None,
            )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("vault_reconciler_crashed", error=str(e))


async def _run_tool_audit_sweep() -> None:
    """Tranche 6: drop tool_invocation_audit rows older than the
    configured retention window (``settings.tool_audit_retention_hours``,
    default 48).

    Observability data, not business data. Hard-delete keeps the
    table bounded so dashboards stay fast.
    """
    from cyrenza.config import get_settings
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        max_age_hours = int(
            getattr(get_settings(), "tool_audit_retention_hours", 48) or 48
        )
        async with _session_factory() as session:
            from cyrenza.tools.tool_audit import sweep_old_audit_rows
            await sweep_old_audit_rows(session, max_age_hours=max_age_hours)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("tool_audit_sweep_failed", error=str(e))


async def _run_phase_h_daily_scan() -> None:
    """Phase H Week 6 — daily scan firing time-based + deadline triggers.

    Two independent passes inside one DB session:

      1. Stale-matter scan — matters with ``last_agent_touch_at < now-7d``
         get a ``time_based`` trigger so the worker can synthesize
         a "where this matter stands" daily-brief candidate.
      2. Deadline-proximity scan — matters whose workplan carries any
         deadline ``when_utc`` within 48h get a ``deadline_proximity``
         trigger so the worker can decide whether to surface.

    Runs once every 24h. The volume is low (per-tenant active-matter
    count × at most one trigger each), so a single session is
    sufficient.
    """
    from cyrenza.db import _session_factory
    if not _session_factory:
        return

    from datetime import datetime, timedelta

    from sqlalchemy import select

    from cyrenza.models import MatterRow, MatterWorkplanRow
    from cyrenza.workers import TriggerKind, enqueue_trigger

    now = datetime.now(UTC)
    stale_cutoff = now - timedelta(days=7)
    deadline_cutoff = now + timedelta(hours=48)

    fired_stale = 0
    fired_deadline = 0
    promoted_total = 0
    try:
        async with _session_factory() as session:
            # --- 1. stale matters --------------------------------------
            stale_stmt = (
                select(MatterRow)
                .where(MatterRow.status == "active")
                .where(MatterRow.async_work_enabled.is_(True))
                .where(
                    (MatterRow.last_agent_touch_at < stale_cutoff)
                    | (MatterRow.last_agent_touch_at.is_(None))
                )
                .limit(500)
            )
            stale_rows = (await session.execute(stale_stmt)).scalars().all()
            for matter in stale_rows:
                try:
                    await enqueue_trigger(
                        matter=matter,
                        trigger_kind=TriggerKind.TIME_BASED,
                        trigger_payload={
                            "reason": "stale_matter_daily_check",
                            "days_since_touch": (
                                (now - matter.last_agent_touch_at).days
                                if matter.last_agent_touch_at else None
                            ),
                        },
                        db=session,
                    )
                    fired_stale += 1
                # rationale: per-matter trigger is best-effort
                except Exception:
                    pass

            # --- 2. deadline proximity ---------------------------------
            deadline_stmt = (
                select(MatterRow, MatterWorkplanRow)
                .join(
                    MatterWorkplanRow,
                    MatterWorkplanRow.matter_id == MatterRow.id,
                )
                .where(MatterRow.status == "active")
                .where(MatterRow.async_work_enabled.is_(True))
                .limit(500)
            )
            for matter, workplan in (
                await session.execute(deadline_stmt)
            ).all():
                deadlines = workplan.upcoming_deadlines or []
                for d in deadlines:
                    if not isinstance(d, dict):
                        continue
                    when = d.get("when_utc") or ""
                    try:
                        when_dt = datetime.fromisoformat(
                            when.replace("Z", "+00:00")
                        )
                    except (ValueError, AttributeError):
                        continue
                    if when_dt.tzinfo is None:
                        when_dt = when_dt.replace(tzinfo=UTC)
                    if now <= when_dt <= deadline_cutoff:
                        try:
                            await enqueue_trigger(
                                matter=matter,
                                trigger_kind=TriggerKind.DEADLINE_PROXIMITY,
                                trigger_payload={
                                    "deadline_id": d.get("deadline_id", ""),
                                    "what": d.get("what", ""),
                                    "when_utc": when,
                                },
                                db=session,
                            )
                            fired_deadline += 1
                        # rationale: scheduler tick best-effort; failed work re-attempts on the next interval
                        except Exception:
                            pass

            # --- 3. Phase H.6 — promote decision-memories into the
            #         workplan's structured decisions array. Walks the
            #         same active matters and runs the helper.
            try:
                from cyrenza.matters import promote_decisions_for_matter
                # Reuse the stale-matter list — it's already loaded and
                # represents the active matters worth promoting against.
                # Matters not in stale_rows are still touched fresh; the
                # nightly cadence is fine for them (the consolidation
                # window default is 30d).
                for matter in stale_rows:
                    try:
                        promoted_total += await promote_decisions_for_matter(
                            matter=matter, db=session,
                        )
                    # rationale: per-matter promotion best-effort
                    except Exception:
                        pass
            # rationale: feature add — never crash the daily scan if
            # promotion path fails
            except Exception as _exc:
                logger.debug(
                    "phase_h6_decision_promotion_skipped",
                    error=str(_exc)[:200],
                )

            await session.commit()
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("phase_h_daily_scan_db_failure", error=str(e)[:200])
        return

    if fired_stale or fired_deadline:
        logger.info(
            "phase_h_daily_scan_complete",
            time_based_fired=fired_stale,
            deadline_proximity_fired=fired_deadline,
            decisions_promoted=promoted_total,
        )


async def _run_phase_h_async_tick() -> None:
    """Phase H Week 5 — matter async-work loop tick.

    Claims up to ``settings.matter_async_concurrency`` items from
    ``async_work_queue``, runs a bounded sub-task per item, hands each
    to the initiative decider, persists the decision + audit row.

    Failures retry with exponential backoff (1m / 5m / 30m); items
    beyond ``max_attempts`` move to status='failed' (DLQ).

    Runs in an isolated session so the scheduler tick boundary is the
    transaction boundary — one bad item rolls back its own row, not
    the rest of the tick.
    """
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        from cyrenza.config import get_settings
        from cyrenza.workers import run_async_worker_tick
        max_items = int(
            getattr(get_settings(), "matter_async_concurrency", 8) or 8
        )
        async with _session_factory() as session:
            counters = await run_async_worker_tick(
                db=session, max_items=max_items,
            )
            await session.commit()
            if any(counters.values()):
                logger.info("phase_h_async_tick_complete", **counters)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("phase_h_async_tick_failed", error=str(e)[:200])


async def _run_failure_rate_rollup() -> None:
    """Phase B1: aggregate tool_invocation_audit rows into
    failure_rate_daily so 7-day failure windows survive the audit
    sweep. Also refreshes Prometheus gauges for external Grafana.

    Runs hourly, always BEFORE the 5-min tool-audit sweep pass. The
    upsert is idempotent on (tenant_id, agent_id, tool_name, date)
    so repeated runs just overwrite the count.
    """
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        async with _session_factory() as session:
            from cyrenza.observability.rollups import (
                refresh_prometheus_gauges,
                rollup_audit_to_daily,
            )
            upserted = await rollup_audit_to_daily(session)
            if upserted:
                logger.info("failure_rate_rollup", upserted=upserted)
            # Gauge refresh reads from the aggregated + live tables.
            # Best-effort; never blocks the next scheduler tick.
            await refresh_prometheus_gauges(session)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("failure_rate_rollup_failed", error=str(e))


async def _run_agent_baseline_recompute() -> None:
    """Phase B3: recompute trailing-14d behavioural baselines for every
    agent with sufficient volume. Runs weekly — enough to catch slow
    drift, rare enough to not thrash the DB."""
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        async with _session_factory() as session:
            from cyrenza.observability.drift import (
                recompute_all_agent_baselines,
            )
            result = await recompute_all_agent_baselines(session)
            logger.info(
                "agent_baseline_recompute",
                computed=result.computed,
                skipped_low_volume=result.skipped_low_volume,
            )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("agent_baseline_recompute_failed", error=str(e))


async def _run_agent_drift_check() -> None:
    """Phase B3: compare last-24h agent behaviour against the persisted
    baseline. Persists drift alerts (idempotent: refreshes an existing
    unacknowledged alert rather than duplicating) and refreshes the
    ``agent_drift_alerts_active`` Prometheus gauge."""
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        async with _session_factory() as session:
            from cyrenza.observability.drift import run_drift_check_all
            result = await run_drift_check_all(session)
            logger.info(
                "agent_drift_check",
                new_alerts=result.new_alerts,
                updated_alerts=result.updated_alerts,
                agents_checked=result.agents_checked,
            )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("agent_drift_check_failed", error=str(e))


async def _run_reviewer_rollup() -> None:
    """T12.P6 shadow-start: nightly compute of the weekly reviewer
    rollup + drift check. The rollup window is ``now - 7d .. now``
    so a Monday 03:00 UTC tick covers the previous calendar week.

    The drift alerts surface the reviewer-pass-rate regression but
    are suppressed for 8 weeks after the first rollup lands so the
    baseline stabilises against the post-T12.P2 quality gate.
    """
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        async with _session_factory() as session:
            from cyrenza.observability.drift import reviewer_drift_check
            from cyrenza.observability.rollups import (
                persist_reviewer_rollup,
                rollup_reviewer_outcomes,
            )

            window_end = datetime.now(UTC)
            window_start = window_end - timedelta(days=7)
            rows = await rollup_reviewer_outcomes(
                session,
                window_start=window_start,
                window_end=window_end,
            )
            written = await persist_reviewer_rollup(session, rows)
            alerts = await reviewer_drift_check(session)
            logger.info(
                "reviewer_rollup_tick",
                window_start=window_start.isoformat(),
                window_end=window_end.isoformat(),
                rollup_rows=written,
                drift_alerts=len(alerts),
            )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("reviewer_rollup_failed", error=str(e))


async def _run_byte_ledger_sweep() -> None:
    """Tranche 5: sweep byte-budget ledger.

    Marks reservations stuck in ``pending`` for more than 5 minutes
    as ``expired`` (defends against crashes that would otherwise leave
    bytes reserved indefinitely). Hard-deletes settled rows older
    than 24h to keep the table bounded.

    Errors are logged and swallowed — the loop must keep running.
    """
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        async with _session_factory() as session:
            from cyrenza.vault.byte_budget import sweep_orphan_reservations
            await sweep_orphan_reservations(session)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("byte_ledger_sweep_failed", error=str(e))


async def _run_daily_purges() -> None:
    """Run daily purges: soft-deleted vault files, artifacts, GDPR accounts."""
    from cyrenza.db import _session_factory
    if not _session_factory:
        return

    logger.info("daily_purges_started")

    async with _session_factory() as session:
        # 1. Purge soft-deleted vault files older than 30 days
        try:
            from datetime import timedelta

            from sqlalchemy import delete as sql_delete

            from cyrenza.models import VaultFileRow

            cutoff = datetime.now(UTC) - timedelta(days=30)
            result = await session.execute(
                sql_delete(VaultFileRow).where(
                    VaultFileRow.deleted_at.isnot(None),
                    VaultFileRow.deleted_at < cutoff,
                )
            )
            vault_purged = result.rowcount
            logger.info("vault_purge_complete", purged=vault_purged)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning("vault_purge_failed", error=str(e))

        # 2. Purge soft-deleted artifacts older than 30 days
        try:
            from cyrenza.models import ArtifactRow
            cutoff = datetime.now(UTC) - timedelta(days=30)
            result = await session.execute(
                sql_delete(ArtifactRow).where(
                    ArtifactRow.deleted_at.isnot(None),
                    ArtifactRow.deleted_at < cutoff,
                )
            )
            artifacts_purged = result.rowcount
            logger.info("artifact_purge_complete", purged=artifacts_purged)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning("artifact_purge_failed", error=str(e))

        # 3. GDPR pending account purges
        try:
            from cyrenza.security.data_purge import check_and_run_pending_purges
            await check_and_run_pending_purges(session)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning("gdpr_purge_failed", error=str(e))

        # 4. PR5.F1 — ActivityLogRow retention.
        try:
            await _purge_activity_logs(session)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning("activity_log_purge_failed", error=str(e))

        # 5. Capability 1 — MemoryRow retention.
        try:
            await _purge_expired_memories(session)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning("memory_purge_failed", error=str(e))

        await session.commit()


async def _run_routing_tuner_aggregation() -> None:
    """PR7 — weekly walk of every active tenant. For each, run the
    routing-tuner heuristic and persist a proposal if any deltas
    trigger. Best-effort per tenant: one tenant's failure must not
    stop the others.

    Tenant context is set per iteration so that ``routing_decisions``
    and ``routing_threshold_proposals`` RLS policies see the expected
    ``app.current_tenant_id``. Each tenant gets its own session so the
    DB connection is checked out with the right tenant_id already set
    (``cyrenza.db._register_rls_hooks`` fires at checkout).
    """
    from sqlalchemy import select

    from cyrenza.db import _session_factory, set_current_tenant
    from cyrenza.learning.routing_tuner import propose_deltas_for_tenant
    from cyrenza.models import TenantRow
    if not _session_factory:
        return
    logger.info("routing_tuner_aggregation_started")
    proposals_written = 0

    # Phase 1: discover active tenants. ``tenants`` is not RLS-scoped,
    # so no per-tenant context is required for this read.
    async with _session_factory() as session:
        tenants = list((await session.execute(
            select(TenantRow.id).where(TenantRow.status == "active")
        )).scalars().all())

    # Phase 2: per-tenant processing with tenant context set before
    # each session opens.
    for tenant_id in tenants:
        try:
            set_current_tenant(tenant_id)
            async with _session_factory() as session:
                proposal = await propose_deltas_for_tenant(
                    tenant_id=tenant_id, db=session,
                )
                if proposal is not None:
                    proposals_written += 1
                await session.commit()
        # rationale: scheduler best-effort — one tenant's failure must not kill the tick loop
        except Exception as e:
            logger.warning(
                "routing_tuner_tenant_failed",
                tenant_id=tenant_id, error=str(e)[:200],
            )
    logger.info(
        "routing_tuner_aggregation_complete",
        tenants_evaluated=len(tenants), proposals_written=proposals_written,
    )


async def _run_daily_brief_sweep() -> None:
    """Capability 5 — daily 06:00 UTC sweep that composes + delivers
    per-user briefs across every active tenant.

    Cross-tenant scan (needs admin bypass on the session) but every
    emitted row lands correctly tagged with tenant_id + user_id so
    the FE endpoints still see the usual per-user scoping."""
    from cyrenza.db import _session_factory
    from cyrenza.security.rls import set_admin_context
    if not _session_factory:
        return
    try:
        async with _session_factory() as session:
            await set_admin_context(session)
            from cyrenza.scheduler.daily_brief import run_global_daily_brief
            totals = await run_global_daily_brief(session)
            logger.info(
                "daily_brief_sweep_tick", **totals,
            )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning(
            "daily_brief_sweep_failed", error=str(e)[:300],
        )


async def _run_firm_pov_synthesis() -> None:
    """Capability 3 — sweep every (tenant, industry) pair, synthesise
    the firm's current stance on each topic in the taxonomy, and
    persist draft rows awaiting admin approval.

    Cross-tenant by design (iterates tenants via admin bypass); every
    write lands tagged with the correct tenant_id so downstream RLS
    stays intact once an admin approves a POV and it enters retrieval.
    """
    from cyrenza.db import _session_factory
    from cyrenza.security.rls import set_admin_context
    if not _session_factory:
        return
    try:
        async with _session_factory() as session:
            await set_admin_context(session)
            from cyrenza.knowledge.pov_synthesis import (
                run_global_pov_synthesis,
            )
            written = await run_global_pov_synthesis(session)
            logger.info(
                "firm_pov_synthesis_complete", rows_written=written,
            )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning(
            "firm_pov_synthesis_failed", error=str(e)[:300],
        )


async def _run_learning_effectiveness_rollup() -> None:
    """Capability 2 — weekly rollup of the per-(tenant, agent)
    learning-effectiveness metrics that answer "is the firm-learning
    loop actually making this agent better?"

    Cross-tenant scan of artifacts / edits / eval runs to compute the
    week's cells; admin bypass set on the session because the scan is
    global by design, while every cell we write is tenant-scoped on
    the row itself.
    """
    from cyrenza.db import _session_factory
    from cyrenza.security.rls import set_admin_context
    if not _session_factory:
        return
    try:
        async with _session_factory() as session:
            await set_admin_context(session)
            from cyrenza.learning.effectiveness import run_weekly_rollup
            written = await run_weekly_rollup(session)
            await session.commit()
            logger.info(
                "learning_effectiveness_rollup_complete",
                rows_written=written,
            )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning(
            "learning_effectiveness_rollup_failed", error=str(e)[:300],
        )


async def _purge_activity_logs(session) -> None:
    """PR5.F1 — daily retention sweep over ``activity_log``.

    Rows older than ``settings.activity_log_retention_days``:
      * ``immutable=true`` rows are moved to ``activity_log_archive``
        (so the GDPR / compliance audit trail survives) — best-effort
        via raw INSERT…SELECT then DELETE under the same session.
      * ``immutable=false`` rows are deleted outright.

    A retention of 0 disables the sweep entirely (escape hatch for
    ops who want to keep everything; not recommended in production).
    """
    from datetime import timedelta

    from sqlalchemy import delete as sql_delete
    from sqlalchemy import text

    from cyrenza.config import get_settings
    from cyrenza.models import ActivityLogRow

    days = int(getattr(get_settings(), "activity_log_retention_days", 365) or 0)
    if days <= 0:
        return
    cutoff = datetime.now(UTC) - timedelta(days=days)

    # Move immutable rows to the archive table FIRST so the subsequent
    # DELETE doesn't lose them. Use raw SQL because the archive table
    # is intentionally not a SQLAlchemy model — it's an append-only
    # cold store the application never reads.
    archive_sql = text(
        """
        INSERT INTO activity_log_archive
            (id, tenant_id, actor_id, actor_email, action, resource_type,
             resource_id, details, immutable, created_at, archived_at)
        SELECT
            id, tenant_id, actor_id, actor_email, action, resource_type,
            resource_id, details, immutable, created_at, :archived_at
        FROM activity_log
        WHERE immutable = true
          AND created_at < :cutoff
          AND archived_at IS NULL
        """
    )
    delete_immutable_sql = text(
        """
        DELETE FROM activity_log
        WHERE immutable = true AND created_at < :cutoff
        """
    )
    archived_count = 0
    try:
        archive_result = await session.execute(
            archive_sql,
            {"cutoff": cutoff, "archived_at": datetime.now(UTC)},
        )
        archived_count = archive_result.rowcount or 0
        await session.execute(delete_immutable_sql, {"cutoff": cutoff})
    # rationale: archive table may not exist on SQLite (tests) — fail-soft
    except Exception as e:
        logger.debug("activity_log_archive_skipped", error=str(e)[:200])

    # Delete non-immutable rows outright.
    deleted_result = await session.execute(
        sql_delete(ActivityLogRow).where(
            ActivityLogRow.immutable.is_(False),
            ActivityLogRow.created_at < cutoff,
        )
    )
    deleted_count = deleted_result.rowcount or 0
    logger.info(
        "activity_log_purge_complete",
        archived=archived_count,
        deleted=deleted_count,
        retention_days=days,
    )


async def _purge_expired_memories(session) -> None:
    """Capability 1 — daily retention sweep over ``memories``.

    Two sweeps in one transaction:

    1. **Explicit TTL** — delete rows where ``expires_at`` has passed.
       Runs regardless of ``memory_retention_days`` setting; an
       explicit expires_at signals the caller's intent.
    2. **Default retention** — delete rows with no ``expires_at`` set
       that are older than ``settings.memory_retention_days``. The
       cap exists to bound unchecked growth of the MemoryRow table.
       Setting ``memory_retention_days`` to 0 disables this sweep
       (explicit TTL still fires).

    Memories don't carry GDPR audit obligations the way activity_log
    does, so neither sweep archives — it deletes outright.
    """
    from datetime import timedelta

    from sqlalchemy import delete as sql_delete

    from cyrenza.config import get_settings
    from cyrenza.models import MemoryRow

    now = datetime.now(UTC)

    # 1. Explicit TTL sweep — unconditional.
    explicit_result = await session.execute(
        sql_delete(MemoryRow).where(
            MemoryRow.expires_at.isnot(None),
            MemoryRow.expires_at < now,
        )
    )
    explicit_deleted = explicit_result.rowcount or 0

    # 2. Default-retention sweep — gated on setting.
    default_deleted = 0
    days = int(getattr(get_settings(), "memory_retention_days", 365) or 0)
    if days > 0:
        cutoff = now - timedelta(days=days)
        default_result = await session.execute(
            sql_delete(MemoryRow).where(
                MemoryRow.expires_at.is_(None),
                MemoryRow.created_at < cutoff,
            )
        )
        default_deleted = default_result.rowcount or 0

    if explicit_deleted or default_deleted:
        logger.info(
            "memory_purge_complete",
            explicit_ttl_deleted=explicit_deleted,
            default_retention_deleted=default_deleted,
            retention_days=days,
        )


async def _check_and_run() -> None:
    """Query for due scheduled runs and execute them."""
    from sqlalchemy import and_, select

    from cyrenza.db import _session_factory
    from cyrenza.models import ScheduledRunRow

    if not _session_factory:
        return

    now = datetime.now(UTC)

    async with _session_factory() as session:
        stmt = select(ScheduledRunRow).where(and_(
            ScheduledRunRow.is_active == True,
            ScheduledRunRow.next_run_at <= now,
        ))
        result = await session.execute(stmt)
        due_runs = result.scalars().all()

        if not due_runs:
            return

        logger.info("scheduler_due_runs", count=len(due_runs))

        for run in due_runs:
            # Distributed lock: prevent double-execution across instances
            if not await _acquire_run_lock(run.id):
                logger.debug("scheduled_run_locked", run_id=run.id)
                continue
            try:
                # Set tenant context for RLS enforcement
                from cyrenza.db import set_current_tenant
                set_current_tenant(run.tenant_id)
                await _execute_scheduled_run(run, session)
            # rationale: scheduler best-effort — one job's failure must not kill the tick loop
            except Exception as e:
                logger.error("scheduled_run_failed", run_id=run.id, error=str(e))
            finally:
                await _release_run_lock(run.id)


async def _execute_scheduled_run(run, session) -> None:
    """Execute a single scheduled run as a non-streaming pipeline call."""
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.models import ChatRequest
    from cyrenza.pipeline.stream import run_pipeline_sync

    logger.info("scheduled_run_executing", run_id=run.id, agent_id=run.agent_id)

    # Build request
    request = ChatRequest(
        message=run.message,
        workspace_id=run.workspace_id,
        agent_id=run.agent_id,
        stream=False,
    )

    auth = AuthContext(
        user_id=run.created_by,
        tenant_id=run.tenant_id,
    )

    # Get registry from app state — we need to import it
    # The registry is global after startup
    from cyrenza.agents.registry import get_registry
    try:
        registry = get_registry()
    except AssertionError:
        logger.error("scheduled_run_no_registry", run_id=run.id)
        return

    from cyrenza.db import _session_factory, get_redis
    redis = get_redis()

    async with _session_factory() as db:
        result = await run_pipeline_sync(
            request=request,
            auth=auth,
            registry=registry,
            db=db,
            redis=redis,
        )

    # Update run timestamps
    run.last_run_at = datetime.now(UTC)
    run.next_run_at = _compute_next_run(run.cron_expression)
    await session.commit()

    logger.info("scheduled_run_completed", run_id=run.id, response_length=len(result.content or ""))


# In-memory fallback for when Redis is unavailable
_inmem_locks: set[str] = set()


async def _acquire_run_lock(run_id: str, ttl: int = 300) -> bool:
    """
    Acquire a distributed lock for a scheduled run.
    Uses Redis SET NX EX. Falls back to in-memory set.
    """
    lock_key = f"scheduler:lock:{run_id}"
    try:
        from cyrenza.db import get_redis
        redis = get_redis()
        acquired = await redis.set(lock_key, "1", nx=True, ex=ttl)
        return bool(acquired)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception:
        # Redis unavailable — in-memory fallback (single instance only)
        if run_id in _inmem_locks:
            return False
        _inmem_locks.add(run_id)
        return True


async def _release_run_lock(run_id: str) -> None:
    """Release the distributed lock after execution."""
    lock_key = f"scheduler:lock:{run_id}"
    try:
        from cyrenza.db import get_redis
        redis = get_redis()
        await redis.delete(lock_key)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception:
        pass
    _inmem_locks.discard(run_id)


# ---------------------------------------------------------------------------
# Phase 5 — memory hygiene jobs
# ---------------------------------------------------------------------------


async def _run_memory_consolidation() -> None:
    """Run global memory consolidation across all tenants. Each tenant
    with any live memories gets its own session; the driver bounds
    concurrency internally so OpenAI quotas don't spike."""
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        from cyrenza.memory.consolidation import run_global_consolidation
        summary = await run_global_consolidation(_session_factory)
        logger.info("scheduler_memory_consolidation", summary=summary)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("scheduler_memory_consolidation_failed", error=str(e))


async def _run_user_profile_sync() -> None:
    """Run weekly user-profile synthesis across all users with enough
    qualifying memories."""
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        from cyrenza.memory.profile import run_global_profile_sync
        summary = await run_global_profile_sync(_session_factory)
        logger.info("scheduler_user_profile_sync", summary=summary)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("scheduler_user_profile_sync_failed", error=str(e))


# ---------------------------------------------------------------------------
# Tranche 8 Loop B — nightly edit-refinement runner
# ---------------------------------------------------------------------------


async def _run_learning_edit_refinement() -> None:
    """Nightly: walk tenants with recent workflow edits and write
    candidate prompt overrides to ``tenant_prompt_overrides`` for
    admin approval.

    Only tenants with at least one edit in the last 24h are visited.
    Each tenant's clustering + refinement is best-effort; a single
    tenant failing is logged and does not block the rest.
    """
    from cyrenza.db import _session_factory
    if not _session_factory:
        return

    try:
        from datetime import timedelta

        from sqlalchemy import select as _select

        from cyrenza.models import WorkflowOutputEditRow
        cutoff = datetime.now(UTC) - timedelta(days=1)
        async with _session_factory() as session:
            tenant_stmt = (
                _select(WorkflowOutputEditRow.tenant_id)
                .where(WorkflowOutputEditRow.created_at >= cutoff)
                .distinct()
            )
            tenant_ids = [r[0] for r in (await session.execute(tenant_stmt)).all() if r[0]]

        if not tenant_ids:
            logger.debug("scheduler_learning_no_tenants")
            return

        from cyrenza.learning.lesson_distiller import distill_lessons_for_tenant
        from cyrenza.learning.refinement import refine_tenant_edits

        for tenant_id in tenant_ids:
            try:
                async with _session_factory() as session:
                    candidates = await refine_tenant_edits(
                        tenant_id=tenant_id,
                        db=session,
                        window_days=7,
                    )
                    logger.info(
                        "tranche8_refinement_complete",
                        tenant_id=tenant_id,
                        candidates=len(candidates),
                    )
            # rationale: scheduler best-effort — one job's failure must not kill the tick loop
            except Exception as e:
                logger.warning(
                    "tranche8_refinement_failed",
                    tenant_id=tenant_id, error=str(e)[:200],
                )

            # M3.3 — distil the SAME signal's mature clusters into
            # firm-wide, industry-scoped recallable lessons. Separate
            # try/except + session so a distillation failure never sinks
            # the override refinement above (or the rest of the sweep).
            try:
                async with _session_factory() as session:
                    lessons = await distill_lessons_for_tenant(
                        tenant_id=tenant_id,
                        db=session,
                        window_days=30,
                    )
                    logger.info(
                        "m33_lesson_distill_complete",
                        tenant_id=tenant_id,
                        lessons=len(lessons),
                    )
            # rationale: scheduler best-effort — one job's failure must not kill the tick loop
            except Exception as e:
                logger.warning(
                    "m33_lesson_distill_failed",
                    tenant_id=tenant_id, error=str(e)[:200],
                )
        logger.info("scheduler_learning_complete", tenants=len(tenant_ids))
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("scheduler_learning_edit_refinement_failed", error=str(e))


def _compute_next_run(cron_expression: str) -> datetime:
    """Compute next run time from cron expression."""
    try:
        from croniter import croniter
        now = datetime.now(UTC)
        cron = croniter(cron_expression, now)
        return cron.get_next(datetime).replace(tzinfo=UTC)
    except ImportError:
        # If croniter not installed, default to 1 hour from now
        from datetime import timedelta
        logger.warning("croniter_not_installed", fallback="1 hour")
        return datetime.now(UTC) + timedelta(hours=1)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        from datetime import timedelta
        logger.warning("cron_parse_failed", expression=cron_expression, error=str(e))
        return datetime.now(UTC) + timedelta(hours=1)

# Tranche 9 9A + 9B scheduler hooks


async def _run_weekly_eval_suite() -> None:
    """Iterate every active agent with a dataset YAML, run the eval
    suite, persist per-prompt rows. Runs unconditionally every Sunday
    2am — cost ($40-80/week) is worth the regression signal.

    T-AE Phase 0 P0.6 — when ``settings.delegation_ab_eval_enabled`` is
    True, each prompt is run in both delegation modes (on/off) via
    :func:`run_prompt_pair_for_ab`, doubling the LLM spend but
    producing the A/B data the reports module aggregates into the
    per-vertical kill-criterion verdict. Opt-in via config so the
    extra cost lands deliberately.
    """
    from cyrenza.config import get_settings
    from cyrenza.db import _session_factory
    if _session_factory is None:
        return

    try:
        from cyrenza.agents.registry import get_registry
        from cyrenza.eval.runner import (
            load_dataset,
            run_dataset_for_agent,
            run_prompt_pair_for_ab,
        )
        registry = get_registry()
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("weekly_eval_registry_unavailable", error=str(e)[:200])
        return

    ab_enabled = bool(get_settings().delegation_ab_eval_enabled)
    agents = registry.list_all()
    ran = 0
    total_prompts = 0
    total_ab_pairs = 0
    for agent in agents:
        ds = load_dataset(agent.agent_id)
        if ds is None:
            continue
        try:
            async with _session_factory() as session:
                if ab_enabled:
                    # A/B mode — each prompt runs twice, persisted with
                    # use_delegation=True and use_delegation=False
                    # respectively. Compute-expensive; cost-gated.
                    pair_count = 0
                    for prompt in ds.prompts:
                        try:
                            await run_prompt_pair_for_ab(
                                agent=agent, prompt=prompt,
                                dataset_version=ds.version,
                                db=session, tenant_id=None,
                                judge_models_override=ds.judges or None,
                            )
                            pair_count += 1
                        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
                        except Exception as pe:
                            logger.warning(
                                "weekly_eval_ab_prompt_failed",
                                agent_id=agent.agent_id,
                                prompt_hash=prompt.prompt_hash,
                                error=str(pe)[:200],
                            )
                    await session.commit()
                    ran += 1
                    total_prompts += pair_count * 2
                    total_ab_pairs += pair_count
                else:
                    results = await run_dataset_for_agent(
                        agent=agent, db=session, tenant_id=None,
                    )
                    await session.commit()
                    ran += 1
                    total_prompts += len(results)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning(
                "weekly_eval_agent_failed",
                agent_id=agent.agent_id, error=str(e)[:200],
            )
    logger.info(
        "weekly_eval_complete",
        agents_evaluated=ran,
        total_prompts=total_prompts,
        ab_pairs=total_ab_pairs,
        ab_enabled=ab_enabled,
    )


async def _run_watcher_tick() -> None:
    """Per-minute watcher engine tick. Global-flag gated."""
    from cyrenza.config import get_settings as _gs
    if not getattr(_gs(), "watchers_enabled", True):
        return
    try:
        from cyrenza.watchers.engine import run_tick
        await run_tick()
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("watcher_tick_failed", error=str(e)[:200])


# ---------------------------------------------------------------------------
# Phase C — nightly smoke runners
# ---------------------------------------------------------------------------


async def _run_nightly_agent_smoke() -> None:
    """Walk every active agent, run its 5-prompt smoke subset, persist
    :class:`AgentSmokeRunRow` per prompt.
    """
    from cyrenza.db import _session_factory
    if _session_factory is None:
        return
    try:
        from cyrenza.eval.smoke import run_nightly_smoke_across_all_agents
        summary = await run_nightly_smoke_across_all_agents(
            session_factory=_session_factory,
        )
        logger.info("scheduler_agent_smoke_complete", summary=summary)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning(
            "scheduler_agent_smoke_failed", error=str(e)[:300],
        )


async def _run_nightly_artifact_smoke() -> None:
    """Exercise every registered artifact_type's renderer + integrity
    gate + reviewer parser. Writes one :class:`ArtifactSmokeRunRow`
    per type per run."""
    from cyrenza.db import _session_factory
    if _session_factory is None:
        return
    try:
        from cyrenza.tools.artifact_synthesis.smoke import (
            persist_report,
            run_all_artifact_smoke,
        )
        report = run_all_artifact_smoke(use_live_reviewer=False)
        written = await persist_report(
            report, session_factory=_session_factory,
        )
        logger.info(
            "scheduler_artifact_smoke_complete",
            total=report.total,
            passed=report.passed,
            failed=report.failed,
            written=written,
        )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning(
            "scheduler_artifact_smoke_failed", error=str(e)[:300],
        )


# ---------------------------------------------------------------------------
# Phase 4 (routing v2) — synthetic LLM probe tick
# ---------------------------------------------------------------------------


async def _run_llm_probe_tick() -> None:
    """Fan out :func:`cyrenza.llm.routing.probes.probe_all_models`.

    Each probe sends a 1-token ``"ping"`` to one ``(provider, model)``
    pair and records the result into the Redis health aggregator. The
    probe function itself never raises — it returns a RoutingDecision
    even on provider failure — so this tick's only failure mode is a
    bug inside the fan-out helper, which we still catch + log to keep
    the scheduler loop alive.
    """
    try:
        from cyrenza.llm.routing.probes import probe_all_models
        decisions = await probe_all_models()
        hits = sum(1 for d in decisions if d.outcome == "primary_hit")
        failures = sum(1 for d in decisions if d.outcome == "all_failed")
        rejected = sum(1 for d in decisions if d.outcome == "rejected")
        logger.info(
            "llm_probe_tick_complete",
            total=len(decisions),
            healthy=hits,
            failed=failures,
            rejected=rejected,
        )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("llm_probe_tick_failed", error=str(e)[:300])


# ---------------------------------------------------------------------------
# 2026-05-11 — Edit-clustering nightly tick
# ---------------------------------------------------------------------------


async def _run_edit_clustering_tick() -> None:
    """Run edit-clustering for every tenant once a day.

    Pulls recent ``WorkflowOutputEditRow`` entries per tenant →
    classifies edits → forms clusters of ≥ ``learning_edit_cluster_min``
    items → emits prompt-override candidates downstream. Per the plan,
    this is how the firm-prior learning loop FIRES: edits become
    clusters, clusters become A/B-shadow candidates, validated
    candidates become live tenant prompt overrides.

    Tenants with no edits in the window produce empty cluster sets —
    cheap no-op. Tenants with many edits produce useful candidates.

    Failures per tenant are caught + logged but do NOT abort the loop —
    one tenant's bad data shouldn't starve the others.
    """
    from cyrenza.db import _session_factory
    if not _session_factory:
        return

    from sqlalchemy import select

    from cyrenza.learning.edit_clustering import run_edit_clustering
    from cyrenza.models import TenantRow

    total_tenants = 0
    total_clusters = 0
    tenant_failures = 0

    try:
        async with _session_factory() as session:
            result = await session.execute(select(TenantRow.id))
            tenant_ids = [r[0] for r in result.all()]
    # rationale: scheduler best-effort — tenant list failure aborts THIS tick only
    except Exception as e:
        logger.warning(
            "edit_clustering_tenant_list_failed", error=str(e)[:200],
        )
        return

    for tenant_id in tenant_ids:
        total_tenants += 1
        try:
            async with _session_factory() as session:
                clusters = await run_edit_clustering(
                    tenant_id=tenant_id,
                    db=session,
                    window_days=1,
                )
                if clusters:
                    total_clusters += len(clusters)
                    logger.info(
                        "edit_clustering_tenant_complete",
                        tenant_id=tenant_id,
                        clusters=len(clusters),
                        edits_sample=sum(c.count for c in clusters),
                    )
        # rationale: scheduler best-effort — one tenant's failure must not kill the loop
        except Exception as e:
            tenant_failures += 1
            logger.warning(
                "edit_clustering_tenant_failed",
                tenant_id=tenant_id,
                error=str(e)[:200],
            )

    logger.info(
        "edit_clustering_tick_complete",
        tenants_scanned=total_tenants,
        total_clusters=total_clusters,
        tenant_failures=tenant_failures,
    )
