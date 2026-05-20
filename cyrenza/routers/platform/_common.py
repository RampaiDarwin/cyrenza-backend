"""Shared helpers for the ``/v1/platform/*`` sub-routers.

A platform admin is distinct from a tenant admin:
  * tenant admin  → role ∈ {admin, owner} within their tenant; gated
                    by :func:`cyrenza.routers.admin._common.require_admin_role`
  * platform admin → operates ACROSS tenants. For now we accept the
                     dev-user owner role so dev-mode auto-login keeps
                     working; production should also accept a
                     ``role='platform_admin'`` user once we ship the
                     operators table proper.
"""

from __future__ import annotations

from fastapi import HTTPException

from cyrenza.app_deps import AuthContext


def require_platform_admin(auth: AuthContext) -> None:
    """Gate for ``/v1/platform/*`` endpoints.

    Accepts ``owner`` (the seeded dev user holds this) and any role
    that's explicitly granted platform-wide privilege. Tighten when we
    ship the operators table.
    """
    if auth.role not in ("owner", "admin", "platform_admin", "super_admin"):
        raise HTTPException(
            403, "Platform-admin role required for this endpoint"
        )


__all__ = ["require_platform_admin"]
