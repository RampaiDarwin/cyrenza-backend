"""Seed the single approved firm identity in an empty development database."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.models import InvitationRow, TenantRow, UserRow, WorkspaceRow

_CONTRACT_PATH = Path(__file__).resolve().parents[1] / "auth0" / "development_contract.json"
_ALLOWED_DATABASE = "cyrenza_cre_enterprise"
_TENANT_ID = "dev-tenant"
_OWNER_ID = "dffeee7b-a23e-48e6-bcc0-a1e3b1386c23"
_WORKSPACE_ID = "dev-workspace"
_INVITATION_ID = "2a3f8e89-7d79-4c02-ae55-bad5d15dc6a1"


async def _seed() -> None:
    database_url = os.environ.get("PLATFORM_DATABASE_URL", "")
    if "postgresql" not in database_url:
        raise SystemExit("PLATFORM_DATABASE_URL must be a PostgreSQL URL")
    if make_url(database_url).database != _ALLOWED_DATABASE:
        raise SystemExit(
            f"Refusing to seed any database except {_ALLOWED_DATABASE}"
        )

    contract = json.loads(_CONTRACT_PATH.read_text())
    email = contract["identity_validation"]["human_owner_email"]
    organization_id = contract["firm"]["organization_id"]
    firm_name = contract["firm"]["display_name"]

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            tenant_count = (await session.execute(
                select(func.count(TenantRow.id))
            )).scalar_one()
            tenant = await session.get(TenantRow, _TENANT_ID)
            if tenant_count and tenant is None:
                raise SystemExit("Development database contains an unexpected firm")

            if tenant is None:
                tenant = TenantRow(
                    id=_TENANT_ID,
                    name=firm_name,
                    slug="cyrenza-development",
                    plan="enterprise",
                    is_active=True,
                    auth0_org_id=organization_id,
                    settings={
                        "branding": {},
                        "identity": {
                            "membership_mode": "invitation_only",
                            "discovery_domains": ["cyrenza.com"],
                        },
                    },
                )
                session.add(tenant)
                await session.flush()
            elif tenant.auth0_org_id != organization_id:
                raise SystemExit("Development firm Auth0 Organization does not match")

            owner = await session.get(UserRow, _OWNER_ID)
            if owner is None:
                owner = UserRow(
                    id=_OWNER_ID,
                    tenant_id=_TENANT_ID,
                    email=email,
                    username="darwin",
                    status="pending",
                    role="owner",
                    identity_provider="auth0",
                    email_verified=False,
                    profile={
                        "first_name": "Darwin",
                        "last_name": "Rampai",
                        "display_name": "Darwin Rampai",
                        "identity_lifecycle": {"state": "invited"},
                    },
                )
                session.add(owner)
                await session.flush()
            elif owner.email.lower() != email:
                raise SystemExit("Development owner identity does not match")

            workspace = await session.get(WorkspaceRow, _WORKSPACE_ID)
            if workspace is None:
                session.add(WorkspaceRow(
                    id=_WORKSPACE_ID,
                    tenant_id=_TENANT_ID,
                    name="Cyrenza Development Firm",
                    slug="firm",
                    owner_id=_OWNER_ID,
                    is_personal=False,
                    is_active=True,
                    settings={"system_managed": True},
                ))

            invitation = await session.get(InvitationRow, _INVITATION_ID)
            if invitation is None:
                session.add(InvitationRow(
                    id=_INVITATION_ID,
                    tenant_id=_TENANT_ID,
                    email=email,
                    role="admin",
                    invited_by=_OWNER_ID,
                    token="development-darwin-owner-bootstrap",
                    status="pending",
                    expires_at=datetime.now(UTC) + timedelta(days=30),
                ))

            await session.commit()
            print(
                "Seeded Cyrenza Development Firm with Darwin's pending owner identity"
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_seed())
