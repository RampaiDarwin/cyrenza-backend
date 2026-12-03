"""The browser receives product events, never private agent execution state."""

from __future__ import annotations

import json
import uuid

import pytest

from cyrenza.pipeline.events import (
    ContentBlockType,
    StopReason,
    chat_review_verdict,
    content_block_delta,
    content_block_start,
    content_block_stop,
    message_delta,
    message_start,
    message_stop,
    provider_switch,
    token_budget_warning,
    tool_executing_event,
    tool_progress_event,
    tool_result_event,
)
from cyrenza.pipeline.presentation import normalize_assistant_document, project_assistant_results
from cyrenza.pipeline.public_stream import PUBLIC_EVENT_TYPES, project_public_stream


def _decode(frame: bytes) -> tuple[str, dict]:
    lines = frame.decode().strip().splitlines()
    event_type = next(line[7:] for line in lines if line.startswith("event: "))
    payload = json.loads(next(line[6:] for line in lines if line.startswith("data: ")))
    return event_type, payload


async def _source(frames: list[bytes]):
    for frame in frames:
        yield frame


async def _project(frames: list[bytes]) -> list[tuple[str, dict]]:
    return [_decode(frame) async for frame in project_public_stream(_source(frames))]


@pytest.mark.asyncio
@pytest.mark.parametrize('legacy_error', [
    {'stack': 'PRIVATE STACK', 'output': 'PRIVATE TOOL OUTPUT'}, ['PRIVATE LOG'], 500,
])
async def test_invalid_error_records_never_become_public_prose_on_live_or_reload(legacy_error):
    from types import SimpleNamespace

    from cyrenza.pipeline.presentation import project_assistant_row_metadata

    restored = project_assistant_row_metadata(SimpleNamespace(metadata_={'error': legacy_error}, stop_reason='error'))
    assert restored['error'] == 'This response could not be completed.'
    assert 'PRIVATE' not in json.dumps(restored)
    frame = ('event: stream_error\nid: error-1\ndata: ' + json.dumps({
        'stream_id': 'error-stream', 'error_message': legacy_error, 'recoverable': False,
    }) + '\n\n').encode()
    live, = await _project([frame])
    assert live[1]['error_message'] == 'The response was interrupted.'
    assert 'PRIVATE' not in json.dumps(live)


@pytest.mark.asyncio
async def test_public_stream_contains_only_product_events() -> None:
    stream_id = "stream-1"
    frames = [
        message_start(
            stream_id,
            "message-1",
            "private-agent-id",
            "private-model-id",
            conversation_id="conversation-1",
            thinking_enabled=True,
            agent_name="Private specialist",
        ).to_sse(),
        content_block_start(
            stream_id,
            0,
            ContentBlockType.THINKING,
        ).to_sse(),
        content_block_delta(
            stream_id,
            0,
            "thinking_delta",
            thinking="private chain of thought",
        ).to_sse(),
        content_block_stop(stream_id, 0).to_sse(),
        content_block_start(
            stream_id,
            1,
            ContentBlockType.TOOL_USE,
            id="tool-1",
            name="private_tool",
        ).to_sse(),
        content_block_delta(
            stream_id,
            1,
            "input_json_delta",
            partial_json='{"secret":true}',
        ).to_sse(),
        tool_executing_event(
            stream_id,
            "tool-1",
            "private_tool",
            {"secret": True},
        ).to_sse(),
        tool_progress_event(
            stream_id,
            "tool-1",
            "private_tool",
            "private_phase",
            50,
            "Reading the supplied evidence",
        ).to_sse(),
        tool_result_event(
            stream_id,
            "tool-1",
            "private_tool",
            {"secret": True},
            "private output",
            False,
            4321.5,
            presentation={
                "kind": "comparison",
                "title": "Lender comparison",
                "columns": [{"key": "lender", "label": "Lender"}],
                "rows": [
                    {
                        "href": "https://unsafe.example/private",
                        "values": {
                            "lender": "First Bank",
                            "raw": "private nested payload",
                        },
                    }
                ],
            },
        ).to_sse(),
        content_block_stop(stream_id, 1).to_sse(),
        content_block_start(stream_id, 2, ContentBlockType.TEXT).to_sse(),
        content_block_delta(
            stream_id,
            2,
            "text_delta",
            text="The comparison is ready.",
        ).to_sse(),
        content_block_delta(
            stream_id,
            2,
            "citation_delta",
            citation={
                "kind": "prov",
                "ordinal": 1,
                "marker_id": "source-1",
                "source_type": "vault",
                "handle": "opaque-source-handle",
            },
        ).to_sse(),
        content_block_stop(stream_id, 2).to_sse(),
        token_budget_warning(stream_id, 95_000, 100_000, 95.0).to_sse(),
        provider_switch(
            stream_id,
            "provider-a",
            "provider-b",
            "private-model",
            "quota",
        ).to_sse(),
        chat_review_verdict(
            stream_id,
            message_id="message-1",
            review_status="failed",
            judge_model="private-judge",
            issues=[{"issue_class": "private-review"}],
        ).to_sse(),
        message_delta(
            stream_id,
            StopReason.END_TURN,
            input_tokens=99_999,
            output_tokens=8_888,
            model_used="private-model",
            provider_used="private-provider",
            context_manifest={"items": [{"score": 0.91234, "tokens": 1234}]},
        ).to_sse(),
        message_stop(stream_id).to_sse(),
    ]

    projected = await _project(frames)
    event_types = [event_type for event_type, _ in projected]
    assert set(event_types) <= PUBLIC_EVENT_TYPES
    assert event_types == [
        "message_start",
        "result",
        "text_delta",
        "citation",
        "message_stop",
    ]

    serialized = json.dumps(projected)
    for forbidden in (
        "private-agent-id",
        "private-model-id",
        "Private specialist",
        "private chain of thought",
        "private_tool",
        "tool-1",
        "private_phase",
        "private output",
        "private-provider",
        "private-judge",
        "private-review",
        "execution_time_ms",
        "full_size_bytes",
        "usage_pct",
        "context_manifest",
        "unsafe.example",
        "private nested payload",
    ):
        assert forbidden not in serialized

    start = projected[0][1]
    assert start["message"] == {
        "id": "message-1",
        "role": "assistant",
        "conversation_id": "conversation-1",
    }
    assert projected[-1][1]["stop_reason"] == "end_turn"
    assert not any(event_type == "activity" for event_type, _ in projected)
    live_result = next(payload for kind, payload in projected if kind == "result")
    restored_result = project_assistant_results(
        [
            {
                "id": "tool-1",
                "presentation": {
                    "kind": "comparison",
                    "title": "Lender comparison",
                    "columns": [{"key": "lender", "label": "Lender"}],
                    "rows": [{"values": {"lender": "First Bank"}}],
                },
            }
        ]
    )[0]
    assert live_result["result_id"] == restored_result["result_id"]
    assert live_result["presentation"] == restored_result["presentation"]


@pytest.mark.asyncio
async def test_document_result_strips_internal_production_metadata() -> None:
    stream_id = "stream-document"
    result = tool_result_event(
        stream_id,
        "tool-document",
        "professional_production",
        {"internal_work_id": str(uuid.uuid4())},
        "private renderer result",
        False,
        840.2,
        output_data={
            "artifact_id": "artifact-1",
            "title": "Credit memorandum",
            "format": "docx",
            "filename": "Credit memorandum.docx",
            "download_url": "/v1/artifacts/artifact-1/download",
            "size_bytes": 1200,
            "artifact_type": "credit_memo",
            "material_state": "authoritative_deal_work",
            "synthesis": {
                "model": "private-model",
                "quality_score": 0.91,
                "retried": True,
            },
        },
    )

    projected = await _project([result.to_sse()])
    document_result = next(payload for kind, payload in projected if kind == "result")
    assert document_result["kind"] == "document"
    assert document_result["document"] == {
        "artifact_id": "artifact-1",
        "title": "Credit memorandum",
        "format": "docx",
        "filename": "Credit memorandum.docx",
        "download_url": "/v1/artifacts/artifact-1/download",
        "size_bytes": 1200,
        "artifact_type": "credit_memo",
        "actions": [],
    }
    restored_result = project_assistant_results(
        [{"id": "private-tool-id", "artifact": document_result["document"]}]
    )[0]
    assert restored_result == {
        key: document_result[key]
        for key in ("result_id", "kind", "document")
    }
    assert "material_state" not in json.dumps(projected)
    assert document_result["document"]["actions"] == []
    assert "synthesis" not in json.dumps(projected)


def test_document_result_exposes_product_actions_not_internal_material_state() -> None:
    document = normalize_assistant_document(
        {
            "artifact_id": "artifact-working",
            "title": "Screening note",
            "format": "docx",
            "filename": "Screening note.docx",
            "download_url": "/v1/artifacts/artifact-working/download",
            "size_bytes": 800,
            "material_state": "conversation_working_material",
        }
    )
    assert document is not None
    assert document["actions"] == []
    assert normalize_assistant_document({**document, 'actions': ['save_to_vault', 'connect_to_deal']})['actions'] == []
    assert "material_state" not in document
    assert normalize_assistant_document(document) == document


def test_old_saved_document_receipt_restores_without_inventing_or_rewriting_a_result() -> None:
    receipt = {"artifact_id": "old-output", "title": "Comparison", "format": "docx",
        "filename": "comparison.docx", "download_url": "/v1/artifacts/old-output/download",
        "size_bytes": 1200, "material_state": "authoritative_professional_work"}
    call = {"name": "professional_production", "result_is_error": False, "result_content": json.dumps(receipt)}
    restored = project_assistant_results([call])
    assert len(restored) == 1
    assert restored[0]["document"] == normalize_assistant_document(receipt)
    assert "artifact" not in call
    assert project_assistant_results([{**call, "result_is_error": True}]) == []
    assert project_assistant_results([{**call, "name": "vault_evidence"}]) == []
    assert project_assistant_results([{**call, "result_content": "File saved: comparison.docx"}]) == []
    assert project_assistant_results([{**call, "result_content": "[" * 2000 + "]" * 2000}]) == []
    assert project_assistant_results([{**call, "result_content": json.dumps({**receipt,
        "download_url": "https://untrusted.example/file.docx"})}]) == []


@pytest.mark.asyncio
async def test_final_citations_are_emitted_when_no_midstream_delta_arrived() -> None:
    stream_id = "stream-citations"
    final = message_delta(
        stream_id,
        StopReason.END_TURN,
        citations=[
            {
                "kind": "web",
                "ordinal": 1,
                "marker_id": "web-1",
                "source_type": "web",
                "url": "https://example.com/source",
                "title": "Source",
            }
        ],
    )
    projected = await _project([final.to_sse(), message_stop(stream_id).to_sse()])
    assert [kind for kind, _ in projected] == ["citation", "message_stop"]
    assert projected[0][1]["citation"]["marker_id"] == "web-1"


def test_tabular_reference_exposes_only_tabular_identity() -> None:
    projected = project_assistant_results(
        [
            {
                "id": "tabular-result",
                "presentation": {
                    "kind": "schedule",
                    "title": "Lender comparison",
                    "columns": [{"key": "lender", "label": "Lender"}],
                    "rows": [{"values": {"lender": "Atlas Bank"}}],
                    "reference": {
                        "kind": "tabular",
                        "id": "review-1",
                        "title": "Lender comparison",
                        "professional_work_id": "work-1",
                        "href": "/tabular/review-1",
                    },
                },
            }
        ]
    )
    reference = projected[0]["presentation"]["reference"]
    assert reference == {
        "kind": "tabular",
        "id": "review-1",
        "title": "Lender comparison",
        "href": "/tabular/review-1",
    }
