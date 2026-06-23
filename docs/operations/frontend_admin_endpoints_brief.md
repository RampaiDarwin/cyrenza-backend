# Frontend Admin Endpoints — Handoff Brief

**Audience**: Cyrenza Platform (Next.js) frontend team
**Backend**: Cyrenza Backend v4
**Status**: Endpoints live on `main` (PR6 / PR7 / PR-F2). No FE consumer exists yet.

This brief documents the 13 admin endpoints shipped by three recent backend PRs that have no frontend counterpart. Read this end-to-end before scaffolding any pages — the cross-cutting conventions (auth, error shape, timestamps) apply uniformly and aren't repeated per endpoint.

---

## What's in scope

| Group | Endpoints | Backend PR | Purpose |
|-------|-----------|------------|---------|
| Shadow tests | 6 | PR6 | A/B-test prompt overrides before promoting to live |
| Routing tuner | 4 | PR7 | Per-tenant routing-threshold proposals + approval queue |
| KEK rotation | 3 | PR-F2 | Operator workflow for rotating connector-credential encryption keys |

All 13 endpoints live under `/v1/admin/`. None require FE work to function — they're already callable from `curl`. This brief exists so the admin pages get built consistently.

---

## Cross-cutting conventions

### Authentication

Every endpoint requires a Bearer JWT in `Authorization: Bearer <token>`. The token must belong to a user with `role` in `("admin", "owner")`. Anyone else gets:

```json
HTTP/1.1 403 Forbidden
{"detail": "Only tenant admins or the owner can manage this resource"}
```

Source: [cyrenza/routers/admin/_common.py](../../cyrenza/routers/admin/_common.py) `require_admin_role`.

The FE should hide these admin pages from non-admin users via the user's `role` claim. Treat any 401/403 from these endpoints as "permissions changed mid-session" — show a toast and force a session refresh.

### Tenant scoping

Every list/get endpoint is implicitly scoped to the caller's `tenant_id`. There is no way for a tenant admin to view another tenant's shadow tests, routing proposals, or KEK status (cross-tenant probing returns 404, not the row). The FE never needs to pass `tenant_id` in a request — it's resolved from the JWT.

### Error envelope

FastAPI's standard `HTTPException` shape is used everywhere:

```json
{"detail": "human-readable error message"}
```

Status codes used in this surface:
- `400` — bad request body (missing required field, out-of-range value)
- `401` — token missing / invalid
- `403` — role check failed (`require_admin_role`)
- `404` — resource not found OR belongs to another tenant (we do not distinguish — see "Tenant scoping")
- `409` — conflict (e.g., trying to promote an already-promoted shadow test) — currently rare, but FE should handle it gracefully

### Timestamps

All `*_at` fields are ISO-8601 strings in UTC, e.g. `"2026-04-19T14:32:11.123456+00:00"`. JS: `new Date(s)` parses them correctly without a timezone library.

### Money / large numbers

None of these endpoints return money or counts that exceed `Number.MAX_SAFE_INTEGER`. Standard `number` type is fine.

---

## 1. Shadow tests — `/v1/admin/shadow-tests/*`

### What this is

A shadow test compares two versions of an agent's prompt overrides — the **baseline** (typically what's currently live) and the **candidate** (the proposed change). When a shadow test is `active` for a `(tenant_id, agent_id)` pair, every chat turn produces both a baseline (user-facing) response and a candidate (background) response. The system computes a `structural_diff_score` per pair and persists it as a `ShadowDiffRow`. Admins review the diffs and either **promote** the candidate to live or **abandon** it.

The structural diff score is bounded `[0.0, 1.0]`. `0.0` = baseline and candidate produced identical output. `1.0` = completely different text, different tool calls, different citation behaviour. Components: text Jaccard (0.50 weight), length divergence (0.15), tool-call Jaccard (0.25), citation parity (0.10).

Source: [cyrenza/routers/admin/shadow_tests.py](../../cyrenza/routers/admin/shadow_tests.py), [cyrenza/learning/shadow_tester.py](../../cyrenza/learning/shadow_tester.py).

### Endpoints

#### `POST /v1/admin/shadow-tests`

Create an active shadow test.

**Request body**:
```json
{
  "agent_id": "contract-review",
  "baseline_overrides": [
    {
      "agent_id_pattern": "contract-review",
      "pattern": "current live override",
      "override_text": "...prompt prefix...",
      "confidence": 0.9
    }
  ],
  "candidate_overrides": [
    {
      "agent_id_pattern": "contract-review",
      "pattern": "candidate change",
      "override_text": "...new prompt prefix...",
      "confidence": 0.8
    }
  ],
  "sample_size_target": 50
}
```

`baseline_overrides` may be `[]` (compare candidate against the unmodified prompt). `candidate_overrides` must be a non-empty list. `sample_size_target` is informational — admins can promote/abandon at any sample count.

**Response**: `200 OK` — full test row (see `_serialise` shape below).

**Errors**: `400` if `agent_id` blank or `candidate_overrides` empty/missing. `403` if not admin.

#### `GET /v1/admin/shadow-tests?status=active`

List shadow tests for the caller's tenant. Default filter `status=active`. Other valid values: `promoted`, `abandoned`. Pass `status=` (empty) for all.

**Response**:
```json
{
  "tests": [
    {
      "id": "uuid",
      "tenant_id": "...",
      "agent_id": "contract-review",
      "status": "active",
      "baseline_overrides": [...],
      "candidate_overrides": [...],
      "sample_size_target": 50,
      "samples_recorded": 12,
      "created_by_user_id": "...",
      "created_at": "2026-04-19T14:32:11.123456+00:00",
      "ended_at": null,
      "ended_by_user_id": null,
      "ended_reason": null
    }
  ]
}
```

#### `GET /v1/admin/shadow-tests/{id}`

Fetch one test plus aggregate diff stats.

**Response**: same shape as list, plus:
```json
{
  "diff_aggregate": {
    "count": 12,
    "mean_score": 0.18,
    "min_score": 0.04,
    "max_score": 0.42
  }
}
```

`mean_score` is `null` when `count == 0`.

**Errors**: `404` if not found OR belongs to another tenant.

#### `GET /v1/admin/shadow-tests/{id}/diffs?limit=20&offset=0`

Paginate diff samples (newest first).

`limit` valid range 1-200 (default 20). `offset` >= 0.

**Response**:
```json
{
  "diffs": [
    {
      "id": "uuid",
      "message_id": "uuid-or-null",
      "structural_diff_score": 0.23,
      "tool_call_diff": {
        "baseline": ["vault_search", "create_artifact"],
        "candidate": ["vault_search", "vault_search", "create_artifact"],
        "components": {
          "text_jaccard": 0.20,
          "length_ratio_divergence": 0.05,
          "tool_call_jaccard": 0.33,
          "citation_parity_divergence": 0.0,
          "composite": 0.23
        }
      },
      "baseline_output": "First 600 chars of baseline...",
      "candidate_output": "First 600 chars of candidate...",
      "created_at": "2026-04-19T14:35:00+00:00"
    }
  ]
}
```

`baseline_output` / `candidate_output` are truncated server-side to 600 chars. The full text isn't exposed — if you need full output for a specific message, surface the `message_id` and route to the existing message-detail UI.

#### `POST /v1/admin/shadow-tests/{id}/promote`

Apply `candidate_overrides` as live `TenantPromptOverrideRow` entries. Flips test status to `promoted`. Idempotent — calling on an already-decided test returns the test row unchanged.

**Request body**: none.

**Response**: full test row with `status="promoted"`, `ended_at` set, `ended_reason="promoted"`.

#### `POST /v1/admin/shadow-tests/{id}/abandon`

Flip test to `abandoned`. No live overrides created. Idempotent.

**Request body**:
```json
{"reason": "candidate produced more verbose output without quality gain"}
```

`reason` is optional (defaults to `"abandoned"`) but the FE should require it in the UI for audit-trail hygiene. Truncated server-side to 500 chars.

**Response**: full test row with `status="abandoned"`, `ended_at`, `ended_by_user_id`, `ended_reason` set.

### Page UX — `/admin/shadow-tests`

**List view** (default):
- Toggle: Active / Promoted / Abandoned (defaults to Active)
- Table columns:
  - Agent ID
  - Samples recorded / target (e.g., `12 / 50`)
  - Mean diff score (badge color: green < 0.20, amber 0.20-0.40, red > 0.40)
  - Created at (relative time, e.g. "2 hours ago")
  - Created by (resolve `created_by_user_id` to user name via existing user-lookup)
  - Actions column: View, Promote, Abandon
- Top-right "+ New shadow test" CTA

**Detail drawer** (opens on row click or "View"):
- Header: agent_id + status badge
- Diff aggregate card (count, mean, min, max)
- Diff samples list — paginated, lazy-load 20 at a time
- Per-diff card: side-by-side baseline / candidate text (use `<pre>` with monospace), diff score in corner, expandable `tool_call_diff` JSON
- Footer actions: "Promote" (primary), "Abandon" (destructive). Both with confirmation modal.

**Create form** (modal or new page):
- Agent picker — autocomplete over the tenant's available agents
- Baseline overrides editor — prefilled with the current live overrides for the selected agent (call existing prompt-overrides endpoint), editable
- Candidate overrides editor — empty by default; same JSON shape as baseline
- Sample size target — numeric input, default 50
- Submit button → `POST /v1/admin/shadow-tests`

For the overrides editor, a JSON textarea + client-side schema validation is fine for v1. Monaco / CodeMirror is nice-to-have but not required.

### Polling

- **List view**: poll every 60s when on the page (`samples_recorded` updates as live traffic accrues)
- **Detail drawer**: poll every 30s while open
- After Promote/Abandon: refetch immediately, show success toast

---

## 2. Routing tuner — `/v1/admin/routing/*`

### What this is

The routing tuner aggregates a tenant's `RoutingDecisionRow` entries weekly and proposes adjustments to the four routing thresholds (`high_threshold`, `medium_threshold`, `noisy_threshold`, `relative_margin`). Proposals are generated by the scheduler (Sundays 04:00 UTC); admins approve or reject them via these endpoints. Approved proposals write to `TenantRoutingThresholdRow`, which the router reads at request time (60s cache, falls through to global settings when NULL).

Source: [cyrenza/routers/admin/routing.py](../../cyrenza/routers/admin/routing.py), [cyrenza/learning/routing_tuner.py](../../cyrenza/learning/routing_tuner.py).

### Endpoints

#### `GET /v1/admin/routing/thresholds`

Show the per-tenant override row + the effective values (after fall-through to settings).

**Response**:
```json
{
  "tenant_id": "...",
  "overrides": {
    "high_threshold": 0.85,
    "medium_threshold": null,
    "noisy_threshold": null,
    "relative_margin": 0.05
  },
  "effective": {
    "high_threshold": 0.85,
    "medium_threshold": 0.70,
    "noisy_threshold": 0.50,
    "relative_margin": 0.05
  },
  "updated_at": "2026-04-15T09:21:00+00:00",
  "updated_by_user_id": "..."
}
```

`overrides.*` may be `null` (no override — falls through). `effective.*` always populated.

#### `GET /v1/admin/routing/proposals?status=pending`

List proposals for the caller's tenant. Default filter `status=pending`. Other values: `approved`, `rejected`.

**Response**:
```json
{
  "proposals": [
    {
      "id": "uuid",
      "tenant_id": "...",
      "proposed_deltas": {
        "relative_margin": -0.01,
        "noisy_threshold": -0.02
      },
      "evidence": {
        "window_days": 7,
        "stats": {
          "audit_count": 432,
          "accept_embedding_rate": 0.62,
          "llm_tiebreak_rate": 0.24,
          "ambiguous_rate": 0.18,
          "fallback_rate": 0.04,
          "correction_rate": 0.03
        },
        "baseline": {
          "high_threshold": 0.80,
          "medium_threshold": 0.70,
          "noisy_threshold": 0.50,
          "relative_margin": 0.05
        },
        "heuristic_triggers": {
          "llm_tiebreak_rate_trigger": 0.20,
          "ambiguous_rate_trigger": 0.15,
          "correction_rate_trigger": 0.05
        }
      },
      "status": "pending",
      "created_at": "2026-04-14T04:00:12+00:00",
      "decided_by": null,
      "decided_at": null,
      "decision_reason": null
    }
  ]
}
```

`proposed_deltas` only contains keys for thresholds being changed — absent keys mean "no proposed change". Read `evidence.heuristic_triggers` to explain *why* each delta was proposed (e.g., `llm_tiebreak_rate=0.24 > trigger=0.20` → propose `relative_margin=-0.01`).

#### `POST /v1/admin/routing/proposals/{id}/approve`

Apply the proposal. Each delta is added to the matching column of `TenantRoutingThresholdRow` (or to the global setting baseline if no override row exists yet). Idempotent on already-decided proposals.

**Request body**:
```json
{"reason": "verified weekly stats; LLM tiebreak rate trending high"}
```

`reason` optional (defaults to `"approved"`), truncated to 500 chars.

**Response**: full proposal row with `status="approved"`, `decided_*` fields set.

#### `POST /v1/admin/routing/proposals/{id}/reject`

Reject the proposal. No threshold change. Same body shape. Same response shape with `status="rejected"`.

### Page UX — `/admin/routing/thresholds`

**Top section — Current thresholds**:
- Two columns: "Override" (4 rows: name + value-or-NULL) vs "Effective" (4 rows: name + resolved value)
- "Last updated" line at the bottom: `<time> by <user>`

**Bottom section — Proposals**:
- Toggle: Pending / Approved / Rejected (defaults to Pending)
- Table columns:
  - Created at (relative time)
  - Proposed deltas (compact: `relative_margin -0.01, noisy_threshold -0.02`)
  - Triggering signal (e.g. `llm_tiebreak: 24%`) — derived from `evidence.stats`
  - Audit count (volume of decisions in the window)
  - Actions: View, Approve, Reject
- Row click → drawer with full `evidence` JSON pretty-printed + decision-reason textarea + approve/reject buttons

### Polling

- **Thresholds card**: refresh on page mount + after any approve/reject
- **Proposals list**: refresh on page mount + after any approve/reject. No polling — proposals are generated weekly.

---

## 3. KEK rotation — `/v1/admin/connectors/*`

### What this is

Connector credentials (OAuth tokens, API keys for external integrations) are encrypted at rest using envelope encryption: each row has its own data encryption key (DEK), wrapped by a versioned key encryption key (KEK). The KEK lives in environment variables; rotation re-wraps every row's DEK to a new KEK version without touching the credential ciphertext.

Three operator workflows:
1. **Backfill** — convert legacy single-KEK rows (pre-PR-F1) to envelope form
2. **Rotate** — re-wrap from one KEK version to another
3. **Status** — see the active version + per-version row counts

Full operator runbook: [docs/operations/connector_kek_rotation.md](connector_kek_rotation.md). The runbook is the source of truth for the operator workflow; this section just documents the API shapes the FE needs.

Source: [cyrenza/routers/admin/connectors.py](../../cyrenza/routers/admin/connectors.py).

### Endpoints

#### `GET /v1/admin/connectors/kek-status`

Show the active KEK version + per-version row counts.

**Response**:
```json
{
  "active_version": 1,
  "registered_versions": [1, 2],
  "row_counts": {
    "legacy": 0,
    "1": 18432,
    "2": 0
  },
  "envelope_enabled": true
}
```

`row_counts` keys: `"legacy"` (rows with `key_version IS NULL` — pre-PR-F1) and string-formatted version numbers. The `"legacy"` bucket should always be `0` after backfill completes.

`envelope_enabled` reflects whether the registry is operating in envelope mode (true once at least one KEK is registered).

#### `POST /v1/admin/connectors/backfill-envelope`

Convert legacy rows to envelope form at the active version. Per-batch transactional; safe to interrupt and re-run.

**Request body**:
```json
{"dry_run": false, "batch_size": 100}
```

`batch_size` valid range 1-1000 (default 100). `dry_run=true` reports counts without writing.

**Response**:
```json
{
  "backfilled": 5234,
  "skipped": 0,
  "failed": 0,
  "remaining_legacy": 0,
  "dry_run": false,
  "batch_size": 100
}
```

`remaining_legacy` is the count of `key_version IS NULL` rows after this run — operator should re-run until it's 0.

**Errors**: `400` if `batch_size` out of range. `400` (with `ConnectorError` detail) if envelope encryption is not enabled.

#### `POST /v1/admin/connectors/rotate-kek`

Re-wrap rows from `from_version` to `to_version`.

**Request body**:
```json
{"from_version": 1, "to_version": 2, "dry_run": false, "batch_size": 100}
```

Both versions must already be registered in the KEK registry (config-managed; outside FE scope).

**Response**:
```json
{
  "rotated": 18432,
  "skipped": 0,
  "failed": 0,
  "remaining_at_from_version": 0,
  "from_version": 1,
  "to_version": 2,
  "dry_run": false,
  "batch_size": 100
}
```

After `remaining_at_from_version` reaches 0, the operator can retire the old KEK from the env config.

**Errors**: `400` if `from_version`/`to_version` missing or non-int. `400` if either version isn't registered.

### Page UX — `/admin/connectors/kek-status`

**Top card — KEK status**:
- "Active version: **N**" (large)
- "Registered versions: 1, 2" (small)
- Bar chart of `row_counts`:
  - Legacy bucket highlighted **red** when count > 0 (signals backfill needed)
  - Version buckets in normal color
- Refresh button (manual; no polling)

**Action buttons** (two adjacent CTAs):

1. **Backfill envelope** (modal):
   - Toggle: "Dry run" (default ON for safety — operator must explicitly switch off to actually write)
   - Numeric: batch_size (default 100, range 1-1000)
   - Submit → POST → render the JSON result in a code block below the form. Highlight `remaining_legacy` — if > 0, show a "Run again" button right there.

2. **Rotate KEK** (modal):
   - Dropdown: `from_version` (populated from `registered_versions`)
   - Dropdown: `to_version` (populated from `registered_versions`)
   - Toggle: "Dry run" (default ON)
   - Numeric: batch_size (default 100, range 1-1000)
   - Submit → POST → render JSON result. Highlight `remaining_at_from_version` — if > 0, show "Run again".

### Polling

No polling. KEK rotation is operator-driven and infrequent (annual or on suspected leak). After kicking off backfill/rotate, refetch `/kek-status` ~5 seconds after the response (gives the worker time to commit + lets the bar chart re-render).

### Safety notes for FE

- **Always** show a confirmation modal before submitting backfill/rotate with `dry_run=false`
- **Default `dry_run` to ON** in both modals (the user must opt INTO writes)
- The "Rotate KEK" modal should disallow `from_version === to_version` client-side
- Show the operator runbook link prominently on the page header — this is not a one-click feature

---

## Information architecture

Suggested admin sidebar nav additions (under existing "Admin" group):

```
Admin
├── Tenants
├── Users
├── ...existing...
├── Shadow Tests          → /admin/shadow-tests
├── Routing Thresholds    → /admin/routing/thresholds
└── Connectors
    ├── ...existing connector pages...
    └── KEK Status        → /admin/connectors/kek-status
```

The three new pages cluster naturally with other admin/ops surfaces. None of them belong in the user-facing nav.

---

## What this brief does NOT specify

- **Design system / component library** — use whatever the rest of the admin pages use. We don't dictate.
- **State management** — same.
- **API client wrapping** — same. Use whatever HTTP client / fetcher the existing admin pages use; the response shapes above are stable enough to type-generate from.
- **Testing framework** — same.
- **Loading / empty / error UI patterns** — follow existing admin pages.

---

## Reference: file locations

Backend:
- [cyrenza/routers/admin/shadow_tests.py](../../cyrenza/routers/admin/shadow_tests.py)
- [cyrenza/routers/admin/routing.py](../../cyrenza/routers/admin/routing.py)
- [cyrenza/routers/admin/connectors.py](../../cyrenza/routers/admin/connectors.py)
- [cyrenza/routers/admin/_common.py](../../cyrenza/routers/admin/_common.py) — `require_admin_role`
- [cyrenza/learning/shadow_tester.py](../../cyrenza/learning/shadow_tester.py) — diff scoring + lifecycle
- [cyrenza/learning/routing_tuner.py](../../cyrenza/learning/routing_tuner.py) — heuristics + aggregation
- [cyrenza/connectors/crypto_envelope.py](../../cyrenza/connectors/crypto_envelope.py) — KEK registry + rotation primitives

Operator runbook for KEK workflows:
- [docs/operations/connector_kek_rotation.md](connector_kek_rotation.md)
