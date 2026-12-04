"""Fail-closed authentication boundary for Cyrenza platform operations."""

from __future__ import annotations

from fastapi import Depends, HTTPException

from cyrenza.auth.middleware import AuthContext, get_current_user
from cyrenza.config import Settings, get_settings

PLATFORM_WORKFORCE_BOUNDARY = "platform_workforce"


def is_platform_workforce(tenant: object) -> bool:
    settings = getattr(tenant, "settings", None)
    return bool(
        isinstance(settings, dict)
        and settings.get("identity_boundary") == PLATFORM_WORKFORCE_BOUNDARY
    )


def _operator_emails(settings: Settings) -> frozenset[str]:
    return frozenset(
        email.strip().lower()
        for email in settings.platform_operator_emails.split(",")
        if email.strip()
    )


def require_platform_operator(
    auth: AuthContext,
    settings: Settings | None = None,
) -> None:
    """Require a separately issued platform-workforce principal.

    Tenant roles, including owner and super_admin, are deliberately ignored.
    Auth0 platform principals were already constrained to the workforce
    Organization and ``cyrenza:platform:operate`` permission by the identity
    adapter. Local development uses the explicit email allowlist.
    """
    settings = settings or get_settings()
    if auth.principal_type != "platform_operator":
        raise HTTPException(403, "Cyrenza platform operator access required")
    if getattr(settings, "auth_provider", "local") == "auth0":
        return
    allowed_emails = _operator_emails(settings)
    if not auth.email or auth.email.strip().lower() not in allowed_emails:
        raise HTTPException(403, "Cyrenza platform operator access required")


async def get_platform_operator(
    auth: AuthContext = Depends(get_current_user),
) -> AuthContext:
    require_platform_operator(auth)
    return auth


__all__ = [
    "PLATFORM_WORKFORCE_BOUNDARY",
    "get_platform_operator",
    "is_platform_workforce",
    "require_platform_operator",
]
