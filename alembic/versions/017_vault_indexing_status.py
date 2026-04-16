"""Vault indexing status columns + backfill.

Phase 4 introduces explicit indexing state on VaultFileRow and richer
instrumentation on PendingIngestionRow so the frontend can surface progress
and ops can diagnose failures.

Columns added:
  vault_files:
    + indexing_status       String(20)  default 'pending'  NOT NULL
    + indexed_at            TIMESTAMPTZ nullable
    + indexing_error        String(1000) nullable
  pending_ingestions:
    + started_at            TIMESTAMPTZ nullable
    + completed_at          TIMESTAMPTZ nullable
    + last_error_detail     TEXT nullable

Backfill (vault_files only):
  * is_indexed = TRUE                                        → indexing_status='indexed', indexed_at=created_at
  * chunk_count = 0 AND is_indexed = FALSE AND >7 days old   → indexing_status='failed'
  * everything else                                          → indexing_status='pending'

Revision ID: 017
Revises: 016
Create Date: 2026-04-14
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "017"
down_revision: Union[str, None] = "016"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # --- vault_files ---
    op.add_column(
        "vault_files",
        sa.Column(
            "indexing_status", sa.String(20),
            nullable=False, server_default="pending",
        ),
    )
    op.add_column(
        "vault_files",
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "vault_files",
        sa.Column("indexing_error", sa.String(1000), nullable=True),
    )

    # --- pending_ingestions ---
    op.add_column(
        "pending_ingestions",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "pending_ingestions",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "pending_ingestions",
        sa.Column("last_error_detail", sa.Text(), nullable=True),
    )

    # --- Backfill ---
    # Mark successful indexings as indexed, copying created_at into indexed_at
    # as a best-effort historical marker.
    op.execute(
        """
        UPDATE vault_files
        SET indexing_status = 'indexed',
            indexed_at = COALESCE(indexed_at, created_at)
        WHERE is_indexed = TRUE
        """
    )
    # Rows never indexed, older than 7 days, with no chunks → mark as failed
    # so users can see them explicitly rather than have them masquerade as
    # perpetually "pending".
    op.execute(
        """
        UPDATE vault_files
        SET indexing_status = 'failed',
            indexing_error = 'backfilled as failed: never indexed within retention window'
        WHERE is_indexed = FALSE
          AND chunk_count = 0
          AND created_at < NOW() - INTERVAL '7 days'
        """
    )
    # Everything else (the default 'pending' server_default) stays pending —
    # the retry_pending_ingestions startup task will pick them up.


def downgrade() -> None:
    op.drop_column("pending_ingestions", "last_error_detail")
    op.drop_column("pending_ingestions", "completed_at")
    op.drop_column("pending_ingestions", "started_at")
    op.drop_column("vault_files", "indexing_error")
    op.drop_column("vault_files", "indexed_at")
    op.drop_column("vault_files", "indexing_status")
