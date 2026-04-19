"""tenant_id format validation.

Every tenant_id reaching the database layer must match
``^[a-zA-Z0-9_-]{1,64}$``. The pattern accepts:
  * UUIDs (e.g. ``550e8400-e29b-41d4-a716-446655440000``)
  * Slug-style IDs (e.g. ``dev-tenant``, ``test-tenant-456``)

It rejects anything that could break out of the parameterised
``set_config`` call in :mod:`cyrenza.db` or smuggle SQL: quotes,
backslashes, semicolons, parentheses, whitespace, control chars,
NUL bytes, path separators, angle brackets, percent signs.

The DB layer already binds ``tenant_id`` as a parameter, so this
check is defence-in-depth — the goal is to fail at ingress with a
401 instead of letting a malformed ID propagate through the request.
"""

from __future__ import annotations

import re

from cyrenza.exceptions import InvalidTenantIDError

_TENANT_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def validate_tenant_id(tenant_id: object) -> str:
    """Return the validated tenant_id string or raise InvalidTenantIDError."""
    if not isinstance(tenant_id, str):
        raise InvalidTenantIDError(
            f"tenant_id must be a string, got {type(tenant_id).__name__}"
        )
    if not _TENANT_ID_PATTERN.fullmatch(tenant_id):
        raise InvalidTenantIDError("tenant_id failed format validation")
    return tenant_id


def is_valid_tenant_id(tenant_id: object) -> bool:
    """Non-raising variant for places that want a boolean check."""
    try:
        validate_tenant_id(tenant_id)
    except InvalidTenantIDError:
        return False
    return True
