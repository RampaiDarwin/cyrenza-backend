# Byte-Budget Rate Limiter (Tranche 5)

## Why

PR-C raised request-count caps so a recruiter can ingest 100 CVs in
one shot. Without a separate byte-budget axis, that lift creates a
1.2 TB/min ceiling per user (120 req/min × 100 files × 100 MB max
each). The byte-budget cap protects the storage backend, the worker's
egress, and noisy-neighbour fairness.

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│ POST /v1/vault/upload                                        │
│  ├─ read file bytes (size known)                             │
│  ├─ check_and_reserve(user_id, tenant_id, size_bytes)        │
│  │     ├─ Redis Lua: atomic check + ZADD on user + tenant    │
│  │     │   sorted set (score=epoch, member="ledger_id:bytes")│
│  │     ├─ DB: write UploadByteLedgerRow(status='pending')    │
│  │     └─ raises ByteBudgetExceeded on overflow              │
│  ├─ store_file()  ← may take seconds                         │
│  └─ commit_reservation(ledger_id, file_id, actual_bytes)     │
│       └─ DB: status='committed', settled_at=now              │
│                                                              │
│ On any failure between reserve and commit:                   │
│  refund_reservation(ledger_id)                               │
│       ├─ Redis Lua: ZREM the member from both sets           │
│       └─ DB: status='refunded', settled_at=now               │
└──────────────────────────────────────────────────────────────┘
```

* **Hot path is Redis.** A single Lua script does the eviction +
  sum + check + reservation atomically. Single-threaded Redis means
  no race between two simultaneous reserves.
* **Audit + recovery is Postgres.** Every reservation, commit, refund
  writes to `upload_byte_ledger`. If Redis is wiped or unavailable,
  the limiter degrades to summing recent ledger rows (slower but
  correct).
* **Sliding window** of 60 seconds (configurable via
  `upload_byte_budget_window_seconds`).
* **Two axes**: per-user cap (default 1 GB/min) and per-tenant cap
  (default 5 GB/min). Both must allow the request.

## Caps + overrides

See `docs/operations/rate_limits.md` for the full table. Defaults:

```
upload_bytes_per_min_user   = 1 GB
upload_bytes_per_min_tenant = 5 GB
```

Override per-tenant via:

```sql
UPDATE tenant_quotas
SET upload_bytes_per_min_override = 10737418240  -- 10 GB/min
WHERE tenant_id = '...';
```

## Reading a 429

The HTTP body identifies which axis was hit:

```json
{
  "detail": {
    "detail": "Upload byte-budget exceeded on tenant axis. Try again in 60 seconds.",
    "axis": "tenant",
    "requested_bytes": 1073741824,
    "used_bytes": 5368709120,
    "cap_bytes": 5368709120,
    "window_seconds": 60
  }
}
```

Frontend can use `axis` to render the right message:

* `"user"` → "You've hit your personal upload limit. Try again in a minute."
* `"tenant"` → "Your team has hit the shared upload limit. Try again in a minute."

`Retry-After` header carries the conservative wait (full window length).
The actual wait may be shorter as the oldest reservation expires.

## Refund mechanics

Two cases trigger a refund:

1. **Storage write failed** (any exception inside `store_file`). The
   bytes were never committed; refund restores headroom immediately.
2. **Bulk upload partial failure**. The pre-flight reserves the full
   batch upfront. After the per-file loop, we commit the bytes that
   actually persisted; the rest are implicitly refunded by committing
   a smaller value than reserved.

## Sweep job

`_run_byte_ledger_sweep` runs every 5 minutes from the scheduler:

* Marks `pending` rows older than 5 minutes as `expired` (defends
  against crashed processes that left forever-pending reservations).
* Hard-deletes settled rows older than 24h to bound table size.

## Debugging

```bash
# Current headroom for a user/tenant pair (admin-only).
curl https://api.cyrenza.com/v1/admin/upload-budget?user_id=u-123&tenant_id=t-456 \
  -H "Authorization: Bearer <admin-token>"

# Recent ledger entries for a user (DB query — no public endpoint).
SELECT id, bytes_reserved, bytes_committed, status, reserved_at, settled_at
FROM upload_byte_ledger
WHERE user_id = 'u-123'
  AND reserved_at > now() - interval '10 minutes'
ORDER BY reserved_at DESC;

# Force-clear a user's window (use sparingly; admin escape hatch).
curl -X POST https://api.cyrenza.com/v1/admin/upload-budget/reset \
  -H "Authorization: Bearer <admin-token>" \
  -d '{"user_id": "u-123"}'
```

## Observe-only mode

Set `upload_byte_budget_enforced=false` to disable rejection without
removing the limiter. Ledger rows still get written so the dashboard
shows consumption, but no requests are blocked. Use for the first
week of a new tenant rollout to dashboard the consumption pattern
before turning enforcement on.
