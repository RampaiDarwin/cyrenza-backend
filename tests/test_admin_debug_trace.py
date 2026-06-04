"""Admin debug-trace endpoint — Phase A2.

Covers the three lookup paths that stitch the per-turn timeline from the
audit tables the pipeline already writes:

  * ``GET /admin/debug/trace/{stream_id}``       — primary, always set
  * ``GET /admin/debug/trace/by-request/{id}``   — ASGI request_id
  * ``GET /admin/debug/trace/by-message/{id}``   — message_id from user complaint

The endpoint functions are tested directly (no HTTP client) so the test
suite remains fast and doesn't need live auth — the same pattern
``tests/test_phase4_tenant_flags.py`` uses.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from cyrenza import models as _models  # noqa: F401 — register tables


@pytest_asyncio.fixture
async def trace_fixture(db_session):
    """Seed a full realistic trace: tenant + routing + messages +
    tool invocations + artifact + usage events. Returns a dict of the
    seeded ids so each test can assert against them."""
    from cyrenza.models import (
        ArtifactRow,
        ConversationRow,
        MessageRow,
        RoutingDecisionRow,
        TenantRow,
        ToolInvocationAuditRow,
        UsageEventRow,
        UserRow,
        WorkspaceRow,
    )

    tenant_id = "t-trace"
    user_id = "u-trace"
    workspace_id = "w-trace"
    conversation_id = "c-trace"
    stream_id = "stream-abcdef"
    request_id = "req-abcdef"
    user_message_id = "m-user-trace"
    asst_message_id = "m-asst-trace"
    artifact_id = "a-trace"

    t0 = datetime.now(timezone.utc) - timedelta(minutes=2)

    db_session.add(TenantRow(
        id=tenant_id, name="Trace Test Tenant", slug="trace-test",
        plan="test",
    ))
    db_session.add(UserRow(
        id=user_id, tenant_id=tenant_id, email="trace@example.com",
        role="admin",
    ))
    db_session.add(WorkspaceRow(
        id=workspace_id, tenant_id=tenant_id, name="ws-trace",
        slug="ws-trace", owner_id=user_id,
    ))
    db_session.add(ConversationRow(
        id=conversation_id, tenant_id=tenant_id,
        workspace_id=workspace_id, user_id=user_id,
        title="Trace test",
        agent_id="cy-legal-contract-review",
    ))
    await db_session.flush()

    # User message comes in slightly before the routing decision.
    db_session.add(MessageRow(
        id=user_message_id, tenant_id=tenant_id,
        conversation_id=conversation_id, role="user",
        content="Review this NDA", sequence=1,
        created_at=t0 - timedelta(seconds=2),
    ))
    # Routing decision — the anchor for the trace.
    db_session.add(RoutingDecisionRow(
        id="r-trace", tenant_id=tenant_id, stream_id=stream_id,
        request_id=request_id, user_id=user_id,
        workspace_id=workspace_id, conversation_id=conversation_id,
        message_hash="abc123" * 10, message_preview="Review this NDA",
        message_length=16,
        selected_agent_id="cy-legal-contract-review",
        routing_source="rag_similarity", routing_confidence=0.87,
        routing_latency_ms=14.5, confidence_tier="high",
        candidates=[{"agent_id": "cy-legal-contract-review", "score": 0.87}],
        phase_latencies_ms={"total_ms": 14.5},
        thresholds_snapshot={"high": 0.65},
        created_at=t0,
    ))
    # Assistant message after routing.
    db_session.add(MessageRow(
        id=asst_message_id, tenant_id=tenant_id,
        conversation_id=conversation_id, role="assistant",
        content="I reviewed the NDA across the 9 standard dimensions...",
        agent_id="cy-legal-contract-review",
        model="claude-opus-4-6", sequence=2,
        stop_reason="end_turn", token_count=1234, thinking_tokens=456,
        tool_calls=[{"tool_name": "vault_search"}],
        tool_results=[{"tool_name": "vault_search", "success": True}],
        created_at=t0 + timedelta(seconds=20),
    ))
    # One tool invocation tied to the assistant message.
    db_session.add(ToolInvocationAuditRow(
        id="ti-trace", tenant_id=tenant_id, user_id=user_id,
        conversation_id=conversation_id, message_id=asst_message_id,
        agent_id="cy-legal-contract-review", tool_name="vault_search",
        input_summary={"query": "NDA", "hits": 3},
        duration_ms=850, outcome="ok",
        created_at=t0 + timedelta(seconds=10),
    ))
    # Artifact generated.
    db_session.add(ArtifactRow(
        id=artifact_id, tenant_id=tenant_id,
        conversation_id=conversation_id, message_id=asst_message_id,
        title="NDA Risk Review", format="docx",
        storage_path="/fake/path", size_bytes=45678,
        artifact_type="contract_review", audience="client",
        synthesis_model="claude-opus-4-6",
        synthesis_input_tokens=8000, synthesis_output_tokens=4000,
        quality_score=0.82,
        review_status="passed", review_retry_count=0,
        review_issues=[],
        reviewed_at=t0 + timedelta(seconds=35),
        reviewed_by="system-reviewer",
        created_at=t0 + timedelta(seconds=30),
    ))
    # Two usage events in the same conversation (synthesis + review LLM calls).
    db_session.add(UsageEventRow(
        id="u-trace-1", tenant_id=tenant_id, workspace_id=workspace_id,
        event_type="llm_call", agent_id="cy-legal-contract-review",
        conversation_id=conversation_id, user_id=user_id,
        input_tokens=8000, output_tokens=4000, total_tokens=12000,
        model_id="claude-opus-4-6", cost_usd=0.18,
        created_at=t0 + timedelta(seconds=25),
    ))
    db_session.add(UsageEventRow(
        id="u-trace-2", tenant_id=tenant_id, workspace_id=workspace_id,
        event_type="llm_call", agent_id="cy-legal-contract-review",
        conversation_id=conversation_id, user_id=user_id,
        input_tokens=2000, output_tokens=500, total_tokens=2500,
        model_id="claude-opus-4-6", cost_usd=0.04,
        created_at=t0 + timedelta(seconds=33),
    ))
    await db_session.commit()

    return {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "conversation_id": conversation_id,
        "stream_id": stream_id,
        "request_id": request_id,
        "user_message_id": user_message_id,
        "asst_message_id": asst_message_id,
        "artifact_id": artifact_id,
    }


@pytest.mark.asyncio
async def test_trace_by_stream_id_returns_full_timeline(trace_fixture, db_session):
    from cyrenza.app_deps import AuthContext
    from cyrenza.routers.admin import admin_debug_trace_by_stream

    auth = AuthContext(
        user_id=trace_fixture["user_id"],
        tenant_id=trace_fixture["tenant_id"],
        role="admin",
    )
    result = await admin_debug_trace_by_stream(
        stream_id=trace_fixture["stream_id"],
        auth=auth, session=db_session,
    )

    assert result["stream_id"] == trace_fixture["stream_id"]
    assert result["tenant_id"] == trace_fixture["tenant_id"]
    assert result["conversation_id"] == trace_fixture["conversation_id"]

    # Routing summary
    assert result["routing"]["selected_agent_id"] == "cy-legal-contract-review"
    assert result["routing"]["routing_source"] == "rag_similarity"
    assert result["routing"]["confidence_tier"] == "high"

    # Messages: both user + assistant attributed to this turn
    message_ids = {m["message_id"] for m in result["messages"]}
    assert trace_fixture["user_message_id"] in message_ids
    assert trace_fixture["asst_message_id"] in message_ids

    # Tool invocations
    assert len(result["tool_invocations"]) == 1
    assert result["tool_invocations"][0]["tool_name"] == "vault_search"
    assert result["tool_invocations"][0]["outcome"] == "ok"

    # Artifact with review verdict
    assert len(result["artifacts"]) == 1
    art = result["artifacts"][0]
    assert art["artifact_id"] == trace_fixture["artifact_id"]
    assert art["review_status"] == "passed"
    assert art["quality_score"] == 0.82

    # Usage events + cost rollup
    assert len(result["usage_events"]) == 2
    assert result["cost_summary"]["total_tokens"] == 14500
    assert result["cost_summary"]["total_cost_usd"] == pytest.approx(0.22, abs=1e-6)
    assert result["cost_summary"]["llm_call_count"] == 2
    assert result["cost_summary"]["models_used"] == ["claude-opus-4-6"]


@pytest.mark.asyncio
async def test_trace_by_request_id_resolves_same_timeline(trace_fixture, db_session):
    from cyrenza.app_deps import AuthContext
    from cyrenza.routers.admin import (
        admin_debug_trace_by_request,
        admin_debug_trace_by_stream,
    )

    auth = AuthContext(
        user_id=trace_fixture["user_id"],
        tenant_id=trace_fixture["tenant_id"],
        role="admin",
    )
    by_stream = await admin_debug_trace_by_stream(
        stream_id=trace_fixture["stream_id"],
        auth=auth, session=db_session,
    )
    by_request = await admin_debug_trace_by_request(
        request_id=trace_fixture["request_id"],
        auth=auth, session=db_session,
    )
    # Both lookups must produce the same routing_audit_id.
    assert by_stream["routing"]["routing_audit_id"] == by_request["routing"]["routing_audit_id"]
    assert by_stream["conversation_id"] == by_request["conversation_id"]


@pytest.mark.asyncio
async def test_trace_by_message_id_resolves_same_timeline(trace_fixture, db_session):
    from cyrenza.app_deps import AuthContext
    from cyrenza.routers.admin import (
        admin_debug_trace_by_message,
        admin_debug_trace_by_stream,
    )

    auth = AuthContext(
        user_id=trace_fixture["user_id"],
        tenant_id=trace_fixture["tenant_id"],
        role="admin",
    )
    by_stream = await admin_debug_trace_by_stream(
        stream_id=trace_fixture["stream_id"],
        auth=auth, session=db_session,
    )
    by_message = await admin_debug_trace_by_message(
        message_id=trace_fixture["asst_message_id"],
        auth=auth, session=db_session,
    )
    assert by_stream["routing"]["routing_audit_id"] == by_message["routing"]["routing_audit_id"]


@pytest.mark.asyncio
async def test_trace_non_admin_forbidden(trace_fixture, db_session):
    from fastapi import HTTPException

    from cyrenza.app_deps import AuthContext
    from cyrenza.routers.admin import admin_debug_trace_by_stream

    auth = AuthContext(
        user_id=trace_fixture["user_id"],
        tenant_id=trace_fixture["tenant_id"],
        role="member",
    )
    with pytest.raises(HTTPException) as exc:
        await admin_debug_trace_by_stream(
            stream_id=trace_fixture["stream_id"],
            auth=auth, session=db_session,
        )
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_trace_404_on_unknown_stream_id(trace_fixture, db_session):
    from fastapi import HTTPException

    from cyrenza.app_deps import AuthContext
    from cyrenza.routers.admin import admin_debug_trace_by_stream

    auth = AuthContext(
        user_id=trace_fixture["user_id"],
        tenant_id=trace_fixture["tenant_id"],
        role="admin",
    )
    with pytest.raises(HTTPException) as exc:
        await admin_debug_trace_by_stream(
            stream_id="does-not-exist",
            auth=auth, session=db_session,
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_trace_is_tenant_scoped(trace_fixture, db_session):
    """An admin from a different tenant cannot read this tenant's trace."""
    from fastapi import HTTPException

    from cyrenza.app_deps import AuthContext
    from cyrenza.routers.admin import admin_debug_trace_by_stream

    auth = AuthContext(
        user_id="other-user", tenant_id="other-tenant", role="admin",
    )
    with pytest.raises(HTTPException) as exc:
        await admin_debug_trace_by_stream(
            stream_id=trace_fixture["stream_id"],
            auth=auth, session=db_session,
        )
    # 404 rather than 403 — we don't leak existence across tenants.
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_trace_by_message_404_when_message_missing(db_session):
    from fastapi import HTTPException

    from cyrenza.app_deps import AuthContext
    from cyrenza.routers.admin import admin_debug_trace_by_message

    auth = AuthContext(user_id="u1", tenant_id="t1", role="admin")
    with pytest.raises(HTTPException) as exc:
        await admin_debug_trace_by_message(
            message_id="missing", auth=auth, session=db_session,
        )
    assert exc.value.status_code == 404
