# Runbook — Reviewer Outage / Drift

**Owns:** the editorial reviewer pipeline (`cyrenza/tools/artifact_synthesis/reviewer.py`) and its 35 reviewer YAMLs (1 generic + 8 vertical + 26 archetype-specialist).

**Risk class:** medium severity, low blast radius. The reviewer is **fail-open by design** — outages produce `review_status='not_reviewed'` artifacts that still ship. Customers see the "not reviewed" banner; the artifact is still usable. The serious failure mode is *silent drift* — the reviewer keeps running but its pass rate degrades, which is harder to spot.

---

## Symptoms

* Customer reports a stream of artifacts marked "Review pending" or "Not reviewed" in the UI
* `review_status='not_reviewed'` count climbs in the artifact dashboard
* Reviewer pass-rate falls below the 8-week rolling baseline (drift detection fires `reviewer_drift` alert at 2σ)
* The "Issues banner" stops appearing on artifacts where it usually would
* Synthesis retries spike (because reviewer is rejecting on `passed=False`+blocking but the retry can't recover)

## Signals

* **Prometheus**
  * `cyrenza_artifact_reviewer_failure_class_total{class=...}` — distribution by failure class. Watch the rate; investigate any class that spikes.
  * `cyrenza_reviewer_pass_rate{reviewer_id=...}` — rolling pass rate per reviewer. Compare to baseline.
  * `cyrenza_reviewer_tier_used_total{tier=...}` — confirms tier escalation working as expected.
* **Logs** (structlog, JSON in production)
  * `reviewer_setup_error` — registry lookup failed; deploy bug
  * `reviewer_outage` — upstream LLM provider error
  * `reviewer_archetype_specialist_missing` — debug-level only; phased rollout is intentional
  * `reviewer_industry_specialist_missing` — warning-level; vertical reviewer absent (deploy bug)
* **Dashboards**
  * Artifact review rollup `/v1/admin/review-rollup/{tenant_id}` — per-reviewer pass-rate vs baseline
  * Drift alerts in PagerDuty / Slack ops channel

## Failure classes — what each one means

| Class | Cause | Triage |
|---|---|---|
| `yaml_missing` | A reviewer YAML expected by the registry is not loaded | Deploy bug. Confirm `_system/reviewer.yaml` (the generic fallback) exists in the deployed image. Other reviewer YAMLs (`reviewer_finance`, `reviewer_legal_litigation`, etc.) are NICE-to-have; the generic must be present. |
| `outage` | Upstream LLM provider error during reviewer call | Check Anthropic / OpenAI status. Confirm fail-open works (see below). |
| `parse_failed` | Reviewer's JSON output didn't parse | Could be a model regression or a malformed prompt. If isolated to one tier, escalate to expert-tier and gather samples. |
| `contradictory_verdict` | `passed=False` with no blocking/major issues — reviewer's logic broke | Sample the failed verdict bodies. Likely a prompt-template regression. |
| `industry_specialist_missing` | A vertical reviewer expected to ship is absent | Deploy bug. Ship the missing YAML. |

---

## Immediate triage (5 min)

1. **Pull the failure-class distribution for the last 60 minutes.**
   ```promql
   sum by (class) (rate(cyrenza_artifact_reviewer_failure_class_total[1h]))
   ```
   The dominant class points to the issue.

2. **Check upstream LLM provider status.** Reviewer defaults to Sonnet (advanced) for most types and Opus (expert) for high-stakes. If both providers are down, the reviewer can't run regardless of our code.

3. **Confirm the fail-open contract is holding.** Even during an outage, artifacts must SHIP — they just ship with `review_status='not_reviewed'`. Run a quick query:
   ```sql
   SELECT review_status, count(*)
   FROM artifacts
   WHERE created_at > NOW() - INTERVAL '1 hour'
   GROUP BY review_status;
   ```
   `failed` should be near zero. `not_reviewed` may be elevated. `passed` will be lower than usual.

4. **Pull a recent failure case for inspection.** Grab one `tool_audit` row where `tool_name='_call_reviewer'` and inspect the input + raw output. Most issues are obvious from one sample.

---

## Containment (15 min)

* **If upstream provider outage**: confirm fail-open. Do not retry — the existing path already retries once at escalated tier. Communicate ETA via status page.

* **If `yaml_missing`**: the generic `_system/reviewer.yaml` must be present. If it's not, redeploy with verified `_system/` directory. If specialist YAMLs are missing, the system silently falls through to the generic — not an emergency, but the deploy still needs fixing.

* **If `parse_failed` at scale**: temporarily flip the reviewer tier override to force expert (Opus) for the affected artifact types. Opus output is more rigorous and less likely to malform.
  ```bash
  # Set via reviewer_tier_map setting (JSON):
  REVIEWER_TIER_MAP='{"credit_memo": "expert", "fairness_opinion": "expert"}'
  ```

* **If `contradictory_verdict` at scale**: this is a reviewer-prompt regression. Roll back the most recent reviewer-prompt change. The override is in `cyrenza/tools/artifact_synthesis/reviewer.py` `_REVIEW_USER_TEMPLATE` and `_REVIEWER_SYSTEM_PROMPT`.

---

## Recovery

* **Provider outage**: wait. The fail-open path covers customers. Once provider recovers, pass-rate returns to baseline within ~10 min as new artifacts come in.
* **Deploy bug**: redeploy with the fix. New artifacts pick up the corrected reviewer immediately; older `not_reviewed` artifacts stay as-is (re-review on demand is not yet supported — see open issue).
* **Drift**: drift is not an outage. Investigate the root cause (prompt change? model update? new artifact type?), update the baseline if appropriate, or fix the regression.

---

## Postmortem checklist

* [ ] Did the fail-open contract hold? (No artifacts blocked from shipping due to reviewer failure)
* [ ] Did the FE banner fire as expected for `not_reviewed` artifacts?
* [ ] Did `passed=False` ever ship during the outage window? (It must not — fail-open should flip to `passed=True+parse_failed=True`)
* [ ] Was the drift detector ahead of the customer report? (Proactive vs reactive)
* [ ] Did synthesis retry behaviour escalate tiers correctly?
* [ ] Did `cyrenza_artifact_reviewer_failure_class_total` cleanly attribute the failure class? If a new mode appeared, add it to `_record_reviewer_failure_class`.
* [ ] Update this runbook with any triage step that surfaced a new diagnostic.
* [ ] Update `tests/test_tranche10_reviewer.py` with a regression test if the failure class wasn't already covered.
