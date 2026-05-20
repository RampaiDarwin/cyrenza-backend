# Runbook — Embedding Service Outage

**Owns:** the embedding pipeline (`cyrenza/rag/embeddings.py` and consumers in `cyrenza/rag/ingestion.py`, `cyrenza/tools/firm_knowledge_check.py`, `cyrenza/agents/router.py`).

**Risk class:** high severity, broad blast radius. The embedding service powers vault search, firm knowledge retrieval, the routing classifier's first stage, and document ingestion. If embeddings are down: agents can't find vault content, the routing system loses its primary signal, and new uploads get stuck in the pending-ingestion queue.

We use **OpenAI text-embedding-3-small** in production. There is no fallback embedding provider today — that's a known gap and tracked separately.

---

## Symptoms

* Customer reports "the agent says the vault is empty" on conversations where vault has content
* Recently uploaded files don't appear in search for >5 minutes
* Routing decisions feel wrong — agent picks default or odd choices
* `firm_knowledge_check` returns no hits even on tenants with substantial firm corpus
* Pending-ingestion queue depth climbs steadily

## Signals

* **Prometheus**
  * `cyrenza_embedding_call_total{outcome=...}` — error rate vs success rate. >5% errors over 5 min = action.
  * `cyrenza_embedding_call_duration_seconds` — p99 latency. Spike often precedes total outage.
  * `cyrenza_pending_ingestion_queue_depth` — should drain continuously; growing depth = embeddings stalled.
  * `cyrenza_vault_search_duration_seconds` — vault search latency. Spikes when embedding cache misses + slow embedding service.
* **Logs**
  * `embedding_call_failed` — direct OpenAI failures
  * `pending_ingestion_blocked` — ingestion worker can't proceed
  * `firm_knowledge_check_embed_failed` — confirms downstream impact
  * `routing_embedding_failed` — confirms router degraded
* **Dashboards**
  * Vault search hit rate per tenant — should be >0 most hours; sudden drop to 0 is the canary
  * OpenAI status page (https://status.openai.com)

---

## Immediate triage (5 min)

1. **Confirm scope: OpenAI-side or our-side?**
   ```promql
   sum by (outcome) (rate(cyrenza_embedding_call_total[5m]))
   ```
   If errors are concentrated in `outcome=upstream_error`, it's OpenAI. If `outcome=quota_exceeded`, it's us hitting our own limit.

2. **Check OpenAI status.** https://status.openai.com — embedding outages are usually region-specific.

3. **Check tenant impact.** Is it one tenant or all?
   ```promql
   topk(10, sum by (tenant_id) (rate(cyrenza_embedding_call_total{outcome="upstream_error"}[5m])))
   ```

4. **Check pending-ingestion queue depth.**
   ```sql
   SELECT count(*) FROM pending_ingestion WHERE status = 'pending';
   ```
   Steadily growing → embedding worker is stuck.

5. **Verify routing's degradation path.** When embeddings fail, the router should escalate to the LLM tiebreak (Gemini Flash classifier). Confirm:
   ```promql
   sum by (source) (rate(cyrenza_routing_decision_total[5m]))
   ```
   `source=llm_tiebreak` should be elevated, NOT `source=fallback`. If `source=fallback` is high, the router's escalation path is broken — see `routing-fallback-storm.md`.

---

## Containment (15 min)

* **If OpenAI-side outage**:
  * Do NOT keep retrying ingestion at full rate — burns retry quota and inflates the post-recovery backlog. Reduce ingestion worker concurrency to 1 (or pause entirely):
    ```bash
    # Pause ingestion worker via feature flag
    PENDING_INGESTION_PAUSED=true  # restart workers
    ```
  * Verify routing continues via LLM tiebreak (it should — every uncertain case escalates, not falls back, since the 2026-05 routing fix).
  * Communicate via status page: "Vault search is degraded due to upstream embedding service outage. Existing context still works; new uploads will resume indexing once OpenAI recovers."

* **If quota exhausted**:
  * Increase the daily OpenAI embedding budget in tenant config (admin endpoint `/v1/admin/quotas/embedding-budget/{tenant_id}`).
  * If it's tenant-specific abuse: rate-limit the offending tenant via `cyrenza_embedding_budget_observation` alert and contact them.

* **If single tenant impact**:
  * Likely a tenant-level rate limit hit. Check `tenant_quotas` for that tenant.
  * Surface a clear error to the user via the SSE banner, not a silent degradation.

---

## Recovery

* **OpenAI recovers**: re-enable ingestion worker at full concurrency. Pending queue drains naturally; verify queue depth returns to baseline within 30 min for a typical backlog. If queue is huge (>10k), increase worker count temporarily.
* **Quota raised**: requests resume immediately. Monitor budget usage to confirm we're not back at the cap within an hour.
* **Recently-uploaded files**: re-verify a sample of files uploaded during the outage are searchable. They should be — the ingestion queue retries on its own. If a file is stuck, check the DLQ:
  ```sql
  SELECT * FROM pending_ingestion WHERE attempts >= 3 AND status = 'failed' ORDER BY updated_at DESC LIMIT 20;
  ```

---

## Postmortem checklist

* [ ] Time to detect via metric alert vs first customer report
* [ ] Did the routing system fall through cleanly to LLM tiebreak? (No `source=fallback` storm)
* [ ] Did `firm_knowledge_check` fail-open or hard-fail? (Should fail-open with empty result; agent reports "no prior firm work")
* [ ] Did pending-ingestion DLQ catch any genuine failures vs transient retries?
* [ ] Did any artifacts ship referencing stale embeddings? (Should not — synthesis paths don't directly call embeddings)
* [ ] Was the customer-facing message accurate? (Yes/no with a one-line reason)
* [ ] Vendor incident report URL and our action items from it
* [ ] Update this runbook if a new diagnostic step was needed
* [ ] Open issue for fallback embedding provider if not already tracked — single-vendor dependency on a critical path is a structural risk
