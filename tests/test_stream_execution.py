"""Delivery may disappear; the same supervised Assistant turn must finish."""

import asyncio
from contextlib import aclosing
from unittest.mock import AsyncMock

import pytest

from cyrenza.pipeline.sse_accumulator import accumulate_stream, fetch_stream_meta, read_events_after, sse_frame
from cyrenza.pipeline.stream_execution import StreamExecution, cancel_execution
from tests.test_stream_reconnect import FakeRedisStreams

pytestmark = pytest.mark.usefixtures("controlled_prose_review")


def test_stream_identity_is_readable_by_the_browser(test_app):
    cors = next(item for item in test_app.user_middleware if item.cls.__name__ == "CORSMiddleware")
    assert "X-Stream-ID" in cors.kwargs["expose_headers"]


@pytest.mark.asyncio
@pytest.mark.parametrize("stop", [False, True], ids=["connection-lost", "explicit-stop"])
async def test_http_turn_owns_its_session_and_preserves_completion_truth(
    test_client, agent_registry, auth_context, mock_redis, monkeypatch, stop, controlled_prose_review,
):
    from sqlalchemy import select
    from starlette.requests import Request

    from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
    from cyrenza.llm.registry import get_model
    from cyrenza.models import ChatRequest, MessageRow, StreamingMessageSnapshotRow, WorkspaceRow
    from cyrenza.pipeline.stream import run_pipeline
    from cyrenza.pipeline.stream_execution import _active
    from cyrenza.routers.chat import chat_completions
    from tests.conftest import auth_headers

    app = test_client._transport.app
    factory = app.state.session_factory_test
    first_text = asyncio.Event()
    continue_provider = asyncio.Event()
    write_pending = asyncio.Event()
    worker_sessions = []
    provider_closed = []
    calls = []

    async def events():
        try:
            yield BlockStart(block_type="text", block_id="text")
            yield BlockDelta(delta_type="text_delta", text="I'll explain the cap rate. ")
            if stop:
                # An unfinished operation must not be committed merely to
                # save the cancelled Assistant's partial response.
                worker = worker_sessions[0]
                workspace = await worker.get(WorkspaceRow, "test-ws-001")
                workspace.name = "Unfinished operation must roll back"
                await worker.flush()
                write_pending.set()
            await continue_provider.wait()
            yield BlockDelta(delta_type="text_delta", text="The completed explanation.")
            yield BlockStop()
            yield MessageEnd(stop_reason="end_turn", input_tokens=20, output_tokens=10)
        finally:
            provider_closed.append(True)

    async def provider(**kwargs):
        calls.append(True)
        return events(), get_model("claude-sonnet-4-6"), "anthropic"

    async def observed_pipeline(**kwargs):
        worker_sessions.append(kwargs["db"])
        async with aclosing(run_pipeline(**kwargs)) as pipeline:
            async for frame in pipeline:
                yield frame

    mock_redis.incr.return_value = 1
    mock_redis.hgetall.return_value = {}
    mock_redis.xadd.side_effect = [f"{index}-0" for index in range(100)]
    monkeypatch.setattr("cyrenza.routers.chat.get_redis", lambda: mock_redis)
    monkeypatch.setattr("cyrenza.routers.chat.run_pipeline", observed_pipeline)
    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", provider)
    monkeypatch.setattr("cyrenza.pipeline.stream.record_usage", AsyncMock())
    monkeypatch.setattr("cyrenza.pipeline.stream._generate_title_inline", AsyncMock(return_value=None))
    scope = {"type": "http", "method": "POST", "path": "/v1/chat/completions", "headers": [], "app": app}
    sent = []

    async def send(message):
        sent.append(message)
        if b"I'll explain the cap rate." in message.get("body", b""):
            first_text.set()

    async def receive():
        await first_text.wait()
        if stop:
            await asyncio.wait_for(write_pending.wait(), 2)
            await asyncio.Event().wait()
        return {"type": "http.disconnect"}

    async with factory() as admission:
        response = await chat_completions(
            ChatRequest(workspace_id="test-ws-001", message="Explain a cap rate.", stream=True),
            Request(scope), auth=auth_context, session=admission,
        )
        stream_id = dict(response._extra_headers)[b"x-stream-id"].decode()
        execution = _active[stream_id]
        delivery = asyncio.create_task(response(scope, receive, send))
        await asyncio.wait_for(first_text.wait(), 5)
        async with factory() as observer:
            instruction = await observer.scalar(select(MessageRow).where(
                MessageRow.role == "user", MessageRow.metadata_["stream_id"].as_string() == stream_id,
            ))
            assert instruction.metadata_["restart_has_public_output"] is True
        if stop:
            cancelled = await test_client.post(
                f"/v1/chat/completions/{stream_id}/cancel", headers=auth_headers(),
            )
            assert cancelled.status_code == 204, cancelled.text
        await asyncio.wait_for(delivery, 5)
    # The request's DB dependency is now closed. Production must not use it.
    if stop:
        with pytest.raises(asyncio.CancelledError):
            await execution.task
    else:
        assert not execution.task.done()
        continue_provider.set()
        await asyncio.wait_for(asyncio.shield(execution.task), 5)
    async with factory() as reader:
        snapshot = await reader.get(StreamingMessageSnapshotRow, stream_id)
        assert snapshot is not None
        assert snapshot.status == ("interrupted" if stop else "completed")
        assert snapshot.content.count("I'll explain the cap rate.") == 1
        assert ("The completed explanation." in snapshot.content) is not stop
        messages = (await reader.scalars(select(MessageRow).where(
            MessageRow.conversation_id == snapshot.conversation_id,
            MessageRow.role == "assistant",
        ))).all()
        assert len(messages) == 1
        assert messages[0].content == snapshot.content
        if stop:
            workspace = await reader.get(WorkspaceRow, "test-ws-001")
            assert workspace.name == "Test Workspace"
    assert provider_closed == [True]
    assert calls == [True]
    mock_redis.decr.assert_awaited_once()
    # Repeated Stop is safe after completion and reveals no foreign identity.
    response = await test_client.post(f"/v1/chat/completions/{stream_id}/cancel", headers=auth_headers())
    assert response.status_code == 204
    response = await test_client.post("/v1/chat/completions/not-a-stream/cancel", headers=auth_headers())
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_detached_delivery_continues_once_and_replays_complete_result():
    redis = FakeRedisStreams()
    proceed = asyncio.Event()
    closed = []

    async def work():
        try:
            yield sse_frame("text_delta", "1", '{"text":"First"}')
            await proceed.wait()
            yield sse_frame("text_delta", "2", '{"text":"Final"}')
            yield sse_frame("message_stop", "3", '{}')
        finally:
            closed.append(True)

    execution = StreamExecution(
        stream_id="detached", tenant_id="firm", user_id="person",
        source=lambda: accumulate_stream(work(), stream_id="detached", redis=redis,
                                         tenant_id="firm", user_id="person", conversation_id="conversation"),
    )
    async with aclosing(execution.frames()) as reader:
        assert b"First" in await anext(reader)
    assert not execution.task.done()
    proceed.set()
    await asyncio.wait_for(asyncio.shield(execution.task), 2)
    replay = await read_events_after(redis, stream_id="detached", after_id=None)
    assert [item[1] for item in replay] == ["text_delta", "text_delta", "message_stop"]
    assert (await fetch_stream_meta(redis, stream_id="detached"))["status"] == "completed"
    assert closed == [True]


@pytest.mark.asyncio
async def test_explicit_cancellation_is_owned_idempotent_and_closes_execution():
    entered = asyncio.Event()
    closed = []

    async def work():
        try:
            entered.set()
            await asyncio.Event().wait()
            yield b"unreachable"
        finally:
            closed.append(True)

    execution = StreamExecution(stream_id="cancel", tenant_id="firm", user_id="person", source=work)
    await entered.wait()
    assert not cancel_execution("cancel", tenant_id="other", user_id="person")
    assert not cancel_execution("cancel", tenant_id="firm", user_id="other")
    assert not execution.task.done()
    assert cancel_execution("cancel", tenant_id="firm", user_id="person")
    assert cancel_execution("cancel", tenant_id="firm", user_id="person")
    with pytest.raises(asyncio.CancelledError):
        await execution.task
    assert closed == [True]


@pytest.mark.asyncio
async def test_slow_consumer_cannot_block_execution_or_accumulate_unbounded_memory():
    async def work():
        for index in range(100):
            yield sse_frame("text_delta", str(index), '{"text":"value"}')

    execution = StreamExecution(stream_id="slow", tenant_id="firm", user_id="person", source=work)
    await asyncio.wait_for(asyncio.shield(execution.task), 2)
    frames = [frame async for frame in execution.frames()]
    assert len(frames) <= 64
    assert b"DELIVERY_INTERRUPTED" in b"".join(frames)


@pytest.mark.asyncio
async def test_failed_producer_is_not_reported_as_completed():
    async def work():
        yield sse_frame("text_delta", "1", '{"text":"Partial"}')
        raise RuntimeError("private provider credentials must not reach delivery")

    execution = StreamExecution(stream_id="failure", tenant_id="firm", user_id="person", source=work)
    frames = b"".join([frame async for frame in execution.frames()])
    await execution.task
    assert b"EXECUTION_INTERRUPTED" in frames
    assert b"credentials" not in frames
    assert b"message_stop" not in frames


@pytest.mark.asyncio
@pytest.mark.parametrize("checkpoint_available", [True, False])
async def test_capability_intent_is_durable_before_execution(
    test_client, agent_registry, auth_context, mock_redis, monkeypatch, checkpoint_available,
):
    from sqlalchemy import select

    from cyrenza.models import ChatRequest, StreamingMessageSnapshotRow
    from cyrenza.pipeline.stream import run_pipeline
    from cyrenza.tools.registry import get_tool_registry
    from tests.test_pipeline import _stream

    factory = test_client._transport.app.state.session_factory_test
    registry = get_tool_registry()
    original = registry.execute
    inspected = []

    async def inspect_intent(**kwargs):
        async with factory() as reader:
            snapshot = await reader.scalar(select(StreamingMessageSnapshotRow).where(
                StreamingMessageSnapshotRow.message_id == kwargs["message_id"],
            ))
            assert snapshot is not None
            assert snapshot.tool_calls == [{"id": "read-deals", "name": "deal_context", "input": {"instruction": "List Deals."}}]
            inspected.append(True)
        return await original(**kwargs)

    monkeypatch.setattr(registry, "execute", inspect_intent)
    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", _stream([
        ("", [{"id": "read-deals", "name": "deal_context", "input": {"instruction": "List Deals."}}]),
        ("No Deals have been supplied.", None),
    ]))
    monkeypatch.setattr("cyrenza.pipeline.stream.record_usage", AsyncMock())
    monkeypatch.setattr("cyrenza.pipeline.stream._generate_title_inline", AsyncMock(return_value=None))
    if not checkpoint_available:
        monkeypatch.setattr("cyrenza.pipeline.stream_persistence.update_snapshot", AsyncMock(return_value=False))
    async with factory() as session:
        frames = [frame async for frame in run_pipeline(
            ChatRequest(workspace_id="test-ws-001", message="List Deals."),
            auth_context, agent_registry, session, mock_redis,
        )]
    assert inspected == ([True] if checkpoint_available else [])
    if not checkpoint_available:
        assert b"checkpoint_unavailable" in b"".join(frames)
        assert b"All LLM providers unavailable" not in b"".join(frames)


@pytest.mark.asyncio
@pytest.mark.parametrize("following_draft", [False, True])
async def test_ineligible_recovery_basis_does_not_break_normal_tool_completion(test_client, agent_registry, auth_context, mock_redis, monkeypatch, tmp_path, following_draft):
    from sqlalchemy import select

    from cyrenza.config import get_settings
    from cyrenza.models import ArtifactRow, ChatRequest
    from cyrenza.pipeline.stream import run_pipeline
    from tests.test_pipeline import _stream

    factory = test_client._transport.app.state.session_factory_test
    monkeypatch.setattr("cyrenza.pipeline.stream.continuation_basis", AsyncMock(side_effect=ValueError("Legacy result cannot be checkpointed")))
    rounds = [
        ("", [{"id":"read", "name":"deal_context", "input":{"instruction":"List Deals."}}]),
        ("There are no Deals in this workspace.", None),
    ]
    if following_draft:
        rounds.insert(1, (
            "This is a draft financing note for a controlled test. No lender proposals have been supplied, so rates, fees, maturity and covenants remain unknown. This note does not recommend a financing option or exercise investment authority. The professional must supply the relevant evidence before a supported recommendation can be prepared. The draft is not accepted work and its missing inputs remain explicit.",
            [{"id":"draft", "name":"professional_production", "input":{"instruction":"Produce the draft financing note.", "title":"Draft financing note", "format":"docx"}}],
        ))
        monkeypatch.setattr(get_settings(), "storage_backend", "local")
        monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
        monkeypatch.setattr("cyrenza.tools.create_artifact._should_run_synthesis", lambda _args: False)
        monkeypatch.setattr("cyrenza.tools.artifact_preview.generate_preview", AsyncMock(return_value=None))
    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", _stream(rounds))
    monkeypatch.setattr("cyrenza.pipeline.stream.record_usage", AsyncMock())
    monkeypatch.setattr("cyrenza.pipeline.stream._generate_title_inline", AsyncMock(return_value=None))
    async with factory() as session:
        output = b"".join([frame async for frame in run_pipeline(
            ChatRequest(workspace_id="test-ws-001", message="List Deals."), auth_context, agent_registry, session, mock_redis,
        )])
    assert b"There are no Deals in this workspace." in output
    assert b"internal_error" not in output
    if following_draft:
        async with factory() as session:
            artifacts = (await session.scalars(select(ArtifactRow))).all()
            assert len(artifacts) == 1
            assert artifacts[0].title == "Draft financing note"
            assert artifacts[0].review_status == "not_reviewed"
