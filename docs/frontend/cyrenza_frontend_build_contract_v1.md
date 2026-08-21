# Cyrenza Frontend Build Contract v1

**Status:** Superseded — frontend expansion against the fixed four-environment
Deal shell is on hold. See
[`Cyrenza Product Truth Audit`](../research/cyrenza_product_truth_audit_2026-08-21.md).

**Audience:** Frontend engineering and product design

**Product:** Authenticated Cyrenza application

This document tells the frontend team what environment to build. It does not
describe Cyrenza's internal agents, extraction pipeline, reasoning, or financial
implementation. The frontend presents durable backend state and gives CRE
professionals fast, obvious ways to review and act on it.

This document records the previous contract for audit purposes. It is not the
current source of product truth.

## 1. The product in one sentence

Cyrenza is the professional work platform in which commercial real estate firms
create and execute Deals, verify their evidence, analyse their economics, make
decisions, and retain firm precedent.

The interface has four and only four primary destinations:

| Destination | User expectation |
|---|---|
| Home | Ask Cyrenza and continue work |
| Deals | Execute a CRE transaction or asset decision |
| Vault | Find and verify the firm's source documents |
| Firm Intelligence | Find approved firm precedent and the Firm Playbook |

Do not add a separate product area for tables, workflows, outputs, agents,
analytics, tasks, projects, or documents. Those are capabilities inside the
four destinations.

## 2. Product boundaries

These ownership rules are non-negotiable:

- **Deals owns the work.** Reviewed tables, reconciliations, diligence,
  assumptions, analysis, approvals, and outcomes belong to a Deal.
- **Vault owns the evidence.** The canonical file, folder, version, metadata,
  preview, access, and links belong to Vault.
- **Firm Intelligence owns approved reusable knowledge.** It does not contain
  draft Deal work or a second copy of Vault.
- **Home directs work.** It is not another system of record.
- A **Property** is the enduring physical asset. A **Deal** is one transaction
  or formal decision concerning that property.
- The frontend never calculates CRE economics, decides readiness, invents
  missing Deal state, or infers user permissions. It renders backend contracts.

## 3. Language the user sees

Use these names consistently:

- `Deal`, not project or workflow
- `Brief`, `Review`, `Analysis`, `Decision`
- `Sources`, not inputs
- `Issues`, not tasks
- `Outputs`, not artifacts
- `Firm Intelligence`, not Firm Knowledge
- `Cyrenza`, not agent, employee, copilot, or specialist
- `Review`, `Approve`, `Resolve`, `Accept risk`, `Run analysis`, and
  `Prepare decision`, not process or execute workflow

`Underwriting` remains valid CRE language inside an analysis where it is the
actual work. It is not the universal navigation label because a lease approval,
workout comparison, disposition bid review, and asset review are not all best
described as underwriting.

## 4. Route contract

Routes must be durable, reload-safe, deep-linkable, and compatible with browser
Back and Forward.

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

The URL is authoritative for the current destination, Deal, and Deal view.
Opening a secondary panel must not replace the primary route.

## 5. Shared interaction rules

Every primary screen must implement these states explicitly:

- initial loading;
- background refresh without clearing current content;
- genuine empty state;
- filtered-empty state;
- recoverable query error with retry;
- access denied;
- record not found;
- mutation in progress;
- mutation failure with the user's unsaved input preserved; and
- stale or changed data when another reviewer has updated the record.

Do not use an empty array to represent loading or a failed request. Do not show
the product's onboarding empty state when a filter simply returned no matches.

Only one contextual panel may be open at a time: Cyrenza, source evidence,
document preview, row detail, or record detail. The main workspace must retain
its filter, selection, scroll, and active Deal view when the panel closes.

The frontend consumes backend capability fields such as `can_edit_deal`,
`can_review_tables`, `can_run_underwriting`, and `can_finalize_decision`.
Disabled actions must explain why. Hidden permission logic must not be
reimplemented from workspace-role strings.

## 6. Deals list

`Deals` opens to one server-backed list of active Deals. This is the firm's live
transaction and formal asset-decision register, not a project board.

The list supports:

- search by Deal, property, location, counterparty, or Deal code;
- filters for Deal type, asset class, stage, owner, and attention;
- sorting by latest activity, critical date, Deal/property, stage, owner, and
  headline metric;
- server pagination; and
- a single primary action: `New Deal`.

The visible row contains only:

- Deal/property identity;
- Deal type and asset class;
- location;
- stage;
- owner;
- one context-appropriate headline metric;
- material attention count;
- critical date when one exists; and
- latest activity.

Do not show every financial field. Do not use a card gallery. Do not expose
internal status payloads.

### Deals empty states

When the firm has no Deals:

```text
No Deals yet

Create a Deal from an OM, rent roll, email, folder, or Deal package.

[New Deal]
```

When filters return no Deals:

```text
No Deals match these filters.

[Clear filters]
```

## 7. Deal creation

`New Deal` opens one intake environment. The first choice is evidence, not a
long form.

The environment accepts:

- drag-and-drop files;
- local file selection;
- a local folder;
- Google Drive files or folders;
- OneDrive files or folders;
- Gmail threads or attachments;
- Outlook threads or attachments; and
- `Enter manually`.

The selected package is a temporary intake. It is not a Deal until the user
confirms it.

### Live intake state

Subscribe to the intake event stream. Render a small number of plain-language
activities from the current events. Never hard-code a fake fixed sequence and
never show chain-of-thought or raw event JSON.

Example, not prescribed copy:

```text
Preparing Deal

Reading documents
Identifying the property and transaction
Preparing Deal details
```

The wording may change as actual events arrive. Keep the selected source list
available behind a disclosure, but show a detailed inventory only when a file,
version, duplicate, property, or classification needs attention.

### Proposal state

When the backend returns a proposal, show one compact confirmation:

```text
Atlantic Quarter Acquisition

Retail · Cape Town
R480m · 84,200 sqm
28 documents

2 items need confirmation

[Create Deal]  [Review]
```

The values and labels come from the proposal contract. Do not assume every Deal
has a price, area, occupancy, or 28 documents.

`Review` opens only fields that need confirmation plus the small set of core
Deal/property facts. It is not a full editable database form.

`Create Deal` calls the atomic confirmation endpoint once. Disable duplicate
submissions while confirming. A retry uses the same intake and idempotency key.
On success, navigate to the returned `deal_id` and `view=brief`.

### Manual creation

Manual creation requests only:

- Deal name;
- Deal type;
- existing or new Property;
- asset class;
- location/market;
- currency;
- target price, financing request, or other context amount when known; and
- owner.

The supported Deal types are:

- Acquisition
- Refinance
- Debt placement / credit
- Development
- Lease transaction
- Disposition
- Workout
- Asset review

Additional metadata sits behind `More details`. Manual creation lands in the
same Deal environment and is not a reduced kind of Deal.

## 8. The Deal environment

Every Deal uses the same four-view shell:

1. **Brief**
2. **Review**
3. **Analysis**
4. **Decision**

Stage is Deal state, not a fifth navigation system. Files are contextual
evidence, not a fifth Deal view.

The Deal header contains:

- Deal/property name;
- Deal type and asset class;
- location;
- stage;
- at most two headline values;
- material-attention count;
- `Files`; and
- `Ask Cyrenza`.

The same shell remains for all Deal types. The backend changes the Review views,
Analysis label/schema, metrics, required evidence, and Decision vocabulary.

### Brief

Brief is the fastest accurate understanding of the Deal. Render the composed
Deal Brief response; do not assemble a parallel interpretation from several
collections.

It contains:

- identity and current Deal position;
- transaction- and asset-specific headline metrics;
- concise investment, credit, development, leasing, workout, disposition, or
  asset-strategy case;
- evidence readiness;
- material risks and blocking issues;
- current recommendation and approval position; and
- no more than three next actions returned by the backend.

Avoid a KPI-card wall. Every risk, missing-evidence item, metric, and next action
must open its real destination in Review, Analysis, Decision, or Vault.

### Review

Review is where users verify what the Deal is based on. It has a compact
backend-provided view switcher. Do not hard-code one universal set of tabs.

System views are:

- Sources
- Reconciliation, when relevant
- Issues

CRE table views are supplied by `GET /deals/:dealId/review-schema`. Examples
include:

- Rent roll, operating statement, and current-effective leases
- Debt terms and covenants
- Development budget, programme, draws, and leasing/absorption
- Lease proposals and landlord economics
- Disposition bids and net proceeds
- Workout covenants and remedies
- Asset performance and capital plan

The first Review view should be the highest-priority unresolved exception when
one exists; otherwise use the first useful source/table view from the response.

#### Shared ReviewTable

Build one reusable `ReviewTable` foundation. A backend schema supplies view ID,
label, columns, data types, editable state, evidence behavior, and allowed
actions.

It must support:

- server pagination, sorting, filtering, and search;
- virtualized scrolling for large sets;
- sticky headers and identity columns;
- typed currency, percentage, ratio, area, date, duration, and status cells;
- inline correction with validation errors at the affected field;
- row and range selection;
- bulk approve/reject where the capability exists;
- unreviewed, approved, corrected, rejected, low-confidence, and conflict
  states;
- one-click access to exact source evidence; and
- preserved selection while evidence is inspected.

Default to material exceptions and unreviewed changes. `Show all` reveals the
complete table. Do not build an Excel clone, formula language, arbitrary table
builder, or generic spreadsheet product.

The table lives in **Deals > Review**. Vault may start `Analyse in Deal`, but
Vault never owns a durable review table.

#### Reconciliation

A variance presents:

- the two conflicting values;
- their source documents and source locations;
- the financial or transaction effect;
- materiality;
- controlling-source selection;
- resolution or dismissal with rationale; and
- conversion to an Issue when appropriate.

The frontend must not calculate the difference or materiality.

#### Issues

Issue rows are CRE diligence records, not generic tasks. They expose category,
severity, status, financial impact, transaction consequence, evidence, owner,
critical date, required resolution, and accepted-risk rationale. Render the
actions returned by backend capabilities.

### Analysis

The navigation label is `Analysis`. Its title and contract are Deal-specific:

| Deal type | Analysis title |
|---|---|
| Acquisition | Acquisition underwriting |
| Refinance | Refinance analysis |
| Debt placement / credit | Credit and debt sizing |
| Development | Development feasibility |
| Lease transaction | Lease economics |
| Disposition | Disposition analysis |
| Workout | Workout and recovery analysis |
| Asset review | Asset strategy review |

The frontend retrieves the analysis input schema and renders only the returned
fields. It distinguishes source-derived values, firm assumptions, user
overrides, calculations, and unresolved exceptions using backend metadata.

The normal sequence is:

1. show readiness and blockers;
2. show source-backed assumptions;
3. allow permitted overrides with required rationale;
4. run Base, Downside, and Upside;
5. show headline results and binding constraints;
6. allow source/calc inspection;
7. open or download the generated XLSX Output; and
8. submit the run for human approval.

Do not calculate scenarios in the browser. Do not silently replace a structured
readiness conflict with a generic toast.

### Decision

Decision is the human approval record. It is locked until the backend says the
required analysis is approved.

It contains:

- recommendation;
- approved analysis and material assumptions;
- concise decision case;
- material risks and mitigants;
- unresolved risks explicitly accepted for decision;
- conditions;
- real approval checkpoints and assigned workspace members;
- professional Decision Outputs; and
- final decision and eventual actual outcome.

Only show actions allowed by backend capabilities. Final actions use the
vocabulary returned for the Deal, normally `Approve`, `Approve with conditions`,
`Decline`, or `Return for revision`.

Do not assign the preparer as an approver automatically in the UI. Do not allow
AI output to appear as a final human decision.

## 9. Vault

Vault is a familiar folder-based document environment with CRE intelligence
underneath it.

It uses three functional regions:

- folder/smart-view navigation;
- the current folder's subfolders and files; and
- one optional preview/details panel.

At each folder level show subfolders first and files beneath them. Keep the full
breadcrumb visible. Support nested navigation, root files, create, rename,
move, upload, restore, and authorized delete.

When a complete Drive or OneDrive folder/data room is imported, preserve its
source hierarchy. Do not silently reorganize a broker, seller, borrower,
lender, or adviser data room.

Cyrenza may also create a minimal canonical hierarchy:

```text
Properties
  Property
    Deals
      Deal
        Source Documents
        Outputs
```

Do not require users to maintain an elaborate prescribed taxonomy. The same
canonical file can be linked to a Property, multiple Deals, a tenant, lease,
Issue, analysis run, or decision package without creating duplicate binaries.

### Vault metadata

Folders answer where a file is. Metadata answers what the evidence means.
Support CRE metadata for Property, Deal, document type, source party, tenant,
as-of date, effective date, period covered, version, primary-source status,
extraction status, review status, and confidentiality.

The default file row stays small: name, CRE document type, linked Deal/property,
as-of date, and status. Detailed metadata, versions, links, access, and
processing state live in the details panel.

### Vault smart views

Smart views are live filters, not physical folders:

- Needs Review
- Recently Added
- Unassigned
- By Deal
- By Property
- By Document Type
- Trash

Search must query filenames and CRE metadata on the server.

### Vault actions

A user can preview, download, inspect evidence, manage versions, link to a Deal,
or choose `Analyse in Deal`. If selected files are not Deal-linked, ask the user
to select an existing Deal or create one. Durable analysis always opens in that
Deal's Review environment.

### Vault empty states

Empty firm Vault:

```text
No documents yet

Upload files or import a folder. Documents added through Deals will also appear here.

[Upload]
```

Empty folder:

```text
This folder is empty.

[Upload files]  [New folder]
```

Filtered/search empty:

```text
No documents match this search.

[Clear search]
```

Trash empty:

```text
Trash is empty.
```

Do not say deletion cannot be undone when the backend retention policy permits
restore.

## 10. Firm Intelligence

Firm Intelligence exists because the value of a CRE firm is not only its files;
it is the investment, credit, development, leasing, workout, and asset-management
judgment accumulated across Deals.

It is one search-first environment with two collections:

- **Precedents:** prior decisions, approved analysis, comparable Deals,
  conditions, counterparties, and actual outcomes.
- **Firm Playbook:** approved criteria, assumptions, thresholds, benchmarks,
  conventions, and risk/mitigant patterns.

Support server search and filters for record type, Deal type, asset class,
market, period, decision, and relevant metric ranges. Each result must show a
human name and context—never raw Deal, artifact, or source IDs.

Opening a record shows:

- what the firm decided or believes;
- the context in which it applies;
- effective date and approval state;
- originating Deal and decision;
- supporting evidence; and
- actual-versus-underwritten outcome when available.

When opened from a Deal, request context-ranked precedents and preserve a direct
return to the Deal. Do not present Firm Intelligence as a wiki, file manager,
knowledge graph, or second chatbot.

Empty Firm Intelligence:

```text
No firm precedent yet

Approved decisions, assumptions, and outcomes will appear here as your firm completes Deals.
```

Filtered/search empty:

```text
No firm precedent matches this search.

[Clear filters]
```

## 11. Backend integration rules

- Use the authenticated BFF/API client. Never read an access token from browser
  storage to call Vault or download an Output.
- Browser requests use the same-origin `/api/backend/v1` boundary. The frontend
  must not construct a second direct-to-backend client for any of the four
  product areas.
- Use one authoritative active workspace context for every query and mutation.
- Query keys include workspace and record identity.
- Load Deal Brief first. Load Review tables, Analysis runs, Decision state, and
  files when their environment opens.
- Preserve structured backend errors, especially `code`, readiness checks,
  attention items, field errors, and capabilities.
- Prefer generated or OpenAPI-validated types. Do not maintain a second manual
  enum for Deal types, document kinds, Review view IDs, or Analysis fields.
- Reconnect SSE with the last event ID and resolve final state with a normal GET.
- Mutations invalidate only affected read models; do not clear the entire app.
- Downloads resolve through the authenticated artifact endpoint.
- Raw provenance markers, storage paths, provider tokens, tenant IDs, and model
  reasoning never appear in the interface.

## 12. Required frontend corrections

The current frontend must make these specific corrections:

1. Rename the Deal workspace views from `Deal Room` to `Review` and from
   `Underwriting` to `Analysis`.
2. Use backend-provided Review schemas instead of hard-coding three tables.
3. Add `lease_transaction` and `workout` to Deal creation and generated types.
4. Replace any acquisition-shaped universal analysis form with the returned
   Deal-specific input schema and title.
5. Keep Review tables inside Deals; remove any durable tabular workspace from
   Vault or top-level navigation.
6. Implement Vault as folders plus CRE metadata plus smart views, preserving
   imported hierarchies and canonical files.
7. Render Firm Intelligence as Precedents and Firm Playbook with named, linked
   sources; never expose raw records or JSON.
8. Keep stage separate from Deal navigation.
9. Make all lists server-backed and distinguish loading, error, true empty, and
   filtered empty.
10. Remove legacy workflow, generic professional-services, and visible-agent
    concepts from the authenticated product.

## 13. Canonical backend endpoint map

Generate frontend types from the authenticated service's OpenAPI document. The
named response schemas in OpenAPI are the source of truth; do not recreate
their fields as handwritten TypeScript interfaces. The canonical product
endpoints are:

### Deal intake and Deal identity

| User action | Endpoint |
|---|---|
| Start or resume intake | `POST /v1/deal-intakes`, `GET /v1/deal-intakes/{intake_id}` |
| Add an existing Vault file | `POST /v1/deal-intakes/{intake_id}/files` |
| Import selected connected-source resources | `POST /v1/deal-intakes/{intake_id}/connected-imports` |
| Confirm an attention item | `PATCH /v1/deal-intakes/{intake_id}/files/{intake_file_id}` |
| Start/restart proposal preparation | `POST /v1/deal-intakes/{intake_id}/prepare` |
| Stream actual processing state | `GET /v1/deal-intakes/{intake_id}/events` |
| Confirm exactly once | `POST /v1/deal-intakes/{intake_id}/confirm` |
| Manual fallback | `POST /v1/deals` |

Intake event names and payloads drive the live status text. Do not hard-code a
fixed sequence. After `confirm`, navigate using the returned `deal_id`.

### Deals

| Environment | Endpoint |
|---|---|
| List | `GET /v1/deals` |
| Deal shell and capabilities | `GET /v1/deals/{deal_id}` |
| Brief | `GET /v1/deals/{deal_id}/brief` |
| Sources | `GET /v1/deals/{deal_id}/documents` |
| Add/reclassify/unlink source | `POST`, `PATCH`, `DELETE /v1/deals/{deal_id}/documents...` |
| Review schema | `GET /v1/deals/{deal_id}/review-schema` |
| Core tables | `GET /v1/deals/{deal_id}/tables/rent-roll`, `operating-statement`, or `leases` |
| Deal/asset-specific tables | `GET /v1/deals/{deal_id}/review-tables/{table_name}` |
| Review or correct rows | The matching `PATCH` row and `POST .../review` endpoints |
| Reconciliation | `GET /v1/deals/{deal_id}/variances` |
| Issues | `GET /v1/deals/{deal_id}/diligence/issues` |
| Analysis fields | `GET /v1/deals/{deal_id}/analysis/input-schema` |
| Analysis runs | `POST`, `GET /v1/deals/{deal_id}/analysis/runs` |
| Analysis review | `POST /v1/deals/{deal_id}/analysis/runs/{run_id}/review` |
| Decision packages | `POST`, `GET /v1/deals/{deal_id}/decision-packages` |
| Package, checkpoints, capabilities | `GET /v1/deals/{deal_id}/decision-packages/{package_id}` |
| Final decision | `POST /v1/deals/{deal_id}/decision-packages/{package_id}/finalize` |
| Outcome fields and capture | `GET /v1/deals/{deal_id}/outcomes/input-schema`, `POST /v1/deals/{deal_id}/outcomes` |

Only request table IDs returned by `review-schema`. Use the `/analysis/...`
routes; legacy `/underwriting/...` aliases are intentionally absent from
OpenAPI. Render Deal and Decision actions from returned `capabilities`.

### Vault

| User action | Endpoint |
|---|---|
| Browse folders | `GET /v1/vault/folders` |
| Folder detail and breadcrumbs | `GET /v1/vault/folders/{folder_id}` |
| Create, rename, move, delete, restore | The matching `/v1/vault/folders...` mutation |
| Browse, search, or apply smart views | `GET /v1/vault/files` |
| File detail and every Deal link | `GET /v1/vault/files/{file_id}` |
| Upload | `POST /v1/vault/upload` or `/v1/vault/upload/bulk` |
| Move, permissions, delete, restore | The matching `/v1/vault/files...` mutation |
| Versions | `GET /v1/vault/files/{file_id}/versions` |
| Preview/download | `GET /v1/vault/files/{file_id}/signed-url` |
| Trash | `GET /v1/vault/trash` |

Pass `folder_id` only for physical browsing. Search, smart views, Deal,
Property, and document-kind filters query canonical files across folders.

### Firm Intelligence

| User need | Endpoint |
|---|---|
| Search Precedents and Firm Playbook | `GET /v1/firm-intelligence/records` |
| Open one approved record | `GET /v1/firm-intelligence/records/{record_id}` |
| Search underwriting precedents | `GET /v1/firm-intelligence/underwriting-precedents` |
| Compare approved analysis with actuals | `GET /v1/firm-intelligence/outcome-comparisons` |
| Retrieve Deal-ranked comparables | `GET /v1/deals/{deal_id}/comparable-precedents` |

Firm Intelligence queries span all workspaces visible to the user. Do not add
the active `workspace_id` unless the user explicitly applies that filter.

## 14. Acceptance journey

The frontend is ready when an authenticated browser test proves this journey
without seed-only UI or mocked API state:

```text
Login
→ resolve active workspace
→ open Deals
→ start Deal intake
→ add a CRE package
→ render live intake events
→ review the proposal
→ confirm the Deal once
→ land on Brief
→ open Review
→ review/correct source-backed table exceptions
→ resolve a material variance and Issue
→ open Analysis
→ satisfy readiness and run scenarios
→ approve the analysis
→ prepare Decision
→ complete independent checkpoints
→ record the final decision
→ find the promoted precedent in Firm Intelligence
→ find, preview, delete, and restore its source evidence in Vault
```

Also verify deep links, refresh, Back/Forward, workspace switching, viewer and
editor permissions, concurrent changes, large tables, intake reconnect, failed
extraction, duplicate confirmation, and filtered-empty states.

## 15. Final product test

A first-time CRE professional should understand the product without training:

- go to Deals to do the transaction;
- use Review to verify the evidence;
- use Analysis to test the economics;
- use Decision to govern the judgment;
- go to Vault to find the source; and
- go to Firm Intelligence to see what the firm has approved or learned before.

The screen remains calm because the interface shows only the state and action
that matter now. The product remains unmistakably CRE because every object,
table, metric, exception, decision, and precedent is native to commercial real
estate.
