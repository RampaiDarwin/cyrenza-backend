# Cyrenza Four-Section API Contract

Cyrenza exposes one CRE product through four frontend sections. These are
presentation boundaries, not separate backend products.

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
- Underwriting: `/v1/deals/{deal_id}/underwriting/runs`
- Decision: `/v1/deals/{deal_id}/decision-packages`
- Comparable precedents: `/v1/deals/{deal_id}/comparable-precedents`

The tabular product belongs inside a selected deal. It is how a professional
reviews normalized rent-roll, operating-statement, and lease records against
their source documents. Vault remains the file system; Deals owns reviewable
transaction data.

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

## Evidence

Conversation citations are returned as structured objects. Artifact provenance
is available from `GET /v1/artifacts/{artifact_id}/provenance`. New artifacts
accept Vault (`PROV`), web (`WEB`), structured fact (`FACT`), consultation
(`CONSULT`), firm-prior (`FIRM`), and CoStar (`COSTAR`) evidence only.
