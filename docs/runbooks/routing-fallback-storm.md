# Runbook — Routing Fallback Storm

**Owns:** the agent routing layer (`cyrenza/agents/router.py`, `cyrenza/agents/routing_confidence.py`). The LLM-tiebreak fallback that used to live in a separate `_router_llm.py` module is now folded into `cyrenza/agents/router.py`.

**Risk class:** high severity, high visibility. Routing is the user's first impression of the platform. When it goes wrong, every prompt feels broken — even if the rest of the system is fine. The 2026-05 fix made every uncertain case escalate to the LLM tiebreak; the only legitimate fallback path is "embedding service down AND LLM tiebreak also down" (the dual-outage scenario, which is rare). A fallback **storm** — many requests hitting the alphabetic-first safety net — is therefore always a bug.

The pre-fix bug was: low-confidence prompts deterministically routed to "actuarial-modeling" (alphabetic first). If you see this symptom return, the fallback path has regressed.

---

## Symptoms

* Customers report "the wrong agent answered" repeatedly across different conversation topics
* The same agent (often alphabetically-first within a vertical) appears as the chosen agent at unusually high frequency in the agent-mix dashboard
* SSE `agent_routed` events show `source=fallback` rather than `source=embedding` or `source=llm_tiebreak`
* Routing decisions show `confidence_tier=low` on most turns

## Signals

* **Prometheus**
  * `cyrenza_routing_decision_total{source=...}` — distribution by source. `source=fallback` should be near-zero in normal operation. >2% sustained = action.
  * `cyrenza_routing_confidence_tier_total{tier=...}` — drift toward `tier=low` indicates either a corpus issue or an embedding issue.
  * `cyrenza_routing_decision_duration_seconds` — spikes can indicate LLM tiebreak overload.
* **Logs**
  * `routing_fallback_low_confidence` — emitted when fallback path fires (with top-3 scores for diagnostics)
  * `routing_llm_tiebreak_failed` — LLM tiebreak path failed; routing escalated to fallback
  * `embedding_health_degraded` — pre-checks before routing detected embedding service issues
* **Dashboards**
  * Per-tenant agent mix — sudden concentration on one agent_id is the canary
  * Routing audit table `routing_audit_row` — full decision trace for any single conversation

---

## Immediate triage (5 min)

1. **Confirm fallback rate.**
   ```promql
   sum by (source) (rate(cyrenza_routing_decision_total[5m]))
   ```
   If `source=fallback` is >2% of total, this is real. Note the window — sustained vs spike matters.

2. **Identify the failure path.** Three causes can produce a fallback storm:
   * **A.** Embedding service degraded (router can't even compute candidate scores)
   * **B.** LLM tiebreak failed (Gemini Flash classifier outage or quota exceeded)
   * **C.** Both A and B at the same time (the only scenario where fallback is *correct*)

   ```promql
   # Embedding: should be near-100% success
   sum by (outcome) (rate(cyrenza_embedding_call_total[5m]))
   # LLM tiebreak: should be near-100% success on the routing path
   sum by (outcome) (rate(cyrenza_routing_llm_tiebreak_total[5m]))
   ```

3. **Sample one fallback decision.**
   ```sql
   SELECT prompt_text, scores, decision_reason, agent_id, source
   FROM routing_audit
   WHERE source = 'fallback'
   ORDER BY created_at DESC
   LIMIT 5;
   ```
   The `scores` field shows the top-N candidate scores; `decision_reason` shows why the gate fired.

4. **Check tenant scope.** Is this one tenant or many?
   ```promql
   topk(5, sum by (tenant_id) (rate(cyrenza_routing_decision_total{source="fallback"}[5m])))
   ```

---

## Containment (15 min)

* **If embedding-only outage (cause A)**: this is the embedding-outage runbook scenario, but on the routing path. The LLM tiebreak should still work since it doesn't need embeddings — it reads the prompt + the agents' `routing_profile` text. Confirm `cyrenza_routing_llm_tiebreak_total` is firing and successful. If it is, the fallback storm should stop within minutes.

* **If LLM tiebreak outage (cause B)**: the Gemini Flash classifier is failing. Check Google AI Studio status. The fix path:
  * If embedding scores are fine, modify the gate temporarily so routing accepts the embedding's top score even at lower confidence than the normal threshold (admin override `routing_thresholds.medium=0.30` instead of 0.45).
  * The Haiku-tier tiebreak fallback path in `cyrenza/agents/router.py` can be enabled if Gemini is the issue.

* **If both down (cause C)**: this is the rare legitimate fallback. The fallback uses the top embedding score (smart fallback added 2026-05), only resorting to alphabetic-first when embedding has zero candidates. Communicate via status page; nothing to do but wait.

* **If neither A nor B and fallback is still firing**: this is a regression in routing logic. Pull the routing audit rows and look for `decision_reason='no candidates'` cases — that should be impossible unless the agent registry is empty. Confirm the registry loaded correctly at startup:
  ```bash
  curl -s http://localhost:8000/health | jq '.agent_registry.count'
  ```
  Should be ~195. If it's 0 or low, the registry didn't load — see deploy logs for `agent_registry_load_failed`.

---

## Recovery

* **Embedding restored**: routing returns to embedding-primary within seconds; fallback rate drops to baseline.
* **LLM tiebreak restored**: routing flow returns to normal. If the threshold was lowered for containment, restore it.
* **Registry issue**: redeploy with verified registry load. Existing conversations stay on whatever agent they got; new conversations route correctly once the registry reloads.

---

## Postmortem checklist

* [ ] Did the smart fallback (top-embedding-score) fire as expected, or did it land on alphabetic-first? Alphabetic-first is the safety net; it firing more than rare = the design's wrong, escalate to engineering.
* [ ] Was the LLM tiebreak escalation path exercised? The routing-confidence design says every uncertain case must hit LLM tiebreak — confirm that held.
* [ ] How many conversations got mis-routed? Sample 10 from `routing_audit` during the incident window and judge whether the chosen agent was reasonable.
* [ ] Did `routing_ambiguous` SSE events fire for genuinely ambiguous prompts (multi-agent disambiguation UI)? If not, that's a UX gap.
* [ ] Are there agents whose `routing_profile` text needs improvement? A pattern of low-confidence routing on the same prompt class often points to weak profile text on the receiving agent.
* [ ] Update this runbook with any diagnostic that wasn't already documented.
* [ ] If the fallback path fired more than 100 times during the incident, file a postmortem-grade investigation of cosine-score distribution.
