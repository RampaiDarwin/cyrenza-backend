# Vault Folder Model Migration (Tranche 4)

## What changed

Pre-Tranche-4 the Vault represented "folder" three different ways:

1. **Explicit folder row** — a `VaultFileRow` with `document_type='folder'`.
2. **Implicit folder** — a text path string in `VaultFileRow.folder` on file rows.
3. **Hash-derived UUID** — a SHA-256 of `tenant:workspace:path` exposed as a folder ID by the API for the implicit case.

`resolve_folder_path` was 60 lines disambiguating between these. The
"files disappear on refresh" bug was a symptom: a request hit a
resolution path that no part of the system uniquely owned, fell back
to root, then a list query against the same id returned an empty
array.

After Tranche 4 there is exactly one concept: a row in the
`vault_folders` table identified by its UUID. Files reference it via
`vault_files.folder_id` (foreign key, `ON DELETE RESTRICT`).
`folder_id IS NULL` means workspace root — explicit, single meaning.

## Migration 023

`alembic/versions/023_vault_consolidation_and_throughput.py` is the
single migration that consolidates the model. It runs in one PostgreSQL
transaction (DDL + DML). On any failure, the entire migration rolls
back to the pre-migration state — no partial / orphan state.

### Steps

1. **Additive**: create `vault_folders` table, add nullable
   `vault_files.folder_id` FK, extend `tenant_quotas` with three
   nullable override columns, create `upload_byte_ledger` table.
2. **Backfill** (5 idempotent SQL passes):
   * Every `document_type='folder'` row → `vault_folders` row with the
     same id (so frontend cached UUIDs continue to resolve).
   * Nested explicit folders' `parent_id` linked by parent's path.
   * Every distinct `vault_files.folder` text path with no matching
     explicit row → synthetic `vault_folders` row.
   * Nested synthetic folders' `parent_id` linked.
   * `vault_files.folder_id` populated by joining on path.
3. **Verification gate**: `SELECT COUNT(*) FROM vault_files WHERE
   folder IS NOT NULL AND folder_id IS NULL` must be zero. The
   migration aborts otherwise — the destructive step won't run.
4. **Destructive cleanup**: drop the legacy `folder` text column,
   delete `document_type='folder'` rows (now duplicated in
   `vault_folders`), recreate the partial unique index on `folder_id`,
   add a CHECK constraint forbidding `document_type='folder'` going
   forward.

### Rollback

`alembic downgrade -1` reverses the **additive** parts cleanly:

* Drops the new tables (`vault_folders`, `upload_byte_ledger`).
* Drops `folder_id` + index from `vault_files`.
* Drops the override columns from `tenant_quotas`.
* Drops the CHECK constraint.

The **destructive** parts are not reversible — synthetic folders
created post-migration won't reverse-backfill into the old text-path
representation. The downgrade adds the `folder` text column back as
nullable, so the system reverts to legacy behaviour for any new
writes, but the migration's own backfill is gone. **Safe rollback
past the destructive boundary requires restore-from-backup.**

## Pre-deployment checklist

1. Apply migration in staging on a snapshot of production.
2. Run the verification queries:

   ```sql
   -- Every folder row has a matching vault_folders row?
   SELECT COUNT(*) FROM vault_files WHERE document_type = 'folder';
   -- Should be 0 after migration.

   -- Every file with a folder_id has a valid folder row?
   SELECT COUNT(*) FROM vault_files vf
   LEFT JOIN vault_folders f ON vf.folder_id = f.id
   WHERE vf.folder_id IS NOT NULL AND f.id IS NULL;
   -- Should be 0.

   -- Distinct folder count matches expectation?
   SELECT COUNT(*) FROM vault_folders;
   ```

3. Smoke the upload + list endpoints:

   ```bash
   # Create a folder
   curl -X POST 'https://api.cyrenza.com/v1/vault/folders?workspace_id=ws-1' \
     -H 'Authorization: Bearer <token>' \
     -d '{"workspace_id": "ws-1", "name": "Test"}'
   # → 201, returns {id, path, ...}

   # Upload into the folder via canonical folder_id
   curl -X POST 'https://api.cyrenza.com/v1/vault/upload?workspace_id=ws-1' \
     -H 'Authorization: Bearer <token>' \
     -F 'folder_id=<uuid-from-above>' \
     -F 'file=@local.pdf'
   # → 200, returns {file_id, folder_id, folder, ...}

   # List inside the folder
   curl 'https://api.cyrenza.com/v1/vault/files?workspace_id=ws-1&folder_id=<uuid>' \
     -H 'Authorization: Bearer <token>'
   # → file present
   ```

4. Confirm an unknown folder_id returns 404 (not 200 empty):

   ```bash
   curl 'https://api.cyrenza.com/v1/vault/files?workspace_id=ws-1&folder_id=deadbeef-...' \
     -H 'Authorization: Bearer <token>'
   # → 404 {"detail": "Folder 'deadbeef-...' not found"}
   ```

## Frontend coordination

The shim that accepts legacy field names (`folder`, `folderId`,
`folder_id` form/query, `parent`, etc.) stays for one release behind
the `vault_legacy_folder_aliases_enabled` flag (default `True`). Each
legacy use logs `vault_legacy_folder_alias_used` with the alias
spelling, endpoint, and caller id.

* **Day 0**: backend deploy. FE clients still using legacy aliases
  keep working.
* **Day 1**: FE deploys typed client built from the new OpenAPI spec.
* **Day +2**: flip `vault_legacy_folder_aliases_enabled=false` in
  staging. Confirm zero `vault_legacy_folder_alias_used` log entries
  in 24h.
* **Day +3**: flip in production. Next release rips out the shim.

## Post-migration metrics to watch

* `vault_legacy_folder_alias_used_total` (counter, tagged by alias +
  endpoint) — should trend to zero as FE updates land.
* `vault_folders_total` (gauge, per tenant) — sanity check.
* Error rate on `/v1/vault/upload` and `/v1/vault/files` — should
  stay flat or improve (the typed contract gives cleaner 404s
  instead of confusing empty-list responses).
