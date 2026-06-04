"""Vault scaling indexes for 100K+ files.

GIN trigram indexes on filename and folder for fast ILIKE search.
Composite indexes for tenant+workspace queries.
Partial index for indexed files.

Revision ID: 007
Revises: 006
Create Date: 2026-04-07
"""
from typing import Union
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "007"
down_revision: str | None = "006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()
    is_postgres = conn.dialect.name == "postgresql"

    if is_postgres:
        # Enable pg_trgm extension for trigram indexes
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

        # GIN trigram indexes for fast ILIKE search on filename and folder
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_vault_files_filename_trgm "
            "ON vault_files USING gin (filename gin_trgm_ops)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_vault_files_folder_trgm "
            "ON vault_files USING gin (folder gin_trgm_ops) "
            "WHERE folder IS NOT NULL"
        )

        # Composite indexes for common query patterns
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_vault_files_tenant_ws_folder "
            "ON vault_files (tenant_id, workspace_id, folder)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_vault_files_tenant_ws_doctype "
            "ON vault_files (tenant_id, workspace_id, document_type)"
        )

        # Partial index for indexed files (used by RAG queries)
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_vault_files_indexed "
            "ON vault_files (tenant_id, workspace_id) "
            "WHERE is_indexed = true"
        )

        # Index for cursor-based pagination (created_at, id)
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_vault_files_pagination "
            "ON vault_files (tenant_id, workspace_id, created_at DESC, id DESC)"
        )
    else:
        # SQLite — standard B-tree indexes (no GIN/trigram support)
        op.create_index(
            "ix_vault_files_tenant_ws_folder",
            "vault_files",
            ["tenant_id", "workspace_id", "folder"],
            if_not_exists=True,
        )
        op.create_index(
            "ix_vault_files_tenant_ws_doctype",
            "vault_files",
            ["tenant_id", "workspace_id", "document_type"],
            if_not_exists=True,
        )
        op.create_index(
            "ix_vault_files_pagination",
            "vault_files",
            ["tenant_id", "workspace_id", sa.text("created_at DESC"), sa.text("id DESC")],
            if_not_exists=True,
        )


def downgrade() -> None:
    conn = op.get_bind()
    is_postgres = conn.dialect.name == "postgresql"

    op.drop_index("ix_vault_files_pagination", table_name="vault_files", if_exists=True)

    if is_postgres:
        op.drop_index("ix_vault_files_indexed", table_name="vault_files", if_exists=True)
        op.drop_index("ix_vault_files_tenant_ws_doctype", table_name="vault_files", if_exists=True)
        op.drop_index("ix_vault_files_tenant_ws_folder", table_name="vault_files", if_exists=True)
        op.drop_index("ix_vault_files_folder_trgm", table_name="vault_files", if_exists=True)
        op.drop_index("ix_vault_files_filename_trgm", table_name="vault_files", if_exists=True)
    else:
        op.drop_index("ix_vault_files_tenant_ws_doctype", table_name="vault_files", if_exists=True)
        op.drop_index("ix_vault_files_tenant_ws_folder", table_name="vault_files", if_exists=True)
