# Watchers Operator Runbook — Tranche 9 9B

**TL;DR:** The watcher engine ticks every 60 seconds, walks every
active watcher, dispatches to the per-type handler, and writes a
`WatcherFiringRow` whenever a condition matches. Users can opt in
to email / Slack amplification for high-severity firings.

## Four watcher types

| Type | Trigger | Shipped |
|---|---|---|
| `topic_change` | rag_query / web_search diff | ✓ |
| `deadline` | N days before a date | ✓ (also auto-registered by deadline extraction) |
| `market_data` | threshold crossing | ✓ (feed clients are tenant-registered; `stub_feed` is the dev default) |
| `document_event` | connector sync event | ✓ (push-driven; connectors call `notify_event`) |

## Enabling

Global flag: `settings.watchers_enabled` (default True). The tick
runs every minute.

Per-tenant opt-in knobs:

* `watcher_email_for_high_severity` — fan out high-severity firings
  via the tenant's SMTP config.
* `watcher_slack_for_high_severity` — fan out via the tenant's
  Slack adapter.
* `deadline_extraction_enabled` — Haiku classifier during vault
  ingestion auto-creates `deadline` watchers. Costs ~$0.0002 per
  ingested document.

## Metrics

```promql
# Per-tenant firing rate by type + severity
sum by (tenant_id, watcher_type, severity) (
  increase(cyrenza_watcher_fired_total[24h])
)

# Notification channel health
sum by (channel, severity) (
  increase(cyrenza_notification_dispatched_total[24h])
)

# Deadlines extracted
sum by (tenant_id) (
  increase(cyrenza_deadline_extracted_total[24h])
)
```

## Common operations

### Enabling deadline extraction for a law-firm tenant

```bash
# Flip the global flag (Tranche 9 — per-tenant is Tranche 10).
export DEADLINE_EXTRACTION_ENABLED=true
# restart the server
```

Newly ingested files get scanned; existing files do NOT retroactively
extract. Re-uploading is the only way to populate
`vault_files.extracted_deadlines` for legacy content.

### Creating a watcher from the admin CLI

Users create watchers via `POST /v1/watchers`. Admins can create
tenant-wide watchers on behalf of a user:

```bash
curl -X POST -H "Authorization: Bearer $ADMIN_TOK" \
  -H "Content-Type: application/json" \
  https://.../v1/watchers \
  -d '{
    "watcher_type": "topic_change",
    "label": "SEC 2030 ETF guidance",
    "schedule_cron": "0 */4 * * *",
    "config": {
      "query": "SEC guidance ETF share classes 2030",
      "sources": ["web_search"],
      "min_change_ratio": 0.25
    }
  }'
```

### Ack-ing firings

Firings surface via `GET /v1/watchers/firings?unacked=true`. A user
acks by calling `POST /v1/watchers/firings/{id}/ack`. Acked firings
stay in the table for audit (`ack_status='acked'`) but drop off the
notifications feed.

## Troubleshooting

### "My deadline watcher fires on every tick"

The handler tracks which `alert_days` have already fired via
`last_state_hash`. If the hash is being wiped (migration, manual
SQL), firings repeat. Check:

```sql
SELECT id, last_state_hash, last_fired_at
FROM agent_watchers
WHERE id = '<watcher_id>';
```

`last_state_hash` should be `"14"` after the 14-day alert fires,
then `"14,7"` after 7-day, then `"14,7,1"`, then `"14,7,1,past_due"`
if the deadline passes.

### "No watcher is firing"

1. Check `settings.watchers_enabled` — if False, the engine tick is
   a no-op.
2. Check scheduler logs for `watcher_tick_complete` in the last
   few minutes.
3. Verify the watcher is `active=True`.
4. For `topic_change`, the very first tick establishes a baseline
   without firing — this is by design. Subsequent ticks fire on
   material diff.

### "Bound workflow isn't running automatically"

Tranche 9 persists the binding on the firing (`workflow_id`,
`workflow_params`, `workflow_run_pending=True`) but does NOT
auto-execute. The FE surfaces a "Run this workflow" action. The
async auto-execute worker ships in Tranche 10.

### "Document event fired for the wrong watcher"

Document event watchers match on `(connector, event)` plus
optional `filter_match`. Verify the filter is strict enough:

```sql
SELECT config FROM agent_watchers
WHERE watcher_type = 'document_event'
  AND tenant_id = '<tenant>';
```

Empty `filter_match` matches EVERY event of that type. Add
filter keys (e.g. `{"period": "FY26Q1"}`) to narrow.

## Rollback

* Whole subsystem: `settings.watchers_enabled=False` + restart.
  Existing watcher rows stay intact; no firings happen.
* Single watcher: `DELETE /v1/watchers/{id}` (soft delete, sets
  `active=False`).
* Deadline extraction: `settings.deadline_extraction_enabled=False`
  stops future extractions. Existing `extracted_deadlines` arrays
  and auto-registered deadline watchers stay — delete them
  manually if they're noise.

## Cross-refs

* [`docs/frontend/tranche-9-update.md`](../frontend/tranche-9-update.md) — FE contract.
* [Migration 027](../../alembic/versions/027_proof_and_proactive.py) — schema.
