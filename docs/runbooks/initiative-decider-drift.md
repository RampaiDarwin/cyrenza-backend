# Runbook — Initiative Decider Drift

**Owns:** the Phase H proactive surface (`cyrenza/workers/initiative_decider.py`, `cyrenza/workers/drift.py`, `cyrenza/routers/admin/async_work.py::get_initiative_drift`).

**Risk class:** medium severity, customer-trust blast radius. Spam is the default failure mode of any proactive system. When the decider drifts toward over-surfacing, customers experience the agent as noisy — they reflexively dismiss surfaces without reading, the UI starts to feel low-signal, and the trust-loss is hard to reverse. This runbook handles the early-warning signal *before* customers complain.

The decider is biased toward silence by design (hard rules + soft-rule shortcuts + LLM with bias-toward-silence prompt). Drift means *something has changed* — a new hook firing too often, a daily cap that's been raised too high, a soft-rule that's mis-firing as positive, or an LLM prompt regression.

---

## Symptoms

* Customer complaints about "the agent keeps interrupting me" or "I get pinged every five minutes"
* Inbox / email / Slack delivery rate climbing fast (same matter being surfaced 5+ times/day)
* `auto_dismiss_rate` climbing — users reflexively clearing without reading
* Specific matters generating disproportionate noise

## Signals

* **Drift snapshot endpoint** — read first
  ```bash
  curl /v1/admin/async-work/drift?window_hours=168 \
    -H "Authorization: Bearer <admin_jwt>"
  ```
  Three alert classes are pre-evaluated server-side:
    * `initiative_decider_over_surfacing` — `surface_rate > 0.30` (default ceiling)
    * `initiative_decider_auto_dismiss_spam` — `auto_dismiss_rate > 0.50` with ≥ 5 acked surfaces
    * `initiative_decider_per_matter_spam` — single matter received > 10 surfaces in window

* **Prometheus**
  * `cyrenza_initiative_decisions_total{action=...}` — distribution by action. `surfaced_now / total` = surface rate.
  * `cyrenza_initiative_decision_duration_seconds` — sudden drop in p99 = decider is short-circuiting on hard rules; sudden rise = LLM path being taken more often (cost watch).

* **DB query — top noisy matters**
  ```sql
  SELECT matter_id, count(*) AS surfaces
  FROM agent_initiative_decisions
  WHERE tenant_id = '<tenant>'
    AND decision = 'surfaced_now'
    AND created_at > now() - interval '7 days'
  GROUP BY matter_id
  ORDER BY surfaces DESC
  LIMIT 20;
  ```

* **DB query — auto-dismiss flick rate**
  ```sql
  SELECT
    count(*) FILTER (WHERE acked_at IS NOT NULL) AS acked,
    count(*) FILTER (WHERE acked_at IS NOT NULL
                       AND extract(epoch FROM (acked_at - created_at)) < 60) AS dismissed_under_60s,
    count(*) AS surfaced
  FROM agent_initiative_decisions
  WHERE tenant_id = '<tenant>'
    AND decision = 'surfaced_now'
    AND created_at > now() - interval '7 days';
  ```
  `dismissed_under_60s / acked > 0.5` = users are not engaging.

---

## Immediate triage (5 min)

1. **Confirm the alert kind.** Open the drift endpoint. Read the `alerts` array. Each entry includes `kind`, `tenant_id`, the metric value, and the ceiling that was breached.

2. **Which matter is the source?** For per-matter spam, the snapshot includes `max_surfaces_per_matter`. Match it to a matter via the DB query above.

3. **Is this driven by one trigger kind?**
   ```sql
   SELECT trigger_kind, decision, count(*)
   FROM agent_initiative_decisions
   WHERE tenant_id = '<tenant>'
     AND created_at > now() - interval '7 days'
   GROUP BY trigger_kind, decision
   ORDER BY count DESC;
   ```
   If one `trigger_kind` (e.g. `vault_upload`) is responsible for the bulk of `surfaced_now`, that hook is the source.

4. **Did the matter's daily cap get raised recently?**
   ```sql
   SELECT id, name, max_proactive_messages_per_day, async_work_enabled,
          proactive_surfacing_enabled, quiet_hours_start_utc, quiet_hours_end_utc
   FROM matters WHERE id = '<matter_id>';
   ```

5. **Is the LLM decider the deviator, or the soft-rule shortcut?** Check the `decision_reason` distribution:
   ```sql
   SELECT decision_reason, count(*)
   FROM agent_initiative_decisions
   WHERE tenant_id = '<tenant>'
     AND decision = 'surfaced_now'
     AND created_at > now() - interval '24 hours'
   GROUP BY decision_reason
   ORDER BY count DESC;
   ```
   * Reasons like *"blocker resolved with a deadline within 48h..."* mean the soft-rule shortcut fired.
   * Reasons that are LLM-generated (free-form sentences) mean the decider's LLM path was the deciding factor.

---

## Containment (15 min)

* **Single noisy matter — kill the channel without disabling the matter**:
  ```sql
  UPDATE matters SET proactive_surfacing_enabled = false
  WHERE id = '<matter_id>';
  ```
  Sub-task runner + initiative decider keep cycling for state maintenance, but every decision lands as `silent_update`. The user sees nothing surfaced; the workplan keeps current.

* **Quiet the matter for the rest of the day**:
  ```sql
  UPDATE matters
  SET max_proactive_messages_per_day = 0
  WHERE id = '<matter_id>';
  ```
  The hard-rule daily cap fires immediately (cap_hit → `queued_for_brief`). User still sees items in the daily brief; not in the live surface.

* **Tenant-wide spam, suspected hook misfire**: identify the trigger kind from the table query above, then disable the hook at its source. Hooks live in `cyrenza/matters/event_hooks.py` — comment out the `maybe_enqueue_for_*` call in the source router (vault, watchers, etc.) and redeploy. Less invasive than disabling async work entirely.

* **Drift alert says auto-dismiss spam is high**: customers are clearing without reading. The decider is producing low-quality surfaces. Don't disable; instead, raise the `surface_rate_ceiling` and `auto_dismiss_ceiling` thresholds temporarily to see signal stabilize, then investigate the prompt or the soft-rule shortcut. The thresholds live in `evaluate_drift_alerts()` keyword args — pin them via configuration if the change is durable.

* **Daily cap was raised by mistake**:
  ```sql
  UPDATE matters
  SET max_proactive_messages_per_day = 5
  WHERE max_proactive_messages_per_day > 10
    AND tenant_id = '<tenant>';
  ```
  5 is the default and a sensible re-floor.

---

## Recovery

* **Re-enable surfacing on the matter** once root-caused:
  ```sql
  UPDATE matters SET proactive_surfacing_enabled = true
  WHERE id = '<matter_id>';
  ```

* **Re-enable the hook** at its source after the bug is fixed.

* **Re-evaluate drift after one full day** — open the drift endpoint with `window_hours=24`. `surface_rate` should be back below 0.30; per-matter max should be back below the ceiling. If not, repeat triage with the next-most-likely cause.

* **Check that legitimate surfaces still flow**: not every silence is a healthy silence. After a containment that disabled surfacing, confirm at least one matter is still surfacing useful items (a known-active matter with a recent vault upload should produce a `surfaced_now` for the right reason). Otherwise the contain-everything path silently broke the proactive surface.

---

## Postmortem checklist

* [ ] Time to detect via drift alert vs first customer complaint (target: alert wins by a wide margin)
* [ ] Was the alert from the right rule? (over-surfacing vs auto-dismiss-spam vs per-matter-spam — they have different remediations)
* [ ] Did containment match the failure mode? (Hook disabled vs matter throttled vs cap re-floored)
* [ ] Did the daily-brief delivery surface still work for the affected tenant during containment? (Customers should have received items via brief even when live surface was off)
* [ ] Did any users churn or complain after the spam window? (Trust-loss is the real cost; track in CS)
* [ ] If the LLM was the deviator, capture an example prompt + response pair for the prompt-override review queue
* [ ] If a hook was the deviator, is its idempotency + back-pressure contract documented + tested?
* [ ] Update this runbook if a new diagnostic step was needed
* [ ] Did `cyrenza_async_work_queue_depth` stay sane during the spam? (If queue grew, the hook is firing too fast even before the decider; back-pressure at the hook layer)
