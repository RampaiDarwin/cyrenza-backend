"""Add foreign keys, composite indexes, tenant_quotas, api_keys, pending_ingestions.

Revision ID: 002
Revises: 001
Create Date: 2026-04-04
"""
from typing import Union
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "002"
down_revision: str | None = "001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # =========================================================================
    # New tables
    # =========================================================================

    # Tenant quotas
    op.create_table(
        "tenant_quotas",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), unique=True, nullable=False),
        sa.Column("monthly_token_limit", sa.Integer(), server_default=sa.text("10000000")),
        sa.Column("current_usage", sa.Integer(), server_default=sa.text("0")),
        sa.Column("period_start", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_tenant_quotas_tenant_id", "tenant_quotas", ["tenant_id"], unique=True)

    # API keys
    op.create_table(
        "api_keys",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("key_prefix", sa.String(20), nullable=False),
        sa.Column("key_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("name", sa.String(100), server_default=""),
        sa.Column("scopes", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_api_keys_tenant_id", "api_keys", ["tenant_id"])
    op.create_index("ix_api_keys_key_prefix", "api_keys", ["key_prefix"])
    op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"], unique=True)

    # Pending ingestions
    op.create_table(
        "pending_ingestions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("file_id", sa.String(36), sa.ForeignKey("vault_files.id"), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("storage_path", sa.String(1000), nullable=False),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column("document_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending"),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0")),
        sa.Column("max_attempts", sa.Integer(), server_default=sa.text("3")),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_pending_ingestions_file_id", "pending_ingestions", ["file_id"])
    op.create_index("ix_pending_ingestions_status", "pending_ingestions", ["status"])

    # =========================================================================
    # Foreign keys on existing tables
    # =========================================================================
    op.create_foreign_key("fk_users_tenant", "users", "tenants", ["tenant_id"], ["id"])
    op.create_foreign_key("fk_workspaces_tenant", "workspaces", "tenants", ["tenant_id"], ["id"])
    op.create_foreign_key("fk_workspaces_owner", "workspaces", "users", ["owner_id"], ["id"])
    op.create_foreign_key("fk_wm_workspace", "workspace_members", "workspaces", ["workspace_id"], ["id"])
    op.create_foreign_key("fk_wm_user", "workspace_members", "users", ["user_id"], ["id"])
    op.create_foreign_key("fk_conversations_tenant", "conversations", "tenants", ["tenant_id"], ["id"])
    op.create_foreign_key("fk_conversations_workspace", "conversations", "workspaces", ["workspace_id"], ["id"])
    op.create_foreign_key("fk_conversations_user", "conversations", "users", ["user_id"], ["id"])
    op.create_foreign_key("fk_messages_conversation", "messages", "conversations", ["conversation_id"], ["id"])
    op.create_foreign_key("fk_messages_tenant", "messages", "tenants", ["tenant_id"], ["id"])
    op.create_foreign_key("fk_vault_files_tenant", "vault_files", "tenants", ["tenant_id"], ["id"])
    op.create_foreign_key("fk_vault_files_workspace", "vault_files", "workspaces", ["workspace_id"], ["id"])
    op.create_foreign_key("fk_vault_files_owner", "vault_files", "users", ["owner_id"], ["id"])
    op.create_foreign_key("fk_artifacts_tenant", "artifacts", "tenants", ["tenant_id"], ["id"])
    op.create_foreign_key("fk_artifacts_conversation", "artifacts", "conversations", ["conversation_id"], ["id"])
    op.create_foreign_key("fk_usage_events_tenant", "usage_events", "tenants", ["tenant_id"], ["id"])

    # =========================================================================
    # Composite indexes for common query patterns
    # =========================================================================
    op.create_index("ix_conv_tenant_workspace_user", "conversations", ["tenant_id", "workspace_id", "user_id"])
    op.create_index("ix_conv_tenant_workspace_status", "conversations", ["tenant_id", "workspace_id", "status"])
    op.create_index("ix_msg_conversation_sequence", "messages", ["conversation_id", "sequence"])
    op.create_index("ix_vault_workspace_folder", "vault_files", ["workspace_id", "folder"])
    op.create_index("ix_usage_tenant_created", "usage_events", ["tenant_id", "created_at"])


def downgrade() -> None:
    # Drop composite indexes
    op.drop_index("ix_usage_tenant_created", "usage_events")
    op.drop_index("ix_vault_workspace_folder", "vault_files")
    op.drop_index("ix_msg_conversation_sequence", "messages")
    op.drop_index("ix_conv_tenant_workspace_status", "conversations")
    op.drop_index("ix_conv_tenant_workspace_user", "conversations")

    # Drop foreign keys
    op.drop_constraint("fk_usage_events_tenant", "usage_events", type_="foreignkey")
    op.drop_constraint("fk_artifacts_conversation", "artifacts", type_="foreignkey")
    op.drop_constraint("fk_artifacts_tenant", "artifacts", type_="foreignkey")
    op.drop_constraint("fk_vault_files_owner", "vault_files", type_="foreignkey")
    op.drop_constraint("fk_vault_files_workspace", "vault_files", type_="foreignkey")
    op.drop_constraint("fk_vault_files_tenant", "vault_files", type_="foreignkey")
    op.drop_constraint("fk_messages_tenant", "messages", type_="foreignkey")
    op.drop_constraint("fk_messages_conversation", "messages", type_="foreignkey")
    op.drop_constraint("fk_conversations_user", "conversations", type_="foreignkey")
    op.drop_constraint("fk_conversations_workspace", "conversations", type_="foreignkey")
    op.drop_constraint("fk_conversations_tenant", "conversations", type_="foreignkey")
    op.drop_constraint("fk_wm_user", "workspace_members", type_="foreignkey")
    op.drop_constraint("fk_wm_workspace", "workspace_members", type_="foreignkey")
    op.drop_constraint("fk_workspaces_owner", "workspaces", type_="foreignkey")
    op.drop_constraint("fk_workspaces_tenant", "workspaces", type_="foreignkey")
    op.drop_constraint("fk_users_tenant", "users", type_="foreignkey")

    # Drop new tables
    op.drop_table("pending_ingestions")
    op.drop_table("api_keys")
    op.drop_table("tenant_quotas")
