"""Firm identity contract used by the authenticated workspace shell."""

from __future__ import annotations

import pytest

from cyrenza.auth.middleware import AuthContext
from cyrenza.routers.org import get_org_profile


@pytest.mark.asyncio
async def test_firm_profile_is_available_to_regular_members(db_session):
    from cyrenza.models import TenantRow

    tenant = TenantRow(
        name="Example Capital",
        slug="example-capital",
        settings={
            "branding": {
                "logo_url": "https://assets.example.com/firm-logo.png",
                "logo_file_id": "logo-file-1",
            },
        },
    )
    db_session.add(tenant)
    await db_session.commit()

    profile = await get_org_profile(
        AuthContext(
            user_id="member-1",
            tenant_id=tenant.id,
            role="user",
        ),
        db_session,
    )

    assert profile == {
        "name": "Example Capital",
        "slug": "example-capital",
        "logo_url": "https://assets.example.com/firm-logo.png",
        "logo_file_id": "logo-file-1",
    }
