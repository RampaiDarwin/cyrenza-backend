# Cyrenza Four-Section API Contract

**Contract version:** 2
**Status:** Authoritative product boundary; endpoint schemas remain subject to
OpenAPI lock review.

Cyrenza exposes one CRE product through four frontend sections. These are
presentation boundaries, not separate backend products.

## Contract Rules

- Deals owns authoritative transaction state.
- Vault owns source documents, versions, access and ingestion lifecycle.
- Firm Intelligence contains approved reusable records, not raw retrieval
  chunks or unreviewed Deal content.
- Home may invoke authorized Deal and Vault actions but cannot create a second
  copy of their state.
- Every Deal identifier is resolved and authorized by the backend.
- Material facts, calculations and claims return stable evidence references.
- Mutations declare idempotency and approval requirements.
- Long-running work returns a durable operation identifier and status.
- Error responses use stable public codes and do not expose internals.
- Additive changes remain in version 1; breaking changes require a versioned
  migration plan.

## Home

Home is the conversation entry point. A conversation may be general or tied to
one deal. When `deal_id` is supplied, Cyrenza validates the deal against the
tenant and workspace, stores it on the conversation, and injects current deal
state into the agent context.

- `POST /v1/chat/completions`
- `GET /v1/chat/completions/{stream_id}/resume`
- `GET /v1/conversations`
- `GET /v1/conversations/{conversation_id}`
- `GET /v1/conversations/{conversation_id}/citations`

The chat request contract uses `workspace_id`, optional `conversation_id`, and
optional `deal_id`. A conversation cannot be silently moved between deals.

## Deals

Deals owns transaction state. The list view reads `GET /v1/deals`; selecting a
row reads `GET /v1/deals/{deal_id}`. The detail response is the deal itself,
property, document count, and open-variance count. Supporting tabs use:

- Documents: `/v1/deals/{deal_id}/documents`
- Rent roll: `/v1/deals/{deal_id}/tables/rent-roll`
- Operating statement: `/v1/deals/{deal_id}/tables/operating-statement`
- Leases: `/v1/deals/{deal_id}/tables/leases`
- Reconciliation: `/v1/deals/{deal_id}/variances`
- Diligence: `/v1/deals/{deal_id}/diligence/issues`
- Analysis input contract: `/v1/deals/{deal_id}/analysis/input-schema`
- Analysis runs: `/v1/deals/{deal_id}/analysis/runs`
- Decision: `/v1/deals/{deal_id}/decision-packages`
- Comparable precedents: `/v1/deals/{deal_id}/comparable-precedents`

The tabular product belongs inside a selected deal. It is how a professional
reviews normalized rent-roll, operating-statement, and lease records against
their source documents. Vault remains the file system; Deals owns reviewable
transaction data.

Deal- and asset-specific Review tables are discovered through
`GET /v1/deals/{deal_id}/review-schema` and read through
`GET /v1/deals/{deal_id}/review-tables/{table_name}`. The frontend must not
invent table identifiers or use the retired `/underwriting/*` aliases.

## Vault

Vault stores source files and folders. Files may be linked to a deal without
being moved or copied. Upload, indexing, permissions, versions, signed URLs,
download, restore, and trash remain Vault responsibilities.

- `GET /v1/vault/files`
- `POST /v1/vault/upload`
- `POST /v1/vault/upload/bulk`
- `GET /v1/vault/folders`
- `GET /v1/vault/files/{file_id}/versions`
- `GET /v1/vault/files/{file_id}/download`

## Firm Intelligence

Firm Intelligence stores reusable firm decisions and evidence learned from
completed CRE work. It is not a generic knowledge dashboard.

- `GET /v1/firm-intelligence/records`
- `GET /v1/firm-intelligence/records/{record_id}`
- `POST /v1/firm-intelligence/records`
- `POST /v1/deals/{deal_id}/outcomes`
- `GET /v1/firm-intelligence/underwriting-precedents`
- `GET /v1/firm-intelligence/underwriting-precedents/{precedent_id}`

Records use the closed types `decision`, `assumption`, `benchmark`, `risk`,
`criteria`, `relationship`, and `outcome`. Final investment decisions
automatically capture the decision, material assumptions, benchmarks, risks,
criteria, and named Deal relationships with source links back to the Deal and
its artifacts. Actual outcomes are recorded against a finalized Deal decision;
the response includes the approved metrics, actual metrics, and variances.

The records list supports the frontend's three product families without
requiring client-side aggregation:

- `family=firm_playbook` returns assumptions, benchmarks, and criteria.
- `family=precedents` returns decisions, risks, and relationships.
- `family=outcomes` returns outcomes.

Omitting `family` returns all visible Firm Intelligence. The repeatable
`record_types` query parameter selects several explicit record types. The
legacy singular `record_type` remains supported. When a family and explicit
types are combined, the explicit types narrow the family; incompatible filters
return an empty result rather than broadening the query.

## Evidence

Conversation citations are returned as structured objects. Artifact provenance
is available from `GET /v1/artifacts/{artifact_id}/provenance`. New artifacts
accept Vault (`PROV`), web (`WEB`), structured fact (`FACT`), consultation
(`CONSULT`), firm-prior (`FIRM`), and CoStar (`COSTAR`) evidence only.
