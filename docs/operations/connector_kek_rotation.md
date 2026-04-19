# Connector KEK rotation runbook

PR-F1 introduced envelope encryption for connector credentials.
Each row stores a per-row data encryption key (DEK) wrapped by the
active key encryption key (KEK). Rotation re-wraps the DEKs only;
the credentials ciphertext never moves.

This runbook covers three operator workflows: **rotate the KEK**,
**backfill legacy rows** (pre-PR-F1 single-KEK rows), and **emergency
revoke**.

## When to rotate

* Annual rotation policy (recommended every 12 months).
* Suspected leak of the current KEK.
* Hardware re-issue when the KEK material lives in an HSM.

## Pre-flight checklist

1. New KEK generated:
   ```python
   from cryptography.fernet import Fernet
   print(Fernet.generate_key().decode())
   ```
2. New version added to `connector_encryption_keks_extra` in the
   environment / settings:
   ```yaml
   connector_encryption_keks_extra:
     - { version: 2, key: "<base64-fernet-key>" }
   ```
3. `connector_encryption_active_version` STILL pointing at the old
   version (don't bump yet — rotation needs both KEKs registered to
   read the old DEKs).
4. Application restarted so the registry reloads.
5. Confirm the registry sees both versions:
   ```bash
   curl -H "Authorization: Bearer $ADMIN_TOKEN" \
        $API/v1/admin/connectors/kek-status
   ```
   Response should show both versions in `registered_versions` and
   the per-version `row_counts`.

## Rotation procedure

### Step 1 — backfill any remaining legacy rows

This converts any pre-PR-F1 rows still at `key_version = NULL` to
envelope form at the current active version. Idempotent and
safe to skip if `row_counts.legacy == 0`.

```bash
# Dry-run first to see what would change.
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"dry_run": true, "batch_size": 100}' \
     $API/v1/admin/connectors/backfill-envelope

# Actual run.
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"dry_run": false, "batch_size": 100}' \
     $API/v1/admin/connectors/backfill-envelope
```

### Step 2 — bump the active version

Edit settings:
```yaml
connector_encryption_active_version: 2
```
Restart the application. New writes from this point use v2.
Existing rows still at v1 continue to decrypt fine — both KEKs
are still in the registry.

### Step 3 — re-wrap DEKs from v1 to v2

```bash
# Dry-run first.
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"from_version": 1, "to_version": 2, "dry_run": true, "batch_size": 100}' \
     $API/v1/admin/connectors/rotate-kek

# Actual rotation. Per-batch transactional — safe to re-run if
# interrupted.
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"from_version": 1, "to_version": 2, "dry_run": false, "batch_size": 100}' \
     $API/v1/admin/connectors/rotate-kek
```

### Step 4 — verify rotation completed

```bash
curl -H "Authorization: Bearer $ADMIN_TOKEN" \
     $API/v1/admin/connectors/kek-status
```
Confirm `row_counts["1"] == 0` and `row_counts["2"] == <total>`. If
some rows are still at v1, re-run step 3 — the most likely cause
is one of the per-row decrypt failures logged as
`envelope_rotate_row_failed`. Triage those individually.

### Step 5 — retire the old KEK

Remove `version: 1` from `connector_encryption_keks_extra`. (The
v1 KEK is the legacy `connector_encryption_key` setting; once no
rows reference it, you can rotate that environment variable
through your secret manager.)

Restart. The v1 KEK material can now be destroyed.

## Rollback

Rotation is per-batch transactional. If step 3 fails partway
through:

* Rows already re-wrapped are at v2 and decrypt under v2.
* Rows not yet re-wrapped are at v1 and decrypt under v1.
* Both KEKs are still in the registry, so reads keep working
  through the transition.
* Re-run step 3 to pick up where you left off.

If step 2 (bump active_version) was wrong — for example, you
rotated to a KEK with a typo — set
`connector_encryption_active_version` back to 1 and restart. New
writes return to v1; the partial-rotation rows at v2 still
decrypt fine because v2 is in the registry.

## Emergency revoke

If you suspect the current KEK has been compromised and you need
to write new credentials with a different key URGENTLY:

1. Generate a new KEK and add it as v(N+1) in
   `connector_encryption_keks_extra`.
2. Bump `connector_encryption_active_version` to N+1. New writes
   immediately use the new KEK.
3. Run rotation (step 3 above) to re-wrap existing rows at the new
   version.
4. After rotation, retire the compromised KEK (step 5).

If you can't generate a new KEK quickly, set
`connector_encryption_active_version: 0` to force NEW writes onto
the legacy single-KEK path while you sort out the registry. This
is an escape hatch — existing envelope rows continue to decrypt
fine, but any new connector connect / OAuth callback writes a
legacy-shape row that will need to be backfilled later.

## Observability

* `cyrenza_background_task_failed_total{task_name=...}` —
  rotation runs as fire-and-forget under `task_manager.spawn` if
  driven from the scheduler; failures tick this counter.
* Application logs:
  * `envelope_backfill_row_failed{row_id, error}` — one legacy
    row failed to decrypt during backfill (likely corrupt or
    legacy-KEK rotated before backfill ran).
  * `envelope_rotate_row_failed{row_id, error}` — one row failed
    to re-wrap (likely DEK is corrupt or wrong source version).
  * `envelope_backfill_complete{converted, skipped, failed,
    dry_run}` — summary at sweep end.
  * `envelope_rotate_complete{from_version, to_version, ...}` —
    summary at rotation end.
