"""Migration 024 sanity tests.

Confirms the migration declares the right revision identifiers and
defines the audit table the rest of Tranche 6 depends on.
"""

from __future__ import annotations


def test_migration_revision_identifiers():
    """Load the migration via importlib (alembic/versions/ is not a
    Python package — it's discovered by alembic at runtime)."""
    import importlib.util
    from pathlib import Path
    spec_path = Path("alembic/versions/024_tool_observability.py").resolve()
    spec = importlib.util.spec_from_file_location("_024_mig", spec_path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.revision == "024"
    assert m.down_revision == "023"


def test_audit_table_columns_present():
    """Every column the audit writer + readers depend on is on the row."""
    from sqlalchemy import inspect

    from cyrenza.models import ToolInvocationAuditRow
    cols = {c.name for c in inspect(ToolInvocationAuditRow).columns}
    assert {
        "id", "tenant_id", "user_id", "conversation_id", "message_id",
        "agent_id", "tool_name", "input_summary", "duration_ms",
        "outcome", "error", "created_at",
    }.issubset(cols)


def test_audit_table_indexes_named_correctly():
    from cyrenza.models import ToolInvocationAuditRow
    index_names = {idx.name for idx in ToolInvocationAuditRow.__table__.indexes}
    assert "ix_tool_audit_conv_tool" in index_names
    assert "ix_tool_audit_agent_tool_created" in index_names


def test_migration_upgrade_script_creates_table():
    """Read the migration source — the create_table call must exist
    and reference the correct table name."""
    from pathlib import Path
    src = Path("alembic/versions/024_tool_observability.py").read_text()
    assert 'op.create_table' in src
    assert '"tool_invocation_audit"' in src
    # The downgrade must drop it.
    assert 'op.drop_table("tool_invocation_audit")' in src


def test_audit_outcome_column_string_short():
    """``outcome`` is a small enum-shaped string. Catch a regression
    that lengthens it without updating the audit writer's truncation."""
    from cyrenza.models import ToolInvocationAuditRow
    col = ToolInvocationAuditRow.__table__.columns["outcome"]
    # SQLAlchemy String length is on .type.length.
    assert col.type.length == 20
