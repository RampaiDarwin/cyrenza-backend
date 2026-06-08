"""Shared helpers for the ``/v1/platform/*`` (cross-tenant operator) routers.

SECURITY (remediation Phase 0.1): platform-operator identity is SEPARATE from
tenant role. A self-service tenant admin/owner must NEVER reach a /v1/platform/*
endpoint — keying the gate on tenant ``role`` was a cross-tenant account-takeover
hole (open signup minted ``role='admin'`` → passed this gate → impersonate any
tenant). The gate now checks an explicit operator allowlist
(``settings.platform_operator_emails``) and is FAIL-CLOSED: an empty allowlist
denies everyone.

  * tenant admin  → role ∈ {admin, owner} WITHIN their tenant; gated by
                    :func:`cyrenza.routers.admin._common.require_admin_role`.
                    Has NO platform privilege.
  * platform operator → an email explicitly listed in
                    ``platform_operator_emails``, authenticated (never the dev
                    bypass). The only identity that passes this gate.
"""

from __future__ import annotations

from fastapi import HTTPException

from cyrenza.app_deps import AuthContext


def _operator_allowlist() -> set[str]:
    from cyrenza.config import get_settings

    raw = get_settings().platform_operator_emails or ""
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def require_platform_admin(auth: AuthContext) -> None:
    """Gate for ``/v1/platform/*`` cross-tenant operator endpoints.

    Passes ONLY if the authenticated caller's email is in the operator
    allowlist. Tenant role is irrelevant — a tenant admin is not an operator.
    Fail-closed: empty allowlist → 403 for everyone.
    """
    allow = _operator_allowlist()
    email = (auth.email or "").strip().lower()
    if not email or email not in allow:
        raise HTTPException(403, "Platform-operator privilege required")


__all__ = ["require_platform_admin"]
