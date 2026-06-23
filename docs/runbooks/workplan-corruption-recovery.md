# Runbook — Matter Workplan Corruption Recovery

**Owns:** the Phase H workplan write surface (`cyrenza/matters/workplan.py`, `cyrenza/matters/view.py`, `cyrenza/tools/update_matter_workplan.py`, `cyrenza/workers/sub_task_runner.py`).

**Risk class:** medium severity, narrow blast radius (one matter at a time). The workplan is the matter's living state — summary, next move, decisions, open items, blockers, deadlines. It's written from two surfaces: the agent's chat tool (`update_matter_workplan`) and the async sub-task runner. Both go through `update_workplan()` with optimistic locking on the `revision` column.

Corruption here means the workplan no longer reflects the actual state of the engagement: a deadline that's been moved, a blocker that's been resolved, a decision that's been overwritten. Customers don't see the row directly — they see the rendered `## CURRENT MATTER STATE` block in the system prompt and the `/v1/matters/{id}/workplan` admin view. Bad state shows up as the agent making wrong recommendations because it's reading wrong context.

---

## Symptoms

* Agent references a closed item as still open, or an open blocker as resolved
* The same item appears in the workplan twice with different `item_id` values
* The workplan summary contradicts the open items list (summary says "ready to file" but blockers are still active)
* `revision` column climbing fast on a single matter (>20/hour = something is loop-writing)
* Customer reports "the agent forgot what we agreed on yesterday" or "the agent thinks we're back at the start"
* Repeated `WorkplanConflictError` in logs for the same `matter_id`

## Signals

* **Logs (structlog)**
  * `phase_h_subtask_workplan_double_conflict` — two retries exhausted; sub-task gave up
  * `update_matter_workplan_conflict` — agent tool hit a 409 stale-revision response
  * `workplan_revision_jump` — revision incremented by > 1 in a single write (shouldn't happen; tripwire)
* **DB queries**
  * Revision velocity:
    ```sql
    SELECT id, matter_id, revision, updated_at
    FROM matter_workplans
    WHERE updated_at > now() - interval '1 hour'
    ORDER BY revision DESC LIMIT 20;
    ```
    A revision that climbed by > 30 in an hour is a hot matter under contention or a loop.
  * Duplicate-item detection (open items with same description):
    ```sql
    SELECT matter_id, jsonb_array_length(open_items) AS n
    FROM matter_workplans WHERE matter_id = '<id>';
    -- Then inspect open_items contents directly
    ```
* **Audit log**
  ```sql
  SELECT id, decision, decision_reason, created_at, work_done_summary
  FROM agent_initiative_decisions
  WHERE matter_id = '<id>'
  ORDER BY created_at DESC LIMIT 50;
  ```
  Look for sub-task `work_done_summary` lines that contradict each other — e.g. one cycle "closed item i_42", next cycle "added item i_42 to track XYZ".

---

## Immediate triage (5 min)

1. **Pull the current state of the affected workplan.**
   ```bash
   curl /v1/matters/<matter_id>/workplan \
     -H "Authorization: Bearer <admin_jwt>"
   ```
   Capture the JSON. This is your "before" snapshot.

2. **Pull the audit log around the suspected corruption window.**
   ```sql
   SELECT created_at, decision, work_done_summary
   FROM agent_initiative_decisions
   WHERE matter_id = '<matter_id>'
     AND created_at > '<incident_start>'
   ORDER BY created_at;
   ```
   Each row's `work_done_summary` is the LLM's claim of what changed. Cross-check against the actual `revision` jumps.

3. **Identify the writer pattern.** Two questions:
   * Is the agent tool (chat surface) writing? Look at `MessageRow` for the relevant conversation.
   * Is the sub-task runner writing? Look at `agent_initiative_decisions.queue_item_id` / `decision` values.
   * Both writing concurrently? That's the contention story; the optimistic-lock retry is doing what it should but state is still drifting.

4. **Detect a loop.** If the revision climbed > 20 in an hour with no chat activity, the async loop is in a self-triggering cycle: a hook fires → sub-task changes the workplan → the change emits another trigger. Hooks live in `cyrenza/matters/event_hooks.py` and should never fire on workplan-internal changes (only on external events: vault upload, watcher firing, deadline proximity, delegation complete).

5. **Detect a malformed list merge.** Look at `open_items`, `blockers`, `upcoming_deadlines` arrays — each entry should have a stable `*_id`. If two entries share an `item_id` with different content, the merge logic in `update_workplan` was bypassed (e.g. an upgrade dropped the dedup step).

---

## Containment (15 min)

* **Stop the bleeding — pause async writes for the matter**:
  ```sql
  UPDATE matters SET async_work_enabled = false
  WHERE id = '<matter_id>';
  ```
  Hard rule short-circuits to `parked`. Chat-tool writes still work (the user can fix things via the agent); sub-task can't. Re-enable when root cause is fixed.

* **Roll forward, not back**: the workplan is append-with-revision-bump. There's no "undo" — but you can snapshot the bad state and write a corrected version through the same locking path.

  ```python
  from cyrenza.matters import (
      WorkplanUpdate, load_workplan, update_workplan,
  )

  current = await load_workplan(matter_id, db=session)
  await update_workplan(
      matter_id=matter_id,
      expected_revision=current.revision,
      update_payload=WorkplanUpdate(
          summary="<the corrected human-written summary>",
          next_planned_move="<the corrected next move>",
          # If items duplicated, wipe and re-add the canonical set:
          remove_open_item_ids=[oi["item_id"] for oi in current.open_items],
          open_items=[<canonical list of dicts>],
          # ... same for blockers / deadlines if needed
      ),
      db=session,
  )
  await session.commit()
  ```
  Run this from a `python -m` REPL pointed at the prod DB through the admin shell, not via raw SQL — the helper enforces dedup + ID stability.

* **If the corruption was the workplan list merge dedup**: do not patch the row in-place; redeploy a fix to `_merge_with_id` first, then re-run the corrective update. Otherwise the next sub-task cycle re-introduces the duplicate.

* **If the corruption was a loop (hook → sub-task → hook)**: identify the hook from the trigger_kind distribution, disable that hook in code, redeploy. The loop will stop on the next tick.

---

## Recovery

* **Verify the corrected state holds for one full day**: monitor `revision` velocity. Should climb naturally (1–5 increments/day on an active matter), not in bursts.
* **Re-enable async work**:
  ```sql
  UPDATE matters SET async_work_enabled = true
  WHERE id = '<matter_id>';
  ```
* **Confirm the agent reads the corrected state**: open the chat surface, ask the agent to summarise the matter, and confirm it cites the corrected items via the `## CURRENT MATTER STATE` block (rendered from the workplan in `cyrenza/matters/view.py::render_matter_state_block`).
* **Backfill missed surfaces**: during the pause, any triggers that would have led to a `surfaced_now` were lost. Run the daily scan manually to re-evaluate the matter's deadline proximity:
  ```bash
  curl -X POST /v1/admin/async-work/daily-scan/<tenant_id> \
    -H "Authorization: Bearer <admin_jwt>"
  ```

---

## Postmortem checklist

* [ ] How was corruption first detected — log alert, dashboard, or customer report?
* [ ] Was the optimistic-lock retry doing its job? (Should: 1 retry on conflict, then surface as audit-log soft-failure. If exhausted regularly, contention is too high)
* [ ] Was the loop / duplicate caused by a hook firing on workplan-internal events? (Hook contract: external triggers only)
* [ ] Was the dedup step in `_merge_with_id` enforced? (Items / blockers / deadlines all use stable `*_id` fields)
* [ ] Did chat and async writers truly serialize on `revision` — no torn reads?
* [ ] Did the corrective write itself create a follow-on trigger? (It shouldn't — the corrective write goes through `update_workplan` only)
* [ ] Update this runbook with the specific corruption pattern (loop / dup / overwrite / merge) and which fix matched
* [ ] If the cause was a hook misfire, is the hook's idempotency contract clear in `event_hooks.py`?
* [ ] Add a regression test under `tests/test_matter_workplan.py` that pins the contract that was violated
