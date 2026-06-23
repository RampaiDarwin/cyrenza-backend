"""Security regression: the platform-operator gate (remediation Phase 0.1).

The cross-tenant account-takeover hole was: open signup -> role='admin' -> the
platform gate accepted role 'admin' -> impersonate any user in any tenant. These
tests lock the fix: tenant role NEVER grants platform access; only an
allowlisted operator EMAIL does; the allowlist is fail-closed.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from cyrenza.auth.middleware import AuthContext
from cyrenza.routers.platform._common import require_platform_admin


def _ctx(email: str = "", role: str = "user") -> AuthContext:
    return AuthContext(user_id="u1", tenant_id="t1", email=email, role=role)


def _settings(operator_emails: str = "") -> SimpleNamespace:
    return SimpleNamespace(platform_operator_emails=operator_emails)


def test_tenant_admin_role_denied_platform_access(monkeypatch):
    # role='admin' is exactly what open signup mints — it must NOT pass.
    monkeypatch.setattr(
        "cyrenza.config.get_settings", lambda: _settings("ops@cyrenza.com")
    )
    with pytest.raises(HTTPException) as e:
        require_platform_admin(_ctx(email="attacker@signup.com", role="admin"))
    assert e.value.status_code == 403


@pytest.mark.parametrize(
    "role", ["owner", "admin", "super_admin", "platform_admin", "user"]
)
def test_no_tenant_role_grants_platform_access(monkeypatch, role):
    # The OLD gate accepted owner/admin/super_admin/platform_admin by role.
    # The new gate ignores role entirely — only the email allowlist matters.
    monkeypatch.setattr(
        "cyrenza.config.get_settings", lambda: _settings("ops@cyrenza.com")
    )
    with pytest.raises(HTTPException):
        require_platform_admin(_ctx(email="random.tenant@example.com", role=role))


def test_allowlisted_operator_email_passes_case_insensitive(monkeypatch):
    monkeypatch.setattr(
        "cyrenza.config.get_settings",
        lambda: _settings("ops@cyrenza.com, ceo@cyrenza.com"),
    )
    # No raise — and email match is case-insensitive + whitespace-tolerant.
    require_platform_admin(_ctx(email="OPS@Cyrenza.com", role="user"))
    require_platform_admin(_ctx(email="ceo@cyrenza.com", role="user"))


def test_empty_allowlist_is_fail_closed(monkeypatch):
    monkeypatch.setattr("cyrenza.config.get_settings", lambda: _settings(""))
    with pytest.raises(HTTPException):
        require_platform_admin(_ctx(email="ops@cyrenza.com", role="owner"))


def test_no_email_is_denied(monkeypatch):
    monkeypatch.setattr(
        "cyrenza.config.get_settings", lambda: _settings("ops@cyrenza.com")
    )
    with pytest.raises(HTTPException):
        require_platform_admin(_ctx(email="", role="admin"))


def test_non_operator_email_denied_even_if_listed_domain(monkeypatch):
    # Allowlist is exact-email, not domain — a different @cyrenza.com address
    # that wasn't listed must still be denied.
    monkeypatch.setattr(
        "cyrenza.config.get_settings", lambda: _settings("ops@cyrenza.com")
    )
    with pytest.raises(HTTPException):
        require_platform_admin(_ctx(email="intern@cyrenza.com", role="admin"))
