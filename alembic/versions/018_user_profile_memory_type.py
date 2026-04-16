"""Phase 5 — user_profile memory type (documentary no-op).

The ``memories.memory_type`` column is an open String(30) with no enum
constraint, so adding a new logical value requires no schema change.
This migration exists to:

  * Keep the alembic history aligned with the Phase 5 release notes.
  * Give us a natural revision pair if we later promote ``user_profile``
    to a dedicated table (the upgrade here is no-op; the dedicated-table
    migration would follow as 019).

Revision ID: 018
Revises: 017
Create Date: 2026-04-14
"""
from __future__ import annotations

from typing import Union


revision: str = "018"
down_revision: Union[str, None] = "017"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # No-op: the Phase 5 `user_profile` memory type is a logical value in
    # the existing String(30) column. See cyrenza/memory/store.MEMORY_TYPES
    # for the canonical list of supported values.
    pass


def downgrade() -> None:
    # Symmetric no-op.
    pass
