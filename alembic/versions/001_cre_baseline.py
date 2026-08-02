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
    from cyrenza.security.rls import (
        _RLS_PROTECTED_TABLES,
        rls_policy_statements,
    )

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "postgresql":
        for table in _RLS_PROTECTED_TABLES:
            for statement in rls_policy_statements(table):
                op.execute(statement)
        from cyrenza.security.audit import append_only_audit_statements
        for statement in append_only_audit_statements():
            op.execute(statement)


def downgrade() -> None:
    from cyrenza.models import Base

    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
