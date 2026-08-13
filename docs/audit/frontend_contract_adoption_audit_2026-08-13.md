# Cyrenza frontend contract adoption audit

**Date:** 13 August 2026  
**Backend:** `/Users/tumelorampai/Cyrenza-Backend-v4`  
**Frontend inspected:** `/Users/tumelorampai/Cyrenza-Platform-Vite`  
**Status:** Backend contract is published; frontend adoption and authenticated
browser acceptance are incomplete.

This is the implementation checklist for the frontend team. It describes the
browser-to-backend boundary and user-facing state the frontend must render. It
does not move extraction, CRE calculations, readiness, permissions, or
transaction decisions into React.

## 1. One browser boundary

- All authenticated product traffic goes through `/api/backend/v1`.
- Auth0 access tokens stay server-side in the BFF.
- `useAuthStore.currentWorkspaceId` is the one active-workspace identity.
- Every workspace-scoped query key includes that identity.
- Workspace switching invalidates or re-keys workspace data without clearing
  unrelated browser state.
- A query has separate loading, background refresh, true-empty,
  filtered-empty, access-denied, not-found, error, retry, and stale states.
- Structured backend errors and capability reasons are rendered; they are not
  collapsed into generic toasts.

## 2. Generate the contract

Generate or validate TypeScript types from the backend OpenAPI document. The
following named response models are the source of truth:

| Product state | Response model |
|---|---|
| Deal intake | `DealIntakeDetailResponse`, `DealIntakeListResponse`, `DealIntakeConfirmationResponse` |
| Deals list | `DealListResponse` |
| Deal shell | `DealDetailResponse` |
| Brief | `DealBriefEnvelope` |
| Review discovery | `ReviewSchemaResponse` |
| Core Review table | `TableRowsResponse` |
| Deal-specific Review table | `NativeReviewTableResponse` |
| Analysis fields | `AnalysisInputSchemaResponse` |
| Analysis runs | `AnalysisRunListResponse`, `AnalysisRunDetailResponse`, `AnalysisRunEnvelope` |
| Decision | `DecisionPackageListResponse`, `DecisionPackageDetailResponse`, `CheckpointDecisionResponse`, `FinalDecisionResponse` |
| Vault list/detail/upload | `VaultFileListResponse`, `VaultFileDetailResponse`, `VaultUploadResponse`, `VaultBulkUploadResponse` |
| Firm Intelligence | `FirmIntelligenceRecordListResponse`, `FirmIntelligenceRecordEnvelope` |
| Precedent and outcome comparison | `UnderwritingPrecedentListResponse`, `UnderwritingPrecedentDetailResponse`, `OutcomeComparisonListResponse` |
| Deal-ranked precedent | `ComparablePrecedentListResponse` |
| Outcome capture | `OutcomeInputSchemaResponse`, `FirmIntelligenceRecordEnvelope` |

Handwritten frontend enums must not drift from these schemas. The exact Deal
types are:

```text
acquisition
refinance
debt_placement
development
lease_transaction
disposition
workout
asset_review
```

## 3. Durable product routes

```text
/home
/deals
/deals/new
/deals/:dealId?view=brief
/deals/:dealId?view=review
/deals/:dealId?view=analysis
/deals/:dealId?view=decision
/vault
/vault/folders/:folderId
/firm-intelligence
/firm-intelligence/:recordId
/settings/connectors
```

The URL owns the selected core, record, and Deal view. Browser Back, Forward,
refresh, and shared deep links must restore the same place.

## 4. Deal Intake contract

Adopt:

```text
POST /deal-intakes
GET /deal-intakes/:intakeId
POST /deal-intakes/:intakeId/files
POST /deal-intakes/:intakeId/connected-imports
PATCH /deal-intakes/:intakeId/files/:intakeFileId
POST /deal-intakes/:intakeId/prepare
GET /deal-intakes/:intakeId/events
POST /deal-intakes/:intakeId/confirm
POST /deal-intakes/:intakeId/cancel
```

- Intake exists before a Deal.
- `proposal` is `DealIntakeProposalResponse`, not `Record<string, unknown>`.
- Attention items, processing errors, document summaries, property proposals,
  and intake files use their named response schemas.
- SSE text is derived from current events. Reconnect with `Last-Event-ID`, then
  resolve final state with `GET`.
- Confirmation uses the same intake/idempotency identity on retry.
- Navigate to the returned `deal_id?view=brief` only after confirmation.

## 5. Deals list, Deal shell, and Brief

Adopt:

```text
GET /deals
GET /deals/:dealId
GET /deals/:dealId/brief
PATCH /deals/:dealId
```

- Use backend search, filters, sorting, offset/limit, `has_more`, attention,
  critical date, owner, Property, and activity fields from `DealListResponse`.
- Do not derive material attention or critical dates in the browser.
- Render Deal actions from `DealCapabilitiesResponse`.
- Brief renders `DealBriefEnvelope`; it is not assembled from documents,
  issues, analysis, and decisions in a client `Promise.all`.
- Load Review, Analysis, and Decision only when opened.
- All mutations refresh the Deal shell and Brief because readiness and next
  actions may change.

## 6. Sources, Review, reconciliation, and Issues

Adopt:

```text
GET|POST /deals/:dealId/documents
PATCH|DELETE /deals/:dealId/documents/:documentId
GET /deals/:dealId/review-schema
GET /deals/:dealId/tables/{rent-roll|operating-statement|leases}
PATCH /deals/:dealId/tables/:tableName/:rowId
POST /deals/:dealId/tables/:tableName/review
GET|PUT /deals/:dealId/review-tables/:tableName
PATCH /deals/:dealId/review-tables/:tableName/:rowId
POST /deals/:dealId/review-tables/:tableName/review
GET /deals/:dealId/variances
PATCH /deals/:dealId/variances/:varianceId
GET|POST /deals/:dealId/diligence/issues
PATCH /deals/:dealId/diligence/issues/:issueId
POST /deals/:dealId/diligence/issues/sync
```

- `ReviewSchemaResponse` supplies the views and columns. Do not hard-code one
  acquisition-shaped tab set.
- Only request native table names returned by the Review schema.
- One shared ReviewTable renders core and native rows, typed columns,
  provenance, review states, server paging/filter/sort, corrections, and bulk
  review.
- A row correction invalidates the row/table, Deal Brief, reconciliation,
  Issues, readiness, and Analysis eligibility.
- Variance difference, materiality, and impact are server values.
- Issues are CRE diligence records and use returned per-issue capabilities.
- Tabular work lives here in Deals. Vault contains the source documents only.

## 7. Analysis contract

Use only:

```text
GET /deals/:dealId/analysis/input-schema
GET|POST /deals/:dealId/analysis/runs
GET /deals/:dealId/analysis/runs/:runId
POST /deals/:dealId/analysis/runs/:runId/review
```

The `/underwriting/*` frontend aliases are retired and return no canonical
OpenAPI contract.

- Render title, fields, required state, defaults, and help from
  `AnalysisInputSchemaResponse`.
- Do not maintain a universal acquisition form.
- Preserve readiness blockers and field errors.
- Show Base, Downside, and Upside from the returned run/scenarios.
- The browser performs no financial calculation.
- Open XLSX Outputs through the authenticated BFF artifact resolver.
- Analysis completion and human approval are separate states.

## 8. Decision and outcome contract

Adopt:

```text
GET|POST /deals/:dealId/decision-packages
GET /deals/:dealId/decision-packages/:packageId
PATCH /deals/:dealId/decision-packages/:packageId/checkpoints/:checkpointId
POST /deals/:dealId/decision-packages/:packageId/finalize
GET /deals/:dealId/outcomes/input-schema
POST /deals/:dealId/outcomes
```

- Prepare from an approved Analysis run only.
- `DecisionPackageDetailResponse.capabilities` owns allowed actions.
- Checkpoints use real workspace members, explicit order, assignment, role,
  note, conditions, and timestamps.
- Do not assign the preparer to committee by default.
- Final decision remains human and capability-gated.
- Outcome fields are Deal-type-specific and come from
  `OutcomeInputSchemaResponse`.
- Outcome is available only after a final decision.

## 9. Vault contract

Adopt:

```text
GET|POST /vault/folders
GET|PATCH|DELETE /vault/folders/:folderId
POST /vault/folders/:folderId/restore
GET /vault/files
GET|PATCH|DELETE /vault/files/:fileId
POST /vault/files/:fileId/restore
POST /vault/files/:fileId/reindex
GET /vault/files/:fileId/versions
PUT /vault/files/:fileId/access
POST /vault/upload
POST /vault/upload/bulk
GET /vault/files/:fileId/signed-url
GET /vault/trash
```

- `folder_id` is the canonical folder identity; `folder` is a display path.
- `VaultBulkUploadResponse` is an envelope with uploaded/failed counts,
  results, and errors. It is not `VaultUploadResponse[]`.
- Do not invent `created_at` or `updated_at` with the browser clock.
- One canonical file may contain multiple `deal_links`.
- Physical folder browsing, smart views, filename/metadata search, Deal,
  Property, and document-kind filters are distinct query parameters.
- Preview/download uses the BFF-safe signed URL/download boundary.
- Remove Vault review/search stubs and fake `unknown` processing responses.
  Deal Review owns durable review; Vault search is `GET /vault/files`.
- Trash and query errors must never be represented as an empty folder.

## 10. Connected sources contract

Adopt:

```text
GET /connectors/available
GET /connectors
GET /connectors/:connectorType/oauth/authorize
POST /connectors/:connectorType/connect
GET /connectors/:connectorId/browse
GET /connectors/:connectorId/resources
POST /connectors/:connectorId/sync
PATCH|DELETE /connectors/:connectorId
```

The Deal Intake picker browses Google Drive, OneDrive, Gmail, and Outlook and
passes selected resource IDs to the Intake connected-import endpoint. Provider
hierarchies and source paths are shown, not reconstructed in the browser.

## 11. Firm Intelligence contract

Adopt:

```text
GET /firm-intelligence/records
GET /firm-intelligence/records/:recordId
GET /firm-intelligence/underwriting-precedents
GET /firm-intelligence/underwriting-precedents/:precedentId
GET /firm-intelligence/outcome-comparisons
GET /deals/:dealId/comparable-precedents
```

- Firm Intelligence is firm-wide across every workspace the user can see.
  Do not silently add the active workspace filter.
- The primary environment exposes Precedents and Firm Playbook, not raw JSON.
- Resolve and link workspace, Property, Deal, Vault file, Output, decision,
  and evidence references by name.
- A Deal requests ranked comparable precedents from its Deal endpoint.
- Support server search, record type, Deal type, asset class, market, decision,
  effective period, sorting, and pagination.
- Show actual-versus-approved comparisons using
  `OutcomeComparisonListResponse`.

## 12. Current frontend drift found in this audit

The inspected frontend currently:

1. omits `lease_transaction` and `workout` from `DealType`;
2. calls retired `/deals/:id/underwriting/*` routes in its API client, tests,
   and authenticated acceptance journey;
3. types Intake proposals and errors as open records instead of named schemas;
4. limits Review view IDs to three acquisition tables plus fixed system views;
5. does not consume native Review-table contracts;
6. consumes Firm Intelligence records but not underwriting precedents, outcome
   comparisons, or Deal-ranked comparables;
7. maps Vault's display `folder` path into the `folder_id` identity;
8. types bulk Vault upload as an array instead of
   `VaultBulkUploadResponse`;
9. invents Vault timestamps with `new Date()` when fields are absent;
10. retains removed-endpoint stubs for Vault review, search, sharing, and file
    status;
11. keeps broad generic/legacy API modules and visible workspace code outside
    the four-core product boundary; and
12. has an authenticated test that assigns the Deal preparer as the sole
    Investment Committee approver.

## 13. Required implementation order

1. Generate/validate OpenAPI types and exact enums.
2. Replace all `/underwriting/*` paths with `/analysis/*` and rename the URL
   view to `analysis`.
3. Correct Intake proposal/event schemas and reconnection.
4. Adopt Deal list, Deal shell, Brief, and capabilities.
5. Build schema-driven core/native ReviewTable loading and invalidation.
6. Adopt Deal-specific Analysis schemas/runs/review.
7. Adopt Decision capabilities, real member checkpoints, and outcome schema.
8. Correct Vault mapping, bulk envelope, processing, signed URLs, and remove
   stubs.
9. Add Firm Intelligence precedents, comparisons, and Deal comparables.
10. Remove generic/legacy slices not used by Home, Deals, Vault, Firm
    Intelligence, Settings/security, or professional Outputs.
11. Update unit/contract tests to assert canonical paths and generated types.
12. Run the authenticated browser journey below.

## 14. Authenticated browser acceptance

The required journey is:

```text
real Auth0 login
→ resolve active workspace
→ reach Home, Deals, Vault, and Firm Intelligence by durable URL
→ start Deal Intake
→ add a real CRE package
→ observe and reconnect the SSE stream
→ review attention and proposal
→ confirm once and land on Brief
→ review/correct source-backed tables
→ resolve a variance and a diligence Issue
→ run and approve Deal-specific Analysis
→ prepare Decision
→ complete an independently assigned checkpoint
→ finalize the human decision
→ record a Deal-type-specific outcome
→ find the promoted record, precedent, and comparison in Firm Intelligence
→ find, preview, delete, and restore the canonical evidence in Vault
```

The suite must also cover refresh and Back/Forward, direct deep links,
workspace switch, viewer/editor/admin capabilities, duplicate confirmation,
SSE reconnect, failed extraction, mixed-property intake, filtered-empty versus
true-empty, stale/concurrent review, and large Review tables.

No authentication bypass or mocked API state is acceptable for this suite.
