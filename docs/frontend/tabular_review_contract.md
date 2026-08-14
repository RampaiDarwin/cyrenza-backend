# Tabular Review frontend contract

## Product boundary

Tabular is a Deal capability. It is not a Vault spreadsheet editor and it is
not a separate generic matrix product.

One Deal can own several saved Tabular Reviews. Each Review has one clear CRE
purpose and one row-subject model. Examples include a current-effective lease
review, a lender comparison, a bid comparison, a development draw review, and
an environmental findings review.

Every Review has an explicit `owner_user_id`. Owners and row/cell assignees
must be members of the Deal workspace; the frontend must select them from the
workspace-member contract rather than accepting arbitrary user IDs.

The frontend must not maintain an authoritative copy of Review state. It
renders the typed backend contract and sends explicit user actions.

## Native and flexible reviews

`GET /v1/deals/{deal_id}/tabular-reviews` returns:

- `items`: saved configurable Reviews;
- `available_native_reviews`: the Deal- and asset-class-specific CRE schedules
  already supported by Deal Room, including rent roll, operating statement,
  leases, development budget, lender terms, bids, draws, and other native
  schedules.

Native CRE schedules remain authoritative for Analysis. A flexible Review is a
professional work product until a cell is independently verified, locked, and
explicitly promoted. The frontend must never infer or bypass this distinction.

## Grid contract

`GET /v1/deals/{deal_id}/tabular-reviews/{review_id}/grid` is the composed,
paginated read model. It returns:

- the Review and backend action capabilities;
- ordered typed columns;
- paginated subject rows;
- the corresponding cells;
- grouped row sources;
- exact cell-level evidence.

The frontend joins cells by `row_id` and `column_id`. It must not infer cell
state from a display value. `execution_status`, `review_status`, `is_stale`,
`is_locked`, `flag`, `error`, `confidence`, and sources are independent.

## Mutations

The generated OpenAPI contract covers:

- Review create, update, archive and optimistic version checks;
- column create, update, reorder and delete;
- row create, update, reorder and delete;
- grouped Deal-document source linking and unlinking;
- cell correction with optimistic revision checks;
- review, independent verification, locking, assignment and flags;
- comments and resolution;
- reusable firm templates based on stable column keys;
- durable runs, cancellation, retry by selected rows/columns and idempotency;
- evidence-preserving XLSX export;
- explicit promotion into authoritative Deal fields;
- complete Review activity history.

The activity feed is durable. It includes Review, column, row and source
changes; cell corrections and professional actions; comments; runs; and
promotions. It is not reconstructed from the current grid state.

The frontend must render actions from `capabilities`. A `409` means state is
stale or the professional transition is invalid; reload the affected Review or
cell and preserve the user's unsaved input for comparison.

## Real-time execution

Run creation returns `202` with a durable run. Progress is streamed from:

`GET /v1/deals/{deal_id}/tabular-reviews/{review_id}/runs/{run_id}/events`

Events are replayable by sequence and include:

- `run_started`;
- `cell_completed`;
- `cell_failed`;
- `run_cancelled`;
- `run_failed`;
- `run_completed`.

The frontend contract helper `streamTabularRun` uses the authenticated BFF,
reconnects with the last sequence through `after`, and exposes terminal state.
It sends no browser bearer token.

## Evidence and professional governance

A row can link several Deal documents—for example a base lease and all of its
amendments. A cell can cite several exact locations across those documents.
New source links capture the canonical Vault content hash automatically so a
later file-version change can make affected unlocked cells stale.

Corrections create immutable revisions. Changed column instructions, changed
row sources, source-version drift, and changed dependency cells mark unlocked
results stale. Locked verified cells are never overwritten by a rerun.

Verification is independent: the user who reviewed a cell cannot verify it.
Promotion requires both `review_status=verified` and `is_locked=true`.
Unpromoted values cannot become authoritative Deal fields or silently affect
Analysis.

## Frontend implementation status

The generated TypeScript OpenAPI types, API client methods, authenticated SSE
client, download contract and contract tests have been adopted. No Tabular UI
has been implemented. Product design can now build against this stable boundary
without inventing backend behaviour in components.
