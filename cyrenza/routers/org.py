"""Organization management — invitations, users, billing, settings, industries, activity."""

import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import delete, func, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import log_activity, require_org_role

router = APIRouter(tags=["org"])


# --- Invitations ---

@router.post("/org/invitations", status_code=201)
async def invite_user(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import InvitationRow

    body = await request.json()
    email = body.get("email", "").strip().lower()
    role = body.get("role", "member")
    if not email:
        raise HTTPException(400, "Email is required")
    if role not in ("admin", "member"):
        raise HTTPException(400, "Role must be 'admin' or 'member'")

    token = secrets.token_urlsafe(48)
    invitation = InvitationRow(
        tenant_id=auth.tenant_id,
        email=email,
        role=role,
        invited_by=auth.user_id,
        token=token,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    session.add(invitation)
    await session.commit()

    await log_activity(auth, "user.invited", "user", details={"email": email, "role": role}, db=session)

    return {"invitation_id": invitation.id, "email": email, "token": token, "expires_at": invitation.expires_at}


@router.post("/org/invitations/bulk", status_code=201)
async def bulk_invite(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import InvitationRow

    body = await request.json()
    emails = body.get("emails", [])
    role = body.get("role", "member")

    if not emails or len(emails) > 500:
        raise HTTPException(400, "Provide 1-500 emails")

    results = []
    seen = set()
    for email in emails:
        email = email.strip().lower()
        if not email or email in seen:
            results.append({"email": email, "status": "skipped_duplicate"})
            continue
        seen.add(email)

        token = secrets.token_urlsafe(48)
        invitation = InvitationRow(
            tenant_id=auth.tenant_id, email=email, role=role,
            invited_by=auth.user_id, token=token,
            expires_at=datetime.now(UTC) + timedelta(days=7),
        )
        session.add(invitation)
        results.append({"email": email, "status": "invited", "token": token})

    await session.commit()
    await log_activity(auth, "user.bulk_invited", "user", details={"count": len(seen)}, db=session)
    return {"results": results, "total_invited": sum(1 for r in results if r["status"] == "invited")}


@router.get("/org/invitations")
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
        {"id": i.id, "email": i.email, "role": i.role, "status": i.status,
         "expires_at": i.expires_at, "created_at": i.created_at}
        for i in result.scalars().all()
    ]


@router.delete("/org/invitations/{invitation_id}", status_code=204)
async def cancel_invitation(
    invitation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import InvitationRow
    inv = await session.get(InvitationRow, invitation_id)
    if not inv or inv.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Invitation not found")
    inv.status = "cancelled"
    await session.commit()
    await log_activity(auth, "invitation.cancelled", "invitation", inv.id, {"email": inv.email}, session)


# --- Org User Management ---

@router.get("/org/users")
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
        {"user_id": u.id, "email": u.email, "username": u.username, "role": u.role,
         "status": u.status, "profile": u.profile, "created_at": u.created_at, "last_login_at": u.last_login_at}
        for u in result.scalars().all()
    ]


@router.patch("/org/users/{user_id}/role")
async def change_user_role(
    user_id: str, request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["owner"])
    from cyrenza.models import UserRow
    body = await request.json()
    new_role = body.get("role")
    if new_role not in ("admin", "member"):
        raise HTTPException(400, "Role must be 'admin' or 'member'")
    user = await session.get(UserRow, user_id)
    if not user or user.tenant_id != auth.tenant_id:
        raise HTTPException(404, "User not found")
    old_role = user.role
    user.role = new_role
    await session.commit()
    await log_activity(auth, "role.changed", "user", user_id, {"old_role": old_role, "new_role": new_role}, session)
    return {"status": "updated", "user_id": user_id, "role": new_role}


@router.delete("/org/users/{user_id}", status_code=204)
async def remove_user(
    user_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow
    user = await session.get(UserRow, user_id)
    if not user or user.tenant_id != auth.tenant_id:
        raise HTTPException(404, "User not found")
    if user.role == "owner":
        raise HTTPException(400, "Cannot remove the organization owner")
    user.status = "deactivated"
    tenant_ws = select(WorkspaceRow.id).where(WorkspaceRow.tenant_id == auth.tenant_id)
    await session.execute(
        delete(WorkspaceMemberRow).where(
            WorkspaceMemberRow.user_id == user_id,
            WorkspaceMemberRow.workspace_id.in_(tenant_ws),
        )
    )
    await session.commit()
    await log_activity(auth, "user.removed", "user", user_id, {"email": user.email}, session)


# --- Org Billing Dashboard ---

@router.get("/org/billing")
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

    token_sum = (await session.execute(
        select(func.coalesce(func.sum(UsageEventRow.total_tokens), 0))
        .where(UsageEventRow.tenant_id == auth.tenant_id, UsageEventRow.created_at >= month_start)
    )).scalar() or 0
    cost_sum = (await session.execute(
        select(func.coalesce(func.sum(UsageEventRow.cost_usd), 0.0))
        .where(UsageEventRow.tenant_id == auth.tenant_id, UsageEventRow.created_at >= month_start)
    )).scalar() or 0.0

    quota = (await session.execute(
        select(TenantQuotaRow).where(TenantQuotaRow.tenant_id == auth.tenant_id)
    )).scalar_one_or_none()
    token_limit = quota.monthly_token_limit if quota else 0
    percent_used = round(token_sum / max(token_limit, 1) * 100, 1) if token_limit else 0

    by_agent = (await session.execute(
        select(UsageEventRow.agent_id, func.sum(UsageEventRow.total_tokens), func.count(UsageEventRow.id))
        .where(UsageEventRow.tenant_id == auth.tenant_id, UsageEventRow.created_at >= month_start)
        .group_by(UsageEventRow.agent_id)
    )).all()

    by_user = (await session.execute(
        select(UsageEventRow.user_id, func.sum(UsageEventRow.total_tokens), func.count(UsageEventRow.id))
        .where(UsageEventRow.tenant_id == auth.tenant_id, UsageEventRow.created_at >= month_start)
        .group_by(UsageEventRow.user_id)
    )).all()

    result = {
        "plan": tenant.plan,
        "enabled_industries": tenant.enabled_industries,
        "billing_period": {"start": month_start.isoformat(), "end": datetime.now(UTC).isoformat()},
        "tokens": {"used": token_sum, "limit": token_limit, "remaining": max(0, token_limit - token_sum), "percent_used": percent_used},
        "cost_usd": round(cost_sum, 2),
        "by_agent": [{"agent_id": a or "unknown", "tokens": int(t), "runs": int(c)} for a, t, c in by_agent],
        "by_user": [{"user_id": u or "unknown", "tokens": int(t), "runs": int(c)} for u, t, c in by_user],
    }
    if percent_used > 80:
        result["warning"] = f"Approaching monthly token limit ({percent_used}% used)"
    return result


# --- Org Settings + Industry Management ---

@router.get("/org/settings")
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
        "enabled_industries": tenant.enabled_industries,
        "settings": tenant.settings or {},
    }


@router.patch("/org/settings")
async def update_org_settings(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import TenantRow
    body = await request.json()
    tenant = await session.get(TenantRow, auth.tenant_id)
    if not tenant:
        raise HTTPException(404)
    current = tenant.settings or {}
    for key in ("disabled_agents", "default_model_tier", "branding"):
        if key in body:
            current[key] = body[key]
    tenant.settings = current
    if "name" in body:
        tenant.name = body["name"]
    await session.commit()
    await log_activity(auth, "settings.updated", "settings", details={"keys": list(body.keys())}, db=session)
    return {"status": "updated"}


@router.get("/org/onboarding")
async def get_org_onboarding(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """First-run cold-start state for the workspace 'Get started' checklist.

    Gated to admin/owner — connecting sources + seeding prior work are
    admin actions, so the checklist is the firm-setup surface they drive.
    ``enabled_industries`` is returned so the FE can derive the
    practice-areas step without a second call."""
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import TenantRow
    tenant = await session.get(TenantRow, auth.tenant_id)
    if not tenant:
        raise HTTPException(404)
    onb = (tenant.settings or {}).get("onboarding", {})
    return {
        "dismissed": bool(onb.get("dismissed", False)),
        "enabled_industries": tenant.enabled_industries or [],
    }


@router.patch("/org/onboarding")
async def update_org_onboarding(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Persist the cold-start checklist state (currently just ``dismissed``)
    into ``TenantRow.settings.onboarding`` — no migration needed."""
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import TenantRow
    body = await request.json()
    tenant = await session.get(TenantRow, auth.tenant_id)
    if not tenant:
        raise HTTPException(404)
    # New top-level dict so SQLAlchemy reliably flags the JSONB column dirty.
    current = dict(tenant.settings or {})
    onb = dict(current.get("onboarding", {}))
    if "dismissed" in body:
        onb["dismissed"] = bool(body["dismissed"])
    current["onboarding"] = onb
    tenant.settings = current
    await session.commit()
    return {"dismissed": bool(onb.get("dismissed", False))}


@router.post("/org/industries", status_code=201)
async def add_industry(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["owner"])
    from cyrenza.models import TenantRow
    body = await request.json()
    industry = body.get("industry", "").strip().lower()
    valid = {"business", "commercial_real_estate", "consulting", "finance", "insurance", "legal", "marketing", "residential_real_estate"}
    if industry not in valid:
        raise HTTPException(400, f"Invalid industry. Valid: {', '.join(sorted(valid))}")
    tenant = await session.get(TenantRow, auth.tenant_id)
    if industry not in (tenant.enabled_industries or []):
        tenant.enabled_industries = (tenant.enabled_industries or []) + [industry]
        await session.commit()
    await log_activity(auth, "industry.added", "settings", details={"industry": industry}, db=session)
    return {"enabled_industries": tenant.enabled_industries}


@router.delete("/org/industries/{industry}", status_code=200)
async def remove_industry(
    industry: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["owner"])
    from cyrenza.models import TenantRow
    tenant = await session.get(TenantRow, auth.tenant_id)
    current = tenant.enabled_industries or []
    if industry in current:
        current.remove(industry)
        tenant.enabled_industries = current
        await session.commit()
    await log_activity(auth, "industry.removed", "settings", details={"industry": industry}, db=session)
    return {"enabled_industries": tenant.enabled_industries}


# --- Activity Log ---

@router.get("/org/activity")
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
         "details": e.details, "created_at": e.created_at}
        for e in result.scalars().all()
    ]
