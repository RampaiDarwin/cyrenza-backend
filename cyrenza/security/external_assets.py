"""Controlled retrieval for tenant-configured rendering assets."""

from __future__ import annotations

from urllib.parse import urljoin

import httpx

from cyrenza.config import get_settings
from cyrenza.security.validators import validate_external_url

MAX_RENDER_ASSET_BYTES = 20 * 1024 * 1024
MAX_RENDER_ASSET_REDIRECTS = 2


def fetch_external_asset(url: str) -> bytes:
    """Fetch a public HTTP asset with validation on every redirect.

    Local paths and non-HTTP schemes are rejected by the shared validator.
    Production traffic uses the mandatory controlled egress proxy configured
    by the startup security gate.
    """
    settings = get_settings()
    current_url = url
    with httpx.Client(
        timeout=5.0,
        follow_redirects=False,
        proxy=settings.outbound_http_proxy,
        headers={"User-Agent": "CyrenzaRenderer/1.0"},
    ) as client:
        for redirect_count in range(MAX_RENDER_ASSET_REDIRECTS + 1):
            validate_external_url(current_url)
            with client.stream("GET", current_url) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location or redirect_count >= MAX_RENDER_ASSET_REDIRECTS:
                        raise ValueError("Rendering asset exceeded redirect policy")
                    current_url = urljoin(current_url, location)
                    continue
                response.raise_for_status()
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > MAX_RENDER_ASSET_BYTES:
                        raise ValueError("Rendering asset exceeds 20 MB limit")
                return bytes(content)
    raise ValueError("Rendering asset redirect policy rejected the request")
