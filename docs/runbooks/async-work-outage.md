# Runbook — Async Work Loop Outage

**Owns:** the Phase H matter async-work loop (`cyrenza/workers/matter_async_loop.py`, `cyrenza/workers/sub_task_runner.py`, `cyrenza/workers/initiative_decider.py`, `cyrenza/scheduler/runner.py::_run_phase_h_async_tick`).

**Risk class:** medium severity, narrow blast radius. Async work is *additional* intelligence — when it stops, chat keeps working, vault keeps working, artifacts keep being produced. What customers lose is the proactive surface: the agent goes quiet between user touches. Customers don't see broken outputs; they see *no* outputs from the proactive channel. Failure mode is silent unless dashboards catch it.

The async loop is supervised by `observability/task_manager.py` so unhandled exceptions log + tick `cyrenza_background_task_failed_total{task_name="phase_h_async_tick"}` rather than killing the worker. The 60s scheduler tick keeps re-arming the cycle.

---

## Symptoms

* Customers stop receiving daily-brief items for matters that previously had activity
* `proactive_message` SSE drop-ins disappear from chat resumes
* Vault uploads + connector syncs no longer "wake the agent" — the matter workplan stays at the prior revision
* Admin queue page (`/v1/admin/async-work/queue`) shows items piling up in `status='queued'` with no movement
* DLQ (`/v1/admin/async-work/dlq`) growing steadily

## Signals

* **Prometheus**
  * `cyrenza_background_task_failed_total{task_name="phase_h_async_tick"}` — non-zero rate over 5 min = action.
  * `cyrenza_background_task_failed_total{task_name="phase_h_daily_scan"}` — daily scan failed.
  * `cyrenza_async_work_queue_depth{status="queued"}` — should drain steadily; sustained climb = workers stalled.
  * `cyrenza_async_work_queue_depth{status="failed"}` — DLQ depth. Spike = a class of triggers consistently failing.
* **Logs (structlog)**
  * `phase_h_async_tick_failed` — top-level worker exception
  * `phase_h_subtask_llm_failed` — sub-task LLM call repeatedly failing (cascades from `embedding-outage.md` or upstream provider issue)
  * `phase_h_initiative_llm_failed` — decider LLM call failed (degrades to `silent_update`, not fatal)
  * `phase_h_subtask_workplan_double_conflict` — optimistic-lock retries exhausted; rare
  * `phase_h_async_usage_record_failed` — billing tag write failed (best-effort; does not break the cycle)
* **DB query — queue depth + age**
  ```sql
  SELECT status, count(*), min(created_at) AS oldest
  FROM async_work_queue
  WHERE tenant_id = '<tenant>'
  GROUP BY status
  ORDER BY count DESC;
  ```
  An item with `status='queued'` older than 5 minutes is a red flag.

---

## Immediate triage (5 min)

1. **Is the scheduler tick firing at all?**
   ```promql
   rate(cyrenza_background_task_failed_total{task_name="phase_h_async_tick"}[5m])
   ```
   If 0 *and* queue depth is climbing, the tick isn't running — usually means the scheduler itself is dead (check `cyrenza/scheduler/runner.py` startup log line `scheduler_starting`).

2. **Workers running but failing — what's the failure class?**
   ```bash
   # Last 100 failures grouped by error
   gcloud logging read 'jsonPayload.event="phase_h_async_tick_failed"' \
     --limit=100 --format="value(jsonPayload.error)" | sort | uniq -c | sort -rn
   ```
   Common classes:
     * `LLM provider not available` → upstream Anthropic/OpenAI outage; cross-check `embedding-outage.md` style
     * `WorkplanConflictError` repeated → two writers on the same matter; check for a stuck consumer
     * `Database connection lost` → DB-side issue; not async-loop specific

3. **One tenant or all?**
   ```sql
   SELECT tenant_id, status, count(*)
   FROM async_work_queue
   WHERE created_at > now() - interval '1 hour'
   GROUP BY tenant_id, status
   ORDER BY count DESC LIMIT 20;
   ```

4. **Is the per-tenant async budget exhausted?** Check `TenantQuotaRow.daily_spend_usd_limit` vs the rolling-24h spend (`/v1/admin/billing/daily-spend/{tenant_id}`). When the daily-spend gate trips, async-work LLM calls 402 and the cycle returns no-op — you'll see a coordinated drop in surfaced messages without queue growth.

5. **Health-check the bias-toward-silence path.** Open `/v1/admin/async-work/drift?window_hours=24` for a busy tenant. The snapshot's `total_decisions` should be > 0 and `surface_rate` should be < 0.30. A long block of `silent_update` with no `surfaced_now` is *expected* (decider is working as designed); a hard zero with no decisions at all is the signal.

---

## Containment (15 min)

* **If the LLM provider is the root cause (sub-task or decider failing)**:
  * Don't drain the queue — the items will retry on their own when the provider recovers (`max_attempts=5` with exponential backoff inside `claim_work`).
  * Pause the daily scan if it's making the situation worse:
    ```bash
    # Set in env, restart scheduler pod
    PHASE_H_DAILY_SCAN_ENABLED=false
    ```
    The matter list endpoint (`/v1/matters`) keeps working — no user-facing impact.
  * The sub-task and decider both fail-open to "no-op + silent_update" so individual items won't go to DLQ on first LLM error; they'll keep retrying.

* **If a single tenant is the source (concentrated failures)**:
  * Disable async-work for that tenant via the matter row:
    ```sql
    UPDATE matters SET async_work_enabled = false
    WHERE tenant_id = '<tenant_id>';
    ```
    Hard rule short-circuits to `parked` without an LLM call. Re-enable per matter once the source is identified.

* **If a specific trigger kind is the source**:
  * Identify the kind from the queue rows:
    ```sql
    SELECT trigger_kind, count(*) FROM async_work_queue
    WHERE status = 'failed' GROUP BY trigger_kind ORDER BY count DESC;
    ```
  * Disable that hook at the source (vault uploader, watcher engine, etc.) until the bug is fixed. Hooks live in `cyrenza/matters/event_hooks.py`.

* **If the workplan write is the failing step (double-conflict)**:
  * Two writers competing on the same matter. Inspect the matter row:
    ```sql
    SELECT id, name, revision, updated_at FROM matter_workplans
    WHERE matter_id = '<matter_id>';
    ```
  * If revision is climbing rapidly and async + chat are colliding, throttle the async loop for that matter (set `matters.async_work_enabled = false` for it). The chat path always wins.

---

## Recovery

* **Provider recovers / quota raised**: items in `status='queued'` and `status='claimed'` retry naturally. Confirm queue depth drains within 15 minutes of recovery.
* **DLQ items**: any items that exhausted `max_attempts=5` need a manual decision:
  ```bash
  # List
  curl /v1/admin/async-work/dlq

  # Retry one (resets attempts to 0, re-queues)
  curl -X POST /v1/admin/async-work/queue/{id}/retry
  ```
  Don't bulk-retry without root-causing — the same failure will re-occur and just refill the DLQ.
* **Stuck-claimed items** (rare; happens on hard pod kill mid-cycle): items in `status='claimed'` more than 10 minutes old that didn't move are abandoned by their worker. They auto-recover via `_recover_stuck_claimed` on the next tick (looks for `claimed_at + claim_lease_seconds < now()`).
* **Verify drift dashboards**: `/v1/admin/async-work/drift` should show non-zero `total_decisions` again. `/v1/admin/async-work/cost` should show `cost_source: "billing"` returning to its pre-incident baseline (the `actual_cost_usd` may dip during the outage and then catch up as queue drains).

---

## Postmortem checklist

* [ ] Time to detect via metric alert vs first customer report (target: alert wins)
* [ ] Did the bias-toward-silence path hold? (No spam during recovery — over-surfacing alert should NOT have fired)
* [ ] Did the workplan revision counter stay monotonic? (No double-writes corrupting state)
* [ ] Did the sub-task fail-open path correctly produce `silent_update` for failed cycles instead of `surfaced_now`-with-error?
* [ ] DLQ items: were they genuine bugs vs transient retries that exhausted attempts? Document by trigger kind.
* [ ] Was the customer-facing surface affected? (Should be: zero outputs to inbox, not bad outputs to inbox)
* [ ] If a hook caused the storm, is the hook's idempotency contract documented + tested?
* [ ] Update this runbook if a new diagnostic step was needed
* [ ] Open follow-up if an LLM-provider fallback should be added (currently sub-task and decider both depend on the standard tier)
