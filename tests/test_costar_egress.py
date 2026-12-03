"""Licensed research may not bypass policy or masquerade failure as no data."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cyrenza.connectors.commercial_real_estate.costar import _costar_http
from cyrenza.security.ai_egress import AIEgressDeniedError


@pytest.mark.asyncio
async def test_costar_policy_denial_precedes_network(monkeypatch):
    import httpx
    def denied(**kwargs):
        raise AIEgressDeniedError("controlled denial")
    monkeypatch.setattr("cyrenza.security.ai_egress.authorize_ai_egress",denied)
    client=AsyncMock()
    monkeypatch.setattr(httpx,"AsyncClient",client)
    with pytest.raises(AIEgressDeniedError):
        await _costar_http(query="private matter",api_key="controlled",limit=5)
    client.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("status,payload",[(503,{}),(200,{"unexpected":[]})])
async def test_costar_failure_is_explicit_and_metered(monkeypatch,status,payload):
    import httpx

    from cyrenza.llm import usage
    monkeypatch.setattr("cyrenza.security.ai_egress.authorize_ai_egress",lambda **kwargs:SimpleNamespace())
    begin=AsyncMock(return_value=None)
    finish=AsyncMock()
    monkeypatch.setattr(usage,"begin_attempt",begin)
    monkeypatch.setattr(usage,"finish_attempt",finish)
    response=httpx.Response(status,json=payload,request=httpx.Request("GET","https://example.test"))
    class Client:
        def __init__(self,**kwargs):
            assert kwargs["follow_redirects"] is False
        async def __aenter__(self):
            return self
        async def __aexit__(self,*args):
            return None
        async def get(self,*args,**kwargs):
            return response
    monkeypatch.setattr(httpx,"AsyncClient",Client)
    with pytest.raises((httpx.HTTPStatusError,ValueError)):
        await _costar_http(query="private matter",api_key="controlled",limit=5)
    assert begin.await_count==1
    assert finish.await_args.kwargs["state"]=="failed"
