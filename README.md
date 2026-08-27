# Cyrenza Backend

Cyrenza is building software-delivered professional-production capacity for
commercial real estate firms. A professional gives Cyrenza a bounded
instruction, the relevant evidence, approved assumptions, and the required
output. The system produces source-connected, reviewable work; the client's
professionals retain institutional judgment and final authority.

The product has four user-facing sections: Home, Deals, Vault, and Firm
Intelligence. This repository owns the FastAPI service, CRE production system,
document and evidence processing, assistant tools, persistence, and security
contracts beneath those sections. It remains one service and one process.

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

The schema has one intentionally non-backward-compatible CRE baseline. The
following command deletes and rebuilds **only** the named local development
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

With the local service running, the two executable product checks are:

```bash
uv run python scripts/verify_local_assistant_stream.py
uv run python scripts/cre_acquisition_walk.py
```

The first proves conversation naming, the SSE wire, persistence, state recovery,
and replay. The second proves the controlled CRE document-to-Decision path and
canonical Firm Intelligence composition.

Real PostgreSQL, Redis, Weaviate, Vault-infrastructure, provider, and browser
tests have explicit infrastructure or credential requirements. See
[`docs/runbooks/local_ci.md`](docs/runbooks/local_ci.md) before running them.

New engineers start with
[`docs/engineering/new_engineer_onboarding.md`](docs/engineering/new_engineer_onboarding.md).
The product and tenancy lifecycle is defined by
[`docs/product/cyrenza_platform_lifecycle.md`](docs/product/cyrenza_platform_lifecycle.md).
