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
    content_block_delta,
    content_block_start,
    content_block_stop,
    error_event,
    message_delta,
    message_start,
    message_stop,
    ping,
    provider_switch,
    token_budget_warning,
    tool_result_event,
)
from cyrenza.pipeline.presentation import (
    project_assistant_results,
    public_assistant_result_id,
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


def test_persisted_tool_call_yields_only_a_finished_customer_result() -> None:
    projected = project_assistant_results([{
        "id": "tool-1",
        "name": "deal_workspace",
        "input": {"query": "private model input"},
        "result_content": '{"internal": "private"}',
        "result_is_error": False,
        "result_full_size_bytes": 1234,
        "execution_time_ms": 17.26,
        "display_label": "Finding Deals",
        "presentation": {
            "kind": "collection",
            "title": "Deals",
            "columns": [{"key": "deal", "label": "Deal"}],
            "rows": [{
                "href": "https://unsafe.example/deal",
                "values": {"deal": "Northbank", "raw": {"secret": True}},
            }],
            "html": "<script>alert(1)</script>",
        },
    }])

    assert projected == [{
        "result_id": public_assistant_result_id(
            {"id": "tool-1"}, {"kind": "collection", "title": "Deals"},
        ),
        "kind": "presentation",
        "presentation": {
            "kind": "collection",
            "title": "Deals",
            "columns": [{"key": "deal", "label": "Deal"}],
            "rows": [{"values": {"deal": "Northbank"}}],
        },
    }]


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

    def test_full_size_reported_for_large_output(self):
        """2026-05 wire change — `output` is NOT in the SSE payload.
        `full_size_bytes` is still emitted so the FE can label a
        "Show full (8 KB)" disclosure if it offers one. Power users
        fetch the actual content via the persisted tool-result endpoint."""
        big_output = "x" * 8000
        evt = tool_result_event(
            STREAM, "tu-2", "vault_search", {}, big_output,
            is_error=False, execution_time_ms=50.0,
        )
        assert evt.data["full_size_bytes"] == 8000
        assert "output" not in evt.data, (
            "raw output JSON must NOT be on the SSE wire (FE was "
            "rendering it as a debug dump). See "
            "GET /v1/conversations/{cid}/messages/{mid}/tool-results/{tu_id} "
            "for the persisted detail endpoint."
        )

    def test_only_bounded_explicit_presentation_reaches_the_wire(self):
        evt = tool_result_event(
            STREAM, "tu-3", "deal_state", {}, "private raw output",
            is_error=False, execution_time_ms=10,
            presentation={
                "kind": "collection",
                "title": "Deals",
                "columns": [{"key": "deal", "label": "Deal"}],
                "rows": [{
                    "href": "https://unsafe.example/deal",
                    "values": {"deal": "Northbank", "raw": {"secret": True}},
                }],
                "html": "<script>alert(1)</script>",
            },
        )

        assert evt.data["presentation"] == {
            "kind": "collection",
            "title": "Deals",
            "columns": [{"key": "deal", "label": "Deal"}],
            "rows": [{"values": {"deal": "Northbank"}}],
        }
        assert "output" not in evt.data

    def test_professional_result_is_identical_live_and_after_reload(self):
        presentation = {
            "kind": "analysis",
            "title": "Acquisition economics",
            "summary": "Base case using reviewed evidence.",
            "metrics": [{
                "key": "going_in_cap_rate",
                "label": "Going-in cap rate",
                "value": 0.082,
                "unit": "%",
                "value_kind": "calculation",
                "reference": {
                    "kind": "deal",
                    "id": "deal-1",
                    "title": "Northbank acquisition",
                    "href": "/deals/deal-1",
                    "private": {"must_not": "leak"},
                },
            }],
            "html": "<script>unsafe</script>",
        }
        live = tool_result_event(
            STREAM, "tu-analysis", "deal_workspace", {}, "private raw output",
            is_error=False, execution_time_ms=5, presentation=presentation,
        )
        reloaded = project_assistant_results([{
            "id": "tu-analysis",
            "name": "deal_workspace",
            "presentation": presentation,
        }])[0]

        assert live.data["presentation"] == reloaded["presentation"]
        assert live.data["presentation"] == {
            "kind": "analysis",
            "title": "Acquisition economics",
            "summary": "Base case using reviewed evidence.",
            "metrics": [{
                "key": "going_in_cap_rate",
                "label": "Going-in cap rate",
                "value": 0.082,
                "unit": "%",
                "value_kind": "calculation",
                "reference": {
                    "kind": "deal",
                    "id": "deal-1",
                    "title": "Northbank acquisition",
                    "href": "/deals/deal-1",
                },
            }],
        }

    def test_internal_professional_work_reference_is_rejected(self):
        presentation = {
            "kind": "resource",
            "title": "Acquisition screening",
            "summary": "Advance subject to property-tax verification.",
            "reference": {
                "kind": "professional_work",
                "id": "work-brief-1",
                "title": "Acquisition screening",
                "href": "/work/work-brief-1",
            },
        }
        live = tool_result_event(
            STREAM, "tu-brief", "professional_work", {}, "private raw output",
            is_error=False, execution_time_ms=5, presentation=presentation,
        )
        reloaded = project_assistant_results([{
            "id": "tu-brief",
            "name": "professional_work",
            "presentation": presentation,
        }])

        assert "presentation" not in live.data
        assert reloaded == []

    def test_tabular_schedule_is_identical_live_and_after_reload(self):
        presentation = {
            "kind": "schedule",
            "title": "Lender proposal comparison",
            "summary": "Source-connected CRE work",
            "columns": [
                {"key": "lender", "label": "Lender"},
                {"key": "rate", "label": "Rate", "private": "remove"},
            ],
            "rows": [{
                "id": "row-1",
                "values": {"lender": "Alpha Bank", "rate": 0.0525, "secret": "remove"},
            }],
            "reference": {
                "kind": "tabular",
                "id": "review-1",
                "title": "Lender proposal comparison",
                "href": "/home?tabular=review-1",
            },
            "presentation_id": "tabular:review-1:v4",
        }
        live = tool_result_event(
            STREAM, "tu-tabular", "deal_review", {}, "private grid output",
            is_error=False, execution_time_ms=5, presentation=presentation,
        )
        reloaded = project_assistant_results([{
            "id": "tu-tabular", "name": "deal_review", "presentation": presentation,
        }])[0]

        assert live.data["presentation"] == reloaded["presentation"]
        assert live.data["presentation"]["rows"][0]["values"] == {
            "lender": "Alpha Bank", "rate": 0.0525,
        }

    def test_input_not_in_payload(self):
        """Same wire change — `input` is also not on the SSE payload.
        The FE renders `display_label` instead, which already carries
        the human-readable form of the input args."""
        evt = tool_result_event(
            STREAM, "tu-4", "vault_evidence",
            {"action": "search", "query": "indemnity caps", "top_k": 8},
            "small output",
            is_error=False, execution_time_ms=1.0,
        )
        assert "input" not in evt.data
        assert evt.data["display_label"] == "Searching Vault for ‘indemnity caps’"

    def test_professional_production_exposes_only_bounded_artifact(self):
        evt = tool_result_event(
            STREAM, "tu-5", "professional_production", {}, "private output",
            is_error=False, execution_time_ms=10,
            output_data={
                "artifact_id": "artifact-1",
                "title": "Northbank screening note",
                "format": "docx",
                "filename": "northbank-screening-note.docx",
                "download_url": "/v1/artifacts/artifact-1/download",
                "size_bytes": 1024,
                "artifact_type": "cre_investment_memo",
                "material_state": "conversation_working_material",
                "secret_renderer_state": {"must_not": "leak"},
            },
        )
        assert evt.data["artifact"] == {
            "artifact_id": "artifact-1",
            "title": "Northbank screening note",
            "format": "docx",
            "filename": "northbank-screening-note.docx",
            "download_url": "/v1/artifacts/artifact-1/download",
            "size_bytes": 1024,
            "artifact_type": "cre_investment_memo",
            "actions": [],
        }
        assert "output" not in evt.data

    def test_professional_production_is_not_gated_by_internal_material_state(self):
        evt = tool_result_event(
            STREAM, "tu-6", "professional_production", {}, "private output",
            is_error=False, execution_time_ms=10,
            output_data={
                "artifact_id": "artifact-1",
                "title": "Northbank screening note",
                "format": "docx",
                "filename": "northbank-screening-note.docx",
                "download_url": "/v1/artifacts/artifact-1/download",
                "size_bytes": 1024,
            },
        )
        assert evt.data["artifact"]["artifact_id"] == "artifact-1"
        assert evt.data["artifact"]["actions"] == []
        assert "material_state" not in evt.data["artifact"]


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

    def test_flat_wire_contract_only(self):
        """Phase A (2026-05-15) deleted the deprecated nested
        ``error.{type, message}`` shape. The payload must carry only the
        flat ``error_code`` / ``error_message`` fields."""
        evt = error_event(STREAM, "timeout", code="timeout_error")
        assert "error" not in evt.data, (
            "Deprecated nested error shape resurfaced. Phase A removed it."
        )
        assert evt.data["error_code"] == "timeout_error"
        assert evt.data["error_message"] == "timeout"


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
        data_line = [line for line in text.split("\n") if line.startswith("data: ")][0]
        payload = json.loads(data_line.removeprefix("data: "))
        assert "stream_id" in payload
        assert payload["stream_id"] == STREAM

    def test_event_id_is_uuid(self):
        evt = ping(STREAM)
        uuid.UUID(evt.event_id)  # raises ValueError if not valid UUID


class TestChoiceEvent:
    """2026-05-11 — structured-decision affordance. Replaces the
    prose-decision anti-pattern; the FE renders a button picker
    instead of asking the user to type a free-text answer the
    model has to interpret.
    """

    def test_choice_event_basic_shape(self):
        from cyrenza.pipeline.events import choice_event

        evt = choice_event(
            STREAM,
            choice_id="aurora.cap_position",
            prompt_text="Draft this as seller-protective or balanced market form?",
            options=[
                {"id": "seller_protective", "label": "Seller-protective"},
                {"id": "balanced", "label": "Balanced market"},
            ],
        )
        assert evt.event_type == EventType.CHOICE
        assert evt.stream_id == STREAM
        assert evt.data["choice_id"] == "aurora.cap_position"
        assert evt.data["prompt_text"].startswith("Draft this")
        assert len(evt.data["options"]) == 2
        assert evt.data["default_option_id"] is None
        assert evt.data["allow_freeform"] is False
        assert evt.data["timeout_seconds"] is None

    def test_choice_event_with_default_and_timeout(self):
        from cyrenza.pipeline.events import choice_event

        evt = choice_event(
            STREAM,
            choice_id="aurora.confidentiality_cap",
            prompt_text="Confidentiality inside the cap, or super-cap fallback?",
            options=[
                {"id": "inside_cap", "label": "Inside general cap",
                 "description": "Seller-protective opening"},
                {"id": "super_cap", "label": "2x super-cap fallback",
                 "description": "More customer-acceptable"},
            ],
            default_option_id="inside_cap",
            timeout_seconds=120,
        )
        assert evt.data["default_option_id"] == "inside_cap"
        assert evt.data["timeout_seconds"] == 120
        assert evt.data["options"][0]["description"].startswith("Seller-protective")

    def test_choice_event_sse_round_trip(self):
        """SSE serialisation includes the choice payload intact."""
        from cyrenza.pipeline.events import choice_event

        evt = choice_event(
            STREAM,
            choice_id="export_format",
            prompt_text="Export as DOCX or PDF?",
            options=[
                {"id": "docx", "label": "DOCX"},
                {"id": "pdf", "label": "PDF"},
            ],
        )
        text = evt.to_sse().decode()
        assert text.startswith("event: choice\n")
        data_line = [line for line in text.split("\n") if line.startswith("data: ")][0]
        payload = json.loads(data_line.removeprefix("data: "))
        assert payload["choice_id"] == "export_format"
        assert len(payload["options"]) == 2

    def test_choice_event_preserves_user_action_contract(self):
        from cyrenza.pipeline.events import choice_event

        evt = choice_event(
            stream_id=STREAM,
            choice_id="action-1",
            prompt_text="Attach the current rent roll.",
            options=[{"id": "evidence_attached", "label": "Evidence attached"}],
            action_kind="upload",
            reason="missing_evidence",
            required_document_kinds=["rent_roll"],
            accepted_extensions=["xlsx", "csv"],
            multiple=False,
            target={"object_type": "deal", "object_id": "deal-1"},
        )
        assert evt.data["action_kind"] == "upload"
        assert evt.data["reason"] == "missing_evidence"
        assert evt.data["required_document_kinds"] == ["rent_roll"]
        assert evt.data["accepted_extensions"] == ["xlsx", "csv"]
        assert evt.data["multiple"] is False
        assert evt.data["target"]["object_id"] == "deal-1"
