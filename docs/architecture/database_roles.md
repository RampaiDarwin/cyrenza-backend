# Database Role Separation

**Status:** Runtime responsibilities, fixed RLS role policies, physical grants,
and the dedicated-role acceptance path are implemented. Validate them against
an isolated PostgreSQL database with the `real_db` test suite before release.

**6 September 2026 correction:** the former worker-wide RLS policy was too
broad. It has been removed from every protected table and from the frozen
development baseline. Worker sessions are now pinned to one tenant for their
whole lifetime, including subsequent transactions. Startup rejects unexpected
policies, so a surviving historical bypass cannot silently remain active.

## Roles

Cyrenza requires distinct PostgreSQL identities:

| Identity | Purpose | Allowed |
|---|---|---|
| `cyrenza_migration` | release-time schema ownership | Alembic DDL, RLS policy ownership and grants |
| `cyrenza_runtime` | authenticated tenant-bound API requests | tenant-scoped DML on application tables and sequences |
| `cyrenza_identity` | credential discovery and tenant-bound identity activation | global identity lookup plus tenant-bound user activation, personal-workspace provisioning, invitations and membership |
| `cyrenza_worker` | tenant-bound durable execution and maintenance | DML constrained by the same tenant predicate as runtime; no tenant means no access |
| `cyrenza_platform` | audited workforce control plane | narrowly approved cross-tenant operational queries |

No runtime identity owns the schema, creates tables, alters RLS, creates
extensions, or has `BYPASSRLS`.

## Implemented Boundary

- FastAPI startup no longer invokes Alembic.
- FastAPI startup no longer creates or replaces RLS policies.
- Runtime performs a read-only RLS integrity check and fails closed.
- `MIGRATION_DATABASE_URL` is separate from `DATABASE_URL`.
- `IDENTITY_DATABASE_URL`, `WORKER_DATABASE_URL`, and
  `PLATFORM_DATABASE_URL` create independent connection pools.
- `scripts/migrate.py` is the supported schema mutation command.
- The baseline migration owns RLS enablement, FORCE RLS and policy creation.

Local tests may fall back to `DATABASE_URL` because they create disposable
databases. That fallback is not the deployed role model.

Identity discovery and listed platform exceptions are based on PostgreSQL
`current_user`, not an application-settable admin flag. Runtime and workers use
the trusted tenant context. This does not defend against stolen database
credentials or arbitrary privileged application SQL; those are separate
controls. The standard worker session refuses rebind to another tenant.

Startup and periodic maintenance use the existing identity connection to fetch
bounded pages of firm IDs only. Each firm's existing recovery operations then
run with that firm's worker context. No new service, database identity, queue
or cross-firm production credential was introduced. A failure in one firm is
reported without skipping the others, and the caller's prior context is restored.
Each named callback also holds a per-firm PostgreSQL transaction advisory lock
on a separate short-lived coordination connection. Concurrent processes skip
that callback while its owner remains active; cancellation/process death releases
the lock. Spawned durable jobs retain their own job-level leases. Deployed
connection-loss and pool-capacity stress acceptance remain separate requirements.

The dedicated-role PostgreSQL test proves unbound-worker denial, cross-firm
read/insert/update/delete denial, wrong-firm ingestion-claim denial, context
pinning across commits and recovery of two firms' stale streams. Local bootstrap
uses the existing platform provisioning identity, not worker bypass authority.

## Acceptance Tests

When PostgreSQL is available, prove:

- `cyrenza_runtime` cannot `CREATE`, `ALTER`, `DROP`, change policies, change table
  ownership, create roles, or use `BYPASSRLS`.
- `cyrenza_runtime` sees only the transaction tenant and cannot enable system access.
- `cyrenza_migration` can apply the clean baseline.
- worker and platform identities can execute only their approved operations.
- startup detects missing, disabled, non-forced, or malformed RLS policies.
- grants are reproducible from reviewed migration or bootstrap SQL.
