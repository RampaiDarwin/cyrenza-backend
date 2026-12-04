"""
Shared OAuth2 authorization code flow helper.
Handles state generation, code exchange, and token refresh for all
OAuth2-based connectors.
"""

from __future__ import annotations

import json
import re
import secrets
import time

import httpx
import structlog

from cyrenza.exceptions import ConnectorError

logger = structlog.get_logger(__name__)

# State tokens live in Redis for 10 minutes (enough time for the user
# to authenticate with the provider and be redirected back).
OAUTH_STATE_TTL_SECONDS = 600
OAUTH_STATE_PREFIX = "connector:oauth:state:"


def _token_response(data) -> dict:
    """Stamp a provider's relative token lifetime at receipt, not at reuse."""
    if not isinstance(data, dict) or not isinstance(data.get("access_token"), str) or not data["access_token"]:
        raise ConnectorError("OAuth response missing access_token")
    data = dict(data)
    data.pop("expires_at", None)
    if "expires_in" in data:
        duration = data["expires_in"]
        if type(duration) is not int or not 0 < duration <= 604800:
            raise ConnectorError("OAuth token lifetime is invalid")
        data["expires_at"] = time.time() + duration
    return data


async def generate_oauth_state(
    tenant_id: str,
    user_id: str,
    connector_type: str,
    workspace_id: str,
    redis,
    *,
    assistant_delivery: bool | None = None,
    code_verifier: str | None = None,
    service_mailbox: str | None = None,
    native_office: bool = False,
    native_connection: dict | None = None,
) -> str:
    """Generate a CSRF-safe state token for an OAuth2 flow.

    The state encodes the Cyrenza context (tenant, user, workspace, connector
    type) so the callback can reconstruct who initiated the flow.

    Returns the opaque state string to include in the authorization URL.
    """
    state = secrets.token_urlsafe(32)
    values: dict = {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "connector_type": connector_type,
        "workspace_id": workspace_id,
    }
    if native_office:
        if (native_office is not True or connector_type != "outlook" or assistant_delivery is not None
                or service_mailbox is not None or not _valid_pkce(code_verifier)
                or (native_connection is not None and not _valid_native_connection(native_connection))):
            raise ConnectorError("Invalid native Office consent purpose")
        values.update(native_office=True, code_verifier=code_verifier)
        if native_connection is not None:
            values["native_connection"] = native_connection
    elif native_connection is not None and (assistant_delivery is None or connector_type != "outlook"
            or service_mailbox is not None or not _valid_native_connection(native_connection)):
        raise ConnectorError("Invalid native Office consent purpose")
    if assistant_delivery is not None:
        if (connector_type not in {"gmail", "outlook"} or type(assistant_delivery) is not bool
                or not isinstance(code_verifier, str) or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", code_verifier)):
            raise ConnectorError("Invalid Assistant mail consent purpose")
        values["assistant_delivery"] = assistant_delivery
        values["code_verifier"] = code_verifier
        if native_connection is not None:
            values["native_connection"] = native_connection
        if service_mailbox is not None:
            from cyrenza.connectors.email.channel import mailbox_address

            if assistant_delivery is not True:
                raise ConnectorError("Company mailbox consent requires sending authority")
            values["service_mailbox"] = mailbox_address(service_mailbox)
    context = json.dumps(values)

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


def _valid_pkce(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", value) is not None


def _valid_native_connection(value):
    return (isinstance(value, dict)
        and set(value) == {"id", "fingerprint", "account_id", "address", "mail_instructions", "mail_delivery", "native_enabled", "scopes"}
        and all(isinstance(value[key], str) and value[key] for key in ("id", "fingerprint", "account_id", "address"))
        and re.fullmatch(r"[a-f0-9]{64}", value["fingerprint"]) is not None
        and type(value["mail_instructions"]) is bool and type(value["mail_delivery"]) is bool
        and type(value["native_enabled"]) is bool
        and (not value["mail_delivery"] or value["mail_instructions"])
        and isinstance(value["scopes"], list) and len(value["scopes"]) <= 4
        and all(isinstance(scope, str) and scope in {"User.Read", "offline_access", "Mail.Read", "Mail.Send"}
            for scope in value["scopes"])
        and {"User.Read", "offline_access"}.issubset(value["scopes"])
        and (not value["mail_instructions"] or "Mail.Read" in value["scopes"])
        and (("Mail.Send" in value["scopes"]) is value["mail_delivery"]))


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
            or set(context) not in (required, required | {"assistant_delivery", "code_verifier"},
                required | {"assistant_delivery", "code_verifier", "service_mailbox"},
                required | {"assistant_delivery", "code_verifier", "native_connection"},
                required | {"native_office", "code_verifier"},
                required | {"native_office", "code_verifier", "native_connection"})
            or any(not isinstance(context[key], str) or not context[key] for key in required)
            or ("assistant_delivery" in context and (type(context["assistant_delivery"]) is not bool
                or context["connector_type"] not in {"gmail", "outlook"}
                or not isinstance(context["code_verifier"], str)
                or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", context["code_verifier"])))
            or ("service_mailbox" in context and (context["assistant_delivery"] is not True
                or not isinstance(context["service_mailbox"], str) or not context["service_mailbox"]))
            or ("native_office" in context and (context["native_office"] is not True
                or context["connector_type"] != "outlook" or not _valid_pkce(context["code_verifier"])))
            or ("native_connection" in context and (context["connector_type"] != "outlook"
                or not _valid_native_connection(context["native_connection"])))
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
    *,
    code_verifier: str | None = None,
) -> dict:
    """Exchange an OAuth2 authorization code for access + refresh tokens.

    Returns dict with: access_token, refresh_token, expires_in, token_type,
    plus any provider-specific fields.
    """
    payload = {
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
        "client_id": client_id, "client_secret": client_secret,
    }
    if code_verifier is not None:
        payload["code_verifier"] = code_verifier
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            token_url,
            data=payload,
            headers={"Accept": "application/json"},
        )

    if response.status_code != 200:
        logger.error(
            "oauth_token_exchange_failed",
            status=response.status_code,
        )
        raise ConnectorError(
            f"OAuth token exchange failed (HTTP {response.status_code})"
        )

    return _token_response(response.json())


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
        )
        raise ConnectorError(
            f"OAuth token refresh failed (HTTP {response.status_code}). "
            "The integration may need to be reconnected.",
            code="oauth_reauthorize" if response.status_code in {400, 401, 403} else "oauth_temporarily_unavailable",
        )

    return _token_response(response.json())
