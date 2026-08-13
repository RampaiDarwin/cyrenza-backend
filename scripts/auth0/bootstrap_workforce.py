#!/usr/bin/env python3
"""Bootstrap the separate Cyrenza workforce identity boundary.

This is a deliberate development-environment operation. Customer-firm owners
cannot bootstrap the cross-tenant control plane and the browser application
credentials are never used here.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.auth.auth0_management import (
    create_organization,
    create_organization_invitation,
    delete_organization,
    delete_organization_invitation,
)
from cyrenza.config import get_settings
from cyrenza.models import InvitationRow, TenantRow, UserRow

_ALLOWED_DATABASE = "cyrenza_cre_enterprise"
_WORKFORCE_TENANT_ID = "cyrenza-workforce"
_WORKFORCE_SLUG = "cyrenza-workforce"
_WORKFORCE_NAME = "Cyrenza Workforce"
_DARWIN_EMAIL = "darwin@cyrenza.com"


def _database_url() -> str:
    value = get_settings().platform_database_url
    if "postgresql" not in value:
        raise SystemExit("PLATFORM_DATABASE_URL must be a PostgreSQL URL")
    if make_url(value).database != _ALLOWED_DATABASE:
        raise SystemExit(
            f"Refusing to bootstrap any database except {_ALLOWED_DATABASE}"
        )
    return value


def _validate_environment(owner_email: str) -> None:
    settings = get_settings()
    if settings.environment != "development" or settings.auth_provider != "auth0":
        raise SystemExit("Workforce bootstrap is restricted to Auth0 development")
    if owner_email.lower() != _DARWIN_EMAIL:
        raise SystemExit(f"Development workforce owner must be {_DARWIN_EMAIL}")
    if settings.auth0_platform_org_id:
        raise SystemExit(
            "AUTH0_PLATFORM_ORG_ID is already configured; refusing to create another"
        )


async def _bootstrap(owner_email: str) -> dict[str, str]:
    _validate_environment(owner_email)
    database_url = _database_url()
    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    organization_id = ""
    provider_invitation_id = ""
    try:
        async with factory() as session:
            existing = await session.get(TenantRow, _WORKFORCE_TENANT_ID)
            if existing is not None:
                raise SystemExit(
                    "Cyrenza workforce already exists locally; no changes were made"
                )
            duplicate = (await session.execute(
                select(func.count(TenantRow.id)).where(
                    TenantRow.slug == _WORKFORCE_SLUG
                )
            )).scalar_one()
            if duplicate:
                raise SystemExit("Cyrenza workforce slug already exists")

            settings = get_settings()
            connections = tuple(
                value.strip()
                for value in settings.auth0_organization_connection_ids.split(",")
                if value.strip()
            )
            if not connections:
                raise SystemExit("AUTH0_ORGANIZATION_CONNECTION_IDS is required")

            organization = await create_organization(
                name=_WORKFORCE_SLUG,
                display_name=_WORKFORCE_NAME,
                connection_ids=connections,
                mfa_owner="auth0",
            )
            organization_id = organization.organization_id
            invitation = await create_organization_invitation(
                organization_id=organization_id,
                inviter_name="Cyrenza Identity Operations",
                invitee_email=owner_email,
                role="admin",
            )
            provider_invitation_id = invitation.invitation_id

            now = datetime.now(UTC)
            user_id = str(uuid.uuid4())
            session.add(TenantRow(
                id=_WORKFORCE_TENANT_ID,
                name=_WORKFORCE_NAME,
                slug=_WORKFORCE_SLUG,
                plan="enterprise",
                is_active=True,
                auth0_org_id=organization_id,
                settings={
                    "identity_boundary": "platform_workforce",
                    "identity": {
                        "connection_ids": list(connections),
                        "membership_mode": "invitation_only",
                    },
                },
            ))
            await session.flush()
            session.add(UserRow(
                id=user_id,
                tenant_id=_WORKFORCE_TENANT_ID,
                email=owner_email,
                username="darwin",
                status="pending",
                role="owner",
                identity_provider="auth0",
                email_verified=False,
                profile={
                    "first_name": "Darwin",
                    "last_name": "Rampai",
                    "display_name": "Darwin Rampai",
                    "identity_lifecycle": {
                        "state": "invited",
                        "invited_at": now.isoformat(),
                    },
                },
            ))
            await session.flush()
            session.add(InvitationRow(
                tenant_id=_WORKFORCE_TENANT_ID,
                email=owner_email,
                role="admin",
                invited_by=user_id,
                token=f"auth0:{invitation.ticket_id}",
                status="pending",
                expires_at=now + timedelta(days=7),
                provider_invitation_id=provider_invitation_id,
            ))
            await session.commit()
            return {
                "organization_id": organization_id,
                "invitation_url": invitation.invitation_url,
                "owner_email": owner_email,
            }
    except BaseException:
        if organization_id:
            if provider_invitation_id:
                try:
                    await delete_organization_invitation(
                        organization_id=organization_id,
                        invitation_id=provider_invitation_id,
                    )
                except Exception:
                    pass
            try:
                await delete_organization(organization_id=organization_id)
            except Exception:
                pass
        raise
    finally:
        await engine.dispose()


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--owner-email", default=_DARWIN_EMAIL)
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Acknowledge that this creates an Auth0 Organization and invitation.",
    )
    args = parser.parse_args()
    if not args.confirm:
        raise SystemExit("Pass --confirm to perform the workforce bootstrap")
    result = await _bootstrap(args.owner_email.strip().lower())
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
