"""User profile endpoints — me, update, change password, delete account."""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.config import get_settings

router = APIRouter(tags=["users"])


class UserProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str | None = None
    profile: dict[str, Any] | None = None
    preferences: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_partial_updates(self):
        for key in ("profile", "preferences"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"Omit {key} rather than setting it to null")
        if self.preferences is not None and "professional" in self.preferences:
            ProfessionalPreferences.model_validate(self.preferences["professional"])
        return self


class UserProfileResponse(BaseModel):
    user_id: str
    tenant_id: str
    email: str
    username: str | None = None
    status: Literal["pending", "active", "suspended", "deactivated", "deletion_pending"]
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


async def _current_user_record(session, auth, *, write=False):
    from cyrenza.models import UserRow

    query = select(UserRow).where(UserRow.id == auth.user_id, UserRow.tenant_id == auth.tenant_id)
    if write:
        query = query.with_for_update()
    user = await session.scalar(query.execution_options(populate_existing=True))
    if user is None:
        raise HTTPException(404, "User not found")
    if write and (user.status != "active" or user.deletion_started_at is not None):
        raise HTTPException(403, "This account cannot change settings")
    return user


@router.get("/users/me", response_model=UserProfileResponse)
async def get_current_user_profile(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    user = await _current_user_record(session, auth)
    return _user_profile_response(user)


@router.put("/users/me", response_model=UserProfileResponse)
async def update_current_user(
    body: UserProfileUpdate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    user = await _current_user_record(session, auth, write=True)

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
    user = await _current_user_record(session, auth)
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
    user = await _current_user_record(session, auth, write=True)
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
    user = await _current_user_record(session, auth, write=True)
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

    body = await request.json()
    current_password = body.get("current_password", "")
    new_password = body.get("new_password", "")

    if not isinstance(current_password, str) or not isinstance(new_password, str):
        raise HTTPException(400, "Passwords must be text")
    if not current_password or not new_password:
        raise HTTPException(400, "Current and new passwords are required")
    if len(new_password) < 8:
        raise HTTPException(400, "New password must be at least 8 characters")
    if len(current_password.encode()) > 72 or len(new_password.encode()) > 72:
        raise HTTPException(400, "Passwords cannot exceed 72 UTF-8 bytes")

    user = await _current_user_record(session, auth, write=True)

    if not bcrypt.checkpw(current_password.encode(), user.password_hash.encode()):
        raise HTTPException(401, "Current password is incorrect")

    # Revoke before committing the password. If revocation fails, keep the
    # old password and report failure, not a false sessions_revoked success.
    from cyrenza.auth.middleware import revoke_all_sessions
    try:
        await revoke_all_sessions(auth.user_id)
    # rationale: session revocation is a required part of password change.
    except Exception as exc:
        raise HTTPException(503, "Password was not changed because session revocation is unavailable") from exc
    user.password_hash = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
    await session.commit()
    return {"status": "password_changed", "sessions_revoked": True}
