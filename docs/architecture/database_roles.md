# Database Role Separation

**Status:** Runtime responsibilities, fixed RLS role policies, physical grants,
and the dedicated-role acceptance path are implemented. Validate them against
an isolated PostgreSQL database with the `real_db` test suite before release.

## Roles

Cyrenza requires distinct PostgreSQL identities:

| Identity | Purpose | Allowed |
|---|---|---|
| `cyrenza_migration` | release-time schema ownership | Alembic DDL, RLS policy ownership and grants |
| `cyrenza_runtime` | authenticated tenant-bound API requests | tenant-scoped DML on application tables and sequences |
| `cyrenza_identity` | credential discovery and tenant-bound identity activation | global identity lookup plus tenant-bound user activation, personal-workspace provisioning, invitations and membership |
| `cyrenza_worker` | durable cross-tenant maintenance | only approved queue/maintenance operations |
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

RLS system access is based on PostgreSQL `current_user`. No application SQL can
enable cross-tenant access with a GUC. The migration removes the former
`*_admin_bypass` policies before creating worker, identity and platform
policies.

## Acceptance Tests

When PostgreSQL is available, prove:

- `cyrenza_runtime` cannot `CREATE`, `ALTER`, `DROP`, change policies, change table
  ownership, create roles, or use `BYPASSRLS`.
- `cyrenza_runtime` sees only the transaction tenant and cannot enable system access.
- `cyrenza_migration` can apply the clean baseline.
- worker and platform identities can execute only their approved operations.
- startup detects missing, disabled, non-forced, or malformed RLS policies.
- grants are reproducible from reviewed migration or bootstrap SQL.
