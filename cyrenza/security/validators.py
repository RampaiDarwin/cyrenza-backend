"""SSRF validation for user-controlled outbound HTTP destinations.

This is an application-side defense. Production also requires a controlled
egress proxy because DNS can change between validation and connection.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import structlog
from fastapi import HTTPException

logger = structlog.get_logger(__name__)

_ALLOWED_SCHEMES = frozenset({"http", "https"})
_ALLOWED_PORTS = frozenset({80, 443})
_BLOCKED_HOSTNAMES = frozenset({
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata.aws.internal",
})


def _is_public_address(value: str) -> bool:
    """Return True only for globally routable unicast addresses."""
    try:
        return ipaddress.ip_address(value.split("%", 1)[0]).is_global
    except ValueError:
        return False


def _resolved_addresses(hostname: str, port: int) -> set[str]:
    """Resolve every IPv4 and IPv6 address returned for a hostname."""
    addresses: set[str] = set()
    for result in socket.getaddrinfo(
        hostname,
        port,
        family=socket.AF_UNSPEC,
        type=socket.SOCK_STREAM,
    ):
        sockaddr = result[4]
        if sockaddr:
            addresses.add(str(sockaddr[0]))
    return addresses


def validate_external_url(url: str) -> None:
    """
    Validate a user-supplied external URL is safe to call.
    Raises HTTPException(400) if the URL targets internal resources.
    """
    if not url:
        raise HTTPException(400, "URL is required")

    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError as exc:
        raise HTTPException(400, "URL contains an invalid port") from exc

    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        raise HTTPException(400, "URL must use http or https")

    hostname = parsed.hostname
    if not hostname:
        raise HTTPException(400, "URL must include a hostname")
    hostname = hostname.rstrip(".").lower()

    if parsed.username is not None or parsed.password is not None:
        raise HTTPException(400, "URL credentials are not allowed")

    effective_port = port or (443 if parsed.scheme.lower() == "https" else 80)
    if effective_port not in _ALLOWED_PORTS:
        raise HTTPException(400, "URL port is not allowed")

    if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(".localhost"):
        raise HTTPException(400, "URL cannot target localhost")

    try:
        addresses = _resolved_addresses(hostname, effective_port)
        if not addresses:
            raise socket.gaierror("hostname returned no addresses")
        blocked = sorted(address for address in addresses if not _is_public_address(address))
        if blocked:
            logger.warning(
                "external_url_ssrf_blocked",
                hostname=hostname,
                resolved_addresses=sorted(addresses),
            )
            raise HTTPException(400, "URL cannot target private or internal networks")
    except socket.gaierror as exc:
        raise HTTPException(400, f"Cannot resolve hostname: {hostname}") from exc
    except HTTPException:
        raise
    # rationale: DNS resolvers may raise platform-specific exceptions; any
    # unresolved validation outcome must fail closed at this boundary.
    except Exception as e:
        logger.warning(
            "external_url_validation_error",
            hostname=hostname,
            error=type(e).__name__,
        )
        raise HTTPException(400, "URL could not be safely validated") from e
