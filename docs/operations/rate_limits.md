# Rate Limits — Operations Reference

Tranche 4+5 splits upload throughput into three orthogonal axes and lets
operators tune each per-tenant. This doc lists every knob, the default,
when to bump it, and how to override it for an individual tenant.

## Three rate-limit axes

| Axis | Knob | Default | Mechanism |
|---|---|---|---|
| **Default request-count** | `user_rate_limit_rpm`, `rate_limit_rpm` | 20 / user · 60 / tenant per minute | Redis sliding window with in-memory fallback |
| **Upload request-count** *(separate bucket)* | `upload_rate_limit_rpm`, `upload_tenant_rate_limit_rpm` | 120 / user · 360 / tenant per minute | Same mechanism, separate Redis key namespace |
| **Upload bytes** *(Tranche 5)* | `upload_bytes_per_min_user`, `upload_bytes_per_min_tenant` | 1 GB / user · 5 GB / tenant per minute | Token-bucket via Redis Lua + DB ledger fallback |

The default bucket applies to `/v1/chat/completions`, `/v1/auth/login`,
`/v1/auth/signup`, `/v1/api-keys`, `/v1/webhooks`. The upload bucket
applies to `/v1/vault/upload` (single + bulk). Hitting any cap returns
**429 Too Many Requests** with a `Retry-After` header.

## Bulk-upload file cap

| Knob | Default |
|---|---|
| `vault_bulk_upload_max` | **100 files per request** (was 20 pre-Tranche-4) |

Returns **400 Bad Request** when exceeded with detail
`Too many files (N). Maximum M per batch.` Frontend should chunk
uploads into batches of at most this size.

## Per-user concurrency cap

| Knob | Default |
|---|---|
| `vault_concurrent_uploads_per_user` | **8 in-flight uploads per user** |

Each in-flight upload acquires a slot in a per-user
`asyncio.Semaphore`. When a 9th request arrives while 8 are in flight,
the new request returns **429** with `Retry-After: 5`. The slot is
released as soon as the upload completes (success or failure). A
60-second sweeper GCs idle semaphores.

## Per-tenant overrides

The `tenant_quotas` table carries three nullable override columns:

| Column | What it overrides |
|---|---|
| `upload_rpm_override` | per-user upload request-count cap |
| `bulk_max_override` | bulk-upload file cap |
| `upload_bytes_per_min_override` | tenant byte-budget cap |

Set via:

```bash
curl -X POST https://api.cyrenza.com/v1/admin/tenants/{tenant_id}/quota \
  -H "Authorization: Bearer <admin-token>" \
  -H "Content-Type: application/json" \
  -d '{
    "monthly_token_limit": 50000000,
    "upload_rpm_override": 600,
    "bulk_max_override": 250,
    "upload_bytes_per_min_override": 21474836480
  }'
```

Pass `null` to revert any field to the system default.

## Reading a 429

### Default / upload bucket (request-count)

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 60
Content-Type: application/json

{"detail": "User upload rate limit exceeded (120/min)"}
```

### Concurrency semaphore

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 5
Content-Type: application/json

{"detail": "Too many concurrent uploads (limit 8)"}
```

### Byte budget

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 60
Content-Type: application/json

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

The `axis` field tells the frontend whether the user or the tenant hit
the cap — useful copy ("you've hit your personal cap" vs "your team has
hit the cap").

## Debugging a 429

`GET /v1/admin/upload-budget?user_id=...&tenant_id=...` (admin-only)
returns the current usage and remaining headroom on both axes:

```json
{
  "user_id": "u-123",
  "tenant_id": "t-456",
  "user_used_bytes": 850000000,
  "user_cap_bytes": 1073741824,
  "user_remaining_bytes": 223741824,
  "tenant_used_bytes": 4200000000,
  "tenant_cap_bytes": 5368709120,
  "tenant_remaining_bytes": 1168709120,
  "window_seconds": 60
}
```

`POST /v1/admin/upload-budget/reset` clears a user's window if a
support case requires the escape hatch:

```bash
curl -X POST https://api.cyrenza.com/v1/admin/upload-budget/reset \
  -H "Authorization: Bearer <admin-token>" \
  -d '{"user_id": "u-123"}'
```

## When to bump

| Symptom | Knob to raise |
|---|---|
| User reports "Too many concurrent uploads" | `vault_concurrent_uploads_per_user` (or per-tenant override) |
| Bulk endpoint returns 400 for legitimate large batches | `vault_bulk_upload_max` (per-tenant override) |
| Steady stream of upload 429s with `Retry-After: 60` | Increase `upload_rate_limit_rpm` for the affected user OR `upload_tenant_rate_limit_rpm` for the tenant |
| Byte-budget 429s with `axis: "user"` | Increase `upload_bytes_per_min_user` |
| Byte-budget 429s with `axis: "tenant"` | Set `upload_bytes_per_min_override` on `tenant_quotas` |

## Disabling enforcement (observe-only mode)

`upload_byte_budget_enforced=false` (in env / Settings) puts the
byte-budget limiter in observe-only mode: ledger rows are still
written so the dashboard reflects consumption, but no requests are
rejected. Useful for the first week of a new tenant rollout.
