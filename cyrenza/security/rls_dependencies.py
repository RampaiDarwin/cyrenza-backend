"""RLS tenant-context dependency for router-level mounting.

``get_current_user`` in ``cyrenza.auth.middleware`` already resolves
tenant identity at the edge (JWT, API key, dev header). Every DB
session subsequently opened under that request runs
``set_current_tenant()`` in ``cyrenza.db`` so PostgreSQL's row-level
security policies see ``app.current_tenant_id`` — the guarantee that
makes tenant isolation structural rather than advisory.

This module exposes the guarantee as a declarative FastAPI dependency
so a router can require tenant context at mount time without having
to introspect the auth layer itself. Typical use:

    from cyrenza.security.rls_dependencies import require_tenant_context

    router = APIRouter(dependencies=[Depends(require_tenant_context)])

The dependency is idempotent and cheap — it only asserts that the
tenant_id resolved by ``get_current_user`` is a valid format. Any
route mounting it inherits the same ingress contract as
``tenant_id_format.validate_tenant_id``.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException

from cyrenza.auth.middleware import AuthContext, get_current_user
from cyrenza.security.tenant_id_format import is_valid_tenant_id


async def require_tenant_context(
    auth: AuthContext = Depends(get_current_user),
) -> AuthContext:
    """Router-level dependency. Enforces that the request carries a
    resolved tenant_id whose format is RLS-safe — rejecting malformed
    identifiers before any DB query runs with that value as the RLS
    parameter."""
    if not auth.tenant_id or not is_valid_tenant_id(auth.tenant_id):
        raise HTTPException(401, "Invalid tenant context")
    return auth
