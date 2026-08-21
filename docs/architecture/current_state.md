# Current Backend State

**Observed:** 2026-08-21

This records the implemented repository state. It is not a production,
professional-services, security, or compliance certification. Live identity,
licensed data and model-provider contracts remain environment-specific.

## Product Boundary

Cyrenza is one professional CRE production platform with four user-facing
sections:

- Home: one Cyrenza Assistant and conversation history.
- Deals: authoritative transaction state and professional work.
- Vault: canonical documents and source evidence.
- Firm Intelligence: reusable firm judgment, precedent and actual outcomes.

The backend is one FastAPI service. It contains no user-facing agent catalog,
generic workflow product, or multi-industry runtime. Seven small internal CRE
capability packs route one Assistant into authoritative domain tools.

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
- active human-review sessions and role-cost configuration;
- acceptance or rejection and the accepted version;
- internal review-cost, first-pass, escalation and material-error metrics;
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
- 208 typed OpenAPI paths at this observed revision.

## Verified on 2026-08-21

- Python compilation, Ruff and Mypy: clean;
- repository-local Bandit medium/high gate: clean;
- dependency audit: no known vulnerabilities;
- frontend-generated OpenAPI contract refreshed from the running backend;
- full backend suite: 4,062 passed, 40 skipped and 42 explicitly deselected;
- final OpenAPI, operational-script, provider, policy, Assistant and CRE
  transaction regressions after that full run: 91 passed;
- real PostgreSQL and Redis gate: 29 passed, one deliberately skipped;
- least-privilege database-role and RLS checks: passed;
- native Weaviate tenant-isolation test: passed;
- secure Vault ClamAV -> MinIO -> OCR -> PostgreSQL -> download test: passed;
- empty-database Alembic upgrade: passed.

The CI fast gate was also repaired to validate the current single-Assistant,
seven-capability architecture. It no longer targets the deleted legacy
multi-agent `produces` system.

## Remaining External Acceptance

These require actual environment credentials or identities and are therefore
run after internal contract and infrastructure validation:

- authenticated Auth0 browser acceptance using a preparer and a distinct
  independent approver (the tenant/JWKS/management-API preflight has passed);
- Google and Microsoft OAuth imports;
- full live Assistant SSE acceptance (the active Bedrock Haiku, Sonnet and Opus
  routes and the configured embedding route have passed provider preflight);
- licensed CoStar entitlement;
- production-style cloud storage credentials and Linux sandbox controls.

The final professional-quality programme is empirical rather than merely
technical: run anonymised or legally usable CRE source packages blind, compare
Cyrenza outputs with accepted professional work, measure T3/T4 escape,
first-pass acceptance, reviewer time and outcome accuracy, and expand scope
only when that evidence supports it.
