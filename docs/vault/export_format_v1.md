# Cyrenza User Data Export — Format v1

Phase 7 Tranche 3 L3. Source-of-truth spec for the archive produced by
`POST /v1/gdpr/export` and by `cyrenza.security.data_export.generate_user_export`.

## Overview

The export is a single `.zip` file. At the top level it contains JSON section
files plus one manifest, with per-file and per-artifact
binaries under `files/` and `artifacts/` when they fit inside the
configured binary cap (default 5 GB).

```
export.zip
├── export_metadata.json        # format_version, exported_at, user_id, tenant_id
├── profile.json                # user profile + preferences
├── conversations.json          # every conversation owned by the user with its messages
├── collections.json            # accessible owned Collection labels and file references
├── vault_files.json            # metadata for every uploaded file
├── folders.json                # accessible owned folder metadata
├── memories.json               # persistent agent memories
├── artifacts.json              # metadata for every generated artifact
├── native_contexts.json         # accessible owned host associations, versions and capture references
├── native_edits.json            # accessible owned write/read-back receipt references and state
├── manifest.json               # L3 addition: binary inclusion tracker
├── files/<file_id>/<filename>  # vault file binaries (when under cap)
└── artifacts/<artifact_id>/<title>.<fmt>  # generated artifact binaries
```

## Format version

`export_metadata.format_version` identifies the schema. Current: **`"1.0"`**.

### Backward compatibility policy

Within a major version (`1.x`):

- **Additive fields only.** Consumers MUST ignore unknown fields rather
  than erroring — this lets us extend the schema without breaking
  existing clients.
- Fields declared required in v1 MUST remain required in v1.x.
- Field types are frozen — never change `string` to `int`, etc.
- Fields MUST NOT be removed from v1.x (deprecate by documentation
  only; drop only in the next major).

A breaking change rolls the major: v2. Consumers that depend on v1
shapes read `export_metadata.format_version` and branch.

## Binary cap behaviour

`generate_user_export` honours a `max_binary_bytes` cap (5 GB default).
When the total embedded binary size would exceed the cap, the remaining
files are recorded in `manifest.json` with `included: false, reason:
"binary_cap_exceeded"` rather than failing the whole export. Consumers
that need those binaries should re-request them individually via the
normal download endpoints.

Per-file failure modes:

- `reason: "binary_cap_exceeded"` — cap reached; rerun with a larger
  cap or fetch the file via `/v1/vault/files/{file_id}/download`.
- `reason: "read_failed"` — the storage backend errored; see server
  logs for detail.
- `reason: "no_storage_path"` — (artifacts only) the artifact row is
  missing its blob reference.

## Companion schema

The authoritative machine-readable schema lives alongside this file:
[`export_format_v1.schema.json`](./export_format_v1.schema.json).
Use it for programmatic validation (`jsonschema`, `ajv`, etc.).

## Integrity guarantees

- **Never leaks cross-user data.** Artifacts are pre-filtered to the
  requesting user's conversation IDs in SQL (Phase 7 H6).
- **Binaries are canonical.** File bytes are read from the pinned
  per-file backend (Phase 7 M6), so an env-var flip doesn't corrupt
  the export.
- **Pending uploads excluded.** Files with `status != "ready"` are
  listed in metadata but their binaries are not embedded — matches
  end-user behaviour where in-flight uploads aren't yet "real".

## Native context and edit receipts

The additive `native_contexts.json` and `native_edits.json` sections are arrays;
both are present and empty when no native history is eligible. They retain host
association, target, result/capture identifiers, revision/version/hash, edit
state and timestamps. Capture bytes use the existing `files/` entries and their
ordinary binary inclusion manifest. Receipts do not duplicate edit-operation
content, internal result-basis metadata, connector credentials or context metadata.

These are not portable access grants. Only the requesting user's associations
whose conversation, current capture and associated result remain accessible are
included. A receipt is withheld if its base or observed capture is unavailable.
Revocation is rechecked when generating the archive; withholding a receipt does
not delete its retained database history. A matched client read-back remains a
client report, not independent proof that Microsoft applied or saved the change.

## Auditability

Every export call writes an `ActivityLogRow` with `action =
"data.exported"`. The row is **not** immutable — unlike purges,
exports can be legitimately rolled out of audit retention once the
data-subject request's retention window closes.
