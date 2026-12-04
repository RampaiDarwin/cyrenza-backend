# Cyrenza Backend

Cyrenza is building software-delivered professional-production capacity for
commercial real estate firms. A professional gives Cyrenza a bounded
instruction, the relevant evidence, approved assumptions, and the required
output. The system produces source-connected, reviewable work; the client's
professionals retain institutional judgment and final authority.

The Assistant is the continuous experience. New instruction and Firm
Intelligence are ordinary destinations; Collections is a sidebar heading with
named folders and their conversations, not a register page. A new instruction
retains the selected Collection while starting a fresh conversation. Tables and
documents remain Assistant results. Deals are optional commercial context and
Vault is the internal durable evidence system, not a required filing product.
The [product constitution](docs/product/cyrenza_product_constitution.md) governs
this repository's FastAPI service, CRE methods, context, documents, persistence
and security. It remains one service and one process.

For a backend-only checkout, start with the
[backend handover guide](docs/engineering/backend_handover.md) for the code map,
local verification, and the infrastructure each check requires.

## Local development

The canonical workstation uses Python 3.12, `uv`, PostgreSQL 15 or newer,
Redis 7, Docker, Node 20 or newer, pnpm 10 or newer, and the sibling
`Cyrenza-Platform-Vite` repository.

```bash
cp .env.example .env
uv sync --extra dev
make doctor
```

Supply unique local passwords in `.env`. If PostgreSQL is not already running
locally on port 5433, start the optional container:

```bash
make postgres-up
```

The schema applies its frozen CRE baseline followed by additive revisions.
The following command deletes and rebuilds **only** the named local development
database, applies the five database-role contract, migrates it, and seeds the
approved pending development identity:

```bash
make db-rebuild CONFIRM=cyrenza_cre_enterprise
```

The command rejects remote hosts, application database roles, any other
database name, and an administrator URL connected to the target database.

Start the remaining dependencies and API:

```bash
make infra-up
make dev
```

In the sibling frontend repository:

```bash
pnpm install
pnpm --filter @cyrenza/workspace dev
```

The workspace runs on `http://localhost:3001`; the API runs on
`http://localhost:8000`.

## API contracts

The reviewed backend OpenAPI document is authoritative. Never hand-edit the
generated frontend types.

```bash
make contracts-check
make contracts-update  # after an intentional backend API change
```

The update command validates the backend contract, updates its reviewed lock,
copies the snapshot into the workspace, regenerates TypeScript, and runs the
frontend contract and type checks.

## Verification

```bash
make ci-fast
make test
make ci
```

With the local service running, verify the Assistant transport with:

```bash
uv run python scripts/verify_local_assistant_stream.py
```

This checks conversation naming, the SSE wire, persistence, state recovery
and replay. It creates controlled conversation records, so do not run it on
an account that must remain empty. Controlled document-to-Decision proof runs
in isolated tests instead:

```bash
uv run pytest tests/test_cre_transaction_e2e.py
```

The old shared-workspace walkthrough and showcase seeders are removed. They
must not be used to repopulate the founder's development account or treated as
proof that Deal-scoped collaboration is implemented.

Real PostgreSQL, Redis, Weaviate, Vault-infrastructure, provider, and browser
tests have explicit infrastructure or credential requirements. See
[`docs/runbooks/local_ci.md`](docs/runbooks/local_ci.md) before running them.

New engineers start with
[`docs/engineering/new_engineer_onboarding.md`](docs/engineering/new_engineer_onboarding.md).
The product and tenancy lifecycle is defined by
[`docs/product/cyrenza_platform_lifecycle.md`](docs/product/cyrenza_platform_lifecycle.md).
