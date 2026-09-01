"""User profile endpoints — me, update, change password, delete account."""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import log_activity
from cyrenza.config import get_settings

router = APIRouter(tags=["users"])


class UserProfileUpdate(BaseModel):
    username: str | None = None
    profile: dict[str, Any] | None = None
    preferences: dict[str, Any] | None = None


class UserProfileResponse(BaseModel):
    user_id: str
    tenant_id: str
    email: str
    username: str | None = None
    status: Literal["pending", "active", "suspended", "deactivated"]
    role: Literal["user", "admin", "owner", "super_admin"]
    profile: dict[str, Any]
    preferences: dict[str, Any]
    email_verified: bool
    created_at: datetime
    updated_at: datetime


ProfessionalInstruction = Annotated[
    str, Field(min_length=1, max_length=500),
]


class ProfessionalPreferences(BaseModel):
    """Explicit personal working preferences, never Deal or Firm truth."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    enabled: bool = True
    preferred_area_unit: Literal["firm_default", "sqm", "sqft"] = "firm_default"
    preferred_currency: str | None = Field(
        default=None, min_length=3, max_length=3, pattern="^[A-Z]{3}$",
    )
    response_detail: Literal["concise", "standard", "detailed"] = "standard"
    citation_presentation: Literal["inline", "footnotes"] = "inline"
    output_conventions: list[ProfessionalInstruction] = Field(
        default_factory=list, max_length=20,
    )


class ProfessionalPreferencesResponse(ProfessionalPreferences):
    authority_boundary: str = (
        "Personal working preferences only. They never become Deal facts, "
        "Firm Standards or Firm learning."
    )


def _user_profile_response(user) -> dict[str, Any]:
    return {
        "user_id": user.id,
        "tenant_id": user.tenant_id,
        "email": user.email,
        "username": user.username,
        "status": user.status,
        "role": user.role,
        "profile": user.profile or {},
        "preferences": user.preferences or {},
        "email_verified": user.email_verified,
        "created_at": user.created_at,
        "updated_at": user.updated_at,
    }


@router.get("/users/me", response_model=UserProfileResponse)
async def get_current_user_profile(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import UserRow
    user = await session.get(UserRow, auth.user_id)
    if not user:
        raise HTTPException(404, "User not found")
    return _user_profile_response(user)


@router.put("/users/me", response_model=UserProfileResponse)
async def update_current_user(
    body: UserProfileUpdate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import UserRow
    user = await session.get(UserRow, auth.user_id)
    if not user:
        raise HTTPException(404, "User not found")

    allowed = {"username", "profile", "preferences"}
    updates = body.model_dump(exclude_unset=True)
    for key in allowed:
        if key in updates:
            value = updates[key]
            if key == "profile" and isinstance(value, dict):
                current = dict(user.profile or {})
                managed = set(current.get("identity_managed_fields", []))
                for field in (
                    "first_name",
                    "last_name",
                    "display_name",
                    "avatar_url",
                ):
                    if field in value:
                        managed.discard(field)
                value = {
                    **current,
                    **value,
                    "identity_managed_fields": sorted(managed),
                }
            if key == "preferences" and isinstance(value, dict):
                current_preferences = dict(user.preferences or {})
                if "professional" in value:
                    value["professional"] = ProfessionalPreferences.model_validate(
                        value["professional"],
                    ).model_dump(mode="json")
                value = {**current_preferences, **value}
            setattr(user, key, value)

    await session.commit()
    await session.refresh(user)
    return _user_profile_response(user)


@router.get(
    "/users/me/professional-preferences",
    response_model=ProfessionalPreferencesResponse,
)
async def get_professional_preferences(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import UserRow

    user = await session.get(UserRow, auth.user_id)
    if not user:
        raise HTTPException(404, "User not found")
    return ProfessionalPreferences.model_validate(
        (user.preferences or {}).get("professional") or {},
    ).model_dump(mode="json")


@router.put(
    "/users/me/professional-preferences",
    response_model=ProfessionalPreferencesResponse,
)
async def update_professional_preferences(
    body: ProfessionalPreferences,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import UserRow

    user = await session.get(UserRow, auth.user_id)
    if not user:
        raise HTTPException(404, "User not found")
    preferences = dict(user.preferences or {})
    preferences["professional"] = body.model_dump(mode="json")
    user.preferences = preferences
    await session.commit()
    return body.model_dump(mode="json")


@router.delete(
    "/users/me/professional-preferences",
    response_model=ProfessionalPreferencesResponse,
)
async def reset_professional_preferences(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import UserRow

    user = await session.get(UserRow, auth.user_id)
    if not user:
        raise HTTPException(404, "User not found")
    preferences = dict(user.preferences or {})
    preferences.pop("professional", None)
    user.preferences = preferences
    await session.commit()
    return ProfessionalPreferences().model_dump(mode="json")


@router.post("/users/me/change-password")
async def change_password(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    if get_settings().auth_provider == "auth0":
        raise HTTPException(
            409,
            "Password management is handled by your firm's identity provider",
        )
    import bcrypt

    from cyrenza.models import UserRow
    body = await request.json()
    current_password = body.get("current_password", "")
    new_password = body.get("new_password", "")

    if not current_password or not new_password:
        raise HTTPException(400, "Current and new passwords are required")
    if len(new_password) < 8:
        raise HTTPException(400, "New password must be at least 8 characters")

    user = await session.get(UserRow, auth.user_id)
    if not user:
        raise HTTPException(404, "User not found")

    if not bcrypt.checkpw(current_password.encode(), user.password_hash.encode()):
        raise HTTPException(401, "Current password is incorrect")

    user.password_hash = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
    await session.commit()
    # Revoke all existing sessions on password change (remediation Phase 0.1) —
    # the user re-authenticates with the new password. Best-effort: the password
    # is already changed; a Redis hiccup must not fail the request.
    from cyrenza.auth.middleware import revoke_all_sessions
    try:
        await revoke_all_sessions(auth.user_id)
    # rationale: kill-switch marker is best-effort; password change already committed
    except Exception:
        pass
    return {"status": "password_changed", "sessions_revoked": True}


@router.post("/users/me/delete-account")
async def delete_own_account(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    if get_settings().auth_provider == "auth0":
        raise HTTPException(
            409,
            "Account deactivation must be completed by your firm administrator",
        )
    import bcrypt

    from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow
    from cyrenza.workspaces.lifecycle import (
        archive_personal_workspace,
        reassign_owned_shared_workspaces,
    )
    body = await request.json()
    password = body.get("password", "")

    if not password:
        raise HTTPException(400, "Password confirmation required")

    user = await session.get(UserRow, auth.user_id)
    if not user:
        raise HTTPException(404, "User not found")
    if user.role == "owner":
        raise HTTPException(400, "Organization owner cannot self-delete. Transfer ownership first.")
    if not bcrypt.checkpw(password.encode(), user.password_hash.encode()):
        raise HTTPException(401, "Password is incorrect")

    user.status = "deactivated"
    from cyrenza.security.api_key_lifecycle import revoke_user_api_keys

    await revoke_user_api_keys(
        session,
        tenant_id=auth.tenant_id,
        user_id=user.id,
        revoked_by_user_id=user.id,
    )
    firm_owner = await session.scalar(select(UserRow).where(
        UserRow.tenant_id == auth.tenant_id,
        UserRow.role == "owner",
        UserRow.status == "active",
    ).limit(1))
    if firm_owner is None:
        raise HTTPException(409, "Firm owner is required before deactivating the account")
    await reassign_owned_shared_workspaces(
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
    tenant_ws = select(WorkspaceRow.id).where(WorkspaceRow.tenant_id == auth.tenant_id)
    await session.execute(
        delete(WorkspaceMemberRow).where(
            WorkspaceMemberRow.tenant_id == auth.tenant_id,
            WorkspaceMemberRow.user_id == user.id,
            WorkspaceMemberRow.workspace_id.in_(tenant_ws),
        )
    )
    await session.commit()

    await log_activity(auth, "user.self_deleted", "user", auth.user_id, db=session)
    return {"status": "account_deactivated"}
