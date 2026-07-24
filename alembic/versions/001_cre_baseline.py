"""CRE baseline schema.

Revision ID: 001
Revises: None
Create Date: 2026-07-08
"""
from __future__ import annotations

from alembic import op

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    from cyrenza.models import Base

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    from cyrenza.models import Base

    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
