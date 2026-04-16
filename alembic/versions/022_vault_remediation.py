"""Vault remediation — atomicity, GDPR, reliability.

Consolidates every schema change required by the three vault remediation
tranches into one migration. Each column / table is called out with the
finding id that motivates it so the audit trail stays readable.

Tranche 1 (security blockers):
  * VaultFileRow.status        — two-phase commit ``pending → ready → failed`` (B2).
  * VaultFileRow.content_type  — magic-byte-detected MIME, used by H5 + M3.
  * VaultFileRow.storage_backend — per-file backend pin (M6).
  * gdpr_purge_locks           — one lock row per active purge (B4).

Tranche 2 (data integrity + GDPR):
  * tenant_embedding_budgets   — per-tenant daily token cap (H9).

Tranche 3 (reliability + observability):
  * PendingIngestionRow.next_retry_at, retry_count — exponential backoff
    scheduling (M7).
  * ActivityLogRow.immutable   — GDPR-deletion audit retention (L2).

Indexes land alongside the columns they support.

Reversible: downgrade drops every new table / column / index. Backfill is
value-preserving (existing rows get sensible defaults — ``status='ready'``
for already-uploaded files; ``storage_backend`` backfilled from the
current settings at migration time).

Revision ID: 022
Revises: 021
Create Date: 2026-04-15
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "022"
down_revision: Union[str, None] = "021"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    # -----------------------------------------------------------------
    # VaultFileRow additions (Tranche 1: B2 + H5/M3 + M6)
    # -----------------------------------------------------------------
    op.add_column(
        "vault_files",
        sa.Column(
            "status", sa.String(16),
            nullable=False, server_default="ready",
        ),
    )
    op.add_column(
        "vault_files",
        sa.Column("content_type", sa.String(128), nullable=True),
    )
    op.add_column(
        "vault_files",
        sa.Column("storage_backend", sa.String(16), nullable=True),
    )

    # Backfill storage_backend for existing rows from current settings —
    # keeps reads working after M6 flips the read path to per-file backend.
    try:
        from cyrenza.config import get_settings
        current_backend = (get_settings().storage_backend or "local").lower()
    except Exception:
        current_backend = "local"
    op.execute(
        sa.text(
            "UPDATE vault_files SET storage_backend = :b "
            "WHERE storage_backend IS NULL"
        ).bindparams(b=current_backend)
    )

    # Hot-path index for the reconciler (B2 sweep_orphan_pending).
    op.create_index(
        "ix_vault_files_status_created",
        "vault_files", ["status", "created_at"],
    )

    # Partial unique index on PostgreSQL only (SQLite doesn't support
    # partial unique indexes). Belt-and-braces for M1 versioning race.
    if is_postgres:
        op.execute(
            "CREATE UNIQUE INDEX ix_vault_files_latest_unique "
            "ON vault_files (tenant_id, workspace_id, folder, filename) "
            "WHERE is_latest AND deleted_at IS NULL"
        )

    # -----------------------------------------------------------------
    # PendingIngestionRow additions (Tranche 3: M7)
    # -----------------------------------------------------------------
    op.add_column(
        "pending_ingestions",
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "pending_ingestions",
        sa.Column(
            "retry_count", sa.Integer(),
            nullable=False, server_default="0",
        ),
    )
    op.create_index(
        "ix_pending_ingestion_retry",
        "pending_ingestions", ["status", "next_retry_at"],
    )

    # -----------------------------------------------------------------
    # ActivityLogRow additions (Tranche 3: L2)
    # -----------------------------------------------------------------
    op.add_column(
        "activity_log",
        sa.Column(
            "immutable", sa.Boolean(),
            nullable=False, server_default=sa.false(),
        ),
    )
    op.create_index(
        "ix_activity_log_immutable",
        "activity_log", ["tenant_id", "immutable"],
    )

    # -----------------------------------------------------------------
    # gdpr_purge_locks (Tranche 1: B4)
    # -----------------------------------------------------------------
    op.create_table(
        "gdpr_purge_locks",
        sa.Column("user_id", sa.String(36), primary_key=True),
        sa.Column(
            "started_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column(
            "lease_expires_at", sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "started_by_user_id", sa.String(36),
            nullable=True,
        ),
        sa.Column("reason", sa.String(200), nullable=True),
    )
    op.create_index(
        "ix_gdpr_purge_locks_expires",
        "gdpr_purge_locks", ["lease_expires_at"],
    )

    # -----------------------------------------------------------------
    # tenant_embedding_budgets (Tranche 2: H9)
    # -----------------------------------------------------------------
    op.create_table(
        "tenant_embedding_budgets",
        sa.Column("tenant_id", sa.String(36), primary_key=True),
        sa.Column(
            "tokens_used_today", sa.Integer(),
            nullable=False, server_default="0",
        ),
        sa.Column(
            "daily_cap_tokens", sa.Integer(),
            nullable=False, server_default="5000000",
        ),
        sa.Column(
            "reset_at_utc", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
    )


def downgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    op.drop_table("tenant_embedding_budgets")
    op.drop_index(
        "ix_gdpr_purge_locks_expires",
        table_name="gdpr_purge_locks",
    )
    op.drop_table("gdpr_purge_locks")
    op.drop_index(
        "ix_activity_log_immutable", table_name="activity_log",
    )
    op.drop_column("activity_log", "immutable")
    op.drop_index(
        "ix_pending_ingestion_retry", table_name="pending_ingestions",
    )
    op.drop_column("pending_ingestions", "retry_count")
    op.drop_column("pending_ingestions", "next_retry_at")
    if is_postgres:
        op.execute("DROP INDEX IF EXISTS ix_vault_files_latest_unique")
    op.drop_index(
        "ix_vault_files_status_created", table_name="vault_files",
    )
    op.drop_column("vault_files", "storage_backend")
    op.drop_column("vault_files", "content_type")
    op.drop_column("vault_files", "status")
