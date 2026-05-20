"""Add compound (tenant_id, workspace_id) index on vault_files.

The April 2026 system audit surfaced that workspace listings on
multi-workspace tenants were full-scanning because ``vault_files``
only had single-column indexes on ``tenant_id`` and ``workspace_id``.
The common query shape — ``WHERE tenant_id = ? AND workspace_id = ?
AND deleted_at IS NULL`` — cannot use two separate indexes efficiently;
Postgres chose a seq scan on large tenants.

The compound index closes that gap. It's a plain b-tree — no partial
filter — so it serves every (tenant, workspace) access path, including
admin scans and GDPR purges. Safe to create concurrently in a follow-up
if this migration blocks writes in production.

Revision ID: 057
Revises: 056
Create Date: 2026-04-20
"""
from __future__ import annotations

from typing import Union

from alembic import op


revision: str = "057"
down_revision: Union[str, None] = "056"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_index(
        "ix_vault_files_tenant_workspace",
        "vault_files",
        ["tenant_id", "workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_vault_files_tenant_workspace", table_name="vault_files")
