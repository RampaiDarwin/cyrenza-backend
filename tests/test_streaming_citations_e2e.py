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

pytestmark = pytest.mark.usefixtures("pipeline_identity", "controlled_prose_review", "synthetic_citation_basis")


@pytest.fixture
def synthetic_citation_basis(monkeypatch):
    """These transport fixtures cite invented sources; they test marker framing,
    not claim admission or financial interpretation. Keep the actual numeric
    admission check covered in the Assistant and reviewer tests.
    """
    monkeypatch.setattr("cyrenza.pipeline._chat_reviewer._material_numbers", lambda text: set())
    from cyrenza.pipeline import _chat_reviewer

    original = _chat_reviewer.review_basis

    async def transport_basis(**kwargs):
        basis = await original(**kwargs)
        # Fixed admitted receipts for this transport fixture, not whatever
        # marker the mocked model happens to emit. Unknown identities remain
        # rejected by the real citation-admission check.
        basis["execution_receipts"].append({"capability": "vault_evidence", "failed": False,
            "result": json.dumps({"files": [
                {"file_id": "file-xyz789", "chunks": [{"chunk_id": "chunk-abc123", "page": 12}]},
                {"file_id": "file-10K", "chunks": [
                    {"chunk_id": "chunk-risk01", "page": 42}, {"chunk_id": "chunk-risk02", "page": 44}]},
            ]})})
        return basis

    monkeypatch.setattr(_chat_reviewer, "review_basis", transport_basis)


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
        yield BlockDelta(delta_type="text_delta", text=text[i : i + 15])
    yield BlockStop()
    yield MessageEnd(stop_reason="end_turn", input_tokens=40, output_tokens=120)


def _mock_stream_with_markers(text: str):
    model = get_model("claude-sonnet-4-6")

    async def mock_fn(**kwargs):
        return _provider_events_with_markers(text), model, "anthropic"

    return mock_fn


@pytest.mark.asyncio
async def test_prov_marker_is_replaced_with_superscript_in_text_deltas(
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
):
    """PROV marker: ``[PROV:...]`` → ``[^1]`` in text; citation_delta carries structured row."""
    request = ChatRequest(
        message="What does the contract say about termination?",
        workspace_id="test-ws",
    )
    cited_text = "The agreement allows 30-day termination [PROV:chunk-abc123:file-xyz789:12]. No penalty applies."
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
        if e["event"] == "content_block_delta" and e["data"].get("delta", {}).get("type") == "text_delta"
    ]
    full_text = "".join(text_chunks)

    # Raw marker must never leak to the text stream.
    assert "[PROV:" not in full_text, f"Raw PROV marker leaked to client text stream: {full_text!r}"
    # Canonical superscript rendering.
    assert "[^1]" in full_text

    # A citation_delta must carry the structured record.
    citation_deltas = [
        e["data"]["delta"]
        for e in parsed
        if e["event"] == "content_block_delta" and e["data"].get("delta", {}).get("type") == "citation_delta"
    ]
    assert len(citation_deltas) == 1
    cit = citation_deltas[0]["citation"]
    assert cit["kind"] == "prov"
    assert cit["ordinal"] == 1
    assert cit["page"] == 12
    # STALE (2026-05-20 opaque citation handles): the wire citation_delta no
    # longer carries the raw chunk_id / source_file_id (a vault UUID) — those
    # are replaced by an opaque, tenant-scoped HMAC ``handle`` the FE redeems
    # via the authenticated preview endpoint. See
    # cyrenza/security/citation_handle.py::to_wire_citation. The raw ids must
    # NOT appear on the wire; the handle must.
    assert "chunk_id" not in cit
    assert "source_file_id" not in cit
    assert cit.get("handle"), "wire citation must carry an opaque handle"
    # The handle round-trips back to the raw ids server-side (tenant-bound).
    from cyrenza.security.citation_handle import verify_citation_handle

    _payload = verify_citation_handle(cit["handle"], expected_tenant=auth_context.tenant_id)
    assert _payload is not None
    assert _payload["c"] == "chunk-abc123"
    assert _payload["f"] == "file-xyz789"

    # message_delta must carry the aggregated citation list.
    msg_delta = next(e for e in parsed if e["event"] == "message_delta")
    assert msg_delta["data"].get("citations") is not None
    assert len(msg_delta["data"]["citations"]) == 1
    assert msg_delta["data"]["citations"][0]["kind"] == "prov"


@pytest.mark.asyncio
async def test_web_and_fact_markers_use_prefixed_superscripts(
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
):
    """WEB/FACT markers render as ``[^W1]``/``[^F1]`` with kind-specific payload."""
    request = ChatRequest(
        message="What's the latest on the Fed?",
        workspace_id="test-ws",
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
        if e["event"] == "content_block_delta" and e["data"].get("delta", {}).get("type") == "text_delta"
    ]
    full_text = "".join(text_chunks)

    assert "[WEB:" not in full_text
    assert "[FACT:" not in full_text
    assert "[^W1]" in full_text
    assert "[^F1]" in full_text

    citation_deltas = [
        e["data"]["delta"]["citation"]
        for e in parsed
        if e["event"] == "content_block_delta" and e["data"].get("delta", {}).get("type") == "citation_delta"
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
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
):
    """``MessageRow.metadata.inline_citations`` matches what the client saw."""
    from sqlalchemy import select

    from cyrenza.models import MessageRow

    request = ChatRequest(
        message="Summarise the risk factors.",
        workspace_id="test-ws",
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
    # STALE (2026-05-20 opaque citation handles): the delta (wire) citations
    # are opaquified by to_wire_citation — the raw chunk_id is stripped and an
    # HMAC ``handle`` substituted — so a chunk_id round-trip against the delta
    # side no longer applies. The persisted MessageRow.metadata retains the raw
    # chunk_id (server-side, never sent to the FE). Correlate the two sides by
    # marker_id (stable on both), and pin the invariant: persisted keeps raw
    # ids, the wire carries only the opaque handle.
    persisted_by_marker = {c["marker_id"]: c for c in persisted_cits}
    delta_by_marker = {c["marker_id"]: c for c in delta_citations}
    assert set(persisted_by_marker) == set(delta_by_marker)
    for _mid, _delta in delta_by_marker.items():
        _persisted = persisted_by_marker[_mid]
        # ordinal survives on both sides.
        assert _persisted["ordinal"] == _delta["ordinal"]
        # Server-side record keeps the raw chunk_id …
        assert _persisted["chunk_id"] in ("chunk-risk01", "chunk-risk02")
        # … while the wire side is opaquified.
        assert "chunk_id" not in _delta
        assert _delta.get("handle")


@pytest.mark.asyncio
async def test_message_without_markers_has_no_citations_field(
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
):
    """Un-cited responses must not emit an empty citations list on message_delta."""
    request = ChatRequest(
        message="What's 2+2?",
        workspace_id="test-ws",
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
        e
        for e in parsed
        if e["event"] == "content_block_delta" and e["data"].get("delta", {}).get("type") == "citation_delta"
    ]
    assert citation_deltas == []
