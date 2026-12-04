"""Service-key lifecycle follows the human principal that created it."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.db_typing import affected_rows


async def revoke_user_api_keys(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    revoked_by_user_id: str,
) -> int:
    """Revoke every live service key owned by one human principal.

    Suspension and deprovisioning are access-revocation events. A service key
    must not outlive the authority of the person who created it, and
    reactivation deliberately does not resurrect old credentials.
    """

    from cyrenza.models import ApiKeyRow

    result = await session.execute(
        update(ApiKeyRow)
        .where(
            ApiKeyRow.tenant_id == tenant_id,
            ApiKeyRow.user_id == user_id,
            ApiKeyRow.revoked_at.is_(None),
        )
        .values(
            revoked_at=datetime.now(UTC),
            revoked_by_user_id=revoked_by_user_id,
        )
    )
    return affected_rows(result)


__all__ = ["revoke_user_api_keys"]
