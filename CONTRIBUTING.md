# Contributing to Cyrenza

Cyrenza is a focused commercial real estate product. Backend work must directly
support Home, Deals, Vault, Firm Intelligence, platform security, or CRE
execution. Do not add generic industry abstractions or expose internal engine
complexity as product surface.

## Product Boundary

The product has four frontend sections:

- **Home** is the Cyrenza concierge and the starting point for CRE work.
- **Deals** holds transactions, source documents, verified data, underwriting,
  diligence issues, decisions, and outcomes.
- **Vault** holds firm files and deal-linked documents.
- **Firm Intelligence** turns completed work into reusable decisions,
  assumptions, benchmarks, risks, criteria, relationships, and outcomes.

New endpoints, models, tools, and background jobs must identify which of these
sections they power. Security, billing, tenancy, connectors, audit, and
observability may remain as supporting infrastructure, but are not standalone
products.

## Shipping Rules

### Ship Working Paths

Features land operational and default-on. A disabled feature, unused table,
unmounted route, unregistered tool, or speculative package does not belong in
the repository.

Configuration switches are limited to:

- rollback kill switches for active behavior;
- external-service dependencies such as email or provider credentials;
- explicit cost controls;
- environment and deployment controls.

`tests/test_no_dormant_flags.py` and
`scripts/check_no_dormant_flags.py` enforce this boundary.

### Remove Replaced Paths

When a new implementation replaces an old one, delete the old code and tests in
the same change. Do not retain compatibility for the pre-CRE platform, removed
industries, scheduled runs, watchers, daily briefs, webhooks, benchmarks, eval
harnesses, CapIQ, or Westlaw.

### Keep CRE Work End To End

Tests should follow user work, not only helper functions. CRE transaction
coverage should connect document ingestion, extraction, reconciliation,
underwriting, diligence, decision, artifacts, evidence, and Firm Intelligence.

Never fabricate a value, source, or completed action. Derived figures must
retain their inputs and evidence. Low-confidence extraction and unresolved
variances must be visible.

## Verification

Before merge, run:

```bash
make doctor
uv run python -m compileall -q cyrenza tests scripts
make test
uv run ruff check cyrenza scripts tests
uv run python scripts/check_no_dormant_flags.py
```

When PostgreSQL is available, also run:

```bash
uv run python -m scripts.migrate
CYRENZA_TEST_DB_URL=postgresql+asyncpg://...@localhost:55432/cyrenza_test \
  uv run pytest -m real_db
```

Real-database tests are destructive and require an explicit disposable test
URL. They never guess or reuse the development database.

Run connector and Redis integration tests when those surfaces change.

Every behavior change includes focused tests and, when it crosses product
boundaries, an end-to-end regression test. API changes must update
`docs/api/four_section_contract.md` where the product contract changes and run
`make contracts-update` to synchronize the reviewed OpenAPI contract.

## Database Baseline

The repository currently uses one clean CRE baseline migration:
`alembic/versions/001_cre_baseline.py`.

The reset intentionally does not support historical non-CRE databases.
Development and pre-production databases should be rebuilt from the baseline.
Future production migrations must be explicit, sequential, tested against an
empty database and an upgraded database, and include a documented recovery
path for destructive changes.

## Engineering Standards

- Keep one service and one process; do not create microservices.
- Follow existing module boundaries and structured APIs.
- Enforce tenant and workspace isolation on every data path.
- Keep RLS registration aligned with the model metadata.
- Use one provenance registry. CRE domain-native evidence is CoStar.
- Keep internal specialist execution behind the Cyrenza concierge.
- Prefer a small complete capability over a broad partial subsystem.
- Add structured logs and meaningful metrics to critical paths.
- Do not add code, comments, or documentation for speculative future phases.

The repository should describe the CRE product that runs now.
