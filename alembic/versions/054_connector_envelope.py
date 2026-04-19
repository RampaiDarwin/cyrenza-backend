"""Connector credential envelope encryption (PR-F1).

Pre-migration: ``connector_configs.credentials_encrypted`` was a
single-KEK Fernet ciphertext over the credentials dict. Rotating the
KEK meant decrypting every row, re-encrypting with the new key, and
hoping nothing broke mid-sweep. A leaked KEK was catastrophic — every
stored OAuth token across every tenant.

Post-migration: rows can carry envelope-encrypted credentials —
   credentials_encrypted = Fernet(DEK).encrypt(json(creds))
   dek_wrapped           = Fernet(KEK_v_active).encrypt(DEK)
   key_version           = v_active

The DEK is per-row and never leaves memory in plaintext outside the
encrypt/decrypt window. Rotation re-wraps DEKs (cheap, no plaintext
exposure) — credentials ciphertext never moves.

Both columns are NULLable so existing rows keep working through the
legacy decrypt path. New writes (PR-F1) use envelope; PR-F2 ships a
backfill admin endpoint that converts legacy rows on demand.

Revision ID: 054
Revises: 053
Create Date: 2026-04-19
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "054"
down_revision: Union[str, None] = "053"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "connector_configs",
        sa.Column("key_version", sa.Integer, nullable=True),
    )
    op.add_column(
        "connector_configs",
        sa.Column("dek_wrapped", sa.Text, nullable=True),
    )
    # Index so the rotation sweep ("rows at version N") and the
    # admin status endpoint ("counts per version") are point-lookup
    # cheap rather than full scans.
    op.create_index(
        "ix_connector_configs_key_version",
        "connector_configs",
        ["key_version"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_connector_configs_key_version",
        table_name="connector_configs",
    )
    op.drop_column("connector_configs", "dek_wrapped")
    op.drop_column("connector_configs", "key_version")
