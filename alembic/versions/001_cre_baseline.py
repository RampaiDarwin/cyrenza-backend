"""Frozen CRE baseline schema.

Revision ID: 001
Revises: None
Create Date: 2026-07-08

The baseline is a reviewed PostgreSQL DDL snapshot. It deliberately does not
import live ORM metadata or live policy generators: revision ``001`` must mean
the same physical database for its entire lifetime.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from alembic import op

revision = "001"
down_revision = None
branch_labels = None
depends_on = None

_SNAPSHOT = Path(__file__).with_suffix(".sql")
_SNAPSHOT_SHA256 = "138fb03c2977fb100c3cbaee41bad4adc5509242f79edc5ba4391a1381b92950"
_CREATE_TABLE = re.compile(r'^CREATE TABLE\s+("?[A-Za-z0-9_]+"?)\s*\(', re.I)


def _snapshot_text() -> str:
    content = _SNAPSHOT.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if digest != _SNAPSHOT_SHA256:
        raise RuntimeError(
            "Frozen migration snapshot checksum mismatch. Do not rewrite "
            "revision 001; add a new Alembic revision."
        )
    return content.decode("utf-8")


def _schema_statements() -> list[str]:
    statements: list[str] = []
    for chunk in _snapshot_text().split("\n\n"):
        lines = [
            line
            for line in chunk.strip().splitlines()
            if not line.lstrip().startswith("--")
        ]
        statement = "\n".join(lines).strip()
        if not statement or statement in {"BEGIN;", "COMMIT;"}:
            continue
        normalized = statement.upper()
        if normalized.startswith("CREATE TABLE ALEMBIC_VERSION"):
            continue
        if normalized.startswith("INSERT INTO ALEMBIC_VERSION"):
            continue
        statements.append(statement)
    return statements


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError(
            "Cyrenza's authoritative schema requires PostgreSQL; "
            f"received {bind.dialect.name}."
        )
    for statement in _schema_statements():
        op.execute(statement)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError(
            "Cyrenza's authoritative schema requires PostgreSQL; "
            f"received {bind.dialect.name}."
        )
    table_names = [
        match.group(1)
        for statement in _schema_statements()
        if (match := _CREATE_TABLE.match(statement)) is not None
    ]
    for table_name in reversed(table_names):
        op.execute(f"DROP TABLE IF EXISTS {table_name} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS reject_security_audit_mutation() CASCADE")
    op.execute(
        "DROP FUNCTION IF EXISTS reject_professional_work_history_mutation() CASCADE"
    )
