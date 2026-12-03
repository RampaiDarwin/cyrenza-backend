"""Retain Collection history when its sidebar folder is archived.

Archival is a navigation choice, not deletion or permission revocation.
Revision 001 stays frozen and 002's exact source links stay intact.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("collections", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("collections", "archived_at")
