"""Optional Collection identity and exact evidence links.

Revision 001 is frozen. This additive migration preserves all existing Deals,
conversations, files and their permissions. Historical conversations remain
unbound until a separately verified, owner-scoped migration admits them.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "collections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_collections_tenant_id", "collections", ["tenant_id"])
    op.create_index("ix_collections_workspace_id", "collections", ["workspace_id"])
    op.create_index("ix_collections_owner_id", "collections", ["owner_id"])
    op.create_index("ix_collections_owner_updated", "collections", ["tenant_id", "owner_id", "updated_at"])

    op.add_column("conversations", sa.Column("collection_id", sa.String(36), nullable=True))
    op.create_foreign_key("fk_conversations_collection_id", "conversations", "collections", ["collection_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_conversations_collection_id", "conversations", ["collection_id"])

    op.create_table(
        "collection_files",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("collection_id", sa.String(36), sa.ForeignKey("collections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vault_file_id", sa.String(36), sa.ForeignKey("vault_files.id", ondelete="CASCADE"), nullable=False),
        sa.Column("added_by_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("collection_id", "vault_file_id", name="uq_collection_file_version"),
    )
    op.create_index("ix_collection_files_tenant_id", "collection_files", ["tenant_id"])
    op.create_index("ix_collection_files_scope", "collection_files", ["tenant_id", "collection_id", "created_at"])

    for table in ("collections", "collection_files"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL "
            "USING (tenant_id = current_setting('app.current_tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true))"
        )


def downgrade() -> None:
    op.drop_index("ix_collection_files_scope", table_name="collection_files")
    op.drop_index("ix_collection_files_tenant_id", table_name="collection_files")
    op.drop_table("collection_files")
    op.drop_index("ix_conversations_collection_id", table_name="conversations")
    op.drop_constraint("fk_conversations_collection_id", "conversations", type_="foreignkey")
    op.drop_column("conversations", "collection_id")
    op.drop_index("ix_collections_owner_updated", table_name="collections")
    op.drop_index("ix_collections_owner_id", table_name="collections")
    op.drop_index("ix_collections_workspace_id", table_name="collections")
    op.drop_index("ix_collections_tenant_id", table_name="collections")
    op.drop_table("collections")
