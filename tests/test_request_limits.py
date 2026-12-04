"""Oversized and chunked input stops before unbounded decoding or dispatch."""
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI, Request

from cyrenza.security.request_limits import RequestBodyLimitMiddleware


def application():
    app = FastAPI()
    app.add_middleware(RequestBodyLimitMiddleware, json_limit=32, multipart_limit=128)
    completed = []
    @app.post("/body")
    @app.post("/v1/vault/upload")
    async def body(request: Request):
        value = await request.body()
        completed.append(len(value))
        return {"bytes":len(value)}
    return app,completed


@pytest.mark.asyncio
@pytest.mark.parametrize("declared", [None,"1","64"])
async def test_actual_bytes_are_bounded_even_without_truthful_content_length(declared):
    app,completed = application()
    async def chunks():
        yield b"a"*24
        yield b"b"*24
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        response = await client.post("/body", content=chunks(),headers={"Content-Length":declared} if declared else {})
    assert response.status_code == 413
    assert not completed


@pytest.mark.asyncio
async def test_declared_oversize_never_enters_application():
    inner,receive,send = AsyncMock(),AsyncMock(),AsyncMock()
    middleware = RequestBodyLimitMiddleware(inner,json_limit=32,multipart_limit=128)
    await middleware({"type":"http","headers":[(b"content-length",b"1000")]},receive,send)
    inner.assert_not_awaited()
    receive.assert_not_awaited()
    assert send.await_args_list[0].args[0]["status"]==413


@pytest.mark.asyncio
async def test_allowed_body_and_multipart_budget_are_unchanged():
    app,completed = application()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        assert (await client.post("/body",content=b"abc")).status_code==200
        assert (await client.post("/v1/vault/upload",content=b"x"*64,headers={"Content-Type":"multipart/form-data; boundary=test"})).status_code==200
        assert (await client.post("/body",content=b"x"*64,headers={"Content-Type":"multipart/form-data; boundary=test"})).status_code==413
    assert completed==[3,64]


@pytest.mark.asyncio
async def test_deep_json_is_blocked_before_decoder_but_quoted_brackets_are_text():
    app=FastAPI()
    app.add_middleware(RequestBodyLimitMiddleware,json_limit=1000,multipart_limit=1000)
    @app.post("/json")
    async def decode(request:Request):
        return {"value":await request.json()}
    async def chunks():
        yield b"["*40
        yield b"["*40+b"0"+b"]"*80
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        rejected=await client.post("/json",content=chunks(),headers={"Content-Type":"application/json"})
        assert rejected.status_code==413
        allowed=await client.post("/json",json={"text":"["*90+"\\\""+"}"*90})
        assert allowed.status_code==200
