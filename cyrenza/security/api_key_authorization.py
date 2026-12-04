"""Closed scope registry and request authorization for API service keys."""

from __future__ import annotations

from fastapi import HTTPException

READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

API_KEY_SCOPES = frozenset({
    "home:read",
    "home:write",
    "deals:read",
    "deals:write",
    "vault:read",
    "vault:write",
    "artifacts:read",
    "artifacts:write",
    "firm_intelligence:read",
    "firm_intelligence:write",
})

_BLOCKED_PREFIXES = (
    "/v1/admin",
    "/v1/platform",
    "/v1/auth",
    "/v1/api-keys",
    "/v1/org",
    "/v1/users",
    "/v1/gdpr",
    "/v1/billing",
    "/v1/connectors",
)

_RESOURCE_PREFIXES = (
    ("/v1/chat", "home"),
    ("/v1/conversations", "home"),
    ("/v1/properties", "deals"),
    ("/v1/deals", "deals"),
    ("/v1/workspaces", "deals"),
    ("/v1/vault", "vault"),
    ("/v1/citations", "vault"),
    ("/v1/artifacts", "artifacts"),
    ("/v1/firm-intelligence", "firm_intelligence"),
    ("/v1/firm-knowledge", "firm_intelligence"),
)

# Production access does not grant a machine the client's reserved judgment.
_HUMAN_AUTHORITY_SEGMENTS = frozenset({
    "checkpoints", "finalize", "review", "review-sessions", "acceptance",
    "acceptances", "decision", "publish", "promote", "activate",
})


def validate_api_key_scopes(scopes: list[str]) -> list[str]:
    """Return canonical unique scopes or reject unknown/empty input."""
    if not isinstance(scopes, list) or not scopes:
        raise HTTPException(400, "At least one API key scope is required")
    if any(not isinstance(scope, str) for scope in scopes):
        raise HTTPException(400, "API key scopes must be strings")

    normalized = sorted({scope.strip().lower() for scope in scopes})
    unknown = sorted(set(normalized) - API_KEY_SCOPES)
    if unknown:
        raise HTTPException(
            400,
            {"message": "Unknown API key scopes", "unknown_scopes": unknown},
        )
    return normalized


def required_api_key_scope(method: str, path: str) -> str:
    """Return the required scope, denying non-product and unknown routes."""
    if any(path.startswith(prefix) for prefix in _BLOCKED_PREFIXES):
        raise HTTPException(403, "API keys cannot access this route")
    if path.startswith("/v1/workspaces") and method.upper() not in READ_METHODS:
        raise HTTPException(403,"Workspace membership and governance require a human principal")
    if method.upper() not in READ_METHODS and _HUMAN_AUTHORITY_SEGMENTS.intersection(path.split("/")):
        raise HTTPException(403, "Professional review, publication and final authority require a human principal")

    for prefix, resource in _RESOURCE_PREFIXES:
        if path.startswith(prefix):
            action = "read" if method.upper() in READ_METHODS else "write"
            return f"{resource}:{action}"

    raise HTTPException(403, "API keys cannot access this route")


def authorize_api_key_request(
    *,
    scopes: list[str] | None,
    method: str,
    path: str,
) -> str:
    required = required_api_key_scope(method, path)
    granted = set(scopes or [])
    resource, action = required.split(":", 1)

    # A write grant includes reads for the same product resource.
    accepted = {required}
    if action == "read":
        accepted.add(f"{resource}:write")
    if granted.isdisjoint(accepted):
        raise HTTPException(403, f"API key requires scope: {required}")
    return required


__all__ = [
    "API_KEY_SCOPES",
    "authorize_api_key_request",
    "required_api_key_scope",
    "validate_api_key_scopes",
]
