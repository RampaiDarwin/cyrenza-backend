"""Static contract for least-privilege PostgreSQL responsibilities."""

from cyrenza.security.database_roles import (
    IDENTITY_TABLE_PRIVILEGES,
    PLATFORM_TABLE_PRIVILEGES,
    post_migration_grant_statements,
)
from cyrenza.security.rls import (
    _PLATFORM_TABLES,
    _RLS_PROTECTED_TABLES,
    _TENANT_SCOPED_TABLES,
)


def test_workspace_membership_is_tenant_scoped() -> None:
    from cyrenza.models import WorkspaceMemberRow

    assert "tenant_id" in WorkspaceMemberRow.__table__.columns
    assert "workspace_members" in _TENANT_SCOPED_TABLES


def test_firm_root_is_rls_protected() -> None:
    assert "tenants" in _RLS_PROTECTED_TABLES


def test_identity_role_cannot_read_cre_business_data() -> None:
    assert set(IDENTITY_TABLE_PRIVILEGES) == {
        "tenants",
        "api_keys",
        "users",
        "invitations",
        "workspaces",
        "workspace_members",
    }
    for forbidden in ("deals", "vault_files", "firm_intelligence_records"):
        assert forbidden not in IDENTITY_TABLE_PRIVILEGES
    assert IDENTITY_TABLE_PRIVILEGES["workspaces"] == (
        "SELECT", "INSERT", "UPDATE",
    )


def test_platform_rls_policies_cover_every_tenant_table_it_can_access() -> None:
    tenant_tables = set(PLATFORM_TABLE_PRIVILEGES) & set(_RLS_PROTECTED_TABLES)
    assert tenant_tables <= _PLATFORM_TABLES


def test_runtime_and_worker_receive_schema_dml_but_identity_does_not() -> None:
    statements = "\n".join(post_migration_grant_statements())
    assert "ON ALL TABLES IN SCHEMA public TO cyrenza_runtime" in statements
    assert "ON ALL TABLES IN SCHEMA public TO cyrenza_worker" in statements
    assert "ON ALL TABLES IN SCHEMA public TO cyrenza_identity" not in statements
