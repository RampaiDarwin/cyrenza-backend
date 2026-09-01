"""run_pipeline_sync returns the real public IDs assigned by the pipeline.

The synchronous chat path exposes conversation and message identity without
turning internal routing or usage telemetry into product fields.
"""
from __future__ import annotations

import pytest

from cyrenza.auth.middleware import AuthContext
from cyrenza.models import ChatRequest
from cyrenza.pipeline import stream as S  # noqa: N812 — conventional short alias in this test
from cyrenza.pipeline.events import (
    StopReason,
    content_block_delta,
    message_delta,
    message_start,
    message_stop,
    tool_result_event,
)


def _text_frame(text: str) -> bytes:
    return content_block_delta(
        "stream-1",
        0,
        "text_delta",
        text=text,
    ).to_sse()


@pytest.mark.asyncio
async def test_run_pipeline_sync_returns_real_ids(monkeypatch):
    """A new conversation: the pipeline creates conv-REAL, assigns msg-REAL, and
    routes to CRE underwriting. The request carries none of these, so the sync
    collector must surface the pipeline's ids, not the empty request echoes."""

    def _frames():
        yield message_start(
            "stream-1",
            "msg-REAL",
            "cre-underwriting",
            "gemini-2.0-flash",
            conversation_id="conv-REAL",
        ).to_sse()
        yield _text_frame("Hello ")
        yield _text_frame("world")
        yield message_delta("stream-1", StopReason.END_TURN, input_tokens=12, output_tokens=34).to_sse()
        yield message_stop("stream-1").to_sse()

    async def _fake_run_pipeline(request, auth, registry, db, redis):
        for f in _frames():
            yield f

    monkeypatch.setattr(S, "run_pipeline", _fake_run_pipeline)

    req = ChatRequest(workspace_id="ws-1", message="underwrite this acquisition")  # no conv/agent id
    auth = AuthContext(user_id="u-1", tenant_id="t-1")

    resp = await S.run_pipeline_sync(req, auth, registry=None, db=None, redis=None)

    assert resp.conversation_id == "conv-REAL"  # not "" (request had none)
    assert resp.message_id == "msg-REAL"  # not a random uuid
    assert resp.content == "Hello world"
    assert "agent_id" not in resp.model_dump()
    assert "usage" not in resp.model_dump()


@pytest.mark.asyncio
async def test_run_pipeline_sync_collects_the_same_public_result(monkeypatch):
    presentation = {
        "kind": "schedule",
        "title": "Lender comparison",
        "columns": [{"key": "lender", "label": "Lender"}],
        "rows": [{"values": {"lender": "Atlas Bank"}}],
        "reference": {
            "kind": "tabular",
            "id": "table-1",
            "title": "Lender comparison",
            "href": "/tabular/table-1",
        },
    }

    async def _fake_run_pipeline(request, auth, registry, db, redis):
        yield message_start(
            "stream-1",
            "message-1",
            "private-agent",
            "private-model",
            conversation_id="conversation-1",
        ).to_sse()
        yield tool_result_event(
            "stream-1",
            "private-tool-id",
            "private-tool-name",
            {},
            "private result",
            False,
            4.2,
            presentation=presentation,
        ).to_sse()
        yield message_stop("stream-1").to_sse()

    monkeypatch.setattr(S, "run_pipeline", _fake_run_pipeline)
    response = await S.run_pipeline_sync(
        ChatRequest(workspace_id="ws-1", message="Compare the proposals"),
        AuthContext(user_id="u-1", tenant_id="t-1"),
        registry=None,
        db=None,
        redis=None,
    )

    assert response.results[0].presentation is not None
    assert response.results[0].presentation.reference is not None
    assert response.results[0].presentation.reference.id == "table-1"
    serialized = response.model_dump_json()
    assert "private-tool" not in serialized
    assert "professional_work" not in serialized


@pytest.mark.asyncio
async def test_run_pipeline_sync_uuid_fallback_without_message_start(monkeypatch):
    """Defensive: a stream with no message_start still yields a non-empty
    message_id (a synthetic uuid) so callers never get an empty id."""

    async def _fake_run_pipeline(request, auth, registry, db, redis):
        yield _text_frame("hi")

    monkeypatch.setattr(S, "run_pipeline", _fake_run_pipeline)
    req = ChatRequest(workspace_id="ws-1", message="hi")
    auth = AuthContext(user_id="u-1", tenant_id="t-1")

    resp = await S.run_pipeline_sync(req, auth, registry=None, db=None, redis=None)

    assert resp.content == "hi"
    assert resp.message_id  # non-empty synthetic uuid
    assert resp.conversation_id == ""  # request had none and none was created


@pytest.mark.asyncio
async def test_run_pipeline_sync_surfaces_llm_error_not_silent_200(monkeypatch):
    """A fatal stream error with no content must surface on response.error — not
    a silent empty 200 (the failure mode the live walk exposed when the model
    was quota-exhausted)."""
    from cyrenza.pipeline.events import error_event, message_start

    def _frames():
        yield message_start(
            "s", "msg-1", "cre-credit-memo", "gemini-2.5-flash-lite",
            conversation_id="conv-1",
        ).to_sse()
        yield error_event(
            "s", "All LLM providers failed for model gemini-2.5-flash-lite",
            code="all_providers_failed",
        ).to_sse()

    async def _fake_run_pipeline(request, auth, registry, db, redis):
        for f in _frames():
            yield f

    monkeypatch.setattr(S, "run_pipeline", _fake_run_pipeline)
    req = ChatRequest(workspace_id="ws-1", message="produce a credit memo")
    auth = AuthContext(user_id="u-1", tenant_id="t-1")

    resp = await S.run_pipeline_sync(req, auth, registry=None, db=None, redis=None)

    assert resp.content == ""
    assert resp.error and "providers failed" in resp.error  # surfaced, not swallowed
    assert resp.conversation_id == "conv-1"  # ids still captured from message_start
