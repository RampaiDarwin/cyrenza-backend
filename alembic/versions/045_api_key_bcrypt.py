"""API key bcrypt migration.

Widens ``api_keys.key_hash`` from 64 to 128 chars (bcrypt hashes are
60 chars; 128 gives headroom for future algorithms) and adds the
``key_hash_algo`` column so verification can dispatch between legacy
SHA256 rows and new bcrypt rows.

Existing rows are backfilled with ``key_hash_algo='sha256'`` so the
verify path continues to work without forcing tenants to rotate.

Revision ID: 045
Revises: 044
Create Date: 2026-04-18
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "045"
down_revision: Union[str, None] = "044"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.alter_column(
        "api_keys", "key_hash",
        existing_type=sa.String(64),
        type_=sa.String(128),
        existing_nullable=False,
    )
    op.add_column(
        "api_keys",
        sa.Column(
            "key_hash_algo",
            sa.String(16),
            nullable=False,
            server_default="sha256",
        ),
    )


def downgrade() -> None:
    op.drop_column("api_keys", "key_hash_algo")
    op.alter_column(
        "api_keys", "key_hash",
        existing_type=sa.String(128),
        type_=sa.String(64),
        existing_nullable=False,
    )
