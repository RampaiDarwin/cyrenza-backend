"""``/v1/platform/operators`` — platform-operator (Cyrenza staff) CRUD.

An operator is a Cyrenza staff member with platform-wide read/write
privilege — distinct from a tenant admin. For now we derive operators
from ``UserRow`` filtered to ``role in ('owner', 'platform_admin',
'super_admin')`` so the dev user (role='owner') shows up. Production
should grow a dedicated ``platform_operators`` table that records role
+ MFA enrolment + audit trail per operator action.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select, text

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import UserRow
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])

_OPERATOR_ROLES = ("owner", "platform_admin", "super_admin")


class Operator(BaseModel):
    operator_id: str
    email: str
    name: str
    role: str
    is_active: bool
    last_login: str | None
    created_at: str


class OperatorListResponse(BaseModel):
    operators: list[Operator]
    total: int


class OperatorCreateRequest(BaseModel):
    user_id: str | None = None
    email: str
    name: str
    role: str = "PLATFORM_SUPPORT"


class OperatorUpdateRequest(BaseModel):
    role: str | None = None
    is_active: bool | None = None


def _to_operator(u: UserRow) -> Operator:
    return Operator(
        operator_id=u.id,
        email=u.email,
        name=u.username or u.email,
        role=u.role.upper() if u.role else "PLATFORM_SUPPORT",
        is_active=(u.status == "active"),
        last_login=u.last_login_at.isoformat() if u.last_login_at else None,
        created_at=u.created_at.isoformat() if u.created_at else "",
    )


@router.get("/platform/operators", response_model=OperatorListResponse)
async def list_operators(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> OperatorListResponse:
    require_platform_admin(auth)
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))
    rows = (await session.execute(
        select(UserRow).where(UserRow.role.in_(_OPERATOR_ROLES))
        .order_by(UserRow.created_at.desc())
    )).scalars().all()
    return OperatorListResponse(
        operators=[_to_operator(r) for r in rows],
        total=len(rows),
    )


@router.post(
    "/platform/operators", response_model=Operator, status_code=201,
)
async def create_operator(
    body: OperatorCreateRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> Operator:
    require_platform_admin(auth)
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    if body.user_id:
        user = (await session.execute(
            select(UserRow).where(UserRow.id == body.user_id)
        )).scalar_one_or_none()
        if not user:
            raise HTTPException(404, "User not found")
    else:
        # Promote an existing user by email; refuse to create a new
        # password-less user from the operator endpoint.
        user = (await session.execute(
            select(UserRow).where(UserRow.email == body.email)
        )).scalar_one_or_none()
        if not user:
            raise HTTPException(
                404,
                "No existing user with that email — operator endpoint promotes "
                "existing users, it does not create them. Run signup first.",
            )
    role_normalized = body.role.lower()
    if role_normalized not in _OPERATOR_ROLES:
        role_normalized = "platform_admin"
    user.role = role_normalized
    if body.name:
        user.username = body.name
    await session.commit()
    return _to_operator(user)


@router.get("/platform/operators/{operator_id}", response_model=Operator)
async def get_operator(
    operator_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> Operator:
    require_platform_admin(auth)
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))
    user = (await session.execute(
        select(UserRow).where(
            UserRow.id == operator_id,
            UserRow.role.in_(_OPERATOR_ROLES),
        )
    )).scalar_one_or_none()
    if not user:
        raise HTTPException(404, "Operator not found")
    return _to_operator(user)


@router.patch("/platform/operators/{operator_id}", response_model=Operator)
async def update_operator(
    operator_id: str,
    body: OperatorUpdateRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> Operator:
    require_platform_admin(auth)
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))
    user = (await session.execute(
        select(UserRow).where(UserRow.id == operator_id)
    )).scalar_one_or_none()
    if not user:
        raise HTTPException(404, "Operator not found")
    if body.role is not None:
        role_normalized = body.role.lower()
        if role_normalized in _OPERATOR_ROLES:
            user.role = role_normalized
    if body.is_active is not None:
        user.status = "active" if body.is_active else "suspended"
    await session.commit()
    return _to_operator(user)


@router.delete("/platform/operators/{operator_id}", status_code=204)
async def delete_operator(
    operator_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    require_platform_admin(auth)
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))
    user = (await session.execute(
        select(UserRow).where(UserRow.id == operator_id)
    )).scalar_one_or_none()
    if not user:
        raise HTTPException(404, "Operator not found")
    # Demote rather than hard-delete — preserves history + prevents
    # foreign-key chaos elsewhere.
    user.role = "user"
    user.status = "suspended"
    await session.commit()


__all__ = ["router"]
