# Database Role Separation

**Status:** Runtime responsibilities and fixed RLS role policies are implemented
in code; physical PostgreSQL grants remain to be proven on a real database.

## Roles

Cyrenza requires distinct PostgreSQL identities:

| Identity | Purpose | Allowed |
|---|---|---|
| `cyrenza_migrator` | release-time schema ownership | Alembic DDL, RLS policy ownership and grants |
| `cyrenza_app` | public API requests | DML on application tables, sequences and read-only schema inspection |
| `cyrenza_identity` | pre-tenant credential discovery | read-only access to users, invitations and API keys |
| `cyrenza_worker` | durable cross-tenant maintenance | only approved queue/maintenance operations |
| `cyrenza_platform` | audited workforce control plane | narrowly approved cross-tenant operational queries |
| `cyrenza_readonly` | controlled diagnostics | explicitly granted read-only views where needed |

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

- `cyrenza_app` cannot `CREATE`, `ALTER`, `DROP`, change policies, change table
  ownership, create roles, or use `BYPASSRLS`.
- `cyrenza_app` sees only the transaction tenant and cannot enable system access.
- `cyrenza_migrator` can apply and roll back the baseline.
- worker and platform identities can execute only their approved operations.
- startup detects missing, disabled, non-forced, or malformed RLS policies.
- grants are reproducible from reviewed migration or bootstrap SQL.
