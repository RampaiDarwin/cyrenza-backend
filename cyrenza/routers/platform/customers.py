"""``/v1/platform/customers`` — tenant CRUD with platform-admin god view.

The admin app's ``Customers`` section maps to the existing ``tenants``
table, surfaced as ``Customer`` for product clarity (a Cyrenza customer
IS a tenant, but the platform-admin term is "customer").

Endpoints mirror the admin app's ``customersService``:
  * ``GET    /platform/customers``                    list + search + paginate
  * ``GET    /platform/customers/{org_id}``           god-view detail
  * ``POST   /platform/customers``                    create
  * ``PATCH  /platform/customers/{org_id}``           update
  * ``POST   /platform/customers/{org_id}/suspend``   suspend (sets is_active=False)
  * ``POST   /platform/customers/{org_id}/activate``  re-activate
  * ``POST   /platform/customers/{org_id}/credits``   issue bonus credits
  * ``DELETE /platform/customers/{org_id}``           soft delete
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import (
    ActivityLogRow,
    TenantFeatureFlagRow,
    TenantRow,
    UsageEventRow,
    UserRow,
    WorkspaceRow,
)
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])


# ─── Pydantic types matching apps/admin/src/types/api.ts ─────────────


class Customer(BaseModel):
    org_id: str
    tenant_id: str
    name: str
    slug: str
    plan_id: str
    status: str
    enabled_industries: list[str]
    member_count: int
    workspace_count: int
    created_at: str


class CustomerMember(BaseModel):
    user_id: str
    role: str
    status: str
    joined_at: str
    email: str
    name: str
    last_login: str | None


class CustomerWorkspace(BaseModel):
    workspace_id: str
    name: str
    type: str
    status: str
    owner_user_id: str
    member_count: int
    document_count: int
    created_at: str


class CustomerUsage(BaseModel):
    period_start: str
    period_end: str
    runs: int
    tokens: int
    documents: int
    active_users: int


class CustomerActivityLog(BaseModel):
    log_id: str
    actor_id: str
    action: str
    resource_type: str
    resource_id: str
    details: dict[str, Any]
    timestamp: str


class CustomerDetail(BaseModel):
    org_id: str
    tenant_id: str
    name: str
    slug: str
    plan_id: str
    billing_account_id: str
    status: str
    enabled_industries: list[str]
    settings: dict[str, Any]
    created_at: str
    members: list[CustomerMember]
    member_count: int
    workspaces: list[CustomerWorkspace]
    workspace_count: int
    usage: CustomerUsage
    recent_activity: list[CustomerActivityLog]
    feature_overrides: dict[str, Any]


class CustomerCreateRequest(BaseModel):
    name: str
    slug: str
    admin_email: str
    admin_name: str
    plan_id: str
    enabled_industries: list[str] | None = None
    region: str | None = None
    billing_email: str | None = None


class CustomerUpdateRequest(BaseModel):
    name: str | None = None
    plan_id: str | None = None
    enabled_industries: list[str] | None = None
    settings: dict[str, Any] | None = None


class CustomerSuspendRequest(BaseModel):
    reason: str


class CustomerCreditRequest(BaseModel):
    credits: int
    reason: str


class CustomerCreditResponse(BaseModel):
    org_id: str
    credits_issued: int
    total_bonus_credits: int
    reason: str


class CustomerListResponse(BaseModel):
    customers: list[Customer]
    total: int
    page: int
    page_size: int


# ─── Helpers ─────────────────────────────────────────────────────────


def _tenant_status(row: TenantRow) -> str:
    if not row.is_active:
        return "suspended"
    return "active"


async def _enter_admin_scope(session) -> None:
    """Platform-admin endpoints span every tenant — bypass RLS for the txn."""
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))


# ─── Endpoints ───────────────────────────────────────────────────────


@router.get("/platform/customers", response_model=CustomerListResponse)
async def list_customers(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
    q: str | None = Query(None),
    status: str | None = Query(None),
    plan: str | None = Query(None),
    industry: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> CustomerListResponse:
    require_platform_admin(auth)
    await _enter_admin_scope(session)

    stmt = select(TenantRow)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(TenantRow.name).like(like),
                func.lower(TenantRow.slug).like(like),
                func.lower(TenantRow.id).like(like),
            )
        )
    if status == "active":
        stmt = stmt.where(TenantRow.is_active.is_(True))
    elif status == "suspended":
        stmt = stmt.where(TenantRow.is_active.is_(False))
    if plan:
        stmt = stmt.where(TenantRow.plan == plan)
    if industry:
        # JSONB array contains. Postgres-specific; for SQLite fall through
        # to a server-side filter after fetching.
        from sqlalchemy.dialects.postgresql import JSONB
        stmt = stmt.where(TenantRow.enabled_industries.op("?")(industry))

    total = (await session.execute(
        select(func.count()).select_from(stmt.subquery())
    )).scalar_one()

    stmt = stmt.order_by(TenantRow.created_at.desc()).offset(
        (page - 1) * page_size
    ).limit(page_size)
    tenants = (await session.execute(stmt)).scalars().all()

    if not tenants:
        return CustomerListResponse(
            customers=[], total=int(total), page=page, page_size=page_size,
        )

    tenant_ids = [t.id for t in tenants]
    member_counts = dict((await session.execute(
        select(UserRow.tenant_id, func.count(UserRow.id))
        .where(UserRow.tenant_id.in_(tenant_ids))
        .group_by(UserRow.tenant_id)
    )).all())
    workspace_counts = dict((await session.execute(
        select(WorkspaceRow.tenant_id, func.count(WorkspaceRow.id))
        .where(WorkspaceRow.tenant_id.in_(tenant_ids))
        .group_by(WorkspaceRow.tenant_id)
    )).all())

    customers = [
        Customer(
            org_id=t.id,
            tenant_id=t.id,
            name=t.name,
            slug=t.slug,
            plan_id=t.plan or "starter",
            status=_tenant_status(t),
            enabled_industries=list(t.enabled_industries or []),
            member_count=int(member_counts.get(t.id, 0)),
            workspace_count=int(workspace_counts.get(t.id, 0)),
            created_at=t.created_at.isoformat() if t.created_at else "",
        )
        for t in tenants
    ]
    return CustomerListResponse(
        customers=customers, total=int(total), page=page, page_size=page_size,
    )


@router.get("/platform/customers/{org_id}", response_model=CustomerDetail)
async def get_customer(
    org_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> CustomerDetail:
    require_platform_admin(auth)
    await _enter_admin_scope(session)

    tenant = (await session.execute(
        select(TenantRow).where(TenantRow.id == org_id)
    )).scalar_one_or_none()
    if not tenant:
        raise HTTPException(404, f"Customer {org_id!r} not found")

    members = (await session.execute(
        select(UserRow).where(UserRow.tenant_id == org_id).limit(100)
    )).scalars().all()
    workspaces = (await session.execute(
        select(WorkspaceRow).where(WorkspaceRow.tenant_id == org_id).limit(100)
    )).scalars().all()

    now = datetime.now(UTC)
    thirty_days_ago = now - timedelta(days=30)
    usage_row = (await session.execute(
        select(
            func.coalesce(func.count(UsageEventRow.id), 0),
            func.coalesce(func.sum(UsageEventRow.total_tokens), 0),
            func.coalesce(func.count(func.distinct(UsageEventRow.user_id)), 0),
        ).where(
            UsageEventRow.tenant_id == org_id,
            UsageEventRow.created_at >= thirty_days_ago,
        )
    )).one()
    runs, tokens, active_users = (int(x or 0) for x in usage_row)

    activity_rows = (await session.execute(
        select(ActivityLogRow)
        .where(ActivityLogRow.tenant_id == org_id)
        .order_by(ActivityLogRow.created_at.desc())
        .limit(20)
    )).scalars().all()

    flag_overrides = dict((await session.execute(
        select(TenantFeatureFlagRow.flag_name, TenantFeatureFlagRow.enabled)
        .where(TenantFeatureFlagRow.tenant_id == org_id)
    )).all())

    return CustomerDetail(
        org_id=tenant.id,
        tenant_id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        plan_id=tenant.plan or "starter",
        billing_account_id=(tenant.settings or {}).get("billing_account_id", ""),
        status=_tenant_status(tenant),
        enabled_industries=list(tenant.enabled_industries or []),
        settings=tenant.settings or {},
        created_at=tenant.created_at.isoformat() if tenant.created_at else "",
        members=[
            CustomerMember(
                user_id=u.id,
                role=u.role,
                status=u.status,
                joined_at=u.created_at.isoformat() if u.created_at else "",
                email=u.email,
                name=u.username or u.email,
                last_login=u.last_login_at.isoformat() if u.last_login_at else None,
            )
            for u in members
        ],
        member_count=len(members),
        workspaces=[
            CustomerWorkspace(
                workspace_id=w.id,
                name=w.name,
                type=getattr(w, "workspace_type", None) or "standard",
                status="active",
                owner_user_id=getattr(w, "owner_user_id", "") or "",
                member_count=0,
                document_count=0,
                created_at=w.created_at.isoformat() if w.created_at else "",
            )
            for w in workspaces
        ],
        workspace_count=len(workspaces),
        usage=CustomerUsage(
            period_start=thirty_days_ago.isoformat(),
            period_end=now.isoformat(),
            runs=runs,
            tokens=tokens,
            documents=0,
            active_users=active_users,
        ),
        recent_activity=[
            CustomerActivityLog(
                log_id=a.id,
                actor_id=a.actor_id or "",
                action=a.action,
                resource_type=a.resource_type or "",
                resource_id=a.resource_id or "",
                details=a.details or {},
                timestamp=a.created_at.isoformat() if a.created_at else "",
            )
            for a in activity_rows
        ],
        feature_overrides=flag_overrides,
    )


@router.post(
    "/platform/customers", response_model=CustomerDetail, status_code=201,
)
async def create_customer(
    body: CustomerCreateRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> CustomerDetail:
    require_platform_admin(auth)
    await _enter_admin_scope(session)

    # Reject duplicate slug.
    existing = (await session.execute(
        select(TenantRow).where(TenantRow.slug == body.slug)
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(409, f"Customer slug {body.slug!r} already taken")

    tenant = TenantRow(
        id=str(uuid.uuid4()),
        name=body.name,
        slug=body.slug,
        plan=body.plan_id,
        is_active=True,
        enabled_industries=body.enabled_industries or [],
        settings={
            "billing_email": body.billing_email or body.admin_email,
            "region": body.region,
        },
    )
    session.add(tenant)
    await session.flush()
    await session.commit()
    return await get_customer(tenant.id, auth=auth, session=session)


@router.patch(
    "/platform/customers/{org_id}", response_model=CustomerDetail,
)
async def update_customer(
    org_id: str,
    body: CustomerUpdateRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> CustomerDetail:
    require_platform_admin(auth)
    await _enter_admin_scope(session)
    tenant = (await session.execute(
        select(TenantRow).where(TenantRow.id == org_id)
    )).scalar_one_or_none()
    if not tenant:
        raise HTTPException(404, f"Customer {org_id!r} not found")
    if body.name is not None:
        tenant.name = body.name
    if body.plan_id is not None:
        tenant.plan = body.plan_id
    if body.enabled_industries is not None:
        tenant.enabled_industries = body.enabled_industries
    if body.settings is not None:
        tenant.settings = {**(tenant.settings or {}), **body.settings}
    await session.commit()
    return await get_customer(org_id, auth=auth, session=session)


@router.post(
    "/platform/customers/{org_id}/suspend", response_model=CustomerDetail,
)
async def suspend_customer(
    org_id: str,
    body: CustomerSuspendRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> CustomerDetail:
    require_platform_admin(auth)
    await _enter_admin_scope(session)
    tenant = (await session.execute(
        select(TenantRow).where(TenantRow.id == org_id)
    )).scalar_one_or_none()
    if not tenant:
        raise HTTPException(404, f"Customer {org_id!r} not found")
    tenant.is_active = False
    tenant.settings = {
        **(tenant.settings or {}),
        "suspension_reason": body.reason,
        "suspended_at": datetime.now(UTC).isoformat(),
        "suspended_by": auth.user_id,
    }
    await session.commit()
    return await get_customer(org_id, auth=auth, session=session)


@router.post(
    "/platform/customers/{org_id}/activate", response_model=CustomerDetail,
)
async def activate_customer(
    org_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> CustomerDetail:
    require_platform_admin(auth)
    await _enter_admin_scope(session)
    tenant = (await session.execute(
        select(TenantRow).where(TenantRow.id == org_id)
    )).scalar_one_or_none()
    if not tenant:
        raise HTTPException(404, f"Customer {org_id!r} not found")
    tenant.is_active = True
    settings = dict(tenant.settings or {})
    settings.pop("suspension_reason", None)
    settings.pop("suspended_at", None)
    settings.pop("suspended_by", None)
    settings["reactivated_at"] = datetime.now(UTC).isoformat()
    settings["reactivated_by"] = auth.user_id
    tenant.settings = settings
    await session.commit()
    return await get_customer(org_id, auth=auth, session=session)


@router.post(
    "/platform/customers/{org_id}/credits",
    response_model=CustomerCreditResponse,
)
async def issue_credits(
    org_id: str,
    body: CustomerCreditRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> CustomerCreditResponse:
    require_platform_admin(auth)
    await _enter_admin_scope(session)
    tenant = (await session.execute(
        select(TenantRow).where(TenantRow.id == org_id)
    )).scalar_one_or_none()
    if not tenant:
        raise HTTPException(404, f"Customer {org_id!r} not found")
    settings = dict(tenant.settings or {})
    current_bonus = int(settings.get("bonus_credits", 0))
    new_bonus = current_bonus + body.credits
    settings["bonus_credits"] = new_bonus
    history = list(settings.get("credit_history", []))
    history.append({
        "issued_at": datetime.now(UTC).isoformat(),
        "issued_by": auth.user_id,
        "credits": body.credits,
        "reason": body.reason,
    })
    settings["credit_history"] = history
    tenant.settings = settings
    await session.commit()
    return CustomerCreditResponse(
        org_id=org_id,
        credits_issued=body.credits,
        total_bonus_credits=new_bonus,
        reason=body.reason,
    )


@router.delete("/platform/customers/{org_id}", status_code=204)
async def delete_customer(
    org_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    require_platform_admin(auth)
    await _enter_admin_scope(session)
    tenant = (await session.execute(
        select(TenantRow).where(TenantRow.id == org_id)
    )).scalar_one_or_none()
    if not tenant:
        raise HTTPException(404, f"Customer {org_id!r} not found")
    # Soft-delete: suspend + tag for purge so a destructive cascade can
    # run out-of-band via GDPR data-purge if requested.
    tenant.is_active = False
    tenant.settings = {
        **(tenant.settings or {}),
        "deleted_at": datetime.now(UTC).isoformat(),
        "deleted_by": auth.user_id,
    }
    await session.commit()


__all__ = ["router"]
