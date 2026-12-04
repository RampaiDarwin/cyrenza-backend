"""Organization management — invitations, users, billing, settings, industries, activity."""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import log_activity, require_org_role
from cyrenza.config import get_settings

router = APIRouter(tags=["org"])


async def _require_org_write(session, auth, roles):
    from cyrenza.models import UserRow
    from cyrenza.security.purge_lock import require_account_write_access

    require_org_role(auth, roles)
    try:
        await require_account_write_access(session, auth.user_id, tenant_id=auth.tenant_id)
    except PermissionError as exc:
        raise HTTPException(403, "This account cannot administer the firm") from exc
    user = await session.get(UserRow, auth.user_id)
    if user is None or user.role not in roles:
        raise HTTPException(403, "Current firm authority is required")


async def _require_org_member_write(session, auth, roles, user_id):
    """Serialize actor authority and target lifecycle with account cleanup."""
    from cyrenza.models import UserRow

    require_org_role(auth, roles)
    # Lock both identities in a stable order before the actor's shared deletion
    # fence. Two administrators changing each other must not upgrade crossed
    # locks, and a stale target read cannot reactivate an account during cleanup.
    rows = list((await session.scalars(select(UserRow).where(
        UserRow.tenant_id == auth.tenant_id, UserRow.id.in_([auth.user_id, user_id]),
    ).order_by(UserRow.id).with_for_update().execution_options(populate_existing=True))).all())
    await _require_org_write(session, auth, roles)
    target = next((row for row in rows if row.id == user_id), None)
    if target is None:
        raise HTTPException(404, "User not found")
    if target.status == "deletion_pending" or target.deletion_started_at is not None:
        raise HTTPException(409, "This member's account deletion must be resolved through the account-deletion process")
    return target


class FirmBranding(BaseModel):
    company_name: str | None = None
    primary_color: str | None = None
    secondary_color: str | None = None
    header_text: str | None = None
    footer_text: str | None = None
    logo_file_id: str | None = None
    logo_url: str | None = None


class FirmBrandingUpdate(FirmBranding):
    model_config = ConfigDict(extra="forbid")


ModelTier = Literal["basic", "standard", "advanced", "expert", "frontier"]


class FirmEmailPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(default=False, strict=True)
    allow_requester_delivery: bool = Field(default=False, strict=True)


class FirmSettingsValues(BaseModel):
    default_model_tier: ModelTier = "advanced"
    branding: FirmBranding = Field(default_factory=FirmBranding)
    assistant_email: FirmEmailPolicy = Field(default_factory=FirmEmailPolicy)


class FirmSettingsResponse(BaseModel):
    name: str
    slug: str
    plan: str
    settings: FirmSettingsValues


class FirmSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=255)
    default_model_tier: ModelTier | None = None
    branding: FirmBrandingUpdate | None = None
    assistant_email: FirmEmailPolicy | None = None


class FirmSettingsUpdatedResponse(BaseModel):
    status: Literal["updated"]


class FirmProfileResponse(BaseModel):
    name: str
    slug: str
    logo_url: str | None = None
    logo_file_id: str | None = None


class FirmOnboardingState(BaseModel):
    dismissed: bool


class FirmOnboardingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dismissed: bool = Field(strict=True)


class FirmBillingPeriod(BaseModel):
    start: datetime
    end: datetime


class FirmBillingTokens(BaseModel):
    used: int
    limit: int
    remaining: int
    percent_used: float


class FirmAgentUsage(BaseModel):
    agent_id: str
    tokens: int
    runs: int


class FirmUserUsage(BaseModel):
    user_id: str
    tokens: int
    runs: int


class FirmBillingResponse(BaseModel):
    plan: str
    billing_period: FirmBillingPeriod
    tokens: FirmBillingTokens
    cost_usd: float
    by_agent: list[FirmAgentUsage]
    by_user: list[FirmUserUsage]
    warning: str | None = None


class FirmActivityResponse(BaseModel):
    id: str
    actor_id: str | None = None
    actor_email: str
    action: str
    resource_type: str
    resource_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    immutable: bool = False


class FirmInvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=255)
    role: Literal["admin", "member"] = "member"


class FirmBulkInvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    emails: list[str] = Field(min_length=1, max_length=500)
    role: Literal["admin", "member"] = "member"


class FirmInvitationCreateResponse(BaseModel):
    invitation_id: str
    email: str
    role: Literal["admin", "member"]
    status: Literal["pending"]
    expires_at: datetime


class FirmBulkInvitationResult(BaseModel):
    email: str
    status: Literal["invited", "failed", "skipped_duplicate"]
    detail: str | None = None


class FirmBulkInvitationResponse(BaseModel):
    results: list[FirmBulkInvitationResult]
    total_invited: int


class FirmInvitationResponse(BaseModel):
    invitation_id: str
    email: str
    role: Literal["admin", "member"]
    status: Literal[
        "pending", "accepted", "expired", "cancellation_pending", "cancelled"
    ]
    expires_at: datetime
    created_at: datetime


class FirmOwnershipTransferRequest(BaseModel):
    target_user_id: str = Field(min_length=1, max_length=36)


class FirmOwnershipTransferResponse(BaseModel):
    status: Literal["transferred"]
    previous_owner_id: str
    owner_id: str


class FirmUserResponse(BaseModel):
    user_id: str
    email: str
    username: str | None = None
    role: Literal["owner", "admin", "member"]
    status: Literal["pending", "active", "suspended", "deactivated", "deletion_pending"]
    profile: dict[str, Any]
    created_at: datetime
    last_login_at: datetime | None = None


class FirmUserRoleUpdate(BaseModel):
    role: Literal["admin", "member"]


class FirmUserRoleResponse(BaseModel):
    status: Literal["updated"]
    user_id: str
    role: Literal["admin", "member"]


class FirmUserStatusUpdate(BaseModel):
    status: Literal["active", "suspended"]


class FirmUserStatusResponse(BaseModel):
    status: Literal["active", "suspended"]
    user_id: str


# --- Invitations ---

async def _create_firm_invitation(
    *,
    auth: AuthContext,
    email: str,
    role: str,
    session,
):
    from cyrenza.models import InvitationRow, TenantRow, UserRow

    # Bulk invitation commits each item. Re-establish authority for each
    # external invitation instead of retaining the first item's grant.
    await _require_org_write(session, auth, ["admin", "owner"])
    now = datetime.now(UTC)
    from cyrenza.auth.organization_queries import firm_identity_exists

    if await firm_identity_exists(
        session,
        tenant_id=auth.tenant_id,
        email=email,
    ):
        raise HTTPException(409, "This email already belongs to the firm")

    existing = (await session.execute(
        select(InvitationRow).where(
            InvitationRow.tenant_id == auth.tenant_id,
            InvitationRow.email == email,
            InvitationRow.status == "pending",
            InvitationRow.expires_at > now,
        )
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(409, "An active invitation already exists for this email")

    token = secrets.token_urlsafe(48)
    provider_invitation_id = None
    provider_organization_id = None
    settings = get_settings()
    if settings.auth_provider == "auth0":
        from cyrenza.auth.auth0_management import create_organization_invitation

        tenant = await session.get(TenantRow, auth.tenant_id)
        if not tenant or not tenant.auth0_org_id:
            raise HTTPException(503, "Firm Auth0 Organization is not configured")
        provider_organization_id = tenant.auth0_org_id
        inviter = await session.get(UserRow, auth.user_id)
        profile = (inviter.profile or {}) if inviter else {}
        inviter_name = (
            profile.get("display_name")
            or " ".join(
                part for part in (
                    profile.get("first_name"),
                    profile.get("last_name"),
                ) if part
            )
            or auth.email
            or "Cyrenza firm administrator"
        )
        provider_invitation = await create_organization_invitation(
            organization_id=tenant.auth0_org_id,
            inviter_name=inviter_name,
            invitee_email=email,
            role=role,
        )
        token = provider_invitation.ticket_id
        provider_invitation_id = provider_invitation.invitation_id

    invitation = InvitationRow(
        tenant_id=auth.tenant_id,
        email=email,
        role=role,
        invited_by=auth.user_id,
        token=token,
        provider_invitation_id=provider_invitation_id,
        expires_at=now + timedelta(days=7),
    )
    session.add(invitation)
    try:
        await session.commit()
    # rationale: any local persistence failure must compensate the provider
    # invitation before the original database error is propagated.
    except Exception:
        await session.rollback()
        if provider_invitation_id and provider_organization_id:
            from cyrenza.auth.auth0_management import (
                delete_organization_invitation,
            )
            try:
                await delete_organization_invitation(
                    organization_id=provider_organization_id,
                    invitation_id=provider_invitation_id,
                )
            except HTTPException:
                pass
        raise
    return invitation


@router.post(
    "/org/invitations",
    status_code=201,
    response_model=FirmInvitationCreateResponse,
)
async def invite_user(
    body: FirmInvitationCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await _require_org_write(session, auth, ["admin", "owner"])
    email = body.email.strip().lower()
    role = body.role
    if not email:
        raise HTTPException(400, "Email is required")

    invitation = await _create_firm_invitation(
        auth=auth,
        email=email,
        role=role,
        session=session,
    )

    await log_activity(auth, "user.invited", "user", details={"email": email, "role": role}, db=session)
    await session.commit()

    return {
        "invitation_id": invitation.id,
        "email": email,
        "role": role,
        "status": "pending",
        "expires_at": invitation.expires_at,
    }


@router.post(
    "/org/invitations/bulk",
    status_code=201,
    response_model=FirmBulkInvitationResponse,
)
async def bulk_invite(
    body: FirmBulkInvitationCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await _require_org_write(session, auth, ["admin", "owner"])
    emails = body.emails
    role = body.role

    results = []
    seen = set()
    for email in emails:
        email = email.strip().lower()
        if not email or email in seen:
            results.append({"email": email, "status": "skipped_duplicate"})
            continue
        seen.add(email)

        try:
            await _create_firm_invitation(
                auth=auth,
                email=email,
                role=role,
                session=session,
            )
            results.append({"email": email, "status": "invited"})
        except HTTPException as exc:
            results.append({
                "email": email,
                "status": "failed",
                "detail": str(exc.detail),
            })

    await log_activity(auth, "user.bulk_invited", "user", details={"count": len(seen)}, db=session)
    await session.commit()
    return {"results": results, "total_invited": sum(1 for r in results if r["status"] == "invited")}


@router.get("/org/invitations", response_model=list[FirmInvitationResponse])
async def list_invitations(
    auth: AuthContext = Depends(get_current_user),
    status: str | None = Query(None),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import InvitationRow

    stmt = select(InvitationRow).where(InvitationRow.tenant_id == auth.tenant_id)
    if status:
        stmt = stmt.where(InvitationRow.status == status)
    stmt = stmt.order_by(InvitationRow.created_at.desc()).limit(200)
    result = await session.execute(stmt)
    return [
        {"invitation_id": i.id, "email": i.email, "role": i.role,
         "status": i.status, "expires_at": i.expires_at,
         "created_at": i.created_at}
        for i in result.scalars().all()
    ]


@router.delete("/org/invitations/{invitation_id}", status_code=204)
async def cancel_invitation(
    invitation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await _require_org_write(session, auth, ["admin", "owner"])
    from cyrenza.models import InvitationRow, TenantRow
    inv = await session.get(InvitationRow, invitation_id)
    if not inv or inv.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Invitation not found")
    if inv.status not in ("pending", "cancellation_pending"):
        raise HTTPException(409, "Only an active invitation can be cancelled")

    # Revoke Cyrenza acceptance before contacting the identity provider. If
    # Auth0 is unavailable, the emailed ticket may still authenticate there,
    # but it can no longer provision a Cyrenza identity.
    if inv.status == "pending":
        inv.status = "cancellation_pending"
        await session.commit()
    if inv.provider_invitation_id:
        from cyrenza.auth.auth0_management import delete_organization_invitation

        tenant = await session.get(TenantRow, auth.tenant_id)
        if not tenant or not tenant.auth0_org_id:
            raise HTTPException(503, "Firm Auth0 Organization is not configured")
        await delete_organization_invitation(
            organization_id=tenant.auth0_org_id,
            invitation_id=inv.provider_invitation_id,
        )
    inv.status = "cancelled"
    await session.commit()
    await log_activity(auth, "invitation.cancelled", "invitation", inv.id, {"email": inv.email}, session)
    await session.commit()


@router.post(
    "/org/ownership-transfer",
    response_model=FirmOwnershipTransferResponse,
)
async def transfer_ownership(
    body: FirmOwnershipTransferRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Transfer the single authoritative firm-owner role."""
    target = await _require_org_member_write(session, auth, ["owner"], body.target_user_id.strip())
    from cyrenza.auth.organization_queries import (
        transfer_firm_workspace_ownership,
    )
    from cyrenza.models import UserRow
    from cyrenza.security.audit import log_security_event

    target_user_id = body.target_user_id.strip()
    if not target_user_id or target_user_id == auth.user_id:
        raise HTTPException(400, "A different active firm member is required")

    current_owner = await session.get(UserRow, auth.user_id)
    if (
        current_owner is None
        or current_owner.tenant_id != auth.tenant_id
        or current_owner.role != "owner"
    ):
        raise HTTPException(403, "Firm owner access required")
    if (
        target is None
        or target.tenant_id != auth.tenant_id
        or target.status != "active"
    ):
        raise HTTPException(404, "Active firm member not found")

    current_owner.role = "admin"
    target.role = "owner"
    await transfer_firm_workspace_ownership(
        session,
        tenant_id=auth.tenant_id,
        previous_owner_id=current_owner.id,
        new_owner_id=target.id,
    )

    await log_security_event(
        "identity.ownership_transferred",
        auth.tenant_id,
        auth.user_id,
        auth.email,
        "user",
        target.id,
        {
            "previous_owner_id": current_owner.id,
            "new_owner_id": target.id,
        },
        session,
        credential_id=auth.credential_id or None,
        request_id=auth.request_id or None,
    )
    await log_activity(
        auth,
        "ownership.transferred",
        "user",
        target.id,
        {"previous_owner_id": current_owner.id},
        session,
    )
    await session.commit()
    return {
        "status": "transferred",
        "previous_owner_id": current_owner.id,
        "owner_id": target.id,
    }


# --- Org User Management ---

@router.get("/org/users", response_model=list[FirmUserResponse])
async def list_org_users(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import UserRow
    stmt = select(UserRow).where(
        UserRow.tenant_id == auth.tenant_id, UserRow.status != "deactivated"
    ).order_by(UserRow.created_at)
    result = await session.execute(stmt)
    return [
        {"user_id": u.id, "email": u.email, "username": u.username,
         "role": "member" if u.role == "user" else u.role,
         "status": u.status, "profile": u.profile, "created_at": u.created_at, "last_login_at": u.last_login_at}
        for u in result.scalars().all()
    ]


@router.patch(
    "/org/users/{user_id}/role",
    response_model=FirmUserRoleResponse,
)
async def change_user_role(
    user_id: str,
    body: FirmUserRoleUpdate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    user = await _require_org_member_write(session, auth, ["owner"], user_id)
    new_role = body.role
    if user.role == "owner":
        raise HTTPException(
            409,
            "Use ownership transfer to change the firm owner",
        )
    old_role = user.role
    stored_role = "admin" if new_role == "admin" else "user"
    user.role = stored_role
    await session.commit()
    await log_activity(
        auth,
        "role.changed",
        "user",
        user_id,
        {"old_role": old_role, "new_role": stored_role},
        session,
    )
    await session.commit()
    return {"status": "updated", "user_id": user_id, "role": new_role}


@router.patch(
    "/org/users/{user_id}/status",
    response_model=FirmUserStatusResponse,
)
async def change_user_status(
    user_id: str,
    body: FirmUserStatusUpdate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Suspend or reactivate one firm member without changing identity membership."""
    user = await _require_org_member_write(session, auth, ["admin", "owner"], user_id)
    from cyrenza.security.audit import log_security_event
    from cyrenza.workspaces.lifecycle import ensure_personal_workspace

    new_status = body.status

    if user.id == auth.user_id:
        raise HTTPException(400, "You cannot change your own access status")
    if user.role == "owner":
        raise HTTPException(400, "Cannot suspend the organization owner")
    if user.status == "deactivated":
        raise HTTPException(409, "A deprovisioned user cannot be reactivated")

    old_status = user.status
    if old_status == new_status:
        return {"status": new_status, "user_id": user.id}

    changed_at = datetime.now(UTC).isoformat()
    profile = dict(user.profile or {})
    lifecycle = dict(profile.get("identity_lifecycle") or {})
    lifecycle.update({
        "state": "suspended" if new_status == "suspended" else "active",
        "status_changed_at": changed_at,
        "status_changed_by": auth.user_id,
    })
    profile["identity_lifecycle"] = lifecycle
    user.profile = profile
    user.status = new_status
    revoked_service_keys = 0
    if new_status == "suspended":
        from cyrenza.security.api_key_lifecycle import revoke_user_api_keys

        revoked_service_keys = await revoke_user_api_keys(
            session,
            tenant_id=auth.tenant_id,
            user_id=user.id,
            revoked_by_user_id=auth.user_id,
        )
    if new_status == "active":
        await ensure_personal_workspace(session, user=user)
    event_type = (
        "identity.suspended"
        if new_status == "suspended"
        else "identity.reactivated"
    )
    await log_security_event(
        event_type,
        auth.tenant_id,
        auth.user_id,
        auth.email,
        "user",
        user.id,
        {
            "email": user.email,
            "old_status": old_status,
            "revoked_service_keys": revoked_service_keys,
        },
        session,
    )
    await log_activity(
        auth,
        event_type,
        "user",
        user.id,
        {
            "email": user.email,
            "old_status": old_status,
            "revoked_service_keys": revoked_service_keys,
        },
        session,
    )
    await session.commit()
    return {"status": new_status, "user_id": user.id}


@router.delete("/org/users/{user_id}", status_code=204)
async def remove_user(
    user_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    user = await _require_org_member_write(session, auth, ["admin", "owner"], user_id)
    from cyrenza.auth.organization_queries import (
        remove_firm_workspace_memberships,
    )
    from cyrenza.models import TenantRow, UserRow
    from cyrenza.security.audit import log_security_event
    from cyrenza.workspaces.lifecycle import (
        archive_personal_workspace,
        reassign_owned_shared_workspaces,
    )

    if user.role == "owner":
        raise HTTPException(400, "Cannot remove the organization owner")

    deprovisioned_at = datetime.now(UTC).isoformat()
    profile = dict(user.profile or {})
    identity_lifecycle = dict(profile.get("identity_lifecycle") or {})
    identity_lifecycle.update({
        "state": "deprovisioning",
        "requested_at": deprovisioned_at,
        "requested_by": auth.user_id,
    })
    profile["identity_lifecycle"] = identity_lifecycle
    user.profile = profile
    user.status = "deactivated"
    from cyrenza.security.api_key_lifecycle import revoke_user_api_keys

    revoked_service_keys = await revoke_user_api_keys(
        session,
        tenant_id=auth.tenant_id,
        user_id=user.id,
        revoked_by_user_id=auth.user_id,
    )
    firm_owner = await session.scalar(select(UserRow).where(
        UserRow.tenant_id == auth.tenant_id,
        UserRow.role == "owner",
        UserRow.status == "active",
    ).limit(1))
    if firm_owner is None:
        raise HTTPException(409, "Firm owner is required before removing a member")
    reassigned_workspace_ids = await reassign_owned_shared_workspaces(
        session,
        tenant_id=auth.tenant_id,
        previous_owner_id=user.id,
        new_owner_id=firm_owner.id,
    )
    await archive_personal_workspace(
        session,
        tenant_id=auth.tenant_id,
        user_id=user.id,
    )
    await remove_firm_workspace_memberships(
        session,
        tenant_id=auth.tenant_id,
        user_id=user_id,
    )
    await log_security_event(
        "identity.deprovisioning_started",
        auth.tenant_id,
        auth.user_id,
        auth.email,
        "user",
        user_id,
        {
            "email": user.email,
            "identity_provider": user.identity_provider,
            "external_id_present": bool(user.external_id),
            "reassigned_workspace_ids": reassigned_workspace_ids,
            "revoked_service_keys": revoked_service_keys,
        },
        session,
    )
    await session.commit()

    settings = get_settings()
    tenant = await session.get(TenantRow, auth.tenant_id)
    provider_removed = False
    if (
        settings.auth_provider == "auth0"
        and user.identity_provider == "auth0"
        and user.external_id
    ):
        if not tenant or not tenant.auth0_org_id:
            profile = dict(user.profile or {})
            identity_lifecycle = dict(profile.get("identity_lifecycle") or {})
            identity_lifecycle.update({
                "state": "provider_removal_pending",
                "last_attempt_at": datetime.now(UTC).isoformat(),
                "failure": "organization_not_configured",
            })
            profile["identity_lifecycle"] = identity_lifecycle
            user.profile = profile
            await log_security_event(
                "identity.provider_deprovision_failed",
                auth.tenant_id,
                auth.user_id,
                auth.email,
                "user",
                user_id,
                {"provider": "auth0", "reason": "organization_not_configured"},
                session,
            )
            await session.commit()
            raise HTTPException(503, "Firm Auth0 Organization is not configured")
        from cyrenza.auth.auth0_management import remove_organization_member

        try:
            await remove_organization_member(
                organization_id=tenant.auth0_org_id,
                member_id=user.external_id,
            )
            provider_removed = True
        except HTTPException:
            profile = dict(user.profile or {})
            identity_lifecycle = dict(profile.get("identity_lifecycle") or {})
            identity_lifecycle.update({
                "state": "provider_removal_pending",
                "last_attempt_at": datetime.now(UTC).isoformat(),
            })
            profile["identity_lifecycle"] = identity_lifecycle
            user.profile = profile
            await log_security_event(
                "identity.provider_deprovision_failed",
                auth.tenant_id,
                auth.user_id,
                auth.email,
                "user",
                user_id,
                {"provider": "auth0"},
                session,
            )
            await session.commit()
            raise

    profile = dict(user.profile or {})
    identity_lifecycle = dict(profile.get("identity_lifecycle") or {})
    identity_lifecycle.update({
        "state": "deprovisioned",
        "completed_at": datetime.now(UTC).isoformat(),
        "provider_membership_removed": provider_removed,
    })
    profile["identity_lifecycle"] = identity_lifecycle
    user.profile = profile
    await log_security_event(
        "identity.deprovisioned",
        auth.tenant_id,
        auth.user_id,
        auth.email,
        "user",
        user_id,
        {
            "email": user.email,
            "provider_membership_removed": provider_removed,
            "reassigned_workspace_ids": reassigned_workspace_ids,
        },
        session,
    )
    await log_activity(
        auth,
        "user.removed",
        "user",
        user_id,
        {"email": user.email, "provider_membership_removed": provider_removed},
        session,
    )
    await session.commit()


# --- Org Billing Dashboard ---

@router.get("/org/billing", response_model=FirmBillingResponse)
async def org_billing_dashboard(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import TenantQuotaRow, TenantRow, UsageEventRow

    tenant = await session.get(TenantRow, auth.tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found")

    month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    billed = (
        UsageEventRow.tenant_id == auth.tenant_id,
        UsageEventRow.created_at >= month_start,
        UsageEventRow.event_type != "provider_attempt",
    )

    token_sum = (await session.execute(
        select(func.coalesce(func.sum(UsageEventRow.total_tokens), 0))
        .where(*billed)
    )).scalar() or 0
    cost_sum = (await session.execute(
        select(func.coalesce(func.sum(UsageEventRow.cost_usd), 0.0))
        .where(*billed)
    )).scalar() or 0.0

    quota = (await session.execute(
        select(TenantQuotaRow).where(TenantQuotaRow.tenant_id == auth.tenant_id)
    )).scalar_one_or_none()
    token_limit = quota.monthly_token_limit if quota else 0
    percent_used = round(token_sum / max(token_limit, 1) * 100, 1) if token_limit else 0

    by_agent = (await session.execute(
        select(UsageEventRow.agent_id, func.sum(UsageEventRow.total_tokens), func.count(UsageEventRow.id))
        .where(*billed)
        .group_by(UsageEventRow.agent_id)
    )).all()

    by_user = (await session.execute(
        select(UsageEventRow.user_id, func.sum(UsageEventRow.total_tokens), func.count(UsageEventRow.id))
        .where(*billed)
        .group_by(UsageEventRow.user_id)
    )).all()

    result = {
        "plan": tenant.plan,
        "billing_period": {"start": month_start.isoformat(), "end": datetime.now(UTC).isoformat()},
        "tokens": {"used": token_sum, "limit": token_limit, "remaining": max(0, token_limit - token_sum), "percent_used": percent_used},
        "cost_usd": round(cost_sum, 2),
        "by_agent": [{"agent_id": a or "unknown", "tokens": int(t), "runs": int(c)} for a, t, c in by_agent],
        "by_user": [{"user_id": u or "unknown", "tokens": int(t), "runs": int(c)} for u, t, c in by_user],
    }
    if percent_used > 80:
        result["warning"] = f"Approaching monthly token limit ({percent_used}% used)"
    return result


# --- Org Settings ---

@router.get("/org/profile", response_model=FirmProfileResponse)
async def get_org_profile(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the firm identity visible to every authenticated member."""
    from cyrenza.models import TenantRow

    tenant = await session.get(TenantRow, auth.tenant_id)
    if not tenant or not tenant.is_active:
        raise HTTPException(404, "Firm not found")
    branding = (tenant.settings or {}).get("branding") or {}
    return {
        "name": tenant.name,
        "slug": tenant.slug,
        "logo_url": branding.get("logo_url"),
        "logo_file_id": branding.get("logo_file_id"),
    }


@router.get("/org/settings", response_model=FirmSettingsResponse)
async def get_org_settings(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import TenantRow
    tenant = await session.get(TenantRow, auth.tenant_id)
    if not tenant:
        raise HTTPException(404)
    return {
        "name": tenant.name, "slug": tenant.slug, "plan": tenant.plan,
        "settings": tenant.settings or {},
    }


@router.patch("/org/settings", response_model=FirmSettingsUpdatedResponse)
async def update_org_settings(
    body: FirmSettingsUpdate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await _require_org_write(session, auth, ["admin", "owner"])
    from cyrenza.models import TenantRow
    tenant = await session.scalar(select(TenantRow).where(TenantRow.id == auth.tenant_id).with_for_update().execution_options(populate_existing=True))
    if not tenant:
        raise HTTPException(404)
    updates = body.model_dump(exclude_unset=True)
    if any(value is None for value in updates.values()):
        raise HTTPException(422, "Omit settings that should remain unchanged; top-level null values are not supported")
    current = dict(tenant.settings or {})
    if "default_model_tier" in updates:
        current["default_model_tier"] = updates["default_model_tier"]
    if "branding" in updates:
        current["branding"] = {**(current.get("branding") or {}), **updates["branding"]}
    if "assistant_email" in updates:
        current["assistant_email"] = {**(current.get("assistant_email") or {}), **updates["assistant_email"]}
    tenant.settings = current
    if "name" in updates:
        tenant.name = updates["name"]
    await log_activity(auth, "settings.updated", "settings", details={"keys": list(updates)}, db=session)
    await session.commit()
    return {"status": "updated"}


@router.get("/org/onboarding", response_model=FirmOnboardingState)
async def get_org_onboarding(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """First-run cold-start state for the workspace 'Get started' checklist.

    Gated to admin/owner because connecting sources and seeding prior work
    are firm-level setup actions."""
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import TenantRow
    tenant = await session.get(TenantRow, auth.tenant_id)
    if not tenant:
        raise HTTPException(404)
    onb = (tenant.settings or {}).get("onboarding", {})
    return {
        "dismissed": bool(onb.get("dismissed", False)),
    }


@router.patch("/org/onboarding", response_model=FirmOnboardingState)
async def update_org_onboarding(
    body: FirmOnboardingUpdate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Persist the cold-start checklist state (currently just ``dismissed``)
    into ``TenantRow.settings.onboarding`` — no migration needed."""
    await _require_org_write(session, auth, ["admin", "owner"])
    from cyrenza.models import TenantRow
    tenant = await session.scalar(select(TenantRow).where(TenantRow.id == auth.tenant_id).with_for_update().execution_options(populate_existing=True))
    if not tenant:
        raise HTTPException(404)
    # New top-level dict so SQLAlchemy reliably flags the JSONB column dirty.
    current = dict(tenant.settings or {})
    onb = dict(current.get("onboarding", {}))
    onb["dismissed"] = body.dismissed
    current["onboarding"] = onb
    tenant.settings = current
    await session.commit()
    return {"dismissed": bool(onb.get("dismissed", False))}


# --- Activity Log ---

@router.get("/org/activity", response_model=list[FirmActivityResponse])
async def get_activity_log(
    auth: AuthContext = Depends(get_current_user),
    action: str | None = Query(None),
    resource_type: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import ActivityLogRow

    stmt = select(ActivityLogRow).where(ActivityLogRow.tenant_id == auth.tenant_id)
    if action:
        stmt = stmt.where(ActivityLogRow.action == action)
    if resource_type:
        stmt = stmt.where(ActivityLogRow.resource_type == resource_type)
    stmt = stmt.order_by(ActivityLogRow.created_at.desc()).offset((page - 1) * page_size).limit(page_size)

    result = await session.execute(stmt)
    return [
        {"id": e.id, "actor_id": e.actor_id, "actor_email": e.actor_email, "action": e.action,
         "resource_type": e.resource_type, "resource_id": e.resource_id,
         "details": e.details or {}, "created_at": e.created_at, "immutable": e.immutable}
        for e in result.scalars().all()
    ]
