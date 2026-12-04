# Cyrenza backend handover

The backend is a single FastAPI service for commercial real estate work. It
combines deterministic CRE calculations, source evidence and permission checks
with an Assistant that assembles, saves and revises work. PostgreSQL holds the
authoritative records. Redis supports runtime coordination, Weaviate indexes
retrievable evidence, and object storage retains source files and artifacts.
The local acceptance steps below use the backend source and synthetic inputs.

| Area | Where to start |
| --- | --- |
| CRE financial methods, reconciliation and underwriting | [`financial_engine.py`](../../cyrenza/cre/financial_engine.py), [`reconciliation.py`](../../cyrenza/cre/reconciliation.py), [`transaction_underwriting.py`](../../cyrenza/cre/transaction_underwriting.py) |
| Assistant instruction, persistence and structured results | [`instructions.py`](../../cyrenza/assistant/instructions.py), [`pipeline/`](../../cyrenza/pipeline/), [`tabular.py`](../../cyrenza/cre/tabular.py) |
| Claim provenance, evidence and native output | [`_artifact_prov_resolution.py`](../../cyrenza/tools/_artifact_prov_resolution.py), [`vault/`](../../cyrenza/vault/), [`artifact_renderers/`](../../cyrenza/tools/artifact_renderers/) |
| Schema, authorization and runtime roles | [`alembic/versions/`](../../alembic/versions/), [`security/`](../../cyrenza/security/), [database roles](../architecture/database_roles.md) |

## Run from a clean source snapshot

Use Python 3.12, `uv`, and a fresh copy of the reviewed source snapshot.
Install the dependencies from the shipped lockfile. Keep the verification
checkout free of a deployment `.env` and provider credentials.

```bash
uv sync --locked --python 3.12 --extra dev
uv run --locked python -m compileall -q cyrenza tests scripts
uv run --locked pytest -q \
  tests/test_cre_capability_packs.py tests/test_tool_registry.py \
  tests/test_connector_verification.py \
  tests/test_cyrenza_assistant_contract.py tests/test_costar_provenance.py \
  tests/test_cre_transaction_e2e.py
```

The representative transaction starts from document evidence, reaches
underwriting and a decision, and records governed firm precedent. The harness
uses an in-process app and controlled inputs. Review the [transaction
test](../../tests/test_cre_transaction_e2e.py) for its exact assertions. For
the broader in-process suite, use the selection in the [local CI
runbook](../runbooks/local_ci.md) and [CI workflow](../../.github/workflows/ci.yml).

## Migrate and verify PostgreSQL

Provision an empty, disposable PostgreSQL 15 database named `cyrenza_test`.
Use a local test server, such as port `55432`, with an administrator URL
for the disposable instance. Source the settings below from that instance and
replace `LOCAL_TEST_PASSWORD` with its generated URL-safe test password.

```bash
export CYRENZA_TEST_DB_URL='postgresql+asyncpg://postgres:LOCAL_TEST_PASSWORD@127.0.0.1:55432/cyrenza_test'
DATABASE_URL="$CYRENZA_TEST_DB_URL" MIGRATION_DATABASE_URL="$CYRENZA_TEST_DB_URL" \
  uv run --locked python -m alembic upgrade head
DATABASE_URL="$CYRENZA_TEST_DB_URL" MIGRATION_DATABASE_URL="$CYRENZA_TEST_DB_URL" \
  uv run --locked python -m alembic current
uv run --locked pytest -q \
  tests/test_rls_production.py::test_select_returns_only_active_tenant_rows
export CYRENZA_WORKER_TEST_DB_URL='postgresql+asyncpg://cyrenza_test_worker:cyrenza_test_worker@127.0.0.1:55432/cyrenza_test'
uv run --locked pytest -m real_db --tb=short
```

The RLS fixture rebuilds the disposable database's `public` schema and
provisions the restricted worker using the test-only credentials above. Other
cases also write and remove records. The [CI workflow](../../.github/workflows/ci.yml)
defines the additional isolated jobs for dedicated roles and database recovery.
Review skipped tests before counting the suite as evidence. The
[native instruction and correction
test](../../tests/test_instruction_native_work.py) verifies source-based
production, revision and preserved DOCX history through the Assistant without
a browser or HTTP request. Provider and model responses in that test are
controlled.

Revision `001` is the immutable baseline. Revision `005` adds the schema
changes for ingestion recovery, account deletion, Deal sharing and live
structured results. It keeps retired routing and knowledge-ingest rows under
forced row-level security with application access denied. Roll back revision
`005` with a verified database backup.

To start the FastAPI service, configure a separate local deployment using
[the database role contract](../architecture/database_roles.md) and
[the local runtime setup](../../README.md#local-development). Run
`make doctor-backend` after configuring the runtime `.env`. `make infra-up`
starts the non-database dependencies and `make dev` launches the API. The
verification database above is reserved for the test suite.

## Transfer and operating boundaries

Pin a source revision and file manifest to the test results. Include the setup
files, dependency lock, migrations and approved fixtures needed to reproduce
those results. Review the snapshot for private records and secrets before
transfer. Keep raw verification runs, sales material and Git metadata outside
the source package. The backend handover scope is separate from the frontend,
operating accounts, hosted infrastructure, licensed provider datasets and
live customer data.

Document dependency licenses and rights to any retained third-party fixtures.
The source depends on [PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright),
available under AGPL or commercial terms. Confirm the terms for the proposed
transfer and buyer deployment.

The controlled checks establish the behavior they exercise. Hosted operation,
provider access, live email delivery, and independent professional acceptance
require their own evidence. The [product
constitution](../product/cyrenza_product_constitution.md) describes the behavior
and authority boundaries of the software.
