"""
Pipeline tests — send a message, verify SSE events + content.
These test the actual user flow.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
from cyrenza.llm.registry import get_model
from cyrenza.models import ChatRequest
from cyrenza.pipeline.stream import run_pipeline


def _parse_sse_events(sse_strings: list[str | bytes]) -> list[dict]:
    """Parse SSE strings into event dicts."""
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


async def _make_provider_events(text: str, tool_calls: list[dict] | None = None):
    """Generate StreamEvent objects matching the provider interface."""
    # Text block
    yield BlockStart(block_type="text", block_id="block_0")
    for i in range(0, len(text), 20):
        yield BlockDelta(delta_type="text_delta", text=text[i:i + 20])
    yield BlockStop()

    # Tool calls
    for tc in (tool_calls or []):
        yield BlockStart(block_type="tool_use", block_id=tc["id"], tool_name=tc["name"])
        yield BlockDelta(delta_type="input_json_delta", partial_json=json.dumps(tc["input"]))
        yield BlockStop()

    # Message end
    stop = "tool_use" if tool_calls else "end_turn"
    yield MessageEnd(stop_reason=stop, input_tokens=100, output_tokens=50)


def _mock_stream_with_fallback(text: str, tool_calls: list[dict] | None = None):
    """Create an async mock for stream_with_fallback that yields StreamEvents."""
    model = get_model("claude-sonnet-4-6")

    async def mock_fn(**kwargs):
        return _make_provider_events(text, tool_calls), model, "anthropic"

    return mock_fn


@pytest.mark.asyncio
async def test_basic_message_produces_sse_stream(agent_registry, db_session, mock_redis, auth_context):
    """Send a message, verify we get proper SSE events."""
    request = ChatRequest(
        message="What is the current federal funds rate?",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    mock_fn = _mock_stream_with_fallback(
        "The current federal funds rate target range is 5.25-5.50%."
    )

    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mock_fn):
        with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
            events = []
            async for sse in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            ):
                events.append(sse)

    parsed = _parse_sse_events(events)
    event_types = [e["event"] for e in parsed]

    # Verify event lifecycle
    assert "message_start" in event_types
    assert "content_block_start" in event_types
    assert "content_block_delta" in event_types
    assert "content_block_stop" in event_types
    assert "message_delta" in event_types
    assert "message_stop" in event_types

    # Verify message_start has agent info
    msg_start = next(e for e in parsed if e["event"] == "message_start")
    assert msg_start["data"]["message"]["agent_id"] == "cyrenza-concierge"
    assert msg_start["data"]["message"]["agent_name"] == "Cyrenza"
    assert msg_start["data"]["message"]["role"] == "assistant"

    from sqlalchemy import select

    from cyrenza.models import ConversationRow, MessageRow

    assistant = await db_session.scalar(
        select(MessageRow).where(MessageRow.role == "assistant")
    )
    conversation = await db_session.get(ConversationRow, assistant.conversation_id)
    assert assistant.agent_id == "cyrenza-concierge"
    assert assistant.metadata_["agent_name"] == "Cyrenza"
    assert assistant.metadata_["skill_id"] == "test-analyst"
    assert conversation.agent_id == "cyrenza-concierge"

    # Verify text content was streamed
    text_deltas = [
        e["data"]["delta"]["text"]
        for e in parsed
        if e["event"] == "content_block_delta" and e["data"].get("delta", {}).get("type") == "text_delta"
    ]
    full_text = "".join(text_deltas)
    assert "federal funds rate" in full_text.lower()

    # Verify stop reason
    msg_delta = next(e for e in parsed if e["event"] == "message_delta")
    assert msg_delta["data"]["delta"]["stop_reason"] == "end_turn"
    assert "usage" in msg_delta["data"]


@pytest.mark.asyncio
async def test_tool_use_in_stream(agent_registry, db_session, mock_redis, auth_context):
    """Verify tool calls produce proper SSE events."""
    request = ChatRequest(
        message="Calculate the debt-to-equity ratio: $500M debt, $1.2B equity",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    model = get_model("claude-sonnet-4-6")
    call_count = 0

    async def multi_round_mock(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _make_provider_events(
                "Let me calculate that ratio.",
                tool_calls=[{
                    "id": "tool_123",
                    "name": "calculator",
                    "input": {"operation": "ratio", "values": {"numerator": 500, "denominator": 1200, "name": "Debt/Equity"}},
                }],
            ), model, "anthropic"
        return _make_provider_events(
            "The debt-to-equity ratio is 0.42x ($500M / $1,200M)."
        ), model, "anthropic"

    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=multi_round_mock):
        with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
            events = []
            async for sse in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            ):
                events.append(sse)

    parsed = _parse_sse_events(events)
    event_types = [e["event"] for e in parsed]

    # 2026-05-11 — chip-visibility audit: calculator is now a SILENT
    # tool (internal computation, not user-visible evidence). The
    # tool still EXECUTES (verified via call_count == 2 below), but
    # no content_block_start / tool_executing / tool_result chip is
    # emitted to the FE. The numeric answer surfaces in the agent's
    # prose response.
    tool_starts = [
        e for e in parsed
        if e["event"] == "content_block_start"
        and e["data"].get("content_block", {}).get("type") == "tool_use"
    ]
    # Calculator is silent — must NOT appear as a tool_use chip
    assert not any(
        t["data"]["content_block"].get("name") == "calculator"
        for t in tool_starts
    ), "Silent tool 'calculator' must not emit a content_block_start chip"

    # Model should have been called twice (tool call + final answer) —
    # the tool ran on the server side regardless of chip visibility.
    assert call_count == 2


@pytest.mark.asyncio
async def test_auto_routing(agent_registry, auth_context):
    """Verify the routing cascade dispatches to a reasonable agent.

    Uses mocked embedding phase because the test environment has no
    OpenAI access. Real semantic routing is verified by the ground-truth
    regression suite (tests/test_routing_quality.py).
    """
    from unittest.mock import patch

    from cyrenza.agents.router import (
        CandidateAgent,
        TenantContext,
        route_to_agent,
    )

    tenant_ctx = TenantContext(
        tenant_id="test-tenant",
        disabled_agents=[],
    )

    def _mock_result(top_id: str, top_industry: str):
        return [
            CandidateAgent(agent_id=top_id, score=0.82, industry=top_industry),
            CandidateAgent(
                agent_id="cre-underwriting", score=0.32, industry="commercial_real_estate",
            ),
        ], 5.0

    # CRE credit query
    with (
        patch("cyrenza.agents.router.is_embeddings_ready", return_value=True),
        patch("cyrenza.agents.router._embedding_matrix", new=object()),
        patch(
            "cyrenza.agents.router._route_by_embedding",
            return_value=_mock_result("test-analyst", "commercial_real_estate"),
        ),
    ):
        agent, decision = await route_to_agent(
            "Analyze the credit risk for this borrower",
            agent_registry,
            tenant_ctx=tenant_ctx,
        )
    assert agent.industry == "commercial_real_estate"

    # CRE query
    with (
        patch("cyrenza.agents.router.is_embeddings_ready", return_value=True),
        patch("cyrenza.agents.router._embedding_matrix", new=object()),
        patch(
            "cyrenza.agents.router._route_by_embedding",
            return_value=_mock_result("cre-valuation", "commercial_real_estate"),
        ),
    ):
        agent, decision = await route_to_agent(
            "What cap rate should I use for this commercial property?",
            agent_registry,
            tenant_ctx=tenant_ctx,
        )
    assert agent.industry == "commercial_real_estate"

    # General query falls back deterministically (no embeddings available)
    agent, decision = await route_to_agent(
        "Hello, how are you?",
        agent_registry,
        tenant_ctx=tenant_ctx,
    )
    assert agent is not None  # Fallback returns the alphabetically-first agent


@pytest.mark.asyncio
async def test_conversation_history_sent_to_llm(agent_registry, db_session, mock_redis, auth_context):
    """Verify conversation history is included in LLM call."""
    from cyrenza.models import ConversationRow, MessageRow

    # Create existing conversation
    conv_id = "conv-123"
    conv = ConversationRow(
        id=conv_id,
        tenant_id=auth_context.tenant_id,
        workspace_id="test-ws",
        user_id=auth_context.user_id,
        agent_id="test-analyst",
        message_count=2,
    )
    db_session.add(conv)

    msg1 = MessageRow(
        conversation_id=conv_id,
        tenant_id=auth_context.tenant_id,
        role="user",
        content="What is EBITDA?",
        sequence=1,
    )
    msg2 = MessageRow(
        conversation_id=conv_id,
        tenant_id=auth_context.tenant_id,
        role="assistant",
        content="EBITDA stands for Earnings Before Interest, Taxes, Depreciation, and Amortization.",
        sequence=2,
    )
    db_session.add_all([msg1, msg2])
    await db_session.commit()

    request = ChatRequest(
        message="How do I calculate it?",
        conversation_id=conv_id,
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    captured_kwargs = []
    model = get_model("claude-sonnet-4-6")

    async def capture_mock(**kwargs):
        captured_kwargs.append(kwargs)
        return _make_provider_events("You calculate EBITDA by taking revenue minus operating expenses."), model, "anthropic"

    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=capture_mock):
        with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
            async for _ in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            ):
                pass

    # Verify history was included in the messages sent to the LLM
    assert len(captured_kwargs) >= 1
    messages = captured_kwargs[0].get("messages", [])
    assert len(messages) >= 3  # 2 history + 1 new
    assert messages[-1]["content"] == "How do I calculate it?"


@pytest.mark.asyncio
async def test_history_reload_pairs_tool_use_with_tool_result(db_session, auth_context):
    """Regression for the 2026-05-21 'All LLM providers unavailable' bug:
    when an assistant message in history carried ``tool_calls`` but the
    follow-up user turn carried no synthetic tool_result blocks,
    Anthropic 400'd with ``tool_use ids were found without tool_result
    blocks``. The loader now appends a synthetic user message with one
    ``tool_result`` block per ``tool_call`` reconstructed from the
    persisted ``result_content`` / ``result_is_error`` fields.
    """
    from cyrenza.models import ConversationRow, MessageRow
    from cyrenza.pipeline.context import load_conversation_history

    conv_id = "conv-tool-history"
    conv = ConversationRow(
        id=conv_id, tenant_id=auth_context.tenant_id,
        workspace_id="test-ws", user_id=auth_context.user_id,
        agent_id="test-analyst", message_count=2,
    )
    db_session.add(conv)
    db_session.add_all([
        MessageRow(
            conversation_id=conv_id, tenant_id=auth_context.tenant_id,
            role="user", content="Search the vault for X", sequence=1,
        ),
        MessageRow(
            conversation_id=conv_id, tenant_id=auth_context.tenant_id,
            role="assistant",
            content="I'll search now.",
            tool_calls=[
                {
                    "id": "toolu_001", "name": "vault_search",
                    "input": {"query": "X"},
                    "result_content": "Found 2 hits", "result_is_error": False,
                },
                {
                    "id": "toolu_002", "name": "vault_fetch_file",
                    "input": {"file_id": "abc"},
                    "result_content": "content here", "result_is_error": False,
                },
            ],
            sequence=2,
        ),
    ])
    await db_session.commit()

    _, messages, _ = await load_conversation_history(
        conv_id, auth_context.tenant_id, db_session,
    )

    # Anthropic shape contract: every tool_use block must be IMMEDIATELY
    # followed by a user message carrying matching tool_result blocks.
    assistant_idx = next(i for i, m in enumerate(messages) if m["role"] == "assistant")
    assistant = messages[assistant_idx]
    tool_use_ids = [
        b["id"] for b in assistant["content"]
        if isinstance(b, dict) and b.get("type") == "tool_use"
    ]
    assert tool_use_ids == ["toolu_001", "toolu_002"], (
        "assistant content should carry tool_use blocks in tool_call order"
    )
    follower = messages[assistant_idx + 1]
    assert follower["role"] == "user", (
        "tool_use must be immediately followed by a user message of tool_results"
    )
    follower_blocks = follower["content"]
    assert isinstance(follower_blocks, list)
    follower_ids = [
        b["tool_use_id"] for b in follower_blocks
        if isinstance(b, dict) and b.get("type") == "tool_result"
    ]
    assert follower_ids == tool_use_ids, (
        "every tool_use must have a matching tool_result by id, in order"
    )
    # And the results carry the persisted content (not a placeholder).
    assert follower_blocks[0]["content"] == "Found 2 hits"
    assert follower_blocks[1]["content"] == "content here"
    assert follower_blocks[0]["is_error"] is False


@pytest.mark.asyncio
async def test_error_produces_error_event(agent_registry, db_session, mock_redis, auth_context):
    """Verify API errors produce proper error SSE events."""
    request = ChatRequest(
        message="Test error",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    async def error_mock(**kwargs):
        raise Exception("All LLM providers failed. Primary error: Rate limited")

    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=error_mock):
        events = []
        async for sse in run_pipeline(
            request=request,
            auth=auth_context,
            registry=agent_registry,
            db=db_session,
            redis=mock_redis,
        ):
            events.append(sse)

    parsed = _parse_sse_events(events)
    error_events = [e for e in parsed if e["event"] == "stream_error"]
    assert len(error_events) >= 1


@pytest.mark.asyncio
async def test_artifact_in_pipeline_stream(agent_registry, db_session, mock_redis, auth_context):
    """Verify create_artifact tool call produces artifact SSE events.

    This is the CRE memo pattern: message → text → create_artifact → artifact events.
    """
    request = ChatRequest(
        message="Produce a credit analysis report for Acme Corp.",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    model = get_model("claude-sonnet-4-6")
    call_count = 0

    async def multi_round_mock(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # Round 1: text + create_artifact tool call
            return _make_provider_events(
                "I'll generate a credit analysis report for Acme Corp.",
                tool_calls=[{
                    "id": "tool_art_1",
                    "name": "create_artifact",
                    "input": {
                        "title": "Credit Analysis — Acme Corp",
                        "format": "csv",
                        "table_data": {
                            "headers": ["Metric", "Value", "Rating"],
                            "rows": [
                                ["Revenue", "$85M", "Strong"],
                                ["Debt/EBITDA", "2.9x", "Investment Grade"],
                            ],
                        },
                    },
                }],
            ), model, "anthropic"
        # Round 2: final answer referencing the artifact
        return _make_provider_events(
            "The credit analysis report has been generated. Key finding: Acme Corp "
            "maintains investment-grade metrics with 2.9x Debt/EBITDA."
        ), model, "anthropic"

    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=multi_round_mock):
        with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
            with patch("cyrenza.vault.storage.store_artifact", new_callable=AsyncMock) as mock_store:
                mock_store.return_value = (
                    "artifacts/test/acme_report.csv",
                    "/v1/artifacts/art-001/download",
                )
                events = []
                async for sse in run_pipeline(
                    request=request,
                    auth=auth_context,
                    registry=agent_registry,
                    db=db_session,
                    redis=mock_redis,
                ):
                    events.append(sse)

    parsed = _parse_sse_events(events)
    event_types = [e["event"] for e in parsed]

    # Must have tool_use content block for create_artifact
    tool_starts = [
        e for e in parsed
        if e["event"] == "content_block_start"
        and e["data"].get("content_block", {}).get("type") == "tool_use"
    ]
    assert any(t["data"]["content_block"]["name"] == "create_artifact" for t in tool_starts)

    # 2026-05-10 — the dedicated artifact_block_start/stop SSE events
    # were removed. Artifact metadata (artifact_id, title, format,
    # download_url, etc.) now ships once: it is baked into the
    # ``create_artifact`` tool_result content (model-visible) and onto
    # the persisted ``MessageRow.tool_calls`` entry the FE reads on
    # render. The SSE contract for the FE is just:
    #   1) a ``tool_use`` content_block_start for ``create_artifact``
    #      (asserted above)
    #   2) a ``tool_result`` SSE event for the same tool_use_id with
    #      ``is_error=false``
    #   3) a ``content_block_stop`` closing the tool_use block with
    #      ``tool_name='create_artifact'`` and ``success=true``
    create_artifact_starts = [
        t for t in tool_starts
        if t["data"]["content_block"]["name"] == "create_artifact"
    ]
    assert len(create_artifact_starts) == 1, (
        "Expected exactly one tool_use content_block_start for create_artifact"
    )
    tool_use_id = create_artifact_starts[0]["data"]["content_block"]["id"]

    tool_results = [
        e for e in parsed
        if e["event"] == "tool_result"
        and e["data"].get("tool_name") == "create_artifact"
    ]
    assert len(tool_results) == 1, "Expected exactly one tool_result for create_artifact"
    assert tool_results[0]["data"]["tool_use_id"] == tool_use_id
    assert tool_results[0]["data"]["is_error"] is False, (
        "create_artifact tool_result must report success"
    )

    create_artifact_stops = [
        e for e in parsed
        if e["event"] == "content_block_stop"
        and e["data"].get("metadata", {}).get("tool_name") == "create_artifact"
    ]
    assert len(create_artifact_stops) == 1, (
        "Expected exactly one content_block_stop closing the create_artifact tool block"
    )
    assert create_artifact_stops[0]["data"]["metadata"]["success"] is True

    # Must complete with final text
    text_deltas = [
        e["data"]["delta"]["text"]
        for e in parsed
        if e["event"] == "content_block_delta"
        and e["data"].get("delta", {}).get("type") == "text_delta"
    ]
    full_text = "".join(text_deltas)
    assert "investment-grade" in full_text.lower() or "credit analysis" in full_text.lower()

    # Model was called twice (tool call round + final answer)
    assert call_count == 2


@pytest.mark.asyncio
async def test_tool_error_recovery(agent_registry, db_session, mock_redis, auth_context):
    """Pipeline handles tool execution errors gracefully without crashing."""
    request = ChatRequest(
        message="Search for recent market data",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    model = get_model("claude-sonnet-4-6")
    call_count = 0

    async def multi_round_mock(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # Round 1: tool call that will fail
            return _make_provider_events(
                "Let me search for that.",
                tool_calls=[{
                    "id": "tool_search_1",
                    "name": "web_search",
                    "input": {"query": "market data 2026"},
                }],
            ), model, "anthropic"
        # Round 2: graceful recovery after tool failure
        return _make_provider_events(
            "I was unable to retrieve external data, but based on available information..."
        ), model, "anthropic"

    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=multi_round_mock):
        with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
            with patch(
                "cyrenza.tools.web_search.WebSearchTool.execute",
                new_callable=AsyncMock,
                side_effect=TimeoutError("search timed out"),
            ):
                events = []
                async for sse in run_pipeline(
                    request=request,
                    auth=auth_context,
                    registry=agent_registry,
                    db=db_session,
                    redis=mock_redis,
                ):
                    events.append(sse)

    parsed = _parse_sse_events(events)

    # Pipeline should still complete (message_stop present)
    event_types = [e["event"] for e in parsed]
    assert "message_stop" in event_types

    # Model should have been called at least twice (tool fail → recovery)
    assert call_count >= 2
