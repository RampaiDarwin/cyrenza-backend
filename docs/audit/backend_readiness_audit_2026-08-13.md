# Cyrenza backend readiness audit

Date: 13 August 2026

Scope: full backend workspace, local infrastructure, backend/frontend API boundary

Deployment excluded by instruction: no GCP, AWS, or other hosted deployment

## Executive finding

Cyrenza's backend feature construction is complete for the currently defined
product scope. It is locally integration-ready for the frontend and for a
controlled pilot. It is not accurate to call the whole product production-live:
an authenticated browser journey, real Google/Microsoft/CoStar credentials,
Linux production sandbox controls, and the chosen hosted infrastructure still
need environment validation.

This audit found and repaired application defects, contract gaps, local
infrastructure issues, and vulnerable dependency floors. No known backend code
failure remains in the verified scope. External validations are explicitly
listed below rather than being hidden behind the word "complete".

## What Cyrenza is

Cyrenza is one AI-powered commercial real estate professional-work platform,
not a generic project manager, document chatbot, CRM, or collection of
microservices.

- **Home** starts and directs work through the assistant.
- **Deals** is the authoritative transaction system of record.
- **Vault** preserves, classifies, secures, and links source evidence.
- **Firm Intelligence** retains reusable firm judgment, precedent, and actual
  outcomes.

The backend implements one transaction spine:

`Deal intake → property and Deal → canonical evidence → CRE review tables → reconciliation → diligence → deterministic analysis → human approval → decision → Firm Intelligence → actual outcome`

The assistant may coordinate that work, but it does not invent Deal IDs,
replace deterministic calculations, or become the source of truth.

## Implemented product boundary

### Deal creation and evidence

- durable pre-Deal Intake for local files, folders, connected files, and email;
- live SSE intake state and recoverable connected-source progress;
- dynamic proposal, attention items, manual review, and idempotent confirmation;
- Property reuse without collapsing distinct properties that share a name;
- automatic Property/Deal Vault hierarchy with preserved source hierarchy;
- one canonical Vault file linked to multiple CRE objects;
- CRE classification, version/duplicate handling, extraction, provenance, and
  missing-evidence tracking.

### Deal execution

- composed Deal list and Deal Brief read models;
- Deal Review with source evidence, pagination, filters, corrections, bulk
  review, source locators, reconciliation, and diligence;
- deterministic engines for acquisition, refinance, debt placement/credit,
  development, lease transactions, disposition, workout, and asset review;
- scenario, readiness, approval, workbook, decision-package, checkpoint,
  final-decision, and outcome contracts;
- Firm Intelligence promotion and underwriting-to-actual comparison.

### CRE depth

Asset-class review contracts exist for office, retail, industrial, logistics,
multifamily, hospitality, self-storage, data centres, mixed-use, land, and an
explicit other fallback. Deal-type-native tables cover debt terms, development
budget/programme/draw/absorption, lease proposals, disposition bids, workout
covenants/remedies, asset performance, and capital plans. Asset-native tables
cover multifamily unit mix, hospitality operating performance, self-storage
performance, and data-centre capacity.

### Vault and Firm Intelligence

- nested real folders, breadcrumbs, provider hierarchy, metadata, CRE smart
  views, canonical links, versions, permissions, Trash and Restore;
- server-side firm-wide search, structured decisions, assumptions, benchmarks,
  risks, criteria, relationships, precedents, actual outcomes, comparables, and
  named source links.

### Runtime and security architecture

- one FastAPI service and one process;
- PostgreSQL authoritative state with tenant RLS;
- Redis for coordination, streams, quotas, and atomic controls;
- Weaviate native-tenant vector isolation;
- S3-compatible object storage with quarantine/promote boundaries;
- ClamAV malware scanning and isolated document parsing;
- Auth0/BFF authentication, capabilities, audit, retention, and evidence-level
  provenance;
- closed connector set: Gmail, Outlook, Google Drive, OneDrive, and CoStar.

## Defects repaired during the final audit

- fixed local CI command parsing and made its interpreter/infrastructure
  boundaries explicit;
- pinned Alembic validation to the disposable test database;
- fixed Vault ACL filtering, pagination, invalid cursors, and async branding
  asset resolution;
- fixed durable connected-intake recovery after partial import progress;
- prevented duplicate Deal/Property/file creation across confirmation retries;
- preserved distinct entity-linked folders for same-named Properties and Deals;
- implemented safe existing-Property reuse and provenance;
- corrected connector public types, capabilities, schemas, and the exact
  five-connector catalogue;
- fixed extraction/parser variable errors, optional vector/cache typing, and
  artifact conviction metrics;
- rejected unresolved artifact placeholders and retained claim provenance;
- removed stale worker, provider override, generic adapter, and dormant tool
  architecture outside the four-core product;
- fixed security audit baselines and justified fail-open boundaries;
- upgraded vulnerable dependency floors and pinned a patched FastAPI/Starlette
  pair that preserves inspection of all 197 `/v1` routes by the security gate;
- held redis-py below its incompatible 8.x pool-default change after the real
  concurrency gate exposed immediate pool exhaustion, then re-proved the full
  Redis integration group.
- eliminated the application typing backlog and made Mypy a required CI gate;
- corrected pytest's class-scoped fixture deprecations and proved the affected
  suite with warnings promoted to errors;
- pinned PyMuPDF to the fixed supported release and enforced a process boundary
  for PDFs, images, inline attachments, OCR, table extraction, and preview
  rendering so native parser faults cannot terminate the API process;
- made Ruff, Mypy, Bandit medium/high checks, and the dependency vulnerability
  audit permanent pull-request gates.

## Verification evidence

The final verification matrix is recorded after the post-security-upgrade CI
run. It includes:

- Python compilation and Ruff lint;
- all non-external unit and user-flow tests;
- dormant-feature and agent-output gates;
- CRE pipeline acceptance;
- clean Alembic baseline and PostgreSQL RLS tests;
- real Redis atomicity and outage tests;
- live Weaviate native-tenant isolation;
- live Vault quarantine, ClamAV scan, promote, OCR/parse, database, object-store,
  and download flow;
- dependency consistency and public vulnerability audit;
- the exact CRE agent/connector/provenance/product-scope acceptance rules.

Final post-upgrade results:

- full warning-strict non-external suite: 4,622 passed, 45 skipped, 47
  deselected;
- clean PostgreSQL/Alembic/RLS group: 14 passed, 1 skipped;
- real Redis group: 15 passed;
- route security matrix: 583 passed across 197 `/v1` routes;
- live Vault infrastructure: 1 passed;
- live Weaviate tenant isolation: 1 passed;
- CRE pipeline: 2 passed;
- dependency audit: no known vulnerabilities;
- Bandit: zero medium/high findings;
- Mypy: zero findings across 331 application source files;
- pytest deprecation warnings: zero in the warning-strict verified suite;
- Bandit: zero medium/high findings, with low findings retained as reviewed
  heuristics rather than release failures;
- compilation, Ruff, dependency consistency, and diff integrity: passed;
- clean single-process Docker image build and in-image 204-route import: passed.

The calibrated live routing check is not treated as passed when paid model
credentials are absent. It remains an external validation below.

## Remaining environment validations

These are not unfinished backend feature construction:

1. Run the authenticated frontend browser journey with a captured Auth0 user
   session, from intake through outcome and restored Vault evidence.
2. Exercise Google Drive, OneDrive, Gmail, and Outlook OAuth with real tenant
   credentials and provider policies.
3. Exercise a real CoStar entitlement without making an unapproved paid call.
4. Validate bubblewrap/seccomp document parsing on the target Linux runtime.
   The macOS audit validates resource isolation, ClamAV, and the full file flow,
   but macOS cannot prove Linux kernel controls.
5. Validate the selected hosted PostgreSQL, Redis, Weaviate, object storage,
   secrets, observability, backup, and recovery configuration when deployment is
   authorized.
6. Run calibrated live LLM/embedding routing with the intended paid credentials
   and quotas.

## Engineering-debt disposition

The concrete debt identified by this audit is closed: application typing is
clean and gated, fixture deprecations are repaired, native document processing
is isolated from the API process, dependency consistency is clean, and the
security/dependency checks are repeatable CI contracts.

Bandit's low-severity heuristic inventory is not being misrepresented as 205
confirmed vulnerabilities. It consists primarily of deliberate best-effort
cleanup/observability exception handling, runtime invariants, non-security
randomness, and controlled subprocess calls. Medium and high findings are zero,
and that threshold is now enforced. Suppressing every low heuristic solely to
obtain a cosmetic zero would reduce the audit's future signal and is therefore
not an engineering fix.

The environment validations above remain open evidence requirements. They are
not source-code debt: Auth0 sessions, provider entitlements, paid model keys,
Linux kernel controls, and hosted infrastructure must be supplied and proved in
their actual environments.

## Release decision

**Backend/API integration:** ready.

**Local infrastructure behaviour:** ready in the verified scope.

**Frontend product:** requires adoption of the current OpenAPI contracts and
authenticated browser acceptance.

**Hosted production:** not yet validated or deployed, by instruction.

Cyrenza now stands as a coherent CRE transaction operating backend: evidence is
traceable, calculations are deterministic, decisions remain human, and firm
learning persists beyond the individual Deal. The remaining work is proving the
complete product in its real identity/provider/deployment environment, not
inventing another backend architecture.
