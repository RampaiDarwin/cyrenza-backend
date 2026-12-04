# Entity-graph backfill — operational runbook

## When to run

- **New tenant with pre-C1 vault history.** Any tenant whose `VaultFileRow`s
  were created before Tier C1 shipped won't have
  `DocumentEntityMentionRow` entries, so those files are invisible to
  `vault_entity_search` and to the entity enrichment on
  `vault_analyze_corpus` runs. Run the backfill once per affected
  tenant to retrofit the graph.
- **After a classifier schema change.** If we widen the entity types
  (e.g. add `jurisdiction_code` or `matter_party`) the old rows no
  longer cover the new surface. Re-run with `--no-skip-existing` to
  force a clean reprocess.
- **Not for fresh tenants.** The ingest-time hook in
  `cyrenza/vault/ingestion_task.py` covers every new upload. Only
  run the backfill when there's a retroactive surface to populate.

## Safety gates

The script is **idempotent** — `extract_and_store_entities` deletes
any prior rows for a document before inserting fresh. Re-running is
safe.

It also **rate-limits** against the shared `(anthropic, standard)`
capacity limiter, so a 10K-file backfill doesn't starve live
tool-call traffic. The limiter is process-wide; if a dev pod is
actively serving chat requests, the backfill queues behind them.

## Cost estimate

Each file runs one Haiku call at ~200–500 input tokens
(content preview) + ~200–500 output tokens (JSON entity list).
At Haiku pricing (~$1/M in, ~$5/M out) that's roughly
**$0.0001 per file**, so:

| Corpus size | Approximate cost |
|---|---|
| 1 000 files | $0.10 |
| 10 000 files | $1 |
| 50 000 files | $5 |
| 100 000 files | $10 |

Approximate. Re-runs without `--no-skip-existing` cost $0 on
already-backfilled rows (`--skip-existing` is default on).

## Running the script

Always dry-run first on a small slice:

```bash
python scripts/backfill_document_entities.py \
    --tenant-id <tenant-uuid> \
    --dry-run \
    --limit 50
```

Output shape (success):

```
tenant=<uuid> candidates=50 limit=50 dry_run=True skip_existing=True
done ok=50 empty=0 errors=0 entities=0
```

If candidates=0, the tenant already has complete entity coverage
or all rows have been filtered by status / deleted_at / workspace.

Then a real run:

```bash
python scripts/backfill_document_entities.py \
    --tenant-id <tenant-uuid> \
    --limit 5000 \
    --batch-size 25
```

Progress prints every `--batch-size` files. Run during off-peak
hours (3am tenant-local) to avoid contending with live tool calls.

## Arguments

| Arg | Default | Notes |
|---|---|---|
| `--tenant-id` | — (required) | Tenant UUID to backfill. |
| `--workspace-id` | None | When set, restrict to one workspace. Useful for incrementally rolling out per-workspace. |
| `--limit` | `1000` | Max files processed this run. Safe to re-run — `--skip-existing` makes the second run a no-op on already-processed rows. |
| `--batch-size` | `25` | How often to `COMMIT`. Smaller = safer on crash, slower. |
| `--dry-run` | False | Print what would happen; no DB writes, no LLM calls for dry. |
| `--no-skip-existing` | False | Force reprocess files that already have entity rows. Use after a classifier schema change. |

## Failure recovery

The script is re-runnable safely:

- **Interrupted mid-run** (SIGTERM, network blip): re-run same
  command. Already-committed batches stay; `--skip-existing` skips
  them automatically.
- **Reader error on a specific file** (corrupt PDF, missing blob):
  logged per file, doesn't kill the batch. Investigate after the
  main run finishes.
- **Haiku rate-limit / 429**: the capacity limiter enforces a hard
  ceiling against the shared `(anthropic, standard)` pool, so the
  script naturally backs off. If Anthropic returns 429 anyway,
  `extract_and_store_entities` catches it and returns an empty
  list — the file is counted as "no entities extracted" rather
  than failing the batch. Re-run with `--no-skip-existing` if you
  want those files retried.

## Verification

After the backfill completes:

```bash
# Count backfilled rows.
psql -c "SELECT COUNT(*) FROM document_entity_mentions
         WHERE tenant_id = '<tenant-uuid>';"

# Pick one known entity and verify vault_entity_search returns
# expected documents. This can be done via the chat endpoint using
# the vault_entity_search tool from a CRE specialist.
```

If the corpus-level DOCX produced by `vault_analyze_corpus` after
backfill still shows an empty "Top Entities" section, double-check:

1. `top_entities_across_documents` filter of
   `min_mentions=2` — singleton entities are excluded by design.
2. The tenant's files aren't all in a non-matching workspace
   (the corpus-entity join filters on tenant_id only, but file-row
   visibility is tenant + workspace).
