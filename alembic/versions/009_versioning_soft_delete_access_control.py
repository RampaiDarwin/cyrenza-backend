"""Versioning, soft-delete, access control — vault_files, artifacts, users.

Adds columns that accumulated during the Sprint 1–6 work:

- vault_files.{version, parent_file_id, is_latest, deleted_at, deleted_by,
  access_level, allowed_users}
- artifacts.{version, parent_artifact_id, is_latest, deleted_at}
- users.deletion_requested_at (GDPR soft-delete request timestamp)

Note: The sqlite dev DB (cyrenza_dev.db) is not alembic-managed; it was
created via Base.metadata.create_all() and is patched directly via
ALTER TABLE ADD COLUMN when needed. This migration targets the Postgres
dev/prod path. Running `alembic upgrade head` against a fresh Postgres DB
with migrations 001–008 applied will bring it to the same schema the
ORM expects.

Revision ID: 009
Revises: 008
Create Date: 2026-04-09
"""
from typing import Union
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "009"
down_revision: str | None = "008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ---- vault_files: versioning ----
    op.add_column(
        "vault_files",
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )
    op.add_column(
        "vault_files",
        sa.Column("parent_file_id", sa.String(36), nullable=True),
    )
    op.add_column(
        "vault_files",
        sa.Column(
            "is_latest",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )

    # ---- vault_files: soft delete ----
    op.add_column(
        "vault_files",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "vault_files",
        sa.Column("deleted_by", sa.String(36), nullable=True),
    )

    # ---- vault_files: access control ----
    op.add_column(
        "vault_files",
        sa.Column(
            "access_level",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'workspace'"),
        ),
    )
    op.add_column(
        "vault_files",
        sa.Column(
            "allowed_users",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )

    # Index for soft-delete filters (is_latest + deleted_at null check)
    op.create_index(
        "ix_vault_files_workspace_latest",
        "vault_files",
        ["workspace_id", "is_latest"],
    )
    op.create_index(
        "ix_vault_files_parent",
        "vault_files",
        ["parent_file_id"],
    )

    # ---- artifacts: versioning ----
    op.add_column(
        "artifacts",
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )
    op.add_column(
        "artifacts",
        sa.Column("parent_artifact_id", sa.String(36), nullable=True),
    )
    op.add_column(
        "artifacts",
        sa.Column(
            "is_latest",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )

    # ---- artifacts: soft delete ----
    op.add_column(
        "artifacts",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index(
        "ix_artifacts_conversation_latest",
        "artifacts",
        ["conversation_id", "is_latest"],
    )
    op.create_index(
        "ix_artifacts_parent",
        "artifacts",
        ["parent_artifact_id"],
    )

    # ---- users: GDPR deletion request timestamp ----
    op.add_column(
        "users",
        sa.Column(
            "deletion_requested_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    # users
    op.drop_column("users", "deletion_requested_at")

    # artifacts
    op.drop_index("ix_artifacts_parent", table_name="artifacts")
    op.drop_index("ix_artifacts_conversation_latest", table_name="artifacts")
    op.drop_column("artifacts", "deleted_at")
    op.drop_column("artifacts", "is_latest")
    op.drop_column("artifacts", "parent_artifact_id")
    op.drop_column("artifacts", "version")

    # vault_files
    op.drop_index("ix_vault_files_parent", table_name="vault_files")
    op.drop_index("ix_vault_files_workspace_latest", table_name="vault_files")
    op.drop_column("vault_files", "allowed_users")
    op.drop_column("vault_files", "access_level")
    op.drop_column("vault_files", "deleted_by")
    op.drop_column("vault_files", "deleted_at")
    op.drop_column("vault_files", "is_latest")
    op.drop_column("vault_files", "parent_file_id")
    op.drop_column("vault_files", "version")
