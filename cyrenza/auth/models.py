"""
Auth request/response models.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str
    password: str


class SignupRequest(BaseModel):
    email: str
    password: str = Field(..., min_length=8)
    first_name: str = ""
    last_name: str = ""
    tenant_name: str | None = None
    industries: list[str] = Field(default_factory=list)  # ["finance", "legal"] — verticals to enable


class AcceptInviteRequest(BaseModel):
    token: str
    password: str = Field(..., min_length=8)
    first_name: str = ""
    last_name: str = ""


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str = ""
    token_type: str = "bearer"
    expires_in: int = 3600
    user_id: str
    tenant_id: str


class RefreshRequest(BaseModel):
    refresh_token: str
