# Runbook — Multi-Agent Coordination Failure

**Owns:** the agent-to-agent coordination surface (`cyrenza/tools/delegate_agent.py`, `cyrenza/models.py::AgentConsultationRow`, the `[CONSULT:...]` marker registry in `cyrenza/tools/artifact_synthesis/provenance.py`, and the Phase H async loop's interaction with delegation in `cyrenza/matters/event_hooks.py::maybe_enqueue_for_delegation_complete`).

**Risk class:** medium severity, deliverable-quality blast radius. When delegation works, a specialist agent gets a sharper answer by consulting a sibling specialist (e.g. `legal_litigation` consults `legal_corporate` on a contract clause). When delegation fails, the calling agent either:
  * Answers without the consultation (silent quality drop), or
  * Hangs / times out (visible failure with bad UX), or
  * Loops infinitely (delegate calls delegate calls delegate — capped at depth 2 by design).

The Phase H async loop adds a wrinkle: a delegation completing fires a `delegation_complete` trigger on the matter, which kicks an async cycle. If delegations are failing, the cycle never fires — and proactive surfacing on the matter goes silent for that pathway.

---

## Symptoms

* `[CONSULT:...]` markers stop appearing in artifacts on a class of agent that previously used them
* Customer reports "the agent gave a thinner answer than usual" on multi-disciplinary work
* `delegate_agent` tool calls timing out
* `agent_consultations` table not growing during periods that previously had consultations
* Async surfacing on matters that involve delegation has dropped to zero

## Signals

* **Prometheus**
  * `cyrenza_tool_invocation_total{tool_name="delegate_agent", outcome="success|error|timeout"}` — outcome distribution
  * `cyrenza_tool_invocation_duration_seconds{tool_name="delegate_agent"}` — p99 spikes precede timeouts
  * `cyrenza_delegation_depth_exceeded_total` — depth ceiling hits (should be near-zero)
* **Logs (structlog)**
  * `delegate_agent_max_depth_exceeded` — depth-2 ceiling hit
  * `delegate_agent_failed` — the inner agent loop errored
  * `delegate_agent_timeout` — wall-clock timeout (default 90s)
  * `phase_h_delegation_complete_hook_failed` — the post-delegation matter hook errored
* **DB queries**
  * Recent consultation activity:
    ```sql
    SELECT count(*) AS consultations,
           count(DISTINCT from_agent_id) AS distinct_callers,
           min(created_at), max(created_at)
    FROM agent_consultations
    WHERE tenant_id = '<tenant>'
      AND created_at > now() - interval '24 hours';
    ```
  * Delegation failure pattern by `from_agent → to_agent`:
    ```sql
    SELECT from_agent_id, to_agent_id, status, count(*)
    FROM agent_consultations
    WHERE tenant_id = '<tenant>'
      AND created_at > now() - interval '24 hours'
    GROUP BY from_agent_id, to_agent_id, status
    ORDER BY count DESC;
    ```

---

## Immediate triage (5 min)

1. **Are delegations being attempted at all?**
   ```promql
   sum by (outcome) (rate(cyrenza_tool_invocation_total{tool_name="delegate_agent"}[15m]))
   ```
   * Zero attempts and zero errors → the calling agents stopped trying. Likely a registry / spec issue (see step 4).
   * Many attempts, all `outcome="error"` → systemic failure in the inner agent loop.
   * Many attempts, mostly `outcome="timeout"` → upstream LLM provider slowness; cross-check with `cyrenza_llm_provider_call_duration_seconds`.

2. **Is one calling agent the source, or all callers?**
   ```sql
   SELECT from_agent_id, count(*) FILTER (WHERE status = 'failed') AS failures,
          count(*) AS total
   FROM agent_consultations
   WHERE tenant_id = '<tenant>'
     AND created_at > now() - interval '6 hours'
   GROUP BY from_agent_id
   ORDER BY failures DESC;
   ```

3. **Is one target agent the source?** Same query grouped by `to_agent_id`. If a single `to_agent` is failing for every caller, that agent's spec / system-prompt / tool config is the problem.

4. **Spec sanity check**: is the target agent registered and loaded?
   ```bash
   curl /v1/agents \
     -H "Authorization: Bearer <admin_jwt>" | jq '.[] | select(.id == "<to_agent>")'
   ```
   If empty, the YAML didn't load (parse failure on startup). Check `cyrenza/agents/registry.py` log line `agent_spec_load_failed`.

5. **Depth-ceiling hits**: if depth-2 ceiling is firing, an agent is calling itself transitively. Inspect:
   ```sql
   SELECT id, from_agent_id, to_agent_id, depth, status, error
   FROM agent_consultations
   WHERE tenant_id = '<tenant>'
     AND depth >= 2
     AND created_at > now() - interval '6 hours'
   LIMIT 20;
   ```

---

## Containment (15 min)

* **Single bad target agent — disable delegation TO it**:
  Edit the agent's YAML to remove it from the allowable consultation list (or set its `allow_consultation_from: []` if the spec uses it). Redeploy.
  *Less invasive option*: use the admin prompt-override surface to push a tenant-scoped override that strips `delegate_agent` from the calling agent's tools temporarily.

* **Single bad caller — strip its delegation**:
  ```bash
  # POST a tenant prompt override removing delegate_agent from the agent's tool list
  curl -X POST /v1/admin/firm-knowledge/prompt-overrides \
    -H "Authorization: Bearer <admin_jwt>" \
    -d '{
      "tenant_id": "<tenant>",
      "agent_id": "<from_agent>",
      "patch": {"strip_tools": ["delegate_agent"]}
    }'
  ```
  Caller falls back to single-agent answer. Quality dips but no hangs.

* **Systemic LLM provider slowness causing delegation timeouts**: the inner agent loop uses the same LLM providers as the outer loop. Cross-check with `routing-fallback-storm.md` and consider tightening the delegation timeout temporarily so failed delegations fail fast and the calling agent answers without the consultation rather than hanging.

* **Depth-loop bug**: if delegation depth = 2 hits are climbing, it's almost always a spec mistake (agent A says "consult B for X", agent B says "consult A for X"). Edit one of the two specs to remove the loop. The depth-2 ceiling is a backstop, not a fix.

* **Phase H delegation hook is failing** (`phase_h_delegation_complete_hook_failed`): the hook just enqueues a trigger; failure here doesn't break delegation itself, only the async-surface. Disable the hook temporarily by commenting out `maybe_enqueue_for_delegation_complete` in the delegate-agent handler if it's noisy. The matter will lose its delegation-complete trigger but vault uploads + watchers + deadlines still kick the loop.

---

## Recovery

* **Re-enable the disabled target / caller** once the spec is fixed and CI green.
* **Confirm consultations are recorded again**:
  ```sql
  SELECT count(*) FROM agent_consultations
  WHERE tenant_id = '<tenant>' AND created_at > now() - interval '1 hour';
  ```
* **Confirm the rendered output cites correctly**: an artifact produced post-recovery that uses delegation should carry a `[CONSULT:consultation_id:from_agent:to_agent]` marker in the visible response and a `## Consultations` appendix in the rendered file. Look at `tools/artifact_synthesis/provenance.py::MARKER_REGISTRY` if the marker doesn't appear — that's a separate failure class from delegation itself.
* **Re-evaluate matter async-surface**: after delegation recovery, matters that involve delegation should resume getting `delegation_complete` triggers and produce normal sub-task cycles. Check `/v1/admin/async-work/queue` for fresh items.

---

## Postmortem checklist

* [ ] Was the failure mode visible (timeout / error) or silent (skipped consultation)? Silent failures are worse for trust.
* [ ] Did the depth-2 ceiling fire as a backstop? (If yes, a spec loop was the root cause.)
* [ ] Did the calling agent gracefully degrade to "answer without consultation" when delegation failed, or did it hang for the user? (Goal: graceful degradation.)
* [ ] Were the affected artifacts already shipped to customers? (If yes, do they need a re-run? CONSULT markers being absent from a shipped artifact may or may not be a quality issue depending on the agent.)
* [ ] Did `[CONSULT:...]` markers in older artifacts still resolve correctly post-recovery? (`artifact_provenance` rows persist; consultation_id is stable.)
* [ ] Did the Phase H matter async-surface lose any triggers during the outage? (Vault uploads + watchers should have continued; only `delegation_complete` triggers were affected.)
* [ ] Update this runbook with the specific spec loop / target failure / timeout pattern that caused the incident.
* [ ] Open an issue if a calling agent's spec should grow a "consult fallback" pattern — instead of hanging on a target failure, fall back to a different specialist.
* [ ] Add a regression test asserting the calling agent degrades gracefully when its delegation target fails.
