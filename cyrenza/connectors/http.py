"""Bounded connected-source downloads and credential-safe continuation links."""
from __future__ import annotations

import asyncio
from urllib.parse import urljoin, urlsplit

import httpx

from cyrenza.security.validators import validate_external_url


def graph_continuation_url(value: str) -> str:
    """Only Graph's existing API origin may receive the connector bearer token."""
    try:
        parsed = urlsplit(value)
        allowed = (
            parsed.scheme == "https" and parsed.hostname == "graph.microsoft.com"
            and parsed.port in {None, 443} and parsed.username is None
            and parsed.password is None and not parsed.fragment
            and parsed.path.startswith("/v1.0/")
            and not any(character in value for character in ("\\", "\r", "\n", "\t"))
        )
    except (TypeError, ValueError):
        allowed = False
    if not allowed:
        raise ValueError("Connected-source continuation has an unauthorized destination")
    return value


async def download_source_bytes(
    client: httpx.AsyncClient,
    url: str,
    *,
    max_bytes: int,
    headers: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
) -> bytes:
    """Validate every hop, bound bytes during reading and never forward tokens.

    Only first-party API requests may carry authorization. Signed download
    locations are bearer URLs in their own right and never get OAuth headers.
    DNS checks complement, not replace, the deployed controlled-egress proxy.
    """
    current = url
    credential_headers = dict(headers or {})
    for hop in range(4):
        parsed = urlsplit(current)
        if parsed.scheme != "https":
            raise ValueError("Connected-source download requires HTTPS")
        if credential_headers and parsed.hostname not in {"www.googleapis.com", "graph.microsoft.com"}:
            raise ValueError("Connected-source credentials cannot be sent to this destination")
        await asyncio.to_thread(validate_external_url, current)
        request = client.build_request("GET", current, headers={
            **credential_headers, "Accept-Encoding": "identity",
        }, params=params)
        # A reusable client's defaults and cookie jar must not smuggle
        # credentials back onto a signed download request.
        if not credential_headers:
            request.headers.pop("Authorization", None)
        request.headers.pop("Cookie", None)
        response = None
        try:
            response = await client.send(request, stream=True, follow_redirects=False, auth=None)
            if response.is_redirect:
                location = response.headers.get("location")
                if not location or hop == 3:
                    raise ValueError("Connected-source download exceeded its redirect limit")
                current = urljoin(current, location)
                credential_headers = {}
                params = None
                continue
            if response.status_code != 200:
                raise ValueError(f"Connected-source file could not be downloaded ({response.status_code})")
            length = response.headers.get("content-length")
            if length is not None:
                if not length.isdecimal() or int(length) > max_bytes:
                    raise ValueError("Connected-source download exceeds its byte limit")
            body = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                if len(body) + len(chunk) > max_bytes:
                    raise ValueError("Connected-source download exceeds its byte limit")
                body.extend(chunk)
            return bytes(body)
        except httpx.HTTPError:
            # HTTPX errors can include signed URLs; do not persist them as
            # connector failure text or expose them to the professional.
            raise ValueError("Connected-source download was interrupted") from None
        finally:
            if response is not None:
                await response.aclose()
    raise ValueError("Connected-source download did not complete")
