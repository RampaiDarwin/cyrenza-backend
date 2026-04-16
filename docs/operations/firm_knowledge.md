# Firm Knowledge Moat — Operator Runbook

Tranche 8. Three learning loops, each opt-in per tenant. This doc is
the operator reference for enabling them, monitoring health, and
troubleshooting.

## What each loop does

| Loop | Name | What it does | Gate |
|---|---|---|---|
| A | Artifact → Knowledge | Every finalized artifact auto-indexes into the tenant's RAG corpus tagged `source_type='firm_generated'` so future agents can cite prior work. | `tenant_quotas.firm_knowledge_auto_index` |
| B | Edit → Refinement | Workflow edits are clustered nightly; patterns become prompt-override candidates an admin approves. Approved candidates inject into every matching agent's system prompt. | Nightly scheduler, always-on engine; `tenant_quotas` flag gates outputs per-tenant. |
| C | Correction → Memory | A Haiku classifier watches for user corrections ("no, actually X") and persists them as `user_correction` memories with scope. Future conversations auto-recall them. | None — runs unconditionally. The regex pre-check (`_CORRECTION_MARKERS`) bounds cost; only messages with a correction-like surface marker reach the Haiku call. |

## Enabling a tenant

### Loop A + retention policy

```bash
curl -sS -X PATCH \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  https://.../v1/admin/firm-knowledge/settings \
  -d '{
    "auto_index": true,
    "retention_days": 365,
    "discoverable_by": "tenant_wide"
  }'
```

`discoverable_by`:
* `tenant_wide` — any user in the tenant can retrieve a prior
  artifact. Default. Right for most firms.
* `workspace_only` — only the workspace that produced the artifact.
  Right for firms with Chinese-wall workspaces.
* `creator_only` — only the originating user. Right for extremely
  sensitive content (litigation).

### Loop C — correction detector

Always on, no flag. Every user turn passes through
`detect_correction()` (Haiku classifier) gated by a regex pre-check
on the user message. No setup required.

## Monitoring

### Is Loop A actually indexing?

```promql
sum by (tenant_id, quality) (
  increase(cyrenza_firm_knowledge_artifacts_indexed_total[24h])
)
```

Expectation: for any tenant with `auto_index=True`, the counter
ticks at least once per artifact created. If zero for a tenant with
artifacts in the last 24h, check the ingest logs:

```
grep firm_knowledge_ingest_failed /path/to/log
```

Most common failure mode: embedding budget exhausted. The ingest
is self-healing (next artifact will retry); escalate only if the
budget is the problem.

### Is Loop B producing candidates?

```promql
sum by (tenant_id) (
  increase(cyrenza_edit_clusters_created_total[7d])
)
```

Expectation: any tenant with ≥ 5 similar workflow edits in the past
week produces at least one candidate. Zero for a tenant with heavy
edit activity suggests the clustering isn't firing — check:

```sql
SELECT tenant_id, COUNT(*)
FROM workflow_output_edits
WHERE created_at > NOW() - INTERVAL '7 days'
GROUP BY tenant_id;
```

If edits exist but no candidates, the nightly scheduler may be
paused. Check for:

```
grep tranche8_refinement_failed /path/to/log
```

### How many live overrides are in flight?

```promql
cyrenza_prompt_overrides_active
```

The gauge updates on every chat turn. A tenant with zero live
overrides has no Loop B effect yet (candidates exist but none
approved, or none ever produced).

### Correction detector health

```promql
sum by (tenant_id, scope) (
  increase(cyrenza_correction_memories_saved_total[24h])
)
```

## Capacity / cost

### Per-artifact cost of Loop A

Embedding a 5,000-word artifact ≈ 6,250 tokens ≈ $0.00013 at
text-embedding-3-small. Tenants producing 1,000 artifacts/month add
~$0.13/month in embedding costs. Negligible.

### Per-turn cost of Loop C

The correction classifier is a Haiku-tier call triggered only
when the user message contains at least one correction marker
(regex pre-check). On a tenant producing ~5,000 user turns/day:

* Estimate ~5% of turns trip the regex (conservative).
* 250 Haiku calls/day × ~$0.00025 per call ≈ $0.06/day.

This is why the feature is opt-in, not why it's not free.

### Per-night cost of Loop B

Clustering is pure Python. Refinement uses Haiku once per
sub-cluster → maybe 5-20 LLM calls per tenant per night. Negligible.

## Troubleshooting

### "Why isn't the agent citing prior work?"

1. Verify `auto_index=True` for the tenant.
2. Check whether any artifact has actually been indexed since the
   flag flipped:

   ```sql
   SELECT COUNT(*) FROM artifacts WHERE tenant_id = ...;
   ```

   Artifacts from BEFORE the flag flipped are NOT retroactively
   indexed. Only new artifacts.
3. Check discoverability: if `creator_only` and a different user is
   querying, the hit gets filtered out.
4. Check the `cyrenza_firm_knowledge_retrieval_hits_total` counter —
   if zero, the agent isn't finding firm hits (might be a query /
   relevance issue).

### "Prompt overrides are approved but agents aren't following them"

1. Check the override's `agent_id_pattern` — does it actually match
   the agent the user is hitting? The matcher supports exact,
   `*` (tenant-wide), and `industry:*` globs.
2. Check a live system prompt — the `## FIRM-SPECIFIC PREFERENCES`
   section should contain the override text.
3. Remember that "live" ≠ "followed verbatim". The override is
   prompt guidance; the model may weigh it against competing
   instructions.

### "Correction detector missed a correction"

1. Verify the regex pre-check matched. The user message must contain
   at least one of: *no,* / *not right* / *actually* / *wrong* /
   *incorrect* / etc.
2. Verify the classifier returned `is_correction=true`. LLM
   reliability isn't perfect — if the correction was implicit, the
   classifier may mark it negative.
3. Verify `confidence >= 0.3` — low-confidence detections are
   dropped.

### "Agent called `remember` for something trivial"

Expected sometimes; the tool description warns agents to use it
sparingly. If a specific agent abuses `remember`, tighten the
directive in that agent's YAML. Metrics:

```sql
SELECT agent_id, COUNT(*)
FROM tool_invocation_audit
WHERE tool_name = 'remember'
  AND created_at > NOW() - INTERVAL '7 days'
GROUP BY agent_id
ORDER BY 2 DESC;
```

## Rollback

Every loop can be turned off without code deploys:

* Loop A: PATCH `auto_index=false`. New artifacts stop indexing; old
  firm-generated chunks remain but retrieval still works. To purge,
  set `retention_days=1` and wait, or run the purge script (Tranche
  9 ships a dedicated endpoint).
* Loop B: reject all live overrides via the admin endpoint. Once
  `status='rejected'`, they're no longer injected. Candidates keep
  getting produced by the nightly job; leave them if useful for
  review, or delete via the migration.
* Loop C: not flag-rollbackable — the detector runs unconditionally.
  Existing `user_correction` memories remain in `memories` and are
  recalled into prompts. To stop recall for a tenant, delete the
  rows via the memory admin surface (Tranche 9). For a full rollback,
  revert the synthesis-time call to `detect_correction()`.

## Cross-refs

* [`docs/product/phases.md`](../product/phases.md) — flag inventory.
* [`docs/frontend/tranche-8-update.md`](../frontend/tranche-8-update.md) — FE update.
* [Migration 026](../../alembic/versions/026_firm_knowledge_moat.py) — schema changes.
