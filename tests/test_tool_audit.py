"""Tests for the tool-invocation audit writer (Tranche 6 foundation)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest


@pytest.mark.asyncio
async def test_record_invocation_writes_row(db_session):
    from cyrenza.models import ToolInvocationAuditRow
    from cyrenza.tools.tool_audit import OUTCOME_OK, record_invocation

    class Ctx:
        tenant_id = "t-1"
        user_id = "u-1"
        conversation_id = "c-1"
        message_id = "m-1"
        agent_id = "hr-talent"

    await record_invocation(
        ctx=Ctx(), tool_name="vault_search",
        input_summary={"query": "seta"},
        duration_ms=42, outcome=OUTCOME_OK,
        db=db_session,
    )
    rows = (await db_session.execute(
        __import__("sqlalchemy").select(ToolInvocationAuditRow)
    )).scalars().all()
    assert len(rows) == 1
    assert rows[0].tool_name == "vault_search"
    assert rows[0].outcome == "ok"
    assert rows[0].duration_ms == 42
    assert rows[0].input_summary == {"query": "seta"}


@pytest.mark.asyncio
async def test_record_invocation_truncates_long_strings(db_session):
    from cyrenza.models import ToolInvocationAuditRow
    from cyrenza.tools.tool_audit import OUTCOME_OK, record_invocation

    class Ctx:
        tenant_id = "t-1"
        user_id = "u-1"
        conversation_id = None
        message_id = None
        agent_id = None

    long = "x" * 2000
    await record_invocation(
        ctx=Ctx(), tool_name="bad_tool_name_way_too_long_" + long,
        input_summary={"k": "v" * 2000},
        duration_ms=-10, outcome=OUTCOME_OK + "_extra_long_label",
        error="e" * 5000,
        db=db_session,
    )
    rows = (await db_session.execute(
        __import__("sqlalchemy").select(ToolInvocationAuditRow)
    )).scalars().all()
    assert len(rows) == 1
    r = rows[0]
    assert len(r.tool_name) <= 64
    assert len(r.outcome) <= 20
    assert r.duration_ms == 0  # negative clamped
    assert len(r.error) <= 2000
    # input_summary values capped at 500 chars each
    assert len(r.input_summary["k"]) <= 500


@pytest.mark.asyncio
async def test_sanitise_summary_handles_non_dict():
    from cyrenza.tools.tool_audit import _sanitise_input_summary
    out = _sanitise_input_summary("not a dict")
    assert "_summary_repr" in out


@pytest.mark.asyncio
async def test_sanitise_summary_trims_lists_and_nested_dicts():
    from cyrenza.tools.tool_audit import _sanitise_input_summary

    result = _sanitise_input_summary({
        "list_of_many": list(range(200)),
        "nested": {"a": 1, "b": "x" * 500, "c": "ok"},
        "big_value": "y" * 1000,
        "okay": 7,
    })
    # List truncated to 50.
    assert len(result["list_of_many"]) == 50
    # Nested strings capped.
    assert len(result["nested"]["b"]) <= 200
    # Top-level string trimmed to 500.
    assert len(result["big_value"]) == 500
    assert result["okay"] == 7


@pytest.mark.asyncio
async def test_sweep_drops_old_rows(db_session):
    from cyrenza.models import ToolInvocationAuditRow
    from cyrenza.tools.tool_audit import sweep_old_audit_rows

    old = ToolInvocationAuditRow(
        id="old-1", tenant_id="t-1", user_id="u-1",
        tool_name="vault_search", input_summary={},
        duration_ms=10, outcome="ok",
        created_at=datetime.now(timezone.utc) - timedelta(hours=100),
    )
    recent = ToolInvocationAuditRow(
        id="recent-1", tenant_id="t-1", user_id="u-1",
        tool_name="vault_search", input_summary={},
        duration_ms=10, outcome="ok",
    )
    db_session.add_all([old, recent])
    await db_session.commit()

    deleted = await sweep_old_audit_rows(db_session, max_age_hours=48)
    assert deleted >= 1
    remaining = (await db_session.execute(
        __import__("sqlalchemy").select(ToolInvocationAuditRow)
    )).scalars().all()
    ids = {r.id for r in remaining}
    assert "old-1" not in ids
    assert "recent-1" in ids


@pytest.mark.asyncio
async def test_record_invocation_resilient_to_missing_ctx_fields(db_session):
    """Context dict missing conversation_id / agent_id still works."""
    from cyrenza.models import ToolInvocationAuditRow
    from cyrenza.tools.tool_audit import OUTCOME_OK, record_invocation

    await record_invocation(
        ctx={"tenant_id": "t-1", "user_id": "u-1"},
        tool_name="vault_fetch_file",
        input_summary={"file_id": "abc"},
        duration_ms=5, outcome=OUTCOME_OK,
        db=db_session,
    )
    rows = (await db_session.execute(
        __import__("sqlalchemy").select(ToolInvocationAuditRow)
    )).scalars().all()
    assert len(rows) == 1
    assert rows[0].conversation_id is None
    assert rows[0].agent_id is None


@pytest.mark.asyncio
async def test_outcome_labels_match_canonical():
    """The canonical outcome labels are stable — tests + dashboards
    rely on them."""
    from cyrenza.tools.tool_audit import (
        OUTCOME_HARD_FAIL,
        OUTCOME_OK,
        OUTCOME_REDIRECTED,
        OUTCOME_SOFT_FAIL,
    )
    assert OUTCOME_OK == "ok"
    assert OUTCOME_SOFT_FAIL == "soft_fail"
    assert OUTCOME_HARD_FAIL == "hard_fail"
    assert OUTCOME_REDIRECTED == "redirected_to_batch"


@pytest.mark.asyncio
async def test_write_failure_does_not_raise(monkeypatch):
    """Audit must never cascade — a DB write explosion returns None
    rather than propagating."""
    from cyrenza.tools import tool_audit

    def _broken_factory():
        raise RuntimeError("DB is on fire")
    monkeypatch.setattr("cyrenza.db.get_session_factory", _broken_factory)

    # Without db kwarg + broken factory: must silently no-op.
    await tool_audit.record_invocation(
        ctx={"tenant_id": "t", "user_id": "u"},
        tool_name="x", input_summary={}, duration_ms=1, outcome="ok",
    )
