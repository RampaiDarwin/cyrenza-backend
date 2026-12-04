"""Authenticated Assistant streaming over authoritative CRE actions."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
from cyrenza.llm.registry import get_model
from cyrenza.models import (
    ChatRequest,
    TenantRow,
    UserRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.pipeline.stream import run_pipeline

pytestmark = pytest.mark.usefixtures("controlled_prose_review")


@pytest.fixture
async def pipeline_actor(db_session,seed_storage_identity):
    await seed_storage_identity(db_session,tenant_id="test-tenant-456",user_id="test-user-123",workspace_id="test-ws")


def _events(frames: list[bytes]) -> list[dict]:
    result = []
    for frame in frames:
        event = {}
        for line in frame.decode().splitlines():
            if line.startswith("event: "):
                event["event"] = line[7:]
            elif line.startswith("data: "):
                event["data"] = json.loads(line[6:])
        if event:
            result.append(event)
    return result


def test_direct_vault_citation_projection_uses_returned_file_marker_only():
    from cyrenza.pipeline.stream import _compact_tool_result_for_turn_log

    direct = {"files": [{"file_id": "file-one", "filename": "Proposal.txt",
        "mode": "single_file", "content": "[SRC:file-one:file-one:0]\nfilename: Proposal.txt\n\nTerm: 24 months."}]}
    assert _compact_tool_result_for_turn_log("vault_evidence", direct) == [{
        "chunk_id": "file-one", "source_file_id": "file-one",
        "filename": "Proposal.txt", "page": 0, "section_path": "whole document",
        "preview": "Term: 24 months."}]
    forged = {"files": [{**direct["files"][0], "file_id": "other-file"}]}
    assert _compact_tool_result_for_turn_log("vault_evidence", forged) == []


async def _provider(text: str, calls: list[dict] | None = None):
    if text:
        yield BlockStart(block_type="text", block_id="text")
        yield BlockDelta(delta_type="text_delta", text=text)
        yield BlockStop()
    for call in calls or []:
        yield BlockStart(block_type="tool_use", block_id=call["id"], tool_name=call["name"])
        yield BlockDelta(delta_type="input_json_delta", partial_json=json.dumps(call["input"]))
        yield BlockStop()
    yield MessageEnd(
        stop_reason="tool_use" if calls else "end_turn",
        input_tokens=20,
        output_tokens=10,
    )


@pytest.mark.asyncio
async def test_queued_table_is_visible_then_settled_before_next_model_round(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    presentation = {'kind': 'resource', 'title': 'Source comparison',
                    'reference': {'kind': 'tabular', 'id': 'settling-table', 'title': 'Source comparison'}}
    queued = ToolResult.success({'tabular_id': 'settling-table', 'rows': [], 'columns': [], 'cells': [],
        'execution': {'run_id': 'settling-run', 'status': 'queued'}}, presentation=presentation)
    completed = ToolResult.success({'tabular_id': 'settling-table', 'rows': [], 'columns': [], 'cells': [],
        'execution': {'run_id': 'settling-run', 'status': 'completed'}}, presentation=presentation)
    observed = []
    calls = 0

    async def settle(result, ctx):
        assert result is queued and ctx.enforce_authorization
        assert any(event['event'] == 'result' for event in observed)
        return completed

    async def provider(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _provider('', [{'id': 'table-action', 'name': 'tabular',
                'input': {'instruction': 'Compare the supplied sources.'}}]), get_model('claude-sonnet-4-6'), 'anthropic'
        receipts = kwargs['messages'][-1]['content']
        assert receipts[0]['tool_use_id'] == 'table-action'
        assert '"status": "completed"' in receipts[0]['content']
        assert '"status": "queued"' not in receipts[0]['content']
        return _provider('The comparison is saved.'), get_model('claude-sonnet-4-6'), 'anthropic'

    with patch('cyrenza.pipeline.stream.stream_with_fallback', side_effect=provider), \
         patch('cyrenza.pipeline.stream.record_usage', new_callable=AsyncMock), \
         patch('cyrenza.pipeline.stream.continuation_basis', AsyncMock(side_effect=ValueError('Controlled timing receipt only'))), \
         patch('cyrenza.pipeline._chat_reviewer.review_basis', AsyncMock(return_value={
             'execution_receipts': [{'capability': 'tabular', 'failed': False}]})), \
         patch('cyrenza.tools.review_tools.TabularAssistantTool.execute', AsyncMock(return_value=queued)), \
         patch('cyrenza.pipeline._tool_execution._settle_tabular_result', side_effect=settle):
        async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message='Compare the sources.', workspace_id='test-ws'),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis)):
            observed.extend(_events([frame]))
    assert calls == 2
    results = [event['data'] for event in observed if event['event'] == 'result']
    assert len(results) == 2 and len({result['result_id'] for result in results}) == 1
    assert all(result['presentation']['reference']['id'] == 'settling-table' for result in results)
    assert next(event['data'] for event in observed if event['event'] == 'message_stop')['stop_reason'] == 'end_turn'


def _stream(rounds: list[tuple[str, list[dict] | None]]):
    model = get_model("claude-sonnet-4-6")
    count = 0

    async def call(**_kwargs):
        nonlocal count
        text, tools = rounds[count]
        count += 1
        return _provider(text, tools), model, "anthropic"

    call.count = lambda: count
    return call


@pytest.mark.asyncio
@pytest.mark.parametrize('boundary', ['call_setup', 'mid_stream'])
async def test_exhausted_provider_after_a_tool_is_saved_and_terminated_as_failure(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context, boundary,
):
    from cyrenza.models import MessageRow
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    calls = 0
    model = get_model('claude-sonnet-4-6')

    async def interrupted():
        yield BlockStart(block_type='text', block_id='text')
        raise RuntimeError('controlled provider outage')

    async def provider(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _provider('', [{'id': 'read', 'name': 'vault_evidence', 'input': {
                'instruction': 'Read the supplied proposal.'}}]), model, 'anthropic'
        if boundary == 'call_setup':
            raise RuntimeError('controlled provider outage')
        return interrupted(), model, 'anthropic'

    async def no_wait(*args):
        if False:
            yield b''

    with patch('cyrenza.pipeline.stream.stream_with_fallback', side_effect=provider), \
         patch('cyrenza.pipeline.stream._sleep_with_keepalive', no_wait), \
         patch('cyrenza.pipeline.stream.record_usage', new_callable=AsyncMock), \
         patch('cyrenza.tools.vault_evidence.VaultEvidenceTool.execute', AsyncMock(
             return_value=ToolResult.success({'content': 'Lender: Alpha Bank.'}))):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message='Read the proposal and explain it.', workspace_id='test-ws'),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis))]
    events = _events(frames)
    assert calls == 4  # one successful tool round, then three bounded attempts
    assert any(event['event'] == 'stream_error' for event in events)
    assert next(event['data'] for event in events if event['event'] == 'message_stop')['stop_reason'] == 'error'
    saved = await db_session.scalar(select(MessageRow).where(MessageRow.role == 'assistant'))
    assert saved is not None
    assert saved.metadata_['stop_reason'] == 'error'


@pytest.mark.asyncio
async def test_forced_final_explanation_starts_with_current_selected_results(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    basis = {'current_tables': [{'tabular_id': 'controlled-table', 'exception_count': 0, 'omitted_rows': 0,
        'rows': [{'label': 'Current subject', 'values': {'rent': 32328},
                  'cells': {'rent': {'execution_status': 'completed'}}, 'sources': {}}]}],
        'saved_documents': [{'saved': True, 'available_to_actor': True, 'stale': False, 'filename': 'comparison.pdf'}],
        'execution_receipts': [{'capability': 'vault_evidence', 'failed': False,
                                'result': 'Abandoned historical 36-month question.'}]}
    calls = 0
    async def provider(**kwargs):
        nonlocal calls
        calls += 1
        if calls <= 8:
            return _provider('', [{'id': f'read-{calls}', 'name': 'vault_evidence',
                'input': {'instruction': f'Read supplied source {calls}.'}}]), get_model('claude-sonnet-4-6'), 'anthropic'
        assert kwargs['tools'] is None
        assert len(kwargs['messages']) == 1
        content = kwargs['messages'][0]['content']
        assert '<current_authorized_results>' in content and 'comparison.pdf' in content
        assert '32328' in content and '36-month' not in content
        return _provider('The sourced comparison and document are saved.'), get_model('claude-sonnet-4-6'), 'anthropic'
    with patch('cyrenza.pipeline.stream.stream_with_fallback', side_effect=provider), \
         patch('cyrenza.pipeline._chat_reviewer.review_basis', AsyncMock(return_value=basis)), \
         patch('cyrenza.pipeline.stream._generate_title_inline', AsyncMock(return_value=None)), \
         patch('cyrenza.pipeline.stream.record_usage', new_callable=AsyncMock), \
         patch('cyrenza.tools.vault_evidence.VaultEvidenceTool.execute', AsyncMock(return_value=ToolResult.success({'content': 'Source read.'}))):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message='Explain the current comparison.', workspace_id='test-ws'),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis))]
    assert calls == 9
    assert next(event['data'] for event in _events(frames) if event['event'] == 'message_stop')['stop_reason'] == 'end_turn'


@pytest.mark.asyncio
async def test_completed_result_explanation_repairs_from_current_basis_in_the_existing_retry(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from copy import deepcopy

    from cyrenza.pipeline.public_stream import project_public_stream

    basis = {'user_and_context': [{'role': 'user', 'content': 'Keep the recommendation cost-only.'}],
        'current_tables': [{'tabular_id': 'table', 'exception_count': 0, 'omitted_rows': 0,
            'rows': [{'label': 'Alpha', 'values': {'cost': 122500},
                'cells': {'cost': {'execution_status': 'completed', 'is_stale': False}}, 'sources': {}}]}],
        'saved_documents': [{'artifact_id': 'document', 'saved': True, 'available_to_actor': True, 'stale': False}],
        'execution_receipts': [{'capability': 'professional_production', 'artifact_id': 'document', 'saved': True}]}
    rounds = _stream([('The saving is 9.3%.', None), ('The current recommendation document is saved.', None)])
    inputs = []
    async def provider(**kwargs):
        inputs.append(deepcopy(kwargs['messages']))
        return await rounds(**kwargs)
    with patch('cyrenza.pipeline.stream.stream_with_fallback', side_effect=provider), \
         patch('cyrenza.pipeline._chat_reviewer.review_basis', AsyncMock(return_value=basis)), \
         patch('cyrenza.pipeline.stream._generate_title_inline', AsyncMock(return_value=None)), \
         patch('cyrenza.pipeline.stream.record_usage', new_callable=AsyncMock):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message='Explain the current revised recommendation.', workspace_id='test-ws'),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis))]
    assert rounds.count() == 2
    assert len(inputs[1]) == 1 and inputs[1][0]['role'] == 'user'
    assert '<current_authorized_results>' in inputs[1][0]['content']
    assert 'Keep the recommendation cost-only.' in inputs[1][0]['content']
    assert 'The saving is 9.3%.' not in inputs[1][0]['content']
    events = _events(frames)
    assert next(event['data'] for event in events if event['event'] == 'message_stop')['stop_reason'] == 'end_turn'
    assert '9.3%' not in ''.join(str(event['data'].get('text', '')) for event in events if event['event'] == 'text_delta')


@pytest.mark.asyncio
async def test_outward_work_explanation_and_elapsed_time_survive_reload(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.models import MessageRow
    from cyrenza.pipeline.presentation import project_assistant_message_metadata
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    note = "I will read the supplied proposal."
    provider = _stream([(note, [{"id": "read", "name": "vault_evidence", "input": {"instruction": "Read the proposal."}}]),
                        ("The proposal names Alpha Bank.", None)])
    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=provider), \
         patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock), \
         patch("cyrenza.tools.vault_evidence.VaultEvidenceTool.execute", AsyncMock(return_value=ToolResult.success({"content": "Lender: Alpha Bank."}))):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message="Read this proposal.", workspace_id="test-ws"),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis))]
    terminal = next(event["data"] for event in _events(frames) if event["event"] == "message_stop")
    saved = await db_session.scalar(select(MessageRow).where(MessageRow.role == "assistant"))
    metadata = project_assistant_message_metadata(saved.metadata_)
    assert terminal["metadata"] == metadata
    assert metadata["work_notes"] == [note]
    assert metadata["duration_ms"] >= 0
    assert "thinking_content" not in terminal["metadata"]
    assert "tool_calls" not in terminal["metadata"]


@pytest.mark.asyncio
@pytest.mark.parametrize("material_state", [
    "conversation_working_material", "authoritative_professional_work", "authoritative_deal_work",
])
async def test_saved_document_is_one_result_live_and_reloaded_regardless_of_internal_ownership(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context, material_state,
):
    from cyrenza.models import ArtifactRow, MessageRow
    from cyrenza.pipeline.presentation import project_assistant_results
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    data = {
        "artifact_id": "saved-comparison", "title": "Lender comparison", "format": "docx",
        "filename": "lender-comparison.docx", "size_bytes": 2000,
        "download_url": "/v1/artifacts/saved-comparison/download", "material_state": material_state,
    }

    async def produce(args, ctx):
        ctx.db.add(ArtifactRow(
            id=data["artifact_id"], tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
            conversation_id=ctx.conversation_id, message_id=ctx.message_id,
            title=data["title"], format=data["format"], size_bytes=data["size_bytes"],
            download_url=data["download_url"], storage_path="controlled.docx",
            metadata_={"material_state": material_state},
        ))
        await ctx.db.commit()
        return ToolResult.success(data)

    provider = _stream([("", [{"id": "produce", "name": "professional_production", "input": {
        "instruction": "Produce the comparison.", "title": "Lender comparison", "format": "docx",
    }}]), ("The lender comparison is saved.", None)])
    with patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=provider), \
         patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock), \
         patch("cyrenza.tools.professional_production.ProfessionalProductionTool.execute", AsyncMock(side_effect=produce)):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message="Produce a comparison document.", workspace_id="test-ws"),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis))]
    live = [event["data"] for event in _events(frames) if event["event"] == "result"]
    saved = await db_session.scalar(select(MessageRow).where(MessageRow.role == "assistant"))
    restored = project_assistant_results(saved.tool_calls)
    assert len(live) == len(restored) == 1
    assert {key: live[0][key] for key in ("result_id", "kind", "document")} == restored[0]
    assert live[0]["document"]["artifact_id"] == data["artifact_id"]
    assert "material_state" not in json.dumps(live)
    assert live[0]["document"]["actions"] == []


@pytest.mark.asyncio
async def test_basic_message_streams_as_one_cyrenza(
    pipeline_actor,
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
) -> None:
    mocked = _stream([("A cap rate is NOI divided by value.", None)])
    request = ChatRequest(message="What is a cap rate?", workspace_id="test-ws")
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mocked),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
    ):
        frames = [
            frame
            async for frame in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            )
        ]
    parsed = _events(frames)
    kinds = {item["event"] for item in parsed}
    assert {"message_start", "content_block_delta", "message_delta", "message_stop"} <= kinds
    start = next(item for item in parsed if item["event"] == "message_start")
    assert start["data"]["message"]["agent_id"] == "assistant"
    assert start["data"]["message"]["agent_name"] == "Assistant"
    assert "plan_mode" not in start["data"]["message"]


@pytest.mark.asyncio
async def test_uncomputed_hold_period_cannot_stream_even_if_model_reviewer_approves(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    call = {"id": "read-once", "name": "vault_evidence", "input": {"instruction": "Read the 24-month proposal."}}
    provider = _stream([("", [call]), ("The lower rate wins after month 18.", None),
        ("The 24-month proposal is available for review; no crossover has been established.", None)])
    action = AsyncMock(return_value=ToolResult.success({"content": "Loan term: 24 months; fixed rate: 6.00%."}))
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=provider),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
        patch("cyrenza.tools.vault_evidence.VaultEvidenceTool.execute", action),
    ):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message="Review the 24-month loan proposal.", workspace_id="test-ws"),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis,
        ))]
    wire = b"".join(frames)
    assert b"month 18" not in wire
    assert b"no crossover has been established" in wire
    action.assert_awaited_once()
    from cyrenza.models import MessageRow, StreamingMessageSnapshotRow

    saved = await db_session.scalar(select(MessageRow).where(MessageRow.role == "assistant"))
    assert "month 18" not in saved.content
    for snapshot in (await db_session.scalars(select(StreamingMessageSnapshotRow))).all():
        assert "month 18" not in snapshot.content


@pytest.mark.asyncio
@pytest.mark.parametrize("correction_passes", [True, False])
async def test_unsupported_prose_is_withheld_from_stream_reload_and_snapshot(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context, correction_passes,
):
    from cyrenza.models import MessageRow, StreamingMessageSnapshotRow
    from cyrenza.pipeline._chat_reviewer import ChatReviewVerdict
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    bad = "Alpha becomes cheaper before month 18."
    good = "The stated Alpha cost is USD 140,000; the stated Beta cost is USD 135,000."
    call = {"id": "read-once", "name": "vault_evidence", "input": {"instruction": "Read the proposals."}}
    provider = _stream([("", [call]), (bad, None), (good, None)])
    verdicts = [ChatReviewVerdict(issues=[{"rationale": "No verified break-even calculation exists."}]),
        ChatReviewVerdict(passed=correction_passes, review_status="passed" if correction_passes else "not_reviewed")]
    action = AsyncMock(return_value=ToolResult.success({"content": "Alpha cost USD 140,000; Beta cost USD 135,000."}))
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=provider),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
        patch("cyrenza.tools.vault_evidence.VaultEvidenceTool.execute", action),
        patch("cyrenza.pipeline._chat_reviewer.review_chat_response", AsyncMock(side_effect=verdicts)),
    ):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message="Compare the proposals.", workspace_id="test-ws"),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis,
        ))]
    assert bad.encode() not in b"".join(frames)
    action.assert_awaited_once()
    saved = await db_session.scalar(select(MessageRow).where(MessageRow.role == "assistant"))
    assert bad not in saved.content
    assert (good in saved.content) == correction_passes
    assert saved.stop_reason == ("end_turn" if correction_passes else "error")
    for snapshot in (await db_session.scalars(select(StreamingMessageSnapshotRow))).all():
        assert bad not in snapshot.content


@pytest.mark.asyncio
@pytest.mark.parametrize("unexpected_final_call", [False, True])
async def test_repeated_failures_end_with_assistant_explanation_and_incomplete_state(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context, unexpected_final_call,
):
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    calls = [{"id": f"failed-{i}", "name": "professional_production", "input": {
        "instruction": "Produce the recommendation.", "title": "Recommendation", "format": "docx",
    }} for i in range(3)]
    unused = {"id": "not-executed", "name": "professional_production", "input": calls[0]['input']}
    provider = _stream([("", [calls[0]]), ("", [calls[1]]), ("", [calls[2], unused])] + [
        ("The comparison is available, but no document was saved because document storage is unavailable.",
         [unused] if unexpected_final_call else None),
    ])
    requests = []

    async def recorded(**kwargs):
        requests.append(kwargs)
        return await provider(**kwargs)

    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=recorded),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
        patch("cyrenza.tools.professional_production.ProfessionalProductionTool.execute", AsyncMock(
            return_value=ToolResult.error("PRIVATE_STORAGE_DIAGNOSTIC"))),
    ):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message="Produce the recommendation document.", workspace_id="test-ws"),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis,
        ))]
    parsed = _events(frames)
    text = ''.join(item['data'].get('text', '') for item in parsed if item['event'] == 'text_delta')
    assert 'no document was saved' in text
    assert requests[-1]['tools'] is None
    results = next(
        message['content']
        for message in reversed(requests[-1]['messages'])
        if isinstance(message.get('content'), list)
        and any(isinstance(item, dict) and item.get('tool_use_id') == 'not-executed'
                for item in message['content'])
    )
    assert 'Current verified result status' in requests[-1]['messages'][-1]['content']
    assert any(item.get('tool_use_id') == 'not-executed' and item['is_error'] for item in results)
    assert len(requests) == 4
    assert any(item['event'] == 'warning' and item['data']['code'] == 'work_incomplete' for item in parsed)
    assert next(item for item in parsed if item['event'] == 'message_stop')['data']['stop_reason'] == 'error'
    assert b'PRIVATE_STORAGE_DIAGNOSTIC' not in b''.join(frames)
    assert b'professional_production' not in b''.join(frames)
    assert b'tools=None' not in b''.join(frames)
    assert any(item['event'] == 'warning' and item['data']['code'] == 'max_rounds_tool_use_dropped'
               for item in parsed) == unexpected_final_call
    from cyrenza.models import MessageRow

    saved = await db_session.scalar(select(MessageRow).where(MessageRow.role == 'assistant'))
    assert saved.stop_reason == 'error'
    assert 'no document was saved' in saved.content


@pytest.mark.asyncio
async def test_exhausted_action_budget_cannot_publish_a_future_production_promise(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.models import MessageRow
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    promise = 'Producing the revised recommendation document now.'
    provider = _stream([('', [{'id': 'read-source', 'name': 'vault_evidence',
        'input': {'instruction': 'Read the supplied proposals.'}}]), (promise, None), (promise, None)])
    with (
        patch('cyrenza.pipeline.stream.MAX_TOOL_ROUNDS', 1),
        patch('cyrenza.pipeline.stream.stream_with_fallback', side_effect=provider),
        patch('cyrenza.pipeline.stream.record_usage', new_callable=AsyncMock),
        patch('cyrenza.tools.vault_evidence.VaultEvidenceTool.execute', AsyncMock(
            return_value=ToolResult.success({'files': [], 'count': 0}))) as read,
    ):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message='Prepare the recommendation document.', workspace_id='test-ws'),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis,
        ))]
    assert provider.count() == 3  # One real action, then the existing bounded final repair.
    read.assert_awaited_once()
    assert promise.encode() not in b''.join(frames)
    parsed = _events(frames)
    assert any(item['event'] == 'warning' and item['data']['code'] == 'work_incomplete' for item in parsed)
    assert next(item for item in parsed if item['event'] == 'message_stop')['data']['stop_reason'] == 'error'
    saved = await db_session.scalar(select(MessageRow).where(MessageRow.role == 'assistant'))
    assert saved.stop_reason == 'error' and promise not in saved.content


@pytest.mark.asyncio
async def test_repeated_unperformed_production_announcement_stops_incomplete(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.models import MessageRow
    from cyrenza.pipeline.public_stream import project_public_stream

    promise = 'Producing the recommendation document now.'
    provider = _stream([(promise, None), (promise, None),
        ('The requested document was not produced. No production action was completed.', None)])
    with patch('cyrenza.pipeline.stream.stream_with_fallback', side_effect=provider), \
         patch('cyrenza.pipeline.stream.record_usage', new_callable=AsyncMock):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message='Produce the recommendation document.', workspace_id='test-ws'),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis,
        ))]
    parsed = _events(frames)
    assert provider.count() == 3  # Existing one remediation, then honest final account.
    assert next(item for item in parsed if item['event'] == 'message_stop')['data']['stop_reason'] == 'error'
    text = ''.join(item['data'].get('text', '') for item in parsed if item['event'] == 'text_delta')
    assert 'document was not produced' in text
    saved = await db_session.scalar(select(MessageRow).where(MessageRow.role == 'assistant'))
    assert saved.stop_reason == 'error'


@pytest.mark.asyncio
async def test_failed_work_corrects_uncomputed_final_claim_without_repeating_actions(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    calls = [{"id": f"failed-{i}", "name": "professional_production", "input": {
        "instruction": "Produce the recommendation.", "title": "Recommendation", "format": "docx",
    }} for i in range(3)]
    provider = _stream([("", [call]) for call in calls] + [
        ("The document is unavailable. The comparison reverses after month 18.", None),
        ("The document could not be saved. Available results remain for review.", None),
    ])
    requests = []

    async def recorded(**kwargs):
        requests.append(kwargs)
        return await provider(**kwargs)

    action = AsyncMock(return_value=ToolResult.error("Controlled storage failure"))
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=recorded),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
        patch("cyrenza.tools.professional_production.ProfessionalProductionTool.execute", action),
    ):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message="Produce the recommendation document.", workspace_id="test-ws"),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis,
        ))]
    wire = b"".join(frames)
    assert b"month 18" not in wire
    assert b"document could not be saved" in wire
    assert len(requests) == 5
    assert requests[-1]["tools"] is None and requests[-2]["tools"] is None
    assert action.await_count == 3
    from cyrenza.models import MessageRow

    saved = await db_session.scalar(select(MessageRow).where(MessageRow.role == "assistant"))
    assert saved.stop_reason == "error"
    assert "month 18" not in saved.content


@pytest.mark.asyncio
async def test_single_failed_document_with_honest_answer_still_ends_incomplete(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.models import MessageRow
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    call = {"id": "failed-document", "name": "professional_production", "input": {
        "instruction": "Produce the recommendation.", "title": "Recommendation", "format": "pdf",
    }}
    provider = _stream([("", [call]),
        ("The requested document could not be saved. The supported table remains available for review.", None)])
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=provider),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
        patch("cyrenza.tools.professional_production.ProfessionalProductionTool.execute",
              AsyncMock(return_value=ToolResult.error("Storage unavailable", code="document_storage_unavailable"))),
    ):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message="Produce the recommendation document.", workspace_id="test-ws"),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis,
        ))]
    parsed = _events(frames)
    assert any(item["event"] == "warning" and item["data"]["code"] == "work_incomplete"
               for item in parsed)
    assert next(item for item in parsed if item["event"] == "message_stop")["data"]["stop_reason"] == "error"
    saved = await db_session.scalar(select(MessageRow).where(MessageRow.role == "assistant"))
    assert saved.stop_reason == "error"
    assert "could not be saved" in saved.content


@pytest.mark.asyncio
async def test_storage_failure_stops_more_document_actions_in_same_turn(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    call = {"id": "failed-document", "name": "professional_production", "input": {
        "instruction": "Produce the recommendation.", "title": "Recommendation", "format": "pdf",
    }}
    provider = _stream([("", [call]),
        ("The document could not be saved because storage is unavailable. The table remains available for review.", None)])
    requests = []

    async def recorded(**kwargs):
        requests.append(kwargs)
        return await provider(**kwargs)

    action = AsyncMock(return_value=ToolResult.error(
        "Document saving could not be confirmed.", code="document_storage_unavailable"))
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=recorded),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
        patch("cyrenza.tools.professional_production.ProfessionalProductionTool.execute", action),
    ):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message="Produce the recommendation PDF.", workspace_id="test-ws"),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis,
        ))]
    assert action.await_count == 1
    assert len(requests) == 2 and requests[-1]["tools"] is None
    assert b"document could not be saved" in b"".join(frames)
    assert next(item for item in _events(frames) if item["event"] == "message_stop")["data"]["stop_reason"] == "error"


@pytest.mark.asyncio
async def test_incomplete_table_basis_stops_document_retries_and_names_missing_input(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    call = {"id": "document-on-incomplete-table", "name": "professional_production", "input": {
        "instruction": "Produce the comparison recommendation.", "title": "Lender recommendation", "format": "pdf",
    }}
    provider = _stream([("", [call]),
        ("Beta's origination fee has not been supplied. I can show the supported terms, "
         "but cannot finish the cost comparison or recommendation document until the lender confirms it.", None)])
    requests = []

    async def recorded(**kwargs):
        requests.append(kwargs)
        return await provider(**kwargs)

    action = AsyncMock(return_value=ToolResult.error(
        "The comparison is not ready for a document: Beta Bank — Origination Fee is required",
        code="incomplete_basis"))
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=recorded),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
        patch("cyrenza.tools.professional_production.ProfessionalProductionTool.execute", action),
    ):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message="Compare the proposals and prepare a recommendation PDF.", workspace_id="test-ws"),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis,
        ))]
    rendered = b"".join(frames)
    action.assert_awaited_once()
    assert len(requests) == 2 and requests[-1]["tools"] is None
    assert b"origination fee has not been supplied" in rendered
    assert b"document is ready" not in rendered
    assert any(item["event"] == "warning" and item["data"]["code"] == "work_incomplete"
               for item in _events(frames))
    assert next(item for item in _events(frames) if item["event"] == "message_stop")["data"]["stop_reason"] == "error"


@pytest.mark.asyncio
async def test_source_confirmed_missing_tabular_term_stops_same_turn_rework(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context,
):
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.tools.base import ToolResult

    call = {"id": "unconfirmed-fee", "name": "tabular", "input": {
        "instruction": "Revise the lender comparison using the same source.",
    }}
    provider = _stream([("", [call]),
        ("Beta Bank's origination fee remains unconfirmed in the lender proposal. "
         "The available comparison is retained, but I cannot finish its ranking or document "
         "until the lender supplies a confirmed fee.", None)])
    requests = []

    async def recorded(**kwargs):
        requests.append(kwargs)
        return await provider(**kwargs)

    action = AsyncMock(return_value=ToolResult.error(
        "Beta Bank — Origination Fee: to be confirmed by the lender.",
        code="incomplete_basis"))
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=recorded),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
        patch("cyrenza.tools.review_tools.TabularAssistantTool.execute", action),
    ):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message="Compare the proposals and prepare a recommendation.", workspace_id="test-ws"),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis,
        ))]
    rendered = b"".join(frames)
    action.assert_awaited_once()
    assert len(requests) == 2 and requests[-1]["tools"] is None
    assert b"remains unconfirmed" in rendered
    assert b"document is ready" not in rendered
    assert next(item for item in _events(frames) if item["event"] == "message_stop")["data"]["stop_reason"] == "error"


@pytest.mark.asyncio
async def test_domain_action_executes_and_streams_one_working_log_item(
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
) -> None:
    db_session.add_all(
        [
            TenantRow(
                id=auth_context.tenant_id,
                name="Test Tenant",
                slug="test-tenant-pipeline",
            ),
            UserRow(
                id=auth_context.user_id,
                tenant_id=auth_context.tenant_id,
                email="pipeline-test@cyrenza.com",
                role="user",
            ),
            WorkspaceRow(
                id="test-ws-001",
                tenant_id=auth_context.tenant_id,
                name="Pipeline Workspace",
                slug="pipeline-workspace",
                owner_id=auth_context.user_id,
                is_personal=True,
            ),
            WorkspaceMemberRow(
                id="test-pipeline-member",
                tenant_id=auth_context.tenant_id,
                workspace_id="test-ws-001",
                user_id=auth_context.user_id,
                role="owner",
            ),
        ]
    )
    await db_session.commit()
    mocked = _stream(
        [
            ("", [{"id": "context", "name": "deal_context", "input": {"instruction": "List the Deals."}}]),
            ("There are no Deals in this workspace.", None),
        ]
    )
    request = ChatRequest(message="List Deals.", workspace_id="test-ws-001")
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mocked),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
    ):
        frames = [
            frame
            async for frame in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            )
        ]
    parsed = _events(frames)
    starts = [item for item in parsed if item["event"] == "content_block_start"]
    assert any(item["data"].get("content_block", {}).get("name") == "deal_context" for item in starts)
    results = [item for item in parsed if item["event"] == "tool_result"]
    assert len(results) == 1
    assert results[0]["data"]["tool_name"] == "deal_context"
    assert results[0]["data"]["is_error"] is False
    assert mocked.count() == 2


@pytest.mark.asyncio
async def test_removed_low_level_tool_fails_closed_without_leaking_product_ui(
    pipeline_actor,
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
) -> None:
    mocked = _stream(
        [
            ("", [{"id": "old", "name": "create_artifact", "input": {"title": "x"}}]),
            ("I cannot create an ungoverned file.", None),
        ]
    )
    request = ChatRequest(message="Create a file.", workspace_id="test-ws")
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mocked),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
    ):
        frames = [
            frame
            async for frame in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            )
        ]
    parsed = _events(frames)
    assert not any(
        item["event"] == "tool_result" and item["data"].get("tool_name") == "create_artifact" for item in parsed
    )
    assert not any(
        item["event"] == "content_block_start"
        and item["data"].get("content_block", {}).get("name") == "create_artifact"
        for item in parsed
    )
    assert mocked.count() == 2


@pytest.mark.asyncio
async def test_model_cannot_confirm_authoritative_deal_intake(
    pipeline_actor,
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
) -> None:
    """A model-invented confirmation fails closed without creating a Deal."""
    from cyrenza.models import DealIntakeRow, DealRow

    intake = DealIntakeRow(
        id="assistant-ready-intake",
        tenant_id=auth_context.tenant_id,
        workspace_id="test-ws",
        conversation_id="assistant-confirm-conversation",
        status="ready_for_confirmation",
        evidence_mode="none",
        proposal={
            "name": "Atlantic Quarter Acquisition",
            "deal_type": "acquisition",
            "currency": "ZAR",
            "target_price": "480000000",
            "property": {
                "name": "Atlantic Quarter",
                "asset_class": "retail",
                "city": "Cape Town",
                "gross_leasable_area": "84200",
                "area_unit": "sqm",
            },
        },
        document_summary={"file_count": 0},
        attention_items=[],
        idempotency_key="assistant-confirm-intake-001",
        created_by_user_id=auth_context.user_id,
    )
    db_session.add(intake)
    await db_session.commit()

    mocked = _stream(
        [
            (
                "",
                [
                    {
                        "id": "confirm-intake",
                            "name": "deal_context",
                            "input": {
                                "instruction": "Confirm this retained Deal context.",
                                "action": "confirm",
                                "intake_id": intake.id,
                            },
                    }
                ],
            ),
            ("Atlantic Quarter has been created as an acquisition Deal.", None),
        ]
    )
    request = ChatRequest(
        message="Create the proposed Atlantic Quarter Deal.",
        workspace_id="test-ws",
    )
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mocked),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
    ):
        frames = [
            frame
            async for frame in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            )
        ]

    parsed = _events(frames)
    result = next(item for item in parsed if item["event"] == "tool_result")
    assert result["data"]["tool_name"] == "deal_context"
    assert result["data"]["is_error"] is True

    stored_intake = await db_session.get(DealIntakeRow, intake.id)
    assert stored_intake.status == "ready_for_confirmation"
    assert stored_intake.confirmed_deal_id is None
    assert await db_session.scalar(select(DealRow).where(DealRow.tenant_id == auth_context.tenant_id)) is None
    assert mocked.count() == 2
