# Current Backend State

**Observed:** 2026-08-31

This records the implemented repository state. It is not a production,
professional-services, security, or compliance certification. Live identity,
licensed data and model-provider contracts remain environment-specific.

## Product Boundary

The canonical product boundary is defined in
[`cyrenza_product_constitution.md`](../product/cyrenza_product_constitution.md).
The visible entries are New instruction, Deals, Vault and Firm Intelligence.
The Assistant is the continuous interaction throughout them. Answers,
documents and Tabular are result forms of that interaction, not peer products
or working modes.

The current repository has not fully converged to that boundary. It still
contains Deal-owned compatibility routes, Professional Work ownership,
`ProfessionalBrief*` synthesis storage and classes named `DealTabular*` that
also serve no-Deal work. Those are recorded below as implemented state, not as
the target product grammar.

The backend is one FastAPI service. It contains no user-facing agent catalog,
generic workflow product, or multi-industry runtime. Eight small internal CRE
capability packs route one Assistant into authoritative domain tools.

Internal CRE experts are a product-and-quality function, not a client-delivery
function. The runtime must never depend on them to prepare, review, approve,
clear exceptions for, or manually rescue customer assignments. Unsupported
production fails explicitly or returns a client-evidence or reserved
professional-judgment exception to the client's authorized professional.

## Current legacy production ownership and retained Deal context

`ProfessionalWorkRow` now belongs to the firm workspace. Its typed subjects
may be Deals, Properties, leases or Vault documents. Deal-scoped production APIs
remain compatibility projections exposing the canonical Work ID; they do not
own the Work acceptance. Property reporting and lease/amendment interpretation
have tested no-Deal paths through explicit client acceptance and outputs.

Submission pins production content and exact output versions. Client Work
acceptance, output acceptance and institutional decision authority remain
separate. A decision requires immutable acceptance of its exact materials;
changed calculations, evidence or outputs cannot inherit an older approval.
Schedule production is closed while its Work is under review, accepted or
cancelled, including assistant calls and worker execution. Comments do not
change production and remain available.

This is the current ownership migration state, not the final canonical
architecture and not a claim that every production family is
already independently executable for every possible subject. Native Tabular,
Analysis, valuation, diligence and produced deliverables now store a required
canonical Work owner and only optional Deal context. Existing Deal routes are
compatibility projections. An explicit Home instruction can plan and create
Tabular without a Deal or a preselected assignment: Cyrenza establishes the
internal Work authority from supplied Vault evidence or a governed logical
working set. The same table then supports canonical row, column, source and cell
mutation by table identity. Transaction-specific Analysis and valuation still
require the Deal context their current deterministic methods depend on. The
current ownership grammar remains encoded in some contracts. Those contracts
require convergence around one Assistant result lifecycle before final visual
and interaction composition can be treated as stable.

Current verification and remaining boundaries are recorded in
[`work_authority_verification_2026-08-28.md`](../audit/work_authority_verification_2026-08-28.md).

## Implemented Transaction Spine

```text
Deal Intake
  -> Property and Deal
  -> canonical Vault evidence
  -> CRE classification and extraction
  -> native schedules and configurable Tabular Reviews
  -> reconciliation and diligence
  -> deterministic Deal-type Analysis
  -> Firm Policy evaluation
  -> professional deliverable and acceptance
  -> approval checkpoints and final decision
  -> Firm Intelligence and outcome
  -> persistent Property performance and surveillance
  -> linked refinance, workout or asset-review Deal when required
```

Property and Deal are separate domain objects. Original Deal underwriting is
immutable; continuing operating performance belongs to the Property.

## Deals

The backend supports:

- durable, resumable Deal Intake with SSE progress and idempotent confirmation;
- Deal list, detail, capability and composed-result compatibility read models;
- source-linked rent-roll, lease and operating-statement tables;
- Deal-type and asset-class-specific native Review schedules;
- first-class configurable Tabular Reviews with multiple saved reviews per
  Work item, optional Deal context, grouped row sources, typed columns, cell provenance, revisions,
  verification, locking, comments, durable runs, SSE, templates, export and
  controlled promotion;
- Assistant-led Tabular planning for all eight Deal types plus freely supplied
  row subjects and typed columns; Home and Deal creation both delegate to the
  same Work-owned mutation and execution services;
- governed automatic Tabular working-set construction from Deal evidence,
  confirmed authority chains, admitted native CRE records and verified
  Vault/Deal/Firm Intelligence/research context;
- typed literal-value and quotation admission for extracted Tabular values,
  confirmed full-document replacement and configured-tolerance reconciliation, active Firm
  Standard evaluation, expanded deterministic CRE calculations and
  source-bearing Tabular-to-deliverable production;
- contract-bound Tabular extraction from admitted fields with exact subject,
  unit/currency checks and dated field-level amendment chains; authoritative
  successors cannot be hidden by omitting a row source;
- exact-value DOCX/PDF comparisons, selected schedules, recorded issue registers
  and criterion-based recommendations with persisted cell/revision claim evidence;
- variances and CRE diligence issues;
- deterministic Analysis for acquisition, refinance, debt placement,
  development, lease transaction, disposition, workout and asset review;
- approved Analysis runs, decision packages, ordered independent approval
  checkpoints, conditional decisions and Deal-specific outcomes.

## Professional Production

Professional work is durable backend state rather than an ungoverned file.
The service records:

- one backend-composed workpaper whose ordered sections expose the actual CRE
  schedules, Analysis, material matters and produced outputs that exist for the
  assignment, without manufacturing empty frontend modules;
- deliverable scope, exclusions and responsibility boundary;
- source cut-off and versioned outputs;
- deterministic, evidential, policy and professional-judgment evaluations;
- T0-T4 findings, corrections and resolution;
- production exceptions separated into `system_production`, `client_evidence`,
  and `professional_judgment`; system failures cannot be manually overridden;
- active customer professional-review sessions and customer role-cost
  configuration;
- acceptance or rejection and the accepted version;
- customer review-cost, first-pass, escalation and material-error metrics;
- a responsibility manifest proving the evidence, policy, review and authority
  boundary applied to the delivered version.

## Firm Policy and Property Lifecycle

Firm Policy is versioned, scoped and deterministic. Runs pin the exact policy
version and return pass, fail, missing-evidence and exception states. Policy
exceptions require explicit authority and a recorded decision.

The Property lifecycle stores reporting periods, actuals, budgets, valuations,
debt, covenants, covenant tests, milestones and asset events. Surveillance is
recurring professional production, not a reminder system. Material findings
can create a linked asset-review, refinance or workout Deal without modifying
the original transaction.

## Vault and Firm Intelligence

Vault provides canonical files, folder hierarchy, imported source paths,
Deal/Property links, versions, access controls, signed delivery, Trash and
restoration. Secure ingestion supports quarantine, ClamAV, trusted object
storage, parser isolation, OCR, classification, extraction and provenance.
Folder uploads use a durable idempotent import manifest: nested relative paths
are preserved, each file has an independent status, partial failures are
explicit and retries cannot silently create duplicate Vault files.

Firm Intelligence exposes named records, underwriting precedents,
actual-versus-underwritten comparisons and Deal-ranked comparable precedents.
It retains institutional judgment and outcomes; it is not a generic document
wiki.

## Runtime and Contract

- one FastAPI process;
- PostgreSQL with one clean Alembic baseline and RLS on tenant-owned rows;
- Redis for coordination, rate limits and streams;
- Weaviate native multi-tenancy;
- local, GCS or S3-compatible object storage;
- SSE for Assistant, Intake and Tabular progress;
- a bounded Assistant presentation contract for collections, comparisons,
  schedules, Analysis, documents, authoritative resources and material
  attention that normalizes identically during live streaming and reload;
- Gmail, Outlook, Google Drive, OneDrive and CoStar connector boundaries;
- 332 typed OpenAPI paths and 417 HTTP operations at this observed revision.

## Verified engineering evidence on 2026-08-31

- Python compilation and Ruff: clean;
- Mypy: clean across 370 application source files and the 29 commands
  classified as operational by the executable-script contract;
- repository-local Bandit medium/high gate: clean;
- dependency audit: no known vulnerabilities;
- reviewed OpenAPI lock, backend snapshot, generated frontend types and
  frontend type contract: synchronized;
- complete mocked/in-process backend suite: 4,930 passed and 39 intentionally
  skipped in 148 seconds, with 66.49% branch coverage and an ordinary
  workspace member as the default customer identity;
- complete deterministic CRE transaction acceptance: passed;
- most recent real PostgreSQL gate against a disposable database: 17 passed and one
  deliberate environment skip;
- real Redis gate against a disposable instance: 15 passed;
- frozen clean baseline: 131 application tables plus Alembic's version table,
  five least-privilege database identities, and 276 RLS policies;
- frontend OpenAPI generation, contract check and type check: passed; the most
  recent focused workspace regression contained 205 passing tests;
- real PostgreSQL and Redis results above were rerun against explicitly
  disposable local boundaries and left no retained test database or Redis
  records;
- the guarded local development database was rebuilt from the frozen baseline,
  started with every durable recovery component healthy, and was repopulated
  through public APIs with 9 Deals, 11 canonical Work records, 4 conversations,
  20 current Vault files in 17 folders, and one governed record in each Firm
  Intelligence family; and
- the current local `/readyz` remains fail-closed because the Docker-hosted
  Weaviate endpoint is unresponsive. PostgreSQL, Redis, local object storage,
  embeddings, chat, supervised workers and every durable recovery drainer are
  healthy; this is an explicit infrastructure gap, not an application-ready
  result.

Earlier live acceptance established the following integration paths. They were
not rerun on 31 August because the corresponding provider/container boundaries
were unavailable, so they must not be read as current release evidence:

- live Bedrock Assistant SSE: 61 live events, 61 replayed events, durable
  conversation state, and a durable generated title;
- live acquisition walk: Property and Deal creation, three CRE source files,
  bounded Professional Work, source-connected Tabular composition, 29 reviewed
  normalized rows, reconciliation, diligence, deterministic Analysis and XLSX,
  backend-composed workpaper, independent approval, final Decision, active
  Standard and Deal Precedent: passed; and
- authenticated local browser acceptance: Home, Deals, Vault, Standards, Deal
  Precedent, Performance Learning, persisted conversation reload, and the
  existing Deal-side SidePeek assistant all rendered against the rebuilt
  database without an application error.

The CI gate validates the current single-Assistant, eight-capability
architecture. It does not target the deleted legacy multi-agent `produces`
system.

## Remaining External Acceptance

These require actual environment credentials or identities and are therefore
run after internal contract and infrastructure validation:

- authenticated Auth0 browser acceptance using a preparer and a distinct
  independent approver (the tenant/JWKS/management-API preflight has passed);
- Google and Microsoft OAuth imports;
- licensed CoStar entitlement;
- production-style cloud storage credentials and Linux sandbox controls.

The final professional-quality programme is empirical rather than merely
technical: run anonymised or legally usable CRE source packages blind, compare
Cyrenza outputs with accepted professional work, measure T3/T4 escape,
first-pass acceptance, reviewer time and outcome accuracy, and expand scope
only when that evidence supports it.

The measurement boundary now exists in the backend. Controlled fixtures are
separated from pilot/client evidence; production versions record manual
intervention; accepted work aggregates turnaround, review time and cost,
first-pass acceptance, rework, T3/T4 escape, and customer delegation signals.
The document corpus also requires permission references, immutable source
hashes, CRE ground-truth adjudication, and individual promotion thresholds for
all 33 document kinds. No document family currently becomes empirically ready
from generated fixtures alone.

Tabular has an equivalent independent promotion boundary. The
`tabular-readiness-v1` manifest records working-set precision/recall, material-cell
accuracy, source support, document-authority resolution, deterministic
calculations, Standard evaluation, output production, professional acceptance,
review time and silent false admission. Generated and synthetic schedules prove
regression behavior only; they cannot promote a Tabular work family. A submitted
manifest also cannot authenticate its own execution receipts: even passing
measurements remain `thresholds_met_unverified` until independently verified.
The read-only `tabular-run-truth-v1` measurement path now verifies actual input
bytes, durable run receipts, unchanged cell revisions and exact evidence against
cell-level adjudication. It records execution proof, not independent permission
or professional ground-truth validation. Literal support remains narrower than
semantic entailment; contract-bound fields use their own admitted evidence and
field-specific authority chain. See `tabular_production.md` for executable
boundaries and the remaining real-document proof requirements.

Connected sources have the same proof boundary. OAuth completion or a healthy
credential is not enough: the explicit connector verification contract observes
provider read scope, pagination where available, a completed sync, exact
connector provenance on Vault files, and trusted ingestion completion. Licensed
CoStar access remains external acceptance until a real paid query is observed.
