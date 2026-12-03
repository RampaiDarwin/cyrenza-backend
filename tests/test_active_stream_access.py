"""A stream grant is rechecked between delivered frames, not frozen at open."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock

import pytest

from cyrenza.auth.middleware import AuthContext
from cyrenza.models import ConversationRow, UserRow, VaultFileRow, WorkspaceMemberRow
from cyrenza.pipeline.sse_accumulator import sse_frame
from tests.conftest import auth_headers
from tests.test_derived_context_access import READER, TENANT, WORKSPACE, seed_derived_result


@pytest.mark.asyncio
async def test_restarted_turn_keeps_checkpoint_evidence_in_live_revocation_checks(test_client):
    from cyrenza.models import ChatRequest
    from cyrenza.pipeline.events import content_block_delta, message_start, message_stop
    from cyrenza.pipeline.stream_execution import produce_stream

    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as writer:
        # This conversation has no historical source receipt. Its source is
        # known only through the restored private tool checkpoint.
        writer.add(ConversationRow(id="resumed-clean-conversation", tenant_id=TENANT, workspace_id=WORKSPACE, user_id=READER, title="Continuing"))
        await writer.commit()

    async def pipeline(**kwargs):
        yield message_start("resumed", "m", "assistant", "controlled", conversation_id="resumed-clean-conversation").to_sse()
        yield content_block_delta("resumed", 0, "text_delta", text="Allowed before revocation.").to_sse()
        async with factory() as writer:
            file = await writer.get(VaultFileRow, "receipt-file")
            file.access_level = "confidential"
            await writer.commit()
        yield content_block_delta("resumed", 0, "text_delta", text="REVOKED CHECKPOINT SECRET").to_sse()
        yield message_stop("resumed").to_sse()

    redis = AsyncMock()
    redis.xadd.side_effect = [f"{index}-0" for index in range(20)]
    output = b"".join([frame async for frame in produce_stream(
        body=ChatRequest(workspace_id=WORKSPACE, conversation_id="resumed-clean-conversation", message="Continue"),
        auth=AuthContext(tenant_id=TENANT, user_id=READER, role="user"), registry=None,
        worker_factory=factory, reader_factory=factory, redis=redis,
        stream_id="resumed", pipeline=pipeline,
        restart={"remaining_seconds":30, "authorization_references":[["vault", "receipt-file"]]},
    )])
    assert b"Allowed before revocation." in output
    assert b"ACCESS_REVOKED" in output
    assert b"REVOKED CHECKPOINT SECRET" not in output


@pytest.mark.asyncio
@pytest.mark.parametrize("revocation", ["file", "membership", "user"])
async def test_stream_stops_at_next_frame_using_a_fresh_transaction(test_client, revocation):
    from cyrenza.security.derived_access import guard_stream_output

    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    closed = []
    async def frames():
        try:
            yield sse_frame('text_delta', '1-0', json.dumps({'text': 'Previously permitted.'}))
            async with factory() as writer:
                if revocation == "file":
                    row = await writer.get(VaultFileRow, 'receipt-file')
                    row.access_level = 'confidential'
                elif revocation == "membership":
                    from sqlalchemy import delete
                    await writer.execute(delete(WorkspaceMemberRow).where(WorkspaceMemberRow.user_id == READER))
                else:
                    row = await writer.get(UserRow, READER)
                    row.status = 'suspended'
                await writer.commit()
            yield sse_frame('text_delta', '2-0', json.dumps({'text': 'MUST NOT BE DELIVERED'}))
            yield sse_frame('message_stop', '3-0', '{}')
        finally:
            closed.append(True)
    async with factory() as request_session:
        # Prime the old ORM identity map before revocation.
        await request_session.get(VaultFileRow, 'receipt-file')
        chunks = [frame async for frame in guard_stream_output(
            frames(), auth=AuthContext(tenant_id=TENANT, user_id=READER, role='user'),
            session_factory=factory, stream_id='controlled', conversation_id='receipt-conversation', workspace_id=WORKSPACE,
        )]
    output = b''.join(chunks)
    assert b'Previously permitted' in output
    assert b'MUST NOT BE DELIVERED' not in output
    assert b'ACCESS_REVOKED' in output
    assert b'"recoverable":false' in output.replace(b' ', b'')
    assert b'message_stop' in chunks[-1]
    assert closed == [True]


@pytest.mark.asyncio
async def test_authorization_outage_stops_output_without_claiming_revocation(test_client, monkeypatch):
    from cyrenza.security.derived_access import guard_stream_output
    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    monkeypatch.setattr('cyrenza.security.derived_access.require_material_access', AsyncMock(side_effect=RuntimeError('private database diagnostic')))
    async def frames():
        yield sse_frame('text_delta', '1-0', '{"text":"SECRET"}')
    output = b''.join([frame async for frame in guard_stream_output(frames(), auth=AuthContext(tenant_id=TENANT, user_id=READER), session_factory=factory, stream_id='controlled', conversation_id='receipt-conversation', workspace_id=WORKSPACE)])
    assert b'ACCESS_CHECK_FAILED' in output
    assert b'private database' not in output and b'SECRET' not in output


@pytest.mark.asyncio
async def test_new_evidence_in_recovery_snapshot_is_checked_before_next_output(test_client):
    from cyrenza.pipeline import stream_persistence as sp
    from cyrenza.security.derived_access import guard_stream_output
    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(VaultFileRow(id='newly-restricted', tenant_id=TENANT, workspace_id=WORKSPACE, filename='secret.txt', document_type='txt', size_bytes=1, storage_path='controlled', owner_id='test-user-123', status='ready', access_level='confidential'))
        await sp.start_snapshot(session=db, stream_id='controlled', tenant_id=TENANT, user_id=READER, conversation_id='receipt-conversation', message_id='new-answer', agent_id='assistant', model=None)
        await sp.update_snapshot(session=db, stream_id='controlled', content='', tool_calls=[{'result_content': '{"source_file_id":"newly-restricted"}'}], force=True)
        await db.commit()
    async def frames():
        yield sse_frame('text_delta', '1-0', '{"text":"NEW SECRET"}')
    output = b''.join([frame async for frame in guard_stream_output(frames(), auth=AuthContext(tenant_id=TENANT, user_id=READER), session_factory=factory, stream_id='controlled', conversation_id='receipt-conversation', workspace_id=WORKSPACE)])
    assert b'ACCESS_REVOKED' in output
    assert b'NEW SECRET' not in output


@pytest.mark.asyncio
async def test_stream_does_not_hold_a_read_transaction_while_waiting_for_generation(test_client):
    from cyrenza.security.derived_access import guard_stream_output
    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async def frames():
        yield sse_frame('message_start', '1-0', '{"message":{"conversation_id":"receipt-conversation"}}')
        # A write between frames is independently committed.
        async with factory() as db:
            row = await db.get(ConversationRow, 'receipt-conversation')
            row.title = 'Still available'
            await db.commit()
        yield sse_frame('text_delta', '2-0', '{"text":"Allowed"}')
    output = b''.join([frame async for frame in guard_stream_output(frames(), auth=AuthContext(tenant_id=TENANT, user_id=READER), session_factory=factory, stream_id='controlled', workspace_id=WORKSPACE)])
    assert b'Allowed' in output
    assert b'stream_error' not in output


@pytest.mark.asyncio
async def test_live_http_stream_rechecks_after_a_visible_frame(test_client, monkeypatch):
    import asyncio

    from cyrenza.app_utils import SSEResponse
    from cyrenza.pipeline.events import content_block_delta, message_start, message_stop

    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    closed = []
    delivered = asyncio.Event()
    original_send_response = SSEResponse.__call__

    async def send_response(self, scope, receive, send):
        async def observed_send(message):
            await send(message)
            if b'Allowed before revocation.' in message.get('body', b''):
                delivered.set()
        await original_send_response(self, scope, receive, observed_send)

    monkeypatch.setattr(SSEResponse, '__call__', send_response)
    async def pipeline(**kwargs):
        try:
            sid = kwargs["stream_id"]
            yield message_start(sid, 'answer', 'assistant', 'test-model', conversation_id='receipt-conversation').to_sse()
            yield content_block_delta(sid, 0, 'text_delta', text='Allowed before revocation.').to_sse()
            await asyncio.wait_for(delivered.wait(), 2)
            async with factory() as writer:
                file = await writer.get(VaultFileRow, 'receipt-file')
                file.access_level = 'confidential'
                await writer.commit()
            yield content_block_delta(sid, 0, 'text_delta', text='DENIED STREAM SECRET').to_sse()
            yield message_stop(sid).to_sse()
        finally:
            closed.append(True)
    redis = AsyncMock()
    redis.incr.return_value = 1
    redis.xadd.side_effect = [f'{i}-0' for i in range(20)]
    monkeypatch.setattr('cyrenza.routers.chat.get_redis', lambda: redis)
    monkeypatch.setattr('cyrenza.routers.chat.run_pipeline', pipeline)
    response = await test_client.post('/v1/chat/completions', headers=auth_headers(user_id=READER), json={"workspace_id":WORKSPACE, "conversation_id":"receipt-conversation", "message":"Continue", "stream":True})
    assert response.status_code == 200, response.text
    assert 'Allowed before revocation.' in response.text
    assert 'ACCESS_REVOKED' in response.text
    assert 'DENIED STREAM SECRET' not in response.text
    assert closed == [True]


@pytest.mark.asyncio
async def test_private_tool_basis_is_checked_without_leaking_identity(test_client):
    from cyrenza.pipeline.events import tool_result_event
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.security.derived_access import guard_stream_output

    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    references = set()
    event = tool_result_event('s', 'tool', 'vault_evidence', {}, '', False, 0, presentation={'kind':'resource','title':'Unsafe result','reference':{'kind':'tabular','id':'receipt-table','title':'Terms','href':'/tabular/receipt-table'}})
    event.data['_authorization_references'] = [['vault','private-missing-source']]
    async def frames():
        yield event.to_sse()
    output = b''.join([frame async for frame in guard_stream_output(project_public_stream(frames(), material_references=references), auth=AuthContext(tenant_id=TENANT,user_id=READER),session_factory=factory,stream_id='s',conversation_id='receipt-conversation',references=references, read_snapshot=False)])
    assert b'ACCESS_REVOKED' in output
    assert b'Unsafe result' not in output
    assert b'private-missing-source' not in output


@pytest.mark.asyncio
async def test_nonstreaming_response_withholds_material_collected_before_revocation(test_client, monkeypatch):
    from cyrenza.models import ChatRequest
    from cyrenza.pipeline import stream
    from cyrenza.pipeline.events import content_block_delta, message_start

    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async def pipeline(*args):
        yield message_start('sync', 'answer', 'assistant', 'test', conversation_id='receipt-conversation').to_sse()
        yield content_block_delta('sync', 0, 'text_delta', text='Previously collected secret.').to_sse()
        async with factory() as writer:
            file = await writer.get(VaultFileRow, 'receipt-file')
            file.access_level = 'confidential'
            await writer.commit()
        yield content_block_delta('sync', 0, 'text_delta', text='Another secret.').to_sse()
    monkeypatch.setattr(stream, 'run_pipeline', pipeline)
    async with factory() as session:
        result = await stream.run_pipeline_sync(ChatRequest(workspace_id=WORKSPACE,conversation_id='receipt-conversation',message='Continue'), AuthContext(tenant_id=TENANT,user_id=READER), None,session,None)
    assert result.content == '' and result.results == []
    assert result.stop_reason == 'error'
    assert result.error == 'Access to this response is no longer available.'


@pytest.mark.asyncio
async def test_replay_guard_stops_between_replayed_events(test_client, monkeypatch):
    from cyrenza.routers import chat

    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async def replay(**kwargs):
        yield sse_frame('text_delta', '1-0', '{"text":"REPLAY BEFORE"}')
        async with factory() as writer:
            file = await writer.get(VaultFileRow, 'receipt-file')
            file.access_level = 'confidential'
            await writer.commit()
        yield sse_frame('text_delta', '2-0', '{"text":"REPLAY AFTER"}')
    monkeypatch.setattr(chat, '_resume_generator', replay)
    async with factory() as request:
        result = b''.join([frame async for frame in chat._guard_resumed_stream(auth=AuthContext(tenant_id=TENANT,user_id=READER), session=request, redis=None,stream_id='test',meta={'conversation_id':'receipt-conversation'},last_event_id=None)])
    assert b'REPLAY BEFORE' in result
    assert b'REPLAY AFTER' not in result
    assert b'ACCESS_REVOKED' in result


@pytest.mark.asyncio
async def test_consumer_cancellation_closes_the_producer(test_client):
    from cyrenza.security.derived_access import guard_stream_output
    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    closed = []
    async def frames():
        try:
            yield sse_frame('text_delta', '1-0', '{"text":"A"}')
            yield sse_frame('text_delta', '2-0', '{"text":"B"}')
        finally:
            closed.append(True)
    guarded = guard_stream_output(frames(),auth=AuthContext(tenant_id=TENANT,user_id=READER),session_factory=factory,stream_id='test',conversation_id='receipt-conversation')
    await anext(guarded)
    await guarded.aclose()
    assert closed == [True]


@pytest.mark.asyncio
async def test_resume_keepalive_without_id_is_preserved_and_rechecks_access(test_client):
    from cyrenza.security.derived_access import guard_stream_output
    await seed_derived_result(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async def frames():
        yield b'event: ping\ndata: {}\n\n'
        async with factory() as writer:
            row = await writer.get(UserRow, READER)
            row.status = 'suspended'
            await writer.commit()
        yield b'event: ping\ndata: {}\n\n'
    chunks = [frame async for frame in guard_stream_output(frames(),auth=AuthContext(tenant_id=TENANT,user_id=READER),session_factory=factory,stream_id='test',conversation_id='receipt-conversation')]
    assert chunks[0] == b'event: ping\ndata: {}\n\n'
    assert b'ACCESS_REVOKED' in chunks[1]
