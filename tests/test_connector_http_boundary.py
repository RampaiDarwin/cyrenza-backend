"""No provider cursor or signed URL can widen credential/byte boundaries."""
from __future__ import annotations

import base64

import httpx
import pytest
from fastapi import HTTPException

from cyrenza.connectors.http import download_source_bytes, graph_continuation_url
from cyrenza.connectors.selection import _decode_graph_cursor
from cyrenza.exceptions import ConnectorError


@pytest.fixture
def public_dns(monkeypatch):
    monkeypatch.setattr("cyrenza.security.validators._resolved_addresses",
        lambda host, port: {"127.0.0.1"} if host == "internal.test" else {"93.184.216.34"})


@pytest.mark.parametrize("url", [
    "https://other.test/v1.0/me/messages", "http://graph.microsoft.com/v1.0/me/messages",
    "https://graph.microsoft.com.other.test/v1.0/me/messages",
    "https://graph.microsoft.com@other.test/v1.0/me/messages",
    "https://user@graph.microsoft.com/v1.0/me/messages",
    "https://graph.microsoft.com:8443/v1.0/me/messages",
    "https://graph.microsoft.com/v1.0/me/messages#fragment",
    "https://graph.microsoft.com/\t/v1.0/me/messages",
    "https://graph.microsoft.com/v1.0/\\other.test",
])
def test_untrusted_graph_continuation_rejected_before_authenticated_request(url):
    with pytest.raises(ValueError):
        graph_continuation_url(url)
    cursor = base64.urlsafe_b64encode(url.encode()).decode()
    with pytest.raises(ConnectorError):
        _decode_graph_cursor(cursor)


def test_graph_opaque_page_query_is_preserved():
    url = "https://graph.microsoft.com/v1.0/me/messages?$skiptoken=opaque%2Fvalue%3D"
    assert graph_continuation_url(url) == url


@pytest.mark.asyncio
async def test_download_redirect_never_forwards_oauth_token(public_dns):
    requests = []
    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(302, headers={"location": "https://download.test/file?sig=private"})
        return httpx.Response(200, content=b"exact document")
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond),
        headers={"Authorization": "Bearer default-secret"}, cookies={"session": "private"}) as client:
        result = await download_source_bytes(client, "https://graph.microsoft.com/v1.0/me/drive/items/1/content",
            headers={"Authorization": "Bearer controlled-secret"}, max_bytes=100)
    assert result == b"exact document"
    assert requests[0].headers["authorization"] == "Bearer controlled-secret"
    assert "authorization" not in requests[1].headers
    assert "cookie" not in requests[1].headers


@pytest.mark.asyncio
async def test_internal_redirect_is_blocked_before_second_request(public_dns):
    requests = []
    def respond(request):
        requests.append(request)
        return httpx.Response(302, headers={"location": "https://internal.test/metadata"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(HTTPException):
            await download_source_bytes(client, "https://graph.microsoft.com/v1.0/content", max_bytes=100)
    assert len(requests) == 1


class Body(httpx.AsyncByteStream):
    def __init__(self):
        self.chunks_read = 0
        self.closed = False

    async def __aiter__(self):
        for _ in range(20):
            self.chunks_read += 1
            yield b"x" * 65536

    async def aclose(self):
        self.closed = True


@pytest.mark.asyncio
@pytest.mark.parametrize("length,expected_reads", [(None, 2), ("1310720", 0), ("1", 2)])
async def test_download_is_bounded_before_loading_the_whole_response(public_dns, length, expected_reads):
    body = Body()
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(
        200, headers={"content-length": length} if length else {}, stream=body))) as client:
        with pytest.raises(ValueError, match="byte limit"):
            await download_source_bytes(client, "https://download.test/file", max_bytes=65536)
    assert body.chunks_read == expected_reads
    assert body.closed


@pytest.mark.asyncio
async def test_download_error_does_not_expose_signed_url(public_dns):
    signed_url = "https://download.test/file?sig=private-secret"
    def respond(request):
        raise httpx.ReadError(signed_url, request=request)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(ValueError, match="interrupted") as error:
            await download_source_bytes(client, signed_url, max_bytes=100)
    assert "private-secret" not in str(error.value)


@pytest.mark.asyncio
async def test_bearer_header_cannot_be_given_to_arbitrary_signed_destination(public_dns):
    def respond(request):
        pytest.fail("Unapproved destination was called")
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(ValueError, match="credentials cannot"):
            await download_source_bytes(client, "https://download.test/file", max_bytes=100,
                headers={"Authorization": "Bearer controlled-secret"})
