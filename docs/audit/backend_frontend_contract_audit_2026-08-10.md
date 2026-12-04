# Cyrenza backend–frontend contract audit

Date: 10 August 2026

Backend audited: `/Users/tumelorampai/Cyrenza-Backend-v4`

Frontend audited: `/Users/tumelorampai/Cyrenza-Platform-Vite`

## Current implementation status

> Historical audit. Its gap analysis records the starting condition on
> 10 August 2026. For the current backend release decision and final local
> verification, use `backend_readiness_audit_2026-08-13.md` in this directory.

The initial audit below remains the source record for why the repair was
necessary. The following gaps have now been closed in code:

- one authoritative frontend workspace context and durable product routes;
- BFF-safe Vault authentication, full nested folders, canonical file links,
  metadata search, smart views, Trash/Restore, versions, and access details;
- a durable pre-Deal Intake aggregate with local file/folder intake, streamed
  events, reviewable proposals, atomic idempotent confirmation, and manual
  creation through the same transaction boundary;
- live Google Drive, OneDrive, Gmail, and Outlook browsing and selected-source
  import into the same durable Intake and canonical Vault model;
- capability-aware Deal, underwriting-review, approval, decision, and outcome
  actions;
- a server-filtered and paginated CRE Deals index with Property, owner,
  attention, critical-date, and activity read models;
- a composed Deal Brief endpoint with operating facts, metrics, risks,
  evidence readiness, approval position, and deterministic next actions;
- Deal Review tables with server pagination, search, CRE filters, sorting,
  source locators, correction, and bulk review;
- explicit accepted-risk governance for diligence, including required rationale,
  admin authority, per-issue action capabilities, and correct reopening state;
- hard gating that prevents the acquisition engine from running against any
  other Deal type;
- firm-wide Firm Intelligence across every visible workspace, with server
  filters, pagination, named Deal/Property/workspace/evidence references,
  structured precedents, comparable Deals, and underwriting-to-outcome
  comparisons; and
- removal of the obsolete parallel frontend connection client and store.

The deterministic transaction engines and asset-class-specific Deal Review
schemas named in the original remaining-work paragraph have since been built.
The remaining work is frontend contract adoption, authenticated browser
acceptance, and environment-specific validation with real provider credentials.

Latest verification:

- backend: 4,597 passed, 82 skipped, 0 failed;
- isolated PostgreSQL/RLS group: 14 passed, 1 skipped;
- frontend (before the latest backend read-model tranche): 66 passed and the
  monorepo TypeScript check passed; and
- the backend is running through `make dev`, which loads the repository-local
  runtime, identity, worker, platform, and migration database roles.

## Initial audit conclusion

Cyrenza does not currently have one complete user journey from Deal intake to Firm Intelligence.

The backend has a credible, tested CRE transaction spine:

`Deal + evidence → extracted CRE tables → reconciliation → diligence → underwriting → underwriting approval → decision → Firm Intelligence`

The frontend exposes parts of that spine, but it does not yet form a working product around it. The most important failures are not visual. They are state, contract, routing, permission, and orchestration failures between the two workspaces.

The current frontend can display existing Deals and operate several downstream review endpoints, but a normal user cannot reliably:

1. establish the active workspace on a fresh session;
2. create a Deal from the interface;
3. upload or link CRE documents to that Deal;
4. see processing progress from those documents;
5. approve an underwriting run;
6. prepare a decision package after underwriting, because approval is a backend prerequisite;
7. navigate the full Vault folder hierarchy or see root files;
8. use the backend’s CRE precedent intelligence; or
9. connect and select evidence from Google Drive, OneDrive, Gmail, or Outlook as part of Deal intake.

This means the frontend should not be cosmetically refined in its current shape. The product boundary must first be made coherent, and then the frontend should be corrected against that boundary.

## What was verified

- The frontend production build succeeds.
- The frontend TypeScript check succeeds.
- All 55 existing frontend unit tests pass.
- A targeted 77-test backend suite covering Deals, Deal uploads, tabular review, variances, diligence, underwriting, decisions, Firm Intelligence, connectors, and the complete CRE transaction test passes.
- The complete backend suite passes: 4,531 passed and 82 skipped.
- The backend OpenAPI document contains 175 operations in total and 60 operations under Deals, Properties, Vault, and Firm Intelligence.
- Only one of those 60 core operations exposes a named response schema reference in OpenAPI. Most frontend response types are therefore maintained by hand.

Passing tests do not mean the application journey is working. The frontend tests mock its own API helpers. There is no authenticated browser test proving that a user can create a Deal, attach evidence, approve underwriting, record a decision, and see the resulting Firm Intelligence.

## P0 — blockers to a complete product journey

### P0.1 There are two active-workspace sources of truth, and the product surfaces use the wrong one

The authenticated entry hydrates `useAuthStore`, including a current workspace. Deals, Home, and Firm Intelligence read `useWorkspacesStore.currentWorkspaceId` instead. No mounted application initializer calls `fetchWorkspaces()` for that store.

On a fresh session, `useAuthStore` can contain the correct workspace while `useWorkspacesStore` remains empty. The result is “No workspace selected” in the three core product surfaces even though authentication succeeded.

Vault has the opposite problem: its data hooks read the Auth store but also require `getAccessToken()` to be non-null. The Auth0 BFF design intentionally keeps the bearer token out of browser JavaScript, so this condition remains false and the Vault queries are disabled.

Required correction:

- establish one application workspace context;
- hydrate it once from the authenticated session and `/workspaces` response;
- make Home, Deals, Vault, Firm Intelligence, connectors, permissions, and query keys consume the same context;
- remove browser-token gating from BFF-backed queries;
- clear or re-key every workspace-scoped cache when the workspace changes.

### P0.2 “New deal” does not create a Deal

The global New Deal action only changes the client-only section to `deals`. There is no Deal creation screen, intake state, manual fallback, or call to `creApi.createDeal()` anywhere in the rendered product.

The backend already accepts an atomic Deal plus a new nested Property, or a Deal linked to an existing Property. That capability is only represented in a TypeScript API helper and its mocked unit test.

Required correction:

- New Deal must open a real intake route or state;
- support local files, folders, and manual creation;
- preserve the intake until confirmation;
- create the Property and Deal only after review;
- navigate to the created Deal by its durable ID.

### P0.3 The desired document-to-Deal path exists in the backend but is inaccessible in the frontend

The backend single-file upload accepts `deal_id` and `document_kind`, links the Vault file to the Deal, creates the Deal-document row, and schedules CRE ingestion.

The frontend Vault upload helper accepts a metadata argument but ignores it. It sends only `workspace_id` and `folder_id`. The CRE API client has no method for `POST /deals/{deal_id}/documents` either.

Consequences:

- files uploaded in Vault do not become Deal evidence;
- files uploaded from Home do not become Deal evidence, even when a Deal is selected;
- rent-roll, operating-statement, and lease extraction cannot begin from the user interface;
- the table, reconciliation, diligence, and underwriting screens normally remain empty;
- the Documents empty state tells users to “Link Vault files” but provides no way to do so.

Required correction:

- expose Deal-aware upload and existing-Vault-file linking in the frontend client;
- support document kind, source party, as-of date, effective date, and primary-version designation;
- add Deal-document reclassification, unlinking, and version-conflict operations to the backend contract;
- make bulk Deal intake a first-class backend operation rather than requiring one unrelated call per file.

### P0.4 The proposed intelligent Deal intake does not exist as a durable backend workflow

There is no intake resource that can represent:

- selected local or connected-source files before Deal creation;
- automatic CRE document classification;
- detected Property and transaction facts;
- duplicate and version warnings;
- multiple-Property ambiguity;
- missing expected evidence;
- the proposed Deal awaiting user confirmation; or
- real-time processing events for that proposal.

The current primitives can be manually orchestrated, but doing that in the browser would place transaction logic in the frontend and create partial Deals when a later call fails.

Required backend boundary:

- a durable `DealIntake` aggregate;
- streamed intake events containing user-visible progress and exceptions;
- a proposal read model;
- an edit/review operation;
- an atomic confirm operation that creates the Property, Deal, Vault hierarchy, Deal-document links, and extraction jobs;
- idempotency for retries and browser reconnection.

The streamed event descriptions must be dynamic states, not hard-coded phrases.

### P0.5 Underwriting can be run, but it cannot be approved from the frontend

The backend requires `underwriting_run.review_status == "approved"` before it will create a decision package. It exposes `POST /deals/{deal_id}/underwriting/runs/{run_id}/review` for this step.

The frontend CRE client does not expose that endpoint, its `UnderwritingRun` type omits the review fields, and the Underwriting screen has no approve or reject action. The Decision screen selects the latest completed run and attempts to create a package from it. The backend correctly rejects that request.

This is a hard break in the transaction lifecycle.

Required correction:

- represent pending, approved, and rejected underwriting review states;
- expose approve/reject with reviewer note;
- distinguish “calculation completed” from “authorized underwriting case”;
- enable Decision only for an approved run;
- refresh Deal readiness and decision eligibility after review.

### P0.6 Vault is not usable under the current authentication architecture

Vault’s folder and file queries require a browser access token. The authenticated product uses a server-side BFF specifically so browser code never receives that token. As a result, the main Vault query hooks do not run.

This is not caught by the current tests because they do not render the authenticated Vault with the production Auth0/BFF model.

Required correction: enable queries from authenticated session/workspace state, not from the presence of a browser bearer token.

### P0.7 Connected sources are not available in the product journey

The backend has live connector management for Gmail, Outlook, Google Drive, and OneDrive. The frontend also contains a live Connections component, but no rendered product route mounts it. The only `/settings/connectors` page is the OAuth return page.

Even if the management screen were reachable, the connector contract supports whole-source sync and coarse resources. It does not provide a Deal-intake picker for an email thread, individual files, multiple files, or one Drive folder.

Required correction:

- expose connector administration to authorized users;
- add provider browsing and selection contracts for Deal intake;
- import selected evidence into Vault with external source identifiers and provider paths;
- preserve the imported hierarchy;
- link the selection to the intake rather than globally syncing everything first.

## Capability-to-interface contract matrix

| Capability | Backend | Frontend client | Rendered user action | Status |
|---|---|---|---|---|
| List Deals | Yes | Yes | Yes | Partial: workspace state can prevent loading |
| Create Property + Deal | Yes | Yes | No | Blocked |
| Update Deal stage/status | Yes | No | No | Missing |
| Deal intake proposal | No | No | No | Missing end to end |
| Upload one file directly to Deal | Yes | No | No | Backend stranded |
| Link an existing Vault file to Deal | Yes | No | No | Backend stranded |
| Bulk Deal-aware upload | No | No | No | Missing end to end |
| List Deal documents | Yes | Yes | Yes | Read-only |
| Reclassify/unlink Deal document | No | No | No | Missing end to end |
| Rent-roll table | Yes | Yes | Yes | Downstream path exists |
| Operating-statement table | Yes | Yes | Yes | Downstream path exists |
| Lease table | Yes | Yes | Yes | Downstream path exists |
| Row correction/approval | Yes | Yes | Yes | Partial: no role gating or robust mutation state |
| Reconciliation variances | Yes | Yes | Yes | Partial |
| Diligence register | Yes | Yes | Yes | Partial: cannot create a manual issue |
| Run acquisition underwriting | Yes | Yes | Yes | Partial: shown for every Deal type |
| Download underwriting model | Yes | BFF-safe helper exists elsewhere | Direct backend-relative URL | Broken in local/BFF mode |
| Review underwriting | Yes | No | No | Lifecycle blocker |
| Create decision package | Yes | Yes | Yes | Cannot succeed through the current UI lifecycle |
| Assigned approval checkpoints | Yes | Yes | Partial | Creator assigns the checkpoint to themselves |
| Conditional checkpoint/decision | Yes | Client type supports | No | Missing user action |
| Admin final decision | Yes | Yes | Shown without role gate | Permission UX mismatch |
| Capture decision intelligence | Yes, automatic | N/A | N/A | Backend works after final decision |
| List Firm Intelligence records | Yes | Yes | Yes | Partial: forced to current workspace |
| List/get underwriting precedents | Yes | No | No | Backend stranded |
| Comparable precedents for a Deal | Yes | No | No | Backend stranded |
| Record actual outcome | Yes | Yes | Yes | UI offers it before a final decision exists |
| Nested Vault folders | Yes | Yes | No | Only root folders and files in one selected folder render |
| Root Vault files | Yes | Yes | No | Files at root are fetched but not rendered |
| Vault trash/restore | Yes | Yes | No | Backend stranded; delete copy is misleading |
| File versions and access | Yes | Yes | Yes | Partial |
| Vault search | No file-search contract | Sends ignored parameter | Folder-name filtering only | Missing end to end |
| Ingestion progress stream | No | No | No | Missing end to end |
| Connector management | Yes | Yes | Component not mounted | Backend stranded |
| Connected-source Deal picker | No | No | No | Missing end to end |

## P1 — serious architecture and UX-contract gaps

### P1.1 The four cores are not addressable routes

The production build exposes one authenticated `/` page. Home, Deals, Vault, and Firm Intelligence are Zustand states inside that page. A Deal has no URL.

Consequences:

- no deep link to a Deal, table, diligence issue, underwriting run, decision package, Vault folder, file, or Firm Intelligence record;
- browser Back/Forward does not represent product navigation;
- reload cannot restore the exact work position;
- committee members cannot share the authoritative review location;
- access-denied and not-found states cannot be handled at the route boundary.

Required route model:

- `/home`
- `/deals`
- `/deals/{deal_id}` with a small query or nested route for the active work surface
- `/vault` and `/vault/folders/{folder_id}`
- `/firm-intelligence` and `/firm-intelligence/{record_or_precedent_id}`

### P1.2 Deal detail loading is all-or-nothing and over-fetches hidden work

Opening a Deal fires six requests in one `Promise.all`. One failed supporting request makes the entire Deal unavailable. It also downloads documents, variances, diligence, underwriting runs, and decision packages before the user opens those areas.

The Workspace shell subsequently mounts all four cores after an idle callback, even when they are hidden. This creates background network work and state complexity that a simple professional platform does not need.

Required correction:

- load the Deal brief first;
- lazy-load each work surface;
- give each surface its own empty, loading, error, and retry state;
- use server-state caching and invalidation rather than manual mirrored arrays;
- do not mount hidden cores solely to make navigation feel warm.

### P1.3 Mutation errors and derived state become stale

Many table, variance, diligence, checkpoint, and final-decision mutations have no user-visible error handling. Local arrays are patched manually, but the authoritative Deal summary, readiness, material-variance count, blocking-issue count, and next-action state are not consistently re-fetched.

Required correction:

- use one query/mutation layer for Deals;
- invalidate the Deal brief and every affected readiness query after a mutation;
- preserve structured 409 readiness details instead of replacing them with generic copy;
- surface validation, permission, and conflict errors at the action that caused them.

The Underwriting screen also opens the backend-provided `artifact.download_url` directly. In local storage mode that value is `/v1/artifacts/{id}/download`, which resolves against the frontend origin rather than the authenticated `/api/backend` boundary. The application already has an authenticated artifact-download helper, but this Deal surface bypasses it. Underwriting and decision work products must always download through the same BFF-safe artifact resolver.

### P1.4 Permissions exist in the backend but are not modeled as product capabilities

The backend differentiates viewers, editors, workspace admins, tenant admins/owners, assigned checkpoint reviewers, file owners, and final-decision admins. The Deal frontend displays the same actions to everyone and lets the backend return 403.

The decision package UI assigns its single Investment Committee checkpoint to the current user. That defeats separation between preparer and approver and does not represent a professional firm’s approval discipline.

Required correction:

- return a capability map with the Deal, Vault file/folder, and decision package;
- render actions from capabilities, not duplicated role-name logic;
- allow selecting real workspace members and ordered approval checkpoints;
- show only the checkpoint assigned to the current reviewer as actionable;
- reserve finalization for users with the backend’s final-decision capability.

### P1.5 Firm Intelligence is not yet firm intelligence in the interface

The backend contains two relevant read models:

1. typed Firm Intelligence records created from decisions and outcomes;
2. structured underwriting precedents, including a Deal-specific comparable-precedent ranking endpoint.

The frontend only displays the first model. It forces the current workspace into the query, loads up to 200 records, and filters locally. It does not expose the structured precedents, comparable Deals, approved assumptions, decision distributions, or underwriting-to-actual variance as reusable CRE intelligence.

Required correction:

- default to all workspaces visible across the firm, with an optional workspace filter;
- make Decisions, Assumptions, Benchmarks, Risks, Criteria, Relationships, Outcomes, and Comparable Deals queryable read models;
- connect a Deal’s Underwriting and Decision surfaces to its comparable precedents;
- use server-side filters, pagination, and search;
- resolve Deal and evidence IDs into meaningful linked records, not raw identifiers.

### P1.6 Vault implements only a shallow folder browser

The backend supports nested folders and returns direct children by `parent_id`. The frontend root renders root folders only. Opening one folder renders files only; it does not render or navigate subfolders. The breadcrumb contains one folder label rather than the real hierarchy.

Additional Vault gaps:

- root files are not shown;
- folder import hierarchy is not represented;
- no Trash surface exists even though delete is recoverable for 30 days;
- the delete confirmation says the action cannot be undone;
- the visible search filters root folder names only;
- the frontend sends a `search` query parameter to `/vault/files`, but the backend does not define or apply it;
- no smart views exist for Needs Review, Unassigned, By Deal, By Property, or By Document Type;
- one canonical file linked to multiple Deals is not represented in Vault details.

Required correction:

- render folders first and files beneath them at every level;
- drive navigation by `folder_id` route plus full breadcrumb ancestry;
- show root files;
- add Trash and Restore;
- add server-side metadata search and smart views;
- expose Deal, Property, document kind, source party, period, version, extraction, and review metadata in the Vault read model.

### P1.7 The frontend contract is hand-maintained against mostly untyped backend responses

The backend uses strict request models for much of the CRE surface but generally returns untyped dictionaries. Only one of the 60 core OpenAPI operations has a named response schema reference.

This makes it easy for the frontend to omit lifecycle fields such as underwriting review status or to preserve stale client APIs that no longer exist. The repository currently contains dormant clients and stores for removed generic source-connection and Firm POV endpoints.

Required correction:

- define response models for every core endpoint;
- generate or mechanically validate the frontend client from OpenAPI;
- version intentional breaking changes;
- delete dormant v4 stubs and unused generic professional-services stores;
- add a CI contract-diff check.

### P1.8 Deal types are enumerated but not implemented end to end

Both workspaces enumerate acquisition, refinance, development, disposition, debt placement, and asset review. The deterministic underwriting service and the rendered form are acquisition-specific. The frontend displays “Acquisition underwriting” for every Deal type.

This is a CRE integrity issue, not merely a missing feature. A refinance, development, credit, disposition, or asset-review Deal must never appear to have been correctly underwritten by an acquisition-only input form.

Required correction:

- gate the current deterministic engine to acquisition Deals;
- return a Deal-type capability/readiness schema;
- implement each additional Deal type deliberately with its own inputs, deterministic calculations, checks, and decision output;
- keep the same four-surface shell while adapting the content.

### P1.9 The Deal Brief is too thin for the intended CRE product

The current backend Deal summary is mainly workflow counts and readiness. The frontend Overview shows basic Property fields, target price/dates, three arbitrary metrics from the latest run, and counts.

Missing from a proper CRE Deal Brief are a stable, typed read model for:

- transaction-specific headline metrics;
- investment or credit case;
- material risks with economic impact;
- evidence readiness;
- missing source evidence;
- unresolved assumptions;
- next required actions;
- approval position; and
- current recommendation.

This should be one backend-composed read model. The frontend should not infer it from six collections.

### P1.10 Home can visually change Deal context without changing the authoritative conversation context

The Home composer sends `deal_id` only when starting a new conversation, which is correct for durable conversation anchoring. However, the Deal picker remains editable during an existing conversation and continues to display the newly selected Deal even though that value is not sent and the backend conversation remains anchored to its original Deal.

Required correction:

- show the authoritative Deal attached to the active conversation;
- lock that Deal for the conversation, or make “switch Deal” explicitly start a new Deal-bound conversation;
- ensure attachments added in a Deal-bound conversation are linked or intentionally staged for confirmation as Deal evidence;
- never let client display state imply that the backend’s active `deal_id` changed when it did not.

## P2 — cleanup and product-discipline gaps

- The rendered Deal hierarchy is `Overview / Documents / Analysis / Decision`, with Underwriting buried inside Analysis. It does not match the intended transaction sequence of `Deal Brief / Deal Review / Underwriting / Decision`.
- The tabular work is correctly Deal-owned, but the component is embedded inside a 1,600+ line monolith. It needs a reusable Deal Table work surface, not a separate core.
- Deal status and search are filtered client-side after requesting up to 200 Deals. Server filters and pagination are not used.
- Firm Intelligence similarly loads 200 records and filters locally.
- Table fetch failure is converted into an empty table, making “backend failed” indistinguishable from “no extracted rows.”
- The latest underwriting item is displayed without consistently checking that it completed successfully.
- The outcome action appears when any package exists, although the backend requires a finalized decision.
- Conditional approval is supported in backend contracts but not in the rendered checkpoint or final-decision actions.
- The connector OAuth full-page fallback redirects to `/workspace`, but the production application has no `/workspace` route.
- Several frontend comments and types still describe generic AI-employees, generic knowledge, MCP, Slack, marketing, HR, or removed v4 endpoints. These should not remain in the buildable product boundary unless they power one of Cyrenza’s four cores.

## Backend strengths to preserve

The audit should not trigger a backend rewrite. The following foundations are sound and should remain authoritative:

- one FastAPI process and one transaction boundary;
- tenant isolation and workspace membership checks;
- Property and Deal as separate records;
- source-linked Deal documents;
- deterministic rent-roll, operating-statement, and lease tables;
- reconciliation variances;
- CRE diligence issues;
- underwriting readiness and deterministic calculations;
- explicit underwriting review;
- ordered approval checkpoints and a final decision;
- automatic promotion of decision intelligence and underwriting precedents;
- outcome capture against approved metrics;
- Vault folder, version, access, trash, and ingestion primitives;
- authenticated BFF and SSE pass-through for Home.

## Recommended closure sequence

### Stage 0 — establish the product contract

1. Freeze the four-core information architecture and authoritative object model.
2. Establish one workspace context and one route model.
3. Add typed backend responses and a generated/validated frontend client.
4. Define a shared capability model for viewer/editor/reviewer/admin actions.
5. Add an authenticated cross-workspace test harness.

Exit condition: Home, Deals, Vault, and Firm Intelligence load the same workspace and have durable URLs.

### Stage 1 — complete Deal intake

1. Implement the durable Deal-intake aggregate and stream.
2. Add local-file, folder, email-thread, Drive, and OneDrive selections.
3. Add CRE classification, version/duplicate checks, Property/transaction proposal, and Review.
4. Confirm atomically into Property + Deal + Vault + Deal documents + extraction.
5. Implement the manual fallback through the same Deal contract.

Exit condition: a new authenticated user can create a Deal from a real package without an assistant being responsible for frontend state.

### Stage 2 — complete Deal execution

1. Recompose the Deal as Brief, Deal Review, Underwriting, and Decision.
2. Keep Rent Roll, Operating Statement, and Leases as Deal-owned tabular work.
3. Add progressive processing states, evidence preview, corrections, variance resolution, and diligence.
4. Add underwriting review and correct role/capability gates.
5. Add real approval assignees, conditional decisions, and finalization.

Exit condition: one Deal can move from uploaded package to finalized decision entirely through the interface.

### Stage 3 — complete Vault

1. Remove the BFF-incompatible token gates.
2. Render root files, nested folders, breadcrumbs, Trash, and Restore.
3. Add CRE metadata search and smart views.
4. Preserve external provider paths and canonical multi-Deal links.

Exit condition: every uploaded or connected document is findable, navigable, permission-correct, and traceable to its CRE context.

### Stage 4 — complete Firm Intelligence

1. Expose records, precedents, comparable Deals, and outcomes.
2. Make the default scope firm-wide across visible workspaces.
3. Add server-side filtering and meaningful evidence links.
4. Connect precedents back into Deal underwriting and decision work.

Exit condition: a professional can find what the firm assumed, approved, experienced, and learned without searching raw documents.

### Stage 5 — expand CRE depth without expanding the shell

1. Gate the acquisition engine correctly.
2. Add refinance, debt placement, development, disposition, and asset-review deterministic schemas one by one.
3. Add asset-class-specific Deal Review tables behind the same small navigation.

Exit condition: the interface remains visually small while the Deal behavior is genuinely transaction- and asset-class-specific.

## Required acceptance journey

The next implementation phase should not be accepted until one automated browser test proves this exact path against real backend contracts:

1. authenticate through the BFF;
2. resolve the active workspace;
3. start New Deal;
4. upload a rent roll, operating statement, and lease;
5. receive streamed intake progress;
6. review and confirm the proposed Property and Deal;
7. open the durable Deal URL;
8. observe documents processing independently;
9. review and correct tabular rows with source evidence;
10. resolve or accept material variances and diligence issues;
11. run deterministic underwriting;
12. approve the underwriting run as an authorized reviewer;
13. prepare a decision package with a different assigned approver;
14. complete checkpoints and finalize the decision;
15. verify the resulting decision, assumptions, risks, benchmarks, and precedent in Firm Intelligence;
16. record an actual outcome and verify underwriting-to-actual variance;
17. find the canonical source files in nested Vault folders and restore one from Trash.

Until this journey passes, Cyrenza has strong CRE backend components and a frontend prototype, but not yet one coherent CRE professional platform.
