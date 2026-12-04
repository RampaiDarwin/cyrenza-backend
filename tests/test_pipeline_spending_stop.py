"""Spending authority cannot become a provider retry or a completion claim."""
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.llm.providers import BlockStart
from cyrenza.llm.registry import get_model
from cyrenza.llm.usage import ProviderAccountingUnavailableError, ProviderBudgetExceededError
from cyrenza.models import ChatRequest
from cyrenza.pipeline.public_stream import project_public_stream
from cyrenza.pipeline.stream import run_pipeline
from tests.test_pipeline import _events, pipeline_actor  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures('controlled_prose_review')]


@pytest.mark.parametrize('where', ['setup', 'iteration'])
@pytest.mark.parametrize('error_type,code', [(ProviderBudgetExceededError, 'provider_budget_exceeded'),
    (ProviderAccountingUnavailableError, 'provider_accounting_unavailable')])
async def test_spending_stop_never_retries_or_reports_provider_outage(
    pipeline_actor, agent_registry, db_session, mock_redis, auth_context, where, error_type, code,  # noqa: F811
):
    async def denied_stream():
        yield BlockStart(block_type='text', block_id='pending')
        raise error_type('Private accounting details must not be reflected to the professional')

    provider = AsyncMock(side_effect=error_type('private receipt unavailable')) if where == 'setup' else AsyncMock(
        return_value=(denied_stream(), get_model('claude-sonnet-4-6'), 'anthropic'))
    pause = AsyncMock()
    with patch('cyrenza.pipeline.stream.stream_with_fallback', provider), \
         patch('cyrenza.pipeline.stream._sleep_with_keepalive', pause), \
         patch('cyrenza.pipeline.stream._generate_title_inline', AsyncMock(return_value=None)), \
         patch('cyrenza.pipeline.stream.record_usage', AsyncMock()):
        frames = [frame async for frame in project_public_stream(run_pipeline(
            request=ChatRequest(message='Explain the current work.', workspace_id='test-ws'),
            auth=auth_context, registry=agent_registry, db=db_session, redis=mock_redis))]
    events = _events(frames)
    errors = [event['data'] for event in events if event['event'] == 'stream_error']
    assert len(errors) == 1 and errors[0]['error_code'] == code
    assert errors[0]['recoverable'] is False
    assert provider.await_count == 1
    pause.assert_not_called()
    assert next(event['data'] for event in events if event['event'] == 'message_stop')['stop_reason'] == 'error'
    assert 'private receipt' not in str(errors) and 'Private accounting' not in str(errors)
    assert not any(event['event'] in {'text_delta', 'result'} for event in events)
