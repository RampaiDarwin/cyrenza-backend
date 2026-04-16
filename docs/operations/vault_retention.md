# Vault Retention Runbook — 30-Day GDPR Deletion Path

**TL;DR:** When a user requests account deletion, their data is
held for exactly 30 days, then purged by the scheduler. This doc is
the operator's reference for verifying the path works and
investigating anomalies.

## The retention window

Source: `cyrenza/security/data_purge.py::DELETION_RETENTION_DAYS`.

Pinned at **30 days** — tested in
`tests/test_vault_retention.py::test_retention_constant_is_30_days`.
A silent change trips the test and the build.

## The lifecycle

1. User (or admin) calls ``POST /v1/gdpr/delete`` →
   ``schedule_data_purge`` sets the user's ``status`` to
   ``deletion_pending`` and stamps ``deletion_requested_at``.
2. User can revoke within 30 days via ``POST /v1/gdpr/cancel`` →
   ``cancel_data_purge`` flips status back to ``active``.
3. Scheduler tick (``scheduler/runner.py``) calls
   ``check_and_run_pending_purges`` periodically. It selects every
   user where ``status = 'deletion_pending'`` AND
   ``deletion_requested_at <= NOW() - INTERVAL '30 days'``.
4. For each matched user, ``execute_data_purge`` acquires the
   per-user purge lock (Phase 7 B4), cascades delete across
   conversations, messages, artifacts, vault files, vector-store
   chunks, folders, memories, API keys, and the user row. Usage
   events are anonymised, not deleted.
5. A ``security_events`` row with ``event_type='account.purged'``
   and ``immutable=True`` is written — kept through any future
   audit-log sweep.

## Verification queries

### The retention boundary (Postgres)

```sql
-- Users pending deletion, age of request.
SELECT
  id,
  email,
  deletion_requested_at,
  NOW() - deletion_requested_at AS age,
  (NOW() - deletion_requested_at > INTERVAL '30 days') AS past_retention
FROM users
WHERE status = 'deletion_pending'
ORDER BY deletion_requested_at ASC;
```

Anything in the result where ``past_retention = true`` and
``deletion_requested_at`` is more than ~1 hour old should have been
processed by the scheduler. If it's still there, see Troubleshooting
below.

### Are purges actually running?

```sql
SELECT
  DATE_TRUNC('day', created_at) AS day,
  COUNT(*) AS purges
FROM security_events
WHERE event_type = 'account.purged'
  AND created_at > NOW() - INTERVAL '30 days'
GROUP BY 1
ORDER BY 1 DESC;
```

## Troubleshooting

### A user is stuck in ``deletion_pending`` past retention

1. Check scheduler logs for ``check_and_run_pending_purges`` entries
   in the last 24h — scheduler may be paused.
2. Check for a stuck purge lock:
   ```sql
   SELECT user_id, acquired_at, reason
   FROM purge_locks
   WHERE user_id = '<USER_ID>';
   ```
   If present and older than the reconciler lease, the reconciler
   will release it automatically; force-clear only as last resort.
3. Check ``security_events`` for failed purge attempts:
   ```sql
   SELECT * FROM security_events
   WHERE resource_type = 'user' AND resource_id = '<USER_ID>'
   ORDER BY created_at DESC
   LIMIT 10;
   ```

### A user expected to keep their data but lost it

Check ``deletion_requested_at`` on the (now-deleted) user row — the
``account.purged`` row in ``security_events`` carries the counts and
the original request timestamp. GDPR requires the purge record
survives the data itself, so the audit trail is always recoverable.

## Code paths

* `cyrenza/security/data_purge.py` — the purge functions themselves.
* `cyrenza/scheduler/runner.py::_run_daily_purges` — the scheduler
  hook that calls `check_and_run_pending_purges`.
* `cyrenza/security/purge_lock.py` — per-user purge serialisation.
* `cyrenza/rag/vector_store.py::delete_by_source` — vector-store
  cascade.
* `cyrenza/vault/storage.py::delete_blob` — blob storage cascade.

## Test evidence

* `tests/test_vault_retention.py` — pins the 30-day boundary with
  three seeded scenarios: 29-day request survives, 31-day request is
  purged, mixed seeds purge only the 31-day one.
