# Embedding-provider outage

**Owns:** `cyrenza/rag/embeddings.py`, Vault indexing and retrieval, Firm
Intelligence prior-deliverable retrieval, and the first stage of CRE capability
routing.

**Impact:** high. Source files remain in Vault and deterministic Deal state
remains available, but new semantic indexing and searches that require a fresh
embedding may fail. Cyrenza must report retrieval as inconclusive; it must not
translate an embedding failure into “no evidence” or “no firm precedent.”

## Supported providers

The configured `EMBEDDING_PROVIDER` may be OpenAI, Gemini, Ollama, or AWS
Bedrock. Check the active provider and its credential or endpoint first.
Changing to a provider with a different vector dimension requires rebuilding
the affected Weaviate collections; do not switch dimensions against a live
index.

## Confirm the failure

1. Check `/health` for the configured embedding provider and Weaviate.
2. Inspect provider errors and `cyrenza_embedding_call_duration_seconds`.
3. Check the pending Vault-ingestion queue and its failed/retry states.
4. Run one known Vault evidence query and one known Firm Intelligence prior-work
   query. Both must fail explicitly if verification cannot complete.
5. Check routing. When embeddings are unavailable, routing may use its bounded
   lexical or model-assisted fallback; the public identity must remain
   `cyrenza` and only a registered CRE capability may be selected.

## Contain

- Do not repeatedly drain a large ingestion backlog into a failing provider.
- Leave uploaded files durable in the pending-ingestion queue.
- Keep SQL-backed Deal state, native Review tables, Analysis, Decision and
  structured Firm Intelligence available where their required evidence is
  already present.
- Tell users that semantic evidence retrieval is temporarily unavailable. Do
  not state that Vault is empty or that the firm has no precedent.
- Do not bypass tenant embedding budgets or evidence permissions.

## Recover

1. Restore the configured provider or its credentials.
2. Verify a single embedding has the dimension expected by the current index.
3. Resume pending ingestion gradually and observe error rate and queue depth.
4. Confirm a file uploaded during the incident becomes searchable.
5. Confirm Firm Intelligence returns both typed records and prior deliverables.
6. Confirm the Verification-Before-Denial gate records a completed,
   query-scoped Firm Intelligence search.

## Re-index only when necessary

A credential or transient provider recovery does not require re-indexing. A
provider or model change that alters vector dimensions does. Rebuild from the
canonical PostgreSQL/Vault sources and validate representative Deal evidence
before restoring semantic retrieval to users.

## Post-incident checks

- No user received a categorical “no evidence” conclusion from a failed search.
- No source file was lost; every pending item completed or has a visible failure.
- Tenant and ethical-wall isolation remained enforced during degraded search.
- Firm Intelligence verification recovered across all permitted workspaces.
- The exact provider, duration, affected queues, and re-index decision are in
  the incident record.
