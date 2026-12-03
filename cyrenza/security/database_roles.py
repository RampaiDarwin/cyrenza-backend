"""PostgreSQL role contract for Cyrenza's single-service deployment."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

MIGRATION_ROLE = "cyrenza_migration"
RUNTIME_ROLE = "cyrenza_runtime"
IDENTITY_ROLE = "cyrenza_identity"
WORKER_ROLE = "cyrenza_worker"
PLATFORM_ROLE = "cyrenza_platform"

LOGIN_ROLES = (
    MIGRATION_ROLE,
    RUNTIME_ROLE,
    IDENTITY_ROLE,
    WORKER_ROLE,
    PLATFORM_ROLE,
)

# Identity establishes a tenant boundary, activates invited users, provisions
# their one personal workspace, and may create explicit membership rows. It
# cannot read Deal or Vault data. Workspace writes remain tenant-bound by RLS.
IDENTITY_TABLE_PRIVILEGES = {
    "tenants": ("SELECT",),
    "api_keys": ("SELECT",),
    "users": ("SELECT", "INSERT", "UPDATE"),
    "invitations": ("SELECT", "UPDATE"),
    "workspaces": ("SELECT", "INSERT", "UPDATE"),
    "workspace_members": ("SELECT", "INSERT"),
}

# Platform operations provision firms and operate global quotas/connector-key
# controls. Customer principals can never use this database identity.
PLATFORM_TABLE_PRIVILEGES = {
    "tenants": ("SELECT", "INSERT", "UPDATE"),
    "users": ("SELECT", "INSERT", "UPDATE"),
    "invitations": ("SELECT", "INSERT", "UPDATE"),
    "workspaces": ("SELECT", "INSERT", "UPDATE"),
    "security_audit_events": ("SELECT", "INSERT"),
    "tenant_quotas": ("SELECT", "INSERT", "UPDATE"),
    "usage_events": ("SELECT",),
    "upload_byte_ledger": ("SELECT",),
    "connector_configs": ("SELECT", "UPDATE"),
    # Cyrenza-owned mailbox transport receipts contain provider IDs/status,
    # never client instructions or work. Customer work tables remain absent.
    "connector_sync_logs": ("SELECT", "INSERT", "UPDATE"),
}


def _grant_tables(role: str, grants: Mapping[str, Iterable[str]]) -> list[str]:
    return [
        f"GRANT {', '.join(privileges)} ON TABLE {table} TO {role}"
        for table, privileges in sorted(grants.items())
    ]


def post_migration_grant_statements() -> tuple[str, ...]:
    """Return grants applied after the migration owner creates the schema."""
    statements = [
        f"GRANT USAGE ON SCHEMA public TO {RUNTIME_ROLE}",
        f"GRANT USAGE ON SCHEMA public TO {IDENTITY_ROLE}",
        f"GRANT USAGE ON SCHEMA public TO {WORKER_ROLE}",
        f"GRANT USAGE ON SCHEMA public TO {PLATFORM_ROLE}",
        (
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
            f"IN SCHEMA public TO {RUNTIME_ROLE}"
        ),
        (
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
            f"IN SCHEMA public TO {WORKER_ROLE}"
        ),
        (
            "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
            f"TO {RUNTIME_ROLE}, {IDENTITY_ROLE}, {WORKER_ROLE}, {PLATFORM_ROLE}"
        ),
    ]
    statements.extend(_grant_tables(IDENTITY_ROLE, IDENTITY_TABLE_PRIVILEGES))
    statements.extend(_grant_tables(PLATFORM_ROLE, PLATFORM_TABLE_PRIVILEGES))
    return tuple(statements)


def default_privilege_statements() -> tuple[str, ...]:
    """Keep runtime and worker grants correct when the schema gains tables."""
    return (
        (
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {MIGRATION_ROLE} "
            "IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES "
            f"TO {RUNTIME_ROLE}, {WORKER_ROLE}"
        ),
        (
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {MIGRATION_ROLE} "
            "IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES "
            f"TO {RUNTIME_ROLE}, {IDENTITY_ROLE}, {WORKER_ROLE}, {PLATFORM_ROLE}"
        ),
    )


__all__ = [
    "IDENTITY_ROLE",
    "IDENTITY_TABLE_PRIVILEGES",
    "LOGIN_ROLES",
    "MIGRATION_ROLE",
    "PLATFORM_ROLE",
    "PLATFORM_TABLE_PRIVILEGES",
    "RUNTIME_ROLE",
    "WORKER_ROLE",
    "default_privilege_statements",
    "post_migration_grant_statements",
]
