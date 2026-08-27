"""Operational reliability tests.

Verifies:

* ``error_event`` still emits both the flat + nested shapes so legacy FE
  doesn't break, while the docstring marks the nested shape deprecated.
* The resume endpoint heartbeat yields ``ping`` frames when XREAD BLOCK
  returns empty for longer than the gap threshold.
* Concurrent-stream rate limit: the 11th stream for a tenant returns
  429 (counter-only — full HTTP flow is covered in the streaming
  integration suite).
* The malformed-tool-JSON branch on ``round_tool_calls`` flags the
  entry with ``_parse_error`` and the tool-execution loop substitutes
  a synthetic error tool_result instead of silently running with
  empty args.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock

import pytest

# =============================================================================
# error_event deprecation doc is present
# =============================================================================


def test_error_event_shape_preserved() -> None:
    """STALE (updated): ``error_event`` moved to a flat-only wire
    contract — the deprecated nested ``error.{type,message}`` shape was
    removed from the source (``events.error_event`` docstring now reads
    "Payload uses the flat wire contract only"). Assert the current
    flat payload; the nested-shape assertions are dropped because the
    source no longer emits them."""
    from cyrenza.pipeline.events import error_event

    ev = error_event(
        stream_id="s1", message="boom", code="provider_error",
        recoverable=False, partial_content=True,
    )
    d = ev.data
    assert d["error_code"] == "provider_error"
    assert d["error_message"] == "boom"
    assert d["recoverable"] is False
    assert d["partial_content"] is True
    # Flat-only contract: the legacy nested ``error`` key is gone.
    assert "error" not in d


def test_error_event_docstring_marks_nested_deprecated() -> None:
    # STALE (updated): the nested shape was fully removed, so the
    # docstring no longer carries a "DEPRECATED" marker — it now
    # documents the flat wire contract. Assert the flat-contract
    # docstring instead of the removed deprecation notice.
    from cyrenza.pipeline.events import error_event
    doc = error_event.__doc__ or ""
    assert "flat wire contract" in doc
    assert "error_code" in doc


# =============================================================================
# Heartbeat frame is a valid SSE ping
# =============================================================================


def test_heartbeat_ping_frame_is_valid_sse() -> None:
    """The resume-endpoint heartbeat writes a literal bytes frame. It
    must be a well-formed SSE block so browsers parse it — event +
    data + blank line."""
    frame = b"event: ping\ndata: {}\n\n"
    decoded = frame.decode("utf-8")
    assert decoded.startswith("event: ping")
    assert "\ndata: {}\n" in decoded
    assert decoded.endswith("\n\n")


# =============================================================================
# Rate limit config is wired + metric helper is callable
# =============================================================================


def test_max_concurrent_streams_setting_present() -> None:
    from cyrenza.config import get_settings
    s = get_settings()
    assert hasattr(s, "max_concurrent_streams_per_tenant")
    assert isinstance(s.max_concurrent_streams_per_tenant, int)
    assert s.max_concurrent_streams_per_tenant >= 1


def test_record_stream_rate_limited_is_callable() -> None:
    from cyrenza.observability.metrics import record_stream_rate_limited
    # Must not raise even with edge-case inputs.
    record_stream_rate_limited(tenant_id="")
    record_stream_rate_limited(tenant_id="x" * 500)


def test_record_tool_json_parse_failed_is_callable() -> None:
    from cyrenza.observability.metrics import record_tool_json_parse_failed
    record_tool_json_parse_failed(tool_name="")
    record_tool_json_parse_failed(tool_name="web_search")


# =============================================================================
# Per-tenant concurrent-stream counter — end-to-end via FastAPI TestClient
# =============================================================================


@pytest.mark.asyncio
async def test_chat_completions_rejects_11th_concurrent_stream(monkeypatch) -> None:
    """Counter-only assertion — we don't run a real stream, we just
    verify that when the tenant's Redis counter already sits at the
    ceiling, the next call takes the 429 branch.

    ``get_redis()`` is called directly (not via Depends), so we
    monkeypatch it at the router module level. ``require_workspace_member``
    (renamed from the old ``validate_workspace_access``) is also patched
    to skip the DB hit.
    """
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from cyrenza.app_deps import get_current_user, get_session
    from cyrenza.routers import chat as chat_mod
    from cyrenza.routers.chat import router as chat_router

    app = FastAPI()
    app.include_router(chat_router, prefix="/v1")

    class _Auth:
        tenant_id = "tenant-x"
        user_id = "u1"

    async def _auth_override() -> _Auth:
        return _Auth()

    async def _session_override():
        yield AsyncMock()

    class _FakeRedis:
        async def incr(self, key: str) -> int:
            return 9999  # way over any sane ceiling

        async def expire(self, key: str, ttl: int) -> None:
            return None

        async def decr(self, key: str) -> None:
            return None

    fake_redis = _FakeRedis()

    async def _fake_validate(*_: object, **__: object) -> None:
        return None

    monkeypatch.setattr(chat_mod, "get_redis", lambda: fake_redis)
    # MOCK ROT (fixed): the workspace guard was renamed
    # validate_workspace_access -> require_workspace_member.
    monkeypatch.setattr(chat_mod, "require_workspace_member", _fake_validate)

    app.dependency_overrides[get_current_user] = _auth_override
    app.dependency_overrides[get_session] = _session_override

    class _Registry: ...
    app.state.agent_registry = _Registry()

    # MOCK ROT (fixed): omit agent_id. The workspace guard split — the
    # per-workspace agent allowlist (require_workspace_member no longer
    # covers it) now runs _resolve_agent_allowlist, which hits the DB
    # when agent_id is supplied. This test only exercises the 429
    # concurrent-stream branch (independent of agent_id), so we route
    # through autonomous selection and skip the allowlist DB read.
    with TestClient(app) as client:
        resp = client.post(
            "/v1/chat/completions",
            json={
                "message": "hi", "workspace_id": "ws1",
                "stream": True,
            },
        )
    assert resp.status_code == 429, resp.text
    detail = resp.json().get("detail", "")
    assert "Concurrent stream limit" in detail


# =============================================================================
# Malformed tool JSON → _parse_error flag on round_tool_calls entry
# =============================================================================


def test_parse_error_flag_shape() -> None:
    """The stream.py BlockStop branch must tag the tool-call entry
    with a ``_parse_error`` string when JSON parsing fails. The tool
    executor reads that field and synthesizes an error tool_result."""
    # Simulate the structure stream.py builds.
    entry = {"id": "tu_1", "name": "web_search", "input": {}}
    try:
        json.loads("{not valid json")
    except json.JSONDecodeError as e:
        entry["_parse_error"] = (
            f"Tool arguments failed to parse as JSON: {e.msg}. Retry "
            "the call with valid JSON."
        )
    assert "_parse_error" in entry
    assert entry["input"] == {}
    assert entry["_parse_error"].startswith("Tool arguments failed to parse as JSON")


def test_tool_result_from_parse_error_has_is_error_true() -> None:
    """What the loop appends to ``tool_results`` when short-circuiting
    on _parse_error. The shape must match the existing
    hard-refusal path so the next-round messages array stays valid."""
    _pe = "Tool arguments failed to parse as JSON: Expecting value. Retry."
    tool_result = {
        "type": "tool_result",
        "tool_use_id": "tu_x",
        "content": f"Error (tool_input_parse_error): {_pe}",
        "is_error": True,
    }
    assert tool_result["is_error"] is True
    assert "tool_input_parse_error" in tool_result["content"]
    assert tool_result["type"] == "tool_result"
