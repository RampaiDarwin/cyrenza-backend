"""Native Office context and compare-before-write receipts.

These records associate existing conversations and exact Vault captures with
host targets. They do not own production or grant access to source material.
The frozen baseline and existing evidence remain unchanged.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_native_contexts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("host", sa.String(16), nullable=False),
        sa.Column("object_key_hash", sa.String(64), nullable=False),
        sa.Column("target_id", sa.String(255), nullable=False),
        sa.Column("result_kind", sa.String(16), nullable=True),
        sa.Column("result_id", sa.String(36), nullable=True),
        sa.Column("current_capture_file_id", sa.String(36), sa.ForeignKey("vault_files.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("content_hash", sa.String(64), nullable=True),
        sa.Column("external_version", sa.String(255), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "owner_id", "host", "object_key_hash", "target_id", name="uq_native_context_target"),
        sa.UniqueConstraint("id", "tenant_id", "owner_id", name="uq_native_context_scope"),
    )
    op.create_index("ix_native_context_conversation", "assistant_native_contexts", ["tenant_id", "conversation_id"])
    op.create_index("ix_native_context_capture", "assistant_native_contexts", ["current_capture_file_id"])
    op.create_table(
        "assistant_native_edits",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("context_id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("base_revision", sa.Integer(), nullable=False),
        sa.Column("base_capture_file_id", sa.String(36), sa.ForeignKey("vault_files.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("result_basis", sa.JSON(), nullable=False),
        sa.Column("operation", sa.JSON(), nullable=False),
        sa.Column("after_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="planned"),
        sa.Column("observed_file_id", sa.String(36), sa.ForeignKey("vault_files.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["context_id", "tenant_id", "owner_id"],
            ["assistant_native_contexts.id", "assistant_native_contexts.tenant_id", "assistant_native_contexts.owner_id"],
            name="fk_native_edit_context_scope", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("context_id", "idempotency_key", name="uq_native_edit_idempotency"),
    )
    op.create_index("ix_native_edit_owner", "assistant_native_edits", ["tenant_id", "owner_id"])
    op.create_index("ix_native_edit_base_capture", "assistant_native_edits", ["base_capture_file_id"])
    op.create_index("ix_native_edit_observed", "assistant_native_edits", ["observed_file_id"])
    for table in ("assistant_native_contexts", "assistant_native_edits"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL "
            "USING (tenant_id = current_setting('app.current_tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true))"
        )


def downgrade() -> None:
    op.drop_table("assistant_native_edits")
    op.drop_table("assistant_native_contexts")
