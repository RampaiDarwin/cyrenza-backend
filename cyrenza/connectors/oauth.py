"""
Shared OAuth2 authorization code flow helper.
Handles state generation, code exchange, and token refresh for all
OAuth2-based connectors.
"""

from __future__ import annotations

import json
import secrets

import httpx
import structlog

from cyrenza.exceptions import ConnectorError

logger = structlog.get_logger(__name__)

# State tokens live in Redis for 10 minutes (enough time for the user
# to authenticate with the provider and be redirected back).
OAUTH_STATE_TTL_SECONDS = 600
OAUTH_STATE_PREFIX = "connector:oauth:state:"


async def generate_oauth_state(
    tenant_id: str,
    user_id: str,
    connector_type: str,
    workspace_id: str,
    redis,
) -> str:
    """Generate a CSRF-safe state token for an OAuth2 flow.

    The state encodes the Cyrenza context (tenant, user, workspace, connector
    type) so the callback can reconstruct who initiated the flow.

    Returns the opaque state string to include in the authorization URL.
    """
    state = secrets.token_urlsafe(32)
    context = json.dumps({
        "tenant_id": tenant_id,
        "user_id": user_id,
        "connector_type": connector_type,
        "workspace_id": workspace_id,
    })

    try:
        await redis.set(
            f"{OAUTH_STATE_PREFIX}{state}",
            context,
            ex=OAUTH_STATE_TTL_SECONDS,
        )
    # rationale: OAuth flow best-effort; typed ConnectorError surfaced to the router on any failure
    except Exception as e:
        logger.error("oauth_state_store_failed", error=str(e)[:200])
        raise ConnectorError("Failed to initiate OAuth flow") from e

    return state


async def validate_oauth_state(state: str, redis) -> dict:
    """Validate and consume a one-time OAuth2 state token.

    Returns the context dict (tenant_id, user_id, connector_type, workspace_id).
    Raises ConnectorError if the state is invalid, expired, or already consumed.
    """
    key = f"{OAUTH_STATE_PREFIX}{state}"
    try:
        # Redis GETDEL is atomic.  The former GET followed by DELETE allowed
        # two concurrent callbacks to observe and exchange the same state.
        # OAuth state is a credential, so a non-atomic fallback is unsafe.
        getdel = getattr(redis, "getdel", None)
        if callable(getdel):
            raw = await getdel(key)
        else:  # compatibility with Redis clients exposing commands directly
            raw = await redis.execute_command("GETDEL", key)
        if not raw:
            raise ConnectorError(
                "OAuth state expired or invalid. Please restart the connection flow."
            )
        context = json.loads(raw)
        required = {"tenant_id", "user_id", "connector_type", "workspace_id"}
        if (
            not isinstance(context, dict)
            or set(context) != required
            or any(not isinstance(context[key], str) or not context[key] for key in required)
        ):
            raise ConnectorError("OAuth state context is invalid")
        return context
    except ConnectorError:
        raise
    # rationale: OAuth flow best-effort; typed ConnectorError surfaced to the router on any failure
    except Exception as e:
        logger.error("oauth_state_validation_failed", error=str(e)[:200])
        raise ConnectorError("OAuth state validation failed") from e


async def exchange_code_for_tokens(
    code: str,
    token_url: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
) -> dict:
    """Exchange an OAuth2 authorization code for access + refresh tokens.

    Returns dict with: access_token, refresh_token, expires_in, token_type,
    plus any provider-specific fields.
    """
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": client_id,
                "client_secret": client_secret,
            },
            headers={"Accept": "application/json"},
        )

    if response.status_code != 200:
        logger.error(
            "oauth_token_exchange_failed",
            status=response.status_code,
            body=response.text[:500],
        )
        raise ConnectorError(
            f"OAuth token exchange failed (HTTP {response.status_code})"
        )

    data = response.json()
    if "access_token" not in data:
        raise ConnectorError("OAuth response missing access_token")

    return data


async def refresh_access_token(
    refresh_token: str,
    token_url: str,
    client_id: str,
    client_secret: str,
) -> dict:
    """Refresh an expired OAuth2 access token.

    Returns dict with new access_token (and possibly new refresh_token).
    """
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            token_url,
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": client_id,
                "client_secret": client_secret,
            },
            headers={"Accept": "application/json"},
        )

    if response.status_code != 200:
        logger.error(
            "oauth_token_refresh_failed",
            status=response.status_code,
            body=response.text[:500],
        )
        raise ConnectorError(
            f"OAuth token refresh failed (HTTP {response.status_code}). "
            "The integration may need to be reconnected."
        )

    data = response.json()
    if "access_token" not in data:
        raise ConnectorError("OAuth refresh response missing access_token")

    return data
