"""Chaos test: transient DB disconnect on commit."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import OperationalError

import cyrenza.models  # noqa: F401

from .faults import db_disconnect_on_write


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_db_disconnect_raises_operational_error(db_session):
    """First commit attempt must raise OperationalError; follow-up
    commits return to normal so the caller can retry."""
    async with db_disconnect_on_write(db_session) as state:
        with pytest.raises(OperationalError):
            await db_session.commit()
        assert state["flag"] is True

        # Subsequent commits work again (patch is single-shot).
        await db_session.rollback()
        await db_session.commit()


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_tool_audit_is_resilient_to_db_disconnect(db_session):
    """The tool-audit writer is fire-and-forget: a DB hiccup during
    its commit must NOT propagate into the caller. Regression guard
    for the audit module's exception-swallowing contract."""
    from cyrenza.tools.tool_audit import record_invocation

    class _Ctx:
        tenant_id = "chaos-tenant"
        user_id = "chaos-user"

    async with db_disconnect_on_write(db_session):
        # Must not raise — audit failures are swallowed by design.
        await record_invocation(
            ctx=_Ctx(),
            tool_name="vault_search",
            input_summary={"query": "anything"},
            duration_ms=5,
            outcome="ok",
            db=db_session,
        )
