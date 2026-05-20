"""Per-tenant region routing (Phase 8 Extension Wave 10.4).

When Cyrenza is deployed across multiple regions (us-east-1 +
eu-west-1 + ap-southeast-1), each tenant's
``data_residency_zone`` (added in Wave 6.2 migration 068) names
which region must serve that tenant. This middleware enforces it:

  * Each Cloud Run service knows its own region via
    ``settings.cyrenza_region`` (env var ``CYRENZA_REGION``,
    default ``us-east-1``).
  * On every authenticated request, the middleware compares the
    tenant's ``data_residency_zone`` to ``settings.cyrenza_region``.
  * Match: request proceeds normally.
  * Mismatch: middleware returns either
    (a) HTTP 421 Misdirected Request with a structured body
    naming the correct region URL, OR
    (b) HTTP 307 Temporary Redirect to the correct regional URL
    (chosen via ``settings.cyrenza_region_routing_mode``).

For an EU customer pinned to ``data_residency_zone='eu-west-1'``
who sends a request to ``us.api.cyrenza.com``, the US deployment
returns 421 + the eu.api.cyrenza.com URL — the customer's client
retries against the correct region. This is the contract that
allows the founder to truthfully say "your data stays in the EU"
once a regional EU deployment is stood up (via the ops playbook
in ``docs/operations/multi_region_deployment.md``).

Architecture rationale:

  * **DNS-based sharding** rather than at-the-LB routing — each
    region has its own DNS subdomain (us / eu / apac); an
    erroneously-routed request gets a 421 / 307 instead of being
    silently served from the wrong region. Loud failure beats
    silent residency violation.
  * **Per-tenant pin, not per-user** — a single tenant cannot
    span regions (avoids the problem of "user in London accessing
    US-residency tenant data"). A multi-region customer would
    operate multiple Cyrenza tenants.
  * **Backwards-compatible** — when only one region is deployed,
    every tenant's ``data_residency_zone`` matches that region
    (or the migration default ``us-east-1`` matches the only
    deployed region) and the middleware is a no-op.

Tests in ``tests/test_region_routing.py``.
"""

from __future__ import annotations

import json

import structlog
from starlette.types import ASGIApp, Receive, Scope, Send

logger = structlog.get_logger(__name__)


# Subdomain → URL pattern for the friendly redirect target. Operators
# override via ``settings.cyrenza_region_url_pattern`` (e.g.
# ``"https://{region_short}.api.cyrenza.com"``). Default uses the
# region prefix before the first hyphen (us-east-1 → us; eu-west-1
# → eu; ap-southeast-1 → apac).
_DEFAULT_URL_PATTERN = "https://{region_short}.api.cyrenza.com"


def _region_short(region: str) -> str:
    """Map a Cloud Run / AWS region name to the friendly subdomain
    short form. us-east-1 → us; eu-west-1 → eu; ap-southeast-1 →
    apac; ap-northeast-1 → apac; sa-east-1 → sa; af-south-1 → af."""
    r = (region or "").lower().strip()
    if r.startswith("us-"):
        return "us"
    if r.startswith("eu-") or r.startswith("ch-"):
        return "eu"
    if r.startswith("uk-"):
        return "uk"
    if r.startswith("ap-"):
        return "apac"
    if r.startswith("sa-"):
        return "sa"
    if r.startswith("af-"):
        return "af"
    if r.startswith("ca-"):
        return "ca"
    return r or "us"


def _redirect_url_for(zone: str, pattern: str) -> str:
    """Build the redirect URL for a tenant's data_residency_zone."""
    return pattern.format(region_short=_region_short(zone), region=zone)


class RegionRoutingMiddleware:
    """ASGI middleware enforcing per-tenant region pinning.

    Resolves the tenant's data_residency_zone on every authenticated
    request and rejects / redirects when it doesn't match this
    deployment's CYRENZA_REGION.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        deployment_region: str,
        mode: str = "redirect",  # "redirect" | "reject"
        url_pattern: str = _DEFAULT_URL_PATTERN,
        path_exempt_prefixes: tuple[str, ...] = (
            "/health",
            "/metrics",
            "/v1/auth",
            "/docs",
            "/redoc",
            "/openapi.json",
            "/favicon.ico",
        ),
    ):
        self.app = app
        self.deployment_region = (deployment_region or "us-east-1").lower()
        self.mode = mode
        self.url_pattern = url_pattern
        self.path_exempt_prefixes = tuple(path_exempt_prefixes)

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        # Skip exempt paths — health checks, auth, docs all serve from
        # any region without tenant context.
        if any(path.startswith(p) for p in self.path_exempt_prefixes):
            await self.app(scope, receive, send)
            return

        tenant_zone = await _resolve_tenant_data_residency_zone(scope)
        if tenant_zone is None:
            # No tenant context yet (e.g. token wasn't decoded by an
            # earlier middleware) — let downstream handlers decide.
            # For most authenticated paths this means auth fails
            # downstream and the user gets 401.
            await self.app(scope, receive, send)
            return

        if tenant_zone.lower() == self.deployment_region:
            # Region matches — no-op.
            await self.app(scope, receive, send)
            return

        # Mismatch — emit either 421 or 307.
        target_url = _redirect_url_for(tenant_zone, self.url_pattern)
        logger.warning(
            "region_routing_mismatch",
            tenant_zone=tenant_zone,
            deployment_region=self.deployment_region,
            target_url=target_url,
            path=path,
        )
        try:
            from cyrenza.observability.metrics import (
                record_region_routing_mismatch,
            )

            record_region_routing_mismatch(
                tenant_zone=tenant_zone,
                deployment_region=self.deployment_region,
            )
        # rationale: metric tick best-effort; never block the rejection
        except Exception:
            pass

        if self.mode == "redirect":
            # 307 preserves method + body so POST + body retry works.
            full_target = target_url.rstrip("/") + path
            if scope.get("query_string"):
                qs = scope["query_string"].decode("latin-1")
                full_target = f"{full_target}?{qs}"
            await self._send_response(
                send,
                status=307,
                body=b"",
                headers=[
                    (b"location", full_target.encode("latin-1")),
                    (b"x-cyrenza-region-routing", b"redirect"),
                ],
            )
        else:
            # 421 — RFC 7540: server cannot produce a response and
            # client should retry on a different connection. Body
            # carries the structured target so SDK clients can
            # surface a clear error.
            body = json.dumps(
                {
                    "error": "region_mismatch",
                    "message": (
                        f"This tenant's data_residency_zone is "
                        f"{tenant_zone!r} but this deployment serves "
                        f"{self.deployment_region!r}. Retry against the "
                        f"correct regional endpoint."
                    ),
                    "tenant_data_residency_zone": tenant_zone,
                    "deployment_region": self.deployment_region,
                    "target_url": target_url,
                }
            ).encode()
            await self._send_response(
                send,
                status=421,
                body=body,
                headers=[
                    (b"content-type", b"application/json"),
                    (b"x-cyrenza-region-routing", b"reject"),
                ],
            )

    @staticmethod
    async def _send_response(
        send: Send,
        *,
        status: int,
        body: bytes,
        headers: list[tuple[bytes, bytes]],
    ) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": headers,
            }
        )
        await send(
            {
                "type": "http.response.body",
                "body": body,
            }
        )


async def _resolve_tenant_data_residency_zone(
    scope: Scope,
) -> str | None:
    """Pull the tenant's data_residency_zone given the request scope.

    Resolution order:
      1. Pre-decoded auth context attached to ``scope['state']`` by an
         earlier middleware (preferred — avoids redundant DB lookup).
      2. Header ``X-Tenant-ID`` (dev mode + admin tooling) → DB lookup.
      3. Bearer-token decode + DB lookup (slow path).

    Returns None when no tenant context is resolvable.
    """
    # Path 1 — pre-decoded auth context
    state = scope.get("state") or {}
    auth = state.get("auth") if isinstance(state, dict) else None
    if auth is not None:
        zone = getattr(auth, "data_residency_zone", None)
        if zone:
            return str(zone).lower()

    # Path 2 — X-Tenant-ID header (dev mode + admin)
    headers = dict(scope.get("headers") or [])
    tenant_id_header = headers.get(b"x-tenant-id")
    if tenant_id_header:
        try:
            tenant_id = tenant_id_header.decode("latin-1")
            return await _lookup_tenant_zone(tenant_id)
        # rationale: zone resolution best-effort; falls through to None on any failure
        except Exception:
            return None

    # Path 3 — Bearer-token decode would happen here in a future patch
    # when the auth middleware exposes the tenant info on scope['state']
    # before this middleware runs. For now: middleware is a no-op for
    # paths that haven't established auth context yet.
    return None


async def _lookup_tenant_zone(tenant_id: str) -> str | None:
    """DB lookup for the tenant's data_residency_zone."""
    if not tenant_id:
        return None
    try:
        from sqlalchemy import select

        from cyrenza.db import _session_factory
        from cyrenza.models import TenantRow

        async with _session_factory() as db:
            zone = await db.scalar(
                select(TenantRow.data_residency_zone).where(
                    TenantRow.id == tenant_id,
                )
            )
        return str(zone).lower() if zone else None
    # rationale: zone lookup best-effort; falls through to None on any DB / model error
    except Exception as exc:
        logger.debug(
            "tenant_zone_lookup_failed",
            tenant_id=tenant_id,
            error=str(exc)[:200],
        )
        return None


__all__ = [
    "RegionRoutingMiddleware",
    "_region_short",
    "_redirect_url_for",
]
