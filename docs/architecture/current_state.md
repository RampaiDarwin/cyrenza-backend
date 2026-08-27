# Current Backend State

**Observed:** 2026-08-27

This records the implemented repository state. It is not a production,
professional-services, security, or compliance certification. Live identity,
licensed data and model-provider contracts remain environment-specific.

## Product Boundary

The current Cyrenza product is one professional CRE production system with four
user-facing sections:

- Home: one Cyrenza Assistant and conversation history.
- Deals: authoritative transaction state and professional work.
- Vault: canonical documents and source evidence.
- Firm Intelligence: reusable firm judgment, precedent and actual outcomes.

The backend is one FastAPI service. It contains no user-facing agent catalog,
generic workflow product, or multi-industry runtime. Eight small internal CRE
capability packs route one Assistant into authoritative domain tools.

Internal CRE experts are a product-and-quality function, not a client-delivery
function. The runtime must never depend on them to prepare, review, approve,
clear exceptions for, or manually rescue customer assignments. Unsupported
production fails explicitly or returns a client-evidence or reserved
professional-judgment exception to the client's authorized professional.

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
- Deal list, detail, capability and composed Brief read models;
- source-linked rent-roll, lease and operating-statement tables;
- Deal-type and asset-class-specific native Review schedules;
- first-class configurable Tabular Reviews with multiple saved reviews per
  Deal, grouped row sources, typed columns, cell provenance, revisions,
  verification, locking, comments, durable runs, SSE, templates, export and
  controlled promotion;
- variances and CRE diligence issues;
- deterministic Analysis for acquisition, refinance, debt placement,
  development, lease transaction, disposition, workout and asset review;
- approved Analysis runs, decision packages, ordered independent approval
  checkpoints, conditional decisions and Deal-specific outcomes.

## Professional Production

Professional work is durable backend state rather than an ungoverned file.
The service records:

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
- Gmail, Outlook, Google Drive, OneDrive and CoStar connector boundaries;
- 276 typed OpenAPI paths and 350 HTTP operations at this observed revision.

## Verified on 2026-08-27

- Python compilation, Ruff and Mypy across 354 source files: clean;
- repository-local Bandit medium/high gate: clean;
- dependency audit: no known vulnerabilities;
- reviewed OpenAPI lock, backend snapshot, generated frontend types and
  frontend type contract: synchronized;
- isolated backend suite: 4,516 passed, 41 intentionally skipped and 42
  infrastructure/e2e cases explicitly deselected;
- complete deterministic CRE transaction acceptance: passed;
- real PostgreSQL gate against a disposable database: 14 passed and one
  deliberate environment skip;
- real Redis gate against a disposable instance: 15 passed;
- clean local baseline: 109 application tables plus Alembic's version table,
  five least-privilege database identities, and 232 RLS policies;
- frontend lint, type check, 152 tests and production build: passed;
- live Bedrock Assistant SSE: 61 live events, 61 replayed events, durable
  conversation state, and a durable generated title;
- live acquisition walk: Property and Deal creation, three CRE source files,
  29 reviewed normalized rows, reconciliation, diligence, deterministic
  Analysis and XLSX, independent approval, final Decision, active Standard,
  and Deal Precedent: passed; and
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

Connected sources have the same proof boundary. OAuth completion or a healthy
credential is not enough: the explicit connector verification contract observes
provider read scope, pagination where available, a completed sync, exact
connector provenance on Vault files, and trusted ingestion completion. Licensed
CoStar access remains external acceptance until a real paid query is observed.
