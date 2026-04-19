"""
URL validation — prevent SSRF in webhook registration and other user-supplied URLs.
Blocks private IPs, link-local, loopback, and metadata service endpoints.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import structlog
from fastapi import HTTPException

logger = structlog.get_logger(__name__)

# IP ranges that must never be targeted by webhooks or external calls
_BLOCKED_NETWORKS = [
    ipaddress.ip_network("10.0.0.0/8"),       # Private
    ipaddress.ip_network("172.16.0.0/12"),     # Private
    ipaddress.ip_network("192.168.0.0/16"),    # Private
    ipaddress.ip_network("127.0.0.0/8"),       # Loopback
    ipaddress.ip_network("169.254.0.0/16"),    # Link-local (GCP metadata)
    ipaddress.ip_network("0.0.0.0/8"),         # Unspecified
    ipaddress.ip_network("::1/128"),           # IPv6 loopback
    ipaddress.ip_network("fc00::/7"),          # IPv6 private
    ipaddress.ip_network("fe80::/10"),         # IPv6 link-local
]


def validate_webhook_url(url: str) -> None:
    """
    Validate a webhook URL is safe to deliver to.
    Raises HTTPException(400) if the URL targets internal resources.
    """
    if not url:
        raise HTTPException(400, "URL is required")

    parsed = urlparse(url)

    # Scheme check
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(400, "Webhook URL must use http or https")

    # Hostname check
    hostname = parsed.hostname
    if not hostname:
        raise HTTPException(400, "Webhook URL must include a hostname")

    # Block obvious localhost aliases
    if hostname in ("localhost", "0.0.0.0", "127.0.0.1", "::1", "[::1]"):
        raise HTTPException(400, "Webhook URL cannot target localhost")

    # Resolve hostname to IP and check against blocked ranges
    try:
        resolved_ip = socket.gethostbyname(hostname)
        ip = ipaddress.ip_address(resolved_ip)

        for network in _BLOCKED_NETWORKS:
            if ip in network:
                logger.warning(
                    "webhook_ssrf_blocked",
                    url=url,
                    resolved_ip=resolved_ip,
                    blocked_network=str(network),
                )
                raise HTTPException(
                    400, "Webhook URL cannot target private or internal networks"
                )

    except socket.gaierror:
        raise HTTPException(400, f"Cannot resolve hostname: {hostname}")
    except HTTPException:
        raise
    # rationale: input validator guard; rejects input on any validation error
    except Exception as e:
        logger.warning("webhook_url_validation_error", url=url, error=str(e))
        raise HTTPException(400, f"Invalid webhook URL: {str(e)[:100]}")
