"""
SSE event factory tests — verify all 9+ event types produce correct structure and SSE format.
"""

from __future__ import annotations

import json
import uuid

import pytest

from cyrenza.pipeline.events import (
    ContentBlockType,
    EventType,
    StopReason,
    StreamEvent,
    artifact_block_start,
    artifact_block_stop,
    content_block_delta,
    content_block_start,
    content_block_stop,
    error_event,
    message_delta,
    message_start,
    message_stop,
    ping,
    provider_switch,
    safety_warning,
    token_budget_warning,
    tool_result_event,
)

STREAM = "test-stream-001"


class TestMessageStart:
    def test_produces_correct_event_type(self):
        evt = message_start(STREAM, "msg-1", "cy-analyst", "claude-sonnet-4.6")
        assert evt.event_type == EventType.MESSAGE_START

    def test_data_fields(self):
        evt = message_start(
            STREAM, "msg-1", "cy-analyst", "claude-sonnet-4.6",
            conversation_id="conv-1", thinking_enabled=True,
        )
        msg = evt.data["message"]
        assert msg["id"] == "msg-1"
        assert msg["agent_id"] == "cy-analyst"
        assert msg["model"] == "claude-sonnet-4.6"
        assert msg["conversation_id"] == "conv-1"
        assert msg["thinking_enabled"] is True
        assert msg["role"] == "assistant"
        assert msg["content"] == []


class TestContentBlockStart:
    @pytest.mark.parametrize("block_type", [
        ContentBlockType.TEXT,
        ContentBlockType.THINKING,
        ContentBlockType.TOOL_USE,
    ])
    def test_block_types(self, block_type):
        evt = content_block_start(STREAM, index=0, block_type=block_type)
        assert evt.event_type == EventType.CONTENT_BLOCK_START
        assert evt.data["content_block"]["type"] == block_type.value
        assert evt.data["index"] == 0

    def test_extra_kwargs_forwarded(self):
        evt = content_block_start(
            STREAM, index=1, block_type=ContentBlockType.TOOL_USE,
            id="tool-1", name="web_search",
        )
        block = evt.data["content_block"]
        assert block["id"] == "tool-1"
        assert block["name"] == "web_search"


class TestContentBlockDelta:
    def test_text_delta(self):
        evt = content_block_delta(STREAM, index=0, delta_type="text_delta", text="hello")
        assert evt.event_type == EventType.CONTENT_BLOCK_DELTA
        assert evt.data["delta"]["type"] == "text_delta"
        assert evt.data["delta"]["text"] == "hello"

    def test_thinking_delta(self):
        evt = content_block_delta(STREAM, index=1, delta_type="thinking_delta", thinking="plan")
        assert evt.data["delta"]["type"] == "thinking_delta"
        assert evt.data["delta"]["thinking"] == "plan"


class TestContentBlockStop:
    def test_with_metadata(self):
        meta = {"duration_ms": 150, "success": True}
        evt = content_block_stop(STREAM, index=0, metadata=meta)
        assert evt.event_type == EventType.CONTENT_BLOCK_STOP
        assert evt.data["metadata"]["duration_ms"] == 150
        assert evt.data["metadata"]["success"] is True

    def test_without_metadata(self):
        evt = content_block_stop(STREAM, index=0)
        assert evt.data["metadata"] == {}


class TestMessageDelta:
    def test_stop_reason_and_usage(self):
        evt = message_delta(STREAM, StopReason.END_TURN, input_tokens=500, output_tokens=200)
        assert evt.event_type == EventType.MESSAGE_DELTA
        assert evt.data["delta"]["stop_reason"] == "end_turn"
        assert evt.data["usage"]["input_tokens"] == 500
        assert evt.data["usage"]["output_tokens"] == 200


class TestMessageStop:
    def test_event_type(self):
        evt = message_stop(STREAM)
        assert evt.event_type == EventType.MESSAGE_STOP
        assert evt.data == {}


class TestToolResultEvent:
    def test_includes_full_size_bytes(self):
        output = "result data"
        evt = tool_result_event(
            STREAM, "tu-1", "web_search", {"query": "test"},
            output, is_error=False, execution_time_ms=123.456,
        )
        assert evt.data["full_size_bytes"] == len(output)
        assert evt.data["tool_name"] == "web_search"
        assert evt.data["execution_time_ms"] == 123.5
        assert evt.data["is_error"] is False

    def test_truncates_large_output(self):
        big_output = "x" * 8000
        evt = tool_result_event(
            STREAM, "tu-2", "rag_query", {}, big_output,
            is_error=False, execution_time_ms=50.0,
        )
        assert evt.data["full_size_bytes"] == 8000
        assert len(evt.data["output"]) < 8000
        assert evt.data["output"].endswith("... [truncated]")

    def test_small_output_not_truncated(self):
        small = "short result"
        evt = tool_result_event(
            STREAM, "tu-3", "calculator", {}, small,
            is_error=False, execution_time_ms=1.0,
        )
        assert evt.data["output"] == small


class TestTokenBudgetWarning:
    def test_fields(self):
        evt = token_budget_warning(STREAM, used_tokens=95000, budget=100000, usage_pct=0.95123)
        assert evt.event_type == EventType.TOKEN_BUDGET_WARNING
        assert evt.data["used_tokens"] == 95000
        assert evt.data["budget"] == 100000
        assert evt.data["usage_pct"] == 0.95


class TestProviderSwitch:
    def test_fields(self):
        evt = provider_switch(
            STREAM, from_provider="anthropic", to_provider="openai",
            to_model="gpt-5.4", reason="rate_limit",
        )
        assert evt.event_type == EventType.PROVIDER_SWITCH
        assert evt.data["from_provider"] == "anthropic"
        assert evt.data["to_provider"] == "openai"
        assert evt.data["to_model"] == "gpt-5.4"
        assert evt.data["reason"] == "rate_limit"


class TestErrorEvent:
    def test_fields(self):
        evt = error_event(STREAM, "something broke", code="provider_error", recoverable=False)
        assert evt.event_type == EventType.ERROR
        assert evt.data["error_code"] == "provider_error"
        assert evt.data["error_message"] == "something broke"
        assert evt.data["recoverable"] is False

    def test_legacy_nested_format(self):
        evt = error_event(STREAM, "timeout", code="timeout_error")
        assert evt.data["error"]["type"] == "timeout_error"
        assert evt.data["error"]["message"] == "timeout"


class TestSSEFormat:
    def test_to_sse_bytes_format(self):
        evt = message_stop(STREAM)
        raw = evt.to_sse()
        assert isinstance(raw, bytes)
        text = raw.decode()
        assert text.startswith("event: message_stop\n")
        assert "\nid: " in text
        assert "\ndata: " in text
        assert text.endswith("\n\n")

    def test_to_sse_data_is_valid_json(self):
        evt = message_start(STREAM, "msg-1", "cy-analyst", "claude-sonnet-4.6")
        text = evt.to_sse().decode()
        data_line = [l for l in text.split("\n") if l.startswith("data: ")][0]
        payload = json.loads(data_line.removeprefix("data: "))
        assert "stream_id" in payload
        assert payload["stream_id"] == STREAM

    def test_event_id_is_uuid(self):
        evt = ping(STREAM)
        uuid.UUID(evt.event_id)  # raises ValueError if not valid UUID


class TestArtifactEvents:
    def test_artifact_block_start_includes_artifact_id(self):
        evt = artifact_block_start(STREAM, 3, title="Report", format="docx", artifact_id="art-001")
        assert evt.event_type == EventType.CONTENT_BLOCK_START
        block = evt.data["content_block"]
        assert block["type"] == "artifact"
        assert block["artifact_id"] == "art-001"
        assert block["title"] == "Report"
        assert block["format"] == "docx"

    def test_artifact_block_start_default_empty_artifact_id(self):
        evt = artifact_block_start(STREAM, 3, title="Report", format="docx")
        assert evt.data["content_block"]["artifact_id"] == ""

    def test_artifact_block_stop_has_full_metadata(self):
        evt = artifact_block_stop(
            STREAM, 3, artifact_id="art-001", title="Report",
            format="docx", size_bytes=5000,
            download_url="/v1/artifacts/art-001/download", filename="report.docx",
        )
        assert evt.event_type == EventType.CONTENT_BLOCK_STOP
        meta = evt.data["metadata"]
        assert meta["type"] == "artifact"
        assert meta["artifact_id"] == "art-001"
        assert meta["download_url"] == "/v1/artifacts/art-001/download"
        assert meta["size_bytes"] == 5000
        assert meta["filename"] == "report.docx"

    def test_artifact_start_stop_same_index(self):
        start = artifact_block_start(STREAM, 5, title="CMA", format="pdf", artifact_id="art-002")
        stop = artifact_block_stop(
            STREAM, 5, artifact_id="art-002", title="CMA",
            format="pdf", size_bytes=12000,
            download_url="/v1/artifacts/art-002/download", filename="cma.pdf",
        )
        assert start.data["index"] == stop.data["index"] == 5
        assert start.data["content_block"]["artifact_id"] == stop.data["metadata"]["artifact_id"]
