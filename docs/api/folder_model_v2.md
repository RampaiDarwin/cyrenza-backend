# Vault Folder Model — v2 (Tranche 4)

## Concept

A **folder** is a row in `vault_folders`, identified by its UUID. A
**file** lives in exactly one folder (or workspace root), referenced
by `vault_files.folder_id` (foreign key, `ON DELETE RESTRICT`).
`folder_id IS NULL` means workspace root.

There is no longer such a thing as an "implicit folder" derived from
a text path on a file row. There is no longer a hash-derived folder
ID. There is no longer a `document_type='folder'` row. The model is
flat: one folder = one row.

## Endpoints

### `POST /v1/vault/folders` — create

Body:

```json
{
  "workspace_id": "ws-1",
  "name": "Reports",
  "parent_id": null
}
```

`parent_id` is optional; omit / null → root folder. Case-insensitive
unique-name-per-parent constraint (PG partial unique index +
in-Python check at the helper layer).

Returns `201 Created`:

```json
{
  "id": "abc-123-...",
  "name": "Reports",
  "path": "Reports",
  "parent_id": null,
  "file_count": 0,
  "subfolder_count": 0,
  "created_at": "2026-04-15T08:18:00Z",
  "owner_id": "u-1",
  "workspace_id": "ws-1",
  "access_level": "workspace"
}
```

### `GET /v1/vault/folders` — list

Query: `workspace_id` (required), `parent_id` (optional — omit for
root, pass UUID to scope to a parent's children).

Unknown `parent_id` returns **404** (not an empty array) so callers
get a clear signal that they're looking at a stale id.

### `PATCH /v1/vault/folders/{folder_id}` — rename + move

Body (all fields optional):

```json
{
  "name": "Renamed",
  "parent_id": "<other-folder-uuid>"
}
```

Move cascades path updates to every descendant. Refuses cycles
(`400 Bad Request`) and depth violations (>32 levels).

### `DELETE /v1/vault/folders/{folder_id}` — soft delete

Cascades: marks the folder + every descendant folder + every file
under any of those folders as `deleted_at = now()`. Idempotent
(repeated DELETE returns 204 either way).

### `POST /v1/vault/upload` — upload a file

Form fields:

* `file` (required) — the file blob.
* `folder_id` (optional) — UUID of destination folder. Omit for root.

Query alternatives:

* `?workspace_id=<id>` (required).
* `?folder_id=<uuid>` (optional, equivalent to the form field).

Errors:

| Status | When |
|---|---|
| 200 | Upload succeeded; response includes `folder_id` + materialised `folder` path. |
| 400 | Missing file, malformed filename, content validation failed. |
| 404 | `folder_id` doesn't match any folder in this workspace. |
| 413 | Storage quota exceeded. |
| 423 | Account in GDPR purge — uploads blocked. |
| 429 | Rate limit (request count, concurrency, or byte budget). |

### `GET /v1/vault/files` — list files

Query: `workspace_id` (required), `folder_id` (optional — omit for
root files only). Unknown `folder_id` → **404**.

### `PATCH /v1/vault/files/{file_id}` — move a file

Body:

```json
{ "folder_id": "<uuid>" }
```

Pass `null` to move to root. Unknown `folder_id` → **404**.

## Legacy compatibility

The pre-Tranche-4 fields are still accepted for one release behind
the `vault_legacy_folder_aliases_enabled` flag (default `True`):

| Endpoint | Legacy field | New field |
|---|---|---|
| Upload single + bulk | `folder`, `folderId`, `parent`, `parent_folder` form/query | `folder_id` |
| List files | `folder` query | `folder_id` query |
| Folder create | `parent` body | `parent_id` body |
| Folder list | `parent` query | `parent_id` query |
| File PATCH | `folder` body | `folder_id` body |

Each legacy use logs `vault_legacy_folder_alias_used`. After zero log
entries for 24h, the flag is flipped off in production and the shim
is removed in the next release.

## Versioning policy

Within v2.x: additive fields only. A `parent_id`, `created_at`, etc.
will never change types. New fields may be added to response bodies
— consumers must ignore unknown fields. Removing a field rolls the
major (v3).

## ACL

Folder-level access (`vault_folders.access_level`, `allowed_users`)
is plumbed through schema but **not yet enforced** at the read path —
file-level ACL is still authoritative. Folder-level enforcement is a
separate UX + product decision (see plan, "Out of scope"). Until then,
the columns on `vault_folders` are advisory.
