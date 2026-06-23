"""run_pipeline_sync must return the REAL ids the streaming pipeline assigns
(remediation Phase 1.3), not a request-echo + a random uuid.

The non-streaming chat endpoint, workflow runs, scheduled runs, and the MCP
server all go through ``run_pipeline_sync``. Pre-fix it returned
``request.conversation_id or ""`` (empty for a brand-new conversation the
pipeline just created) + ``uuid4()`` as the message id + ``request.agent_id or
""`` (dropping the auto-routed agent) — so every caller got back ids that
referenced nothing. These tests lock the fix: ids come from ``message_start``.
"""
from __future__ import annotations

import json

import pytest

from cyrenza.auth.middleware import AuthContext
from cyrenza.models import ChatRequest
from cyrenza.pipeline import stream as S  # noqa: N812 — conventional short alias in this test
from cyrenza.pipeline.events import StopReason, message_delta, message_start, message_stop


def _text_frame(text: str) -> bytes:
    return (
        b"event: content_block_delta\ndata: "
        + json.dumps({"stream_id": "stream-1", "delta": {"type": "text_delta", "text": text}}).encode()
        + b"\n\n"
    )


@pytest.mark.asyncio
async def test_run_pipeline_sync_returns_real_ids(monkeypatch):
    """A new conversation: the pipeline creates conv-REAL, assigns msg-REAL, and
    routes to finance-credit. The request carries none of these — the sync
    collector must surface the pipeline's ids, not the empty request echoes."""

    def _frames():
        yield message_start(
            "stream-1",
            "msg-REAL",
            "finance-credit",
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

    req = ChatRequest(workspace_id="ws-1", message="produce a credit memo")  # no conv/agent id
    auth = AuthContext(user_id="u-1", tenant_id="t-1")

    resp = await S.run_pipeline_sync(req, auth, registry=None, db=None, redis=None)

    assert resp.conversation_id == "conv-REAL"  # not "" (request had none)
    assert resp.message_id == "msg-REAL"  # not a random uuid
    assert resp.agent_id == "finance-credit"  # the auto-routed agent, not ""
    assert resp.content == "Hello world"
    assert resp.usage.input_tokens == 12
    assert resp.usage.output_tokens == 34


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
            "s", "msg-1", "finance-credit-memo", "gemini-2.5-flash-lite",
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
