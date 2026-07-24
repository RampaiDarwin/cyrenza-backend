"""Static checks for the squashed CRE Alembic baseline."""

from __future__ import annotations


def test_cre_baseline_revision_identifiers():
    """Load the baseline via importlib; alembic/versions is not a package."""
    import importlib.util
    from pathlib import Path

    spec_path = Path("alembic/versions/001_cre_baseline.py").resolve()
    spec = importlib.util.spec_from_file_location("_001_cre_baseline", spec_path)
    m = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(m)
    assert m.revision == "001"
    assert m.down_revision is None


def test_cre_baseline_uses_clean_model_metadata():
    """The reset baseline intentionally builds an empty DB from metadata."""
    from pathlib import Path

    src = Path("alembic/versions/001_cre_baseline.py").read_text()
    assert "Base.metadata.create_all" in src
    assert "Base.metadata.drop_all" in src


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


def test_audit_outcome_column_string_short():
    """``outcome`` is a small enum-shaped string."""
    from cyrenza.models import ToolInvocationAuditRow

    col = ToolInvocationAuditRow.__table__.columns["outcome"]
    assert col.type.length == 20
