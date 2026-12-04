"""Retry fail-closed Auth0 Organization membership removals."""

from __future__ import annotations

from datetime import UTC, datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


async def retry_pending_auth0_deprovisioning(
    session: AsyncSession,
    *,
    max_batch: int = 25,
) -> int:
    """Remove provider memberships left pending by an Auth0 outage.

    Local access was already revoked before a row enters this state. The
    worker identity may scan across firms, but each provider operation is
    bound to the Organization recorded on that user's authoritative tenant.
    """
    from cyrenza.auth.auth0_management import remove_organization_member
    from cyrenza.config import get_settings
    from cyrenza.models import TenantRow, UserRow
    from cyrenza.security.api_key_lifecycle import revoke_user_api_keys
    from cyrenza.security.audit import log_security_event

    if get_settings().auth_provider != "auth0":
        return 0

    candidates = (await session.execute(
        select(UserRow)
        .where(
            UserRow.status == "deactivated",
            UserRow.identity_provider == "auth0",
            UserRow.external_id.is_not(None),
        )
        .order_by(UserRow.updated_at)
        .limit(max_batch * 4)
    )).scalars().all()

    processed = 0
    for user in candidates:
        profile = dict(user.profile or {})
        lifecycle = dict(profile.get("identity_lifecycle") or {})
        if lifecycle.get("state") != "provider_removal_pending":
            continue
        tenant = await session.get(TenantRow, user.tenant_id)
        if tenant is None or not tenant.auth0_org_id or not user.external_id:
            continue

        # Repair legacy pending rows as well as new deprovisioning requests:
        # provider retry must never leave the creator's service keys live.
        await revoke_user_api_keys(
            session,
            tenant_id=user.tenant_id,
            user_id=user.id,
            revoked_by_user_id="system",
        )

        attempted_at = datetime.now(UTC).isoformat()
        try:
            await remove_organization_member(
                organization_id=tenant.auth0_org_id,
                member_id=user.external_id,
            )
        # rationale: provider/client failures must remain row-isolated so one
        # unavailable membership cannot block deprovisioning retries for firms.
        except Exception as exc:
            lifecycle.update({
                "last_attempt_at": attempted_at,
                "failure": type(exc).__name__,
            })
            profile["identity_lifecycle"] = lifecycle
            user.profile = profile
            logger.warning(
                "auth0_deprovision_retry_failed",
                tenant_id=user.tenant_id,
                user_id=user.id,
                error=type(exc).__name__,
            )
            continue

        lifecycle.update({
            "state": "deprovisioned",
            "completed_at": attempted_at,
            "provider_membership_removed": True,
        })
        lifecycle.pop("failure", None)
        profile["identity_lifecycle"] = lifecycle
        user.profile = profile
        await log_security_event(
            "identity.deprovisioned",
            user.tenant_id,
            "system",
            "system@cyrenza",
            "user",
            user.id,
            {"provider": "auth0", "retry": True},
            session,
            principal_type="worker",
        )
        processed += 1
        if processed >= max_batch:
            break

    await session.commit()
    return processed


__all__ = ["retry_pending_auth0_deprovisioning"]
