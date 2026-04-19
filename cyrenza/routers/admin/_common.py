"""Shared helpers for the admin sub-routers.

Lives in a sibling module so each sub-router can import what it needs
without pulling in the others.
"""

from __future__ import annotations

from fastapi import HTTPException

from cyrenza.app_deps import AuthContext


def require_admin_role(auth: AuthContext) -> None:
    """Gate for admin-only endpoints in this router package.

    Distinct from :func:`cyrenza.app_utils.require_admin` — some legacy
    endpoints called that, some wrote the role check inline. Both paths
    land here now.
    """
    if auth.role not in ("admin", "owner"):
        raise HTTPException(
            403,
            "Only tenant admins or the owner can manage this resource",
        )


__all__ = ["require_admin_role"]
