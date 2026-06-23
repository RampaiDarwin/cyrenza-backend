"""
End-to-end citation streaming integration — Phase 1 (T-streaming-E2E).

Exercises the full pipeline with a mocked LLM provider that emits text
containing [PROV:...]/[WEB:...]/[FACT:...] markers. Asserts:

  * raw markers never appear in the user-facing text_delta stream;
  * each citation surfaces as a ``citation_delta`` content_block_delta;
  * ``message_delta`` carries the aggregated citation list;
  * ``MessageRow.metadata["inline_citations"]`` matches what the client saw.

These are the load-bearing invariants the audit called out: before this
phase ``ProvStreamBuffer`` existed but was never instantiated in
``stream.py``, so markers reached the client as visible text.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
from cyrenza.llm.registry import get_model
from cyrenza.models import ChatRequest
from cyrenza.pipeline.stream import run_pipeline


def _parse_sse_events(sse_strings):
    events = []
    for sse in sse_strings:
        text = sse.decode() if isinstance(sse, bytes) else sse
        for block in text.strip().split("\n\n"):
            event = {}
            for line in block.strip().split("\n"):
                if line.startswith("event: "):
                    event["event"] = line[7:]
                elif line.startswith("data: "):
                    try:
                        event["data"] = json.loads(line[6:])
                    except json.JSONDecodeError:
                        event["data"] = line[6:]
                elif line.startswith("id: "):
                    event["id"] = line[4:]
            if event:
                events.append(event)
    return events


async def _provider_events_with_markers(text: str):
    yield BlockStart(block_type="text", block_id="block_0")
    # Emit in 15-char chunks to exercise split-across-chunk-boundary paths.
    for i in range(0, len(text), 15):
        yield BlockDelta(delta_type="text_delta", text=text[i:i + 15])
    yield BlockStop()
    yield MessageEnd(stop_reason="end_turn", input_tokens=40, output_tokens=120)


def _mock_stream_with_markers(text: str):
    model = get_model("claude-sonnet-4-6")

    async def mock_fn(**kwargs):
        return _provider_events_with_markers(text), model, "anthropic"

    return mock_fn


@pytest.mark.asyncio
async def test_prov_marker_is_replaced_with_superscript_in_text_deltas(
    agent_registry, db_session, mock_redis, auth_context,
):
    """PROV marker: ``[PROV:...]`` → ``[^1]`` in text; citation_delta carries structured row."""
    request = ChatRequest(
        message="What does the contract say about termination?",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )
    cited_text = (
        "The agreement allows 30-day termination "
        "[PROV:chunk-abc123:file-xyz789:12]. "
        "No penalty applies."
    )
    mock_fn = _mock_stream_with_markers(cited_text)

    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mock_fn):
        with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
            sse_events = []
            async for sse in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            ):
                sse_events.append(sse)

    parsed = _parse_sse_events(sse_events)

    text_chunks = [
        e["data"]["delta"]["text"]
        for e in parsed
        if e["event"] == "content_block_delta"
        and e["data"].get("delta", {}).get("type") == "text_delta"
    ]
    full_text = "".join(text_chunks)

    # Raw marker must never leak to the text stream.
    assert "[PROV:" not in full_text, (
        f"Raw PROV marker leaked to client text stream: {full_text!r}"
    )
    # Canonical superscript rendering.
    assert "[^1]" in full_text

    # A citation_delta must carry the structured record.
    citation_deltas = [
        e["data"]["delta"]
        for e in parsed
        if e["event"] == "content_block_delta"
        and e["data"].get("delta", {}).get("type") == "citation_delta"
    ]
    assert len(citation_deltas) == 1
    cit = citation_deltas[0]["citation"]
    assert cit["kind"] == "prov"
    assert cit["ordinal"] == 1
    assert cit["chunk_id"] == "chunk-abc123"
    assert cit["source_file_id"] == "file-xyz789"
    assert cit["page"] == 12

    # message_delta must carry the aggregated citation list.
    msg_delta = next(e for e in parsed if e["event"] == "message_delta")
    assert msg_delta["data"].get("citations") is not None
    assert len(msg_delta["data"]["citations"]) == 1
    assert msg_delta["data"]["citations"][0]["kind"] == "prov"


@pytest.mark.asyncio
async def test_web_and_fact_markers_use_prefixed_superscripts(
    agent_registry, db_session, mock_redis, auth_context,
):
    """WEB/FACT markers render as ``[^W1]``/``[^F1]`` with kind-specific payload."""
    request = ChatRequest(
        message="What's the latest on the Fed?",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )
    cited_text = (
        "The Fed held rates steady "
        "[WEB:deadbeefcafe:reuters.com:2026-01-15]. "
        "Inflation printed 2.9% YoY "
        "[FACT:abc123def456:bls.gov:aggregate]."
    )
    mock_fn = _mock_stream_with_markers(cited_text)

    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mock_fn):
        with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
            sse_events = []
            async for sse in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            ):
                sse_events.append(sse)

    parsed = _parse_sse_events(sse_events)
    text_chunks = [
        e["data"]["delta"]["text"]
        for e in parsed
        if e["event"] == "content_block_delta"
        and e["data"].get("delta", {}).get("type") == "text_delta"
    ]
    full_text = "".join(text_chunks)

    assert "[WEB:" not in full_text
    assert "[FACT:" not in full_text
    assert "[^W1]" in full_text
    assert "[^F1]" in full_text

    citation_deltas = [
        e["data"]["delta"]["citation"]
        for e in parsed
        if e["event"] == "content_block_delta"
        and e["data"].get("delta", {}).get("type") == "citation_delta"
    ]
    assert len(citation_deltas) == 2
    kinds = {c["kind"] for c in citation_deltas}
    assert kinds == {"web", "fact"}

    web = next(c for c in citation_deltas if c["kind"] == "web")
    assert web["ordinal"] == 1
    assert web["domain"] == "reuters.com"
    assert web["accessed_date"] == "2026-01-15"

    fact = next(c for c in citation_deltas if c["kind"] == "fact")
    assert fact["ordinal"] == 1
    assert fact["fact_id"] == "abc123def456"
    assert fact["source_id"] == "bls.gov"


@pytest.mark.asyncio
async def test_persisted_message_carries_inline_citations(
    agent_registry, db_session, mock_redis, auth_context,
):
    """``MessageRow.metadata.inline_citations`` matches what the client saw."""
    from sqlalchemy import select

    from cyrenza.models import MessageRow

    request = ChatRequest(
        message="Summarise the risk factors.",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )
    cited_text = (
        "Revenue concentration with three customers drives 60% of sales "
        "[PROV:chunk-risk01:file-10K:42]. "
        "Supply chain risk escalated in Q3 "
        "[PROV:chunk-risk02:file-10K:44]."
    )
    mock_fn = _mock_stream_with_markers(cited_text)

    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mock_fn):
        with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
            sse_events = []
            async for sse in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            ):
                sse_events.append(sse)

    parsed = _parse_sse_events(sse_events)
    msg_delta = next(e for e in parsed if e["event"] == "message_delta")
    delta_citations = msg_delta["data"].get("citations") or []
    assert len(delta_citations) == 2

    # MessageRow should exist with inline_citations in metadata matching delta.
    stmt = select(MessageRow).where(MessageRow.role == "assistant")
    result = await db_session.execute(stmt)
    rows = result.scalars().all()
    assert rows, "assistant MessageRow was never persisted"
    persisted = rows[-1]
    meta = persisted.metadata_ or {}
    persisted_cits = meta.get("inline_citations") or []
    assert len(persisted_cits) == len(delta_citations)
    # Ordinal + chunk_id round-trip intact.
    persisted_by_ordinal = {c["ordinal"]: c for c in persisted_cits}
    delta_by_ordinal = {c["ordinal"]: c for c in delta_citations}
    for ord_ in (1, 2):
        assert persisted_by_ordinal[ord_]["chunk_id"] == delta_by_ordinal[ord_]["chunk_id"]


@pytest.mark.asyncio
async def test_message_without_markers_has_no_citations_field(
    agent_registry, db_session, mock_redis, auth_context,
):
    """Un-cited responses must not emit an empty citations list on message_delta."""
    request = ChatRequest(
        message="What's 2+2?",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )
    mock_fn = _mock_stream_with_markers("Four.")

    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mock_fn):
        with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
            sse_events = []
            async for sse in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            ):
                sse_events.append(sse)

    parsed = _parse_sse_events(sse_events)
    msg_delta = next(e for e in parsed if e["event"] == "message_delta")
    # Absent, not an empty list — message_delta() only sets the key when non-empty.
    assert "citations" not in msg_delta["data"]

    citation_deltas = [
        e for e in parsed
        if e["event"] == "content_block_delta"
        and e["data"].get("delta", {}).get("type") == "citation_delta"
    ]
    assert citation_deltas == []
