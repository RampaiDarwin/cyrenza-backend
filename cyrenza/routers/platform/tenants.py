"""Cross-tenant operations reserved for Cyrenza platform workforce."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from typing import Literal
from urllib.parse import urlparse

import sqlalchemy
import structlog
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from cyrenza.app_deps import AuthContext, get_platform_session
from cyrenza.auth.platform import get_platform_operator, is_platform_workforce
from cyrenza.config import get_settings

router = APIRouter(prefix="/tenants")
logger = structlog.get_logger(__name__)

_FIRM_SLUG = re.compile(r"^[a-z0-9_-]{1,50}$")
_AUTH0_CONNECTION_ID = re.compile(r"^con_[A-Za-z0-9]+$")
_DOMAIN_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_PLANS = frozenset({"starter", "pro", "enterprise"})


async def _customer_tenant(session, tenant_id: str):
    from cyrenza.models import TenantRow

    tenant = await session.get(TenantRow, tenant_id)
    if tenant is None or is_platform_workforce(tenant):
        raise HTTPException(404, "Firm not found")
    return tenant


class FirmProvisionRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    slug: str = Field(min_length=1, max_length=50)
    owner_email: str = Field(min_length=3, max_length=255)
    owner_first_name: str = Field(default="", max_length=100)
    owner_last_name: str = Field(default="", max_length=100)
    plan: str = Field(default="enterprise", max_length=50)
    logo_url: str | None = Field(default=None, max_length=2048)
    connection_ids: list[str] = Field(default_factory=list, max_length=10)
    discovery_domains: list[str] = Field(min_length=1, max_length=10)
    mfa_owner: Literal["identity_provider", "auth0"] = "identity_provider"


def _connection_ids(body: FirmProvisionRequest) -> tuple[str, ...]:
    configured = tuple(
        value.strip()
        for value in get_settings().auth0_organization_connection_ids.split(",")
        if value.strip()
    )
    requested = tuple(value.strip() for value in body.connection_ids if value.strip())
    values = requested or configured
    if not values:
        raise HTTPException(
            503,
            "No Auth0 connection is configured for firm onboarding",
        )
    if len(set(values)) != len(values) or any(
        not _AUTH0_CONNECTION_ID.fullmatch(value) for value in values
    ):
        raise HTTPException(400, "Invalid Auth0 connection configuration")
    return values


def _validated_logo_url(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlparse(value.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise HTTPException(400, "Firm logo URL must use HTTPS")
    return value.strip()


def _validated_discovery_domains(values: list[str]) -> tuple[str, ...]:
    domains: list[str] = []
    for value in values:
        candidate = value.strip().lower().rstrip(".")
        try:
            domain = candidate.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise HTTPException(400, "Invalid firm discovery domain") from exc
        labels = domain.split(".")
        if (
            len(domain) > 253
            or len(labels) < 2
            or any(not _DOMAIN_LABEL.fullmatch(label) for label in labels)
        ):
            raise HTTPException(400, "Invalid firm discovery domain")
        try:
            ip_address(domain)
        except ValueError:
            pass
        else:
            raise HTTPException(400, "Firm discovery domains cannot be IP addresses")
        domains.append(domain)
    if len(domains) != len(set(domains)):
        raise HTTPException(400, "Firm discovery domains must be unique")
    return tuple(domains)


@router.post("", status_code=201)
async def provision_tenant(
    body: FirmProvisionRequest,
    operator: AuthContext = Depends(get_platform_operator),
    session=Depends(get_platform_session),
):
    """Provision a firm, its Auth0 Organization, and its first owner invite."""
    from cyrenza.auth.auth0_management import (
        create_organization,
        create_organization_discovery_domain,
        create_organization_invitation,
        delete_organization,
        delete_organization_invitation,
    )
    from cyrenza.auth.onboarding import normalize_work_email
    from cyrenza.models import (
        InvitationRow,
        TenantRow,
        UserRow,
        WorkspaceRow,
    )
    from cyrenza.security.audit import log_security_event

    settings = get_settings()
    if settings.auth_provider != "auth0":
        raise HTTPException(503, "Enterprise firm onboarding requires Auth0")

    name = " ".join(body.name.split())
    slug = body.slug.strip().lower()
    owner_email = normalize_work_email(body.owner_email)
    plan = body.plan.strip().lower()
    logo_url = _validated_logo_url(body.logo_url)
    connection_ids = _connection_ids(body)
    discovery_domains = _validated_discovery_domains(body.discovery_domains)
    if not _FIRM_SLUG.fullmatch(slug):
        raise HTTPException(
            400,
            "Firm slug may contain lowercase letters, numbers, dashes, and underscores",
        )
    if not owner_email:
        raise HTTPException(400, "A valid owner work email is required")
    if plan not in _PLANS:
        raise HTTPException(400, "Unsupported firm plan")

    from cyrenza.auth.organization_queries import tenant_slug_exists

    if await tenant_slug_exists(session, slug=slug):
        raise HTTPException(409, "A firm with this slug already exists")

    provider_organization_id: str | None = None
    provider_invitation_id: str | None = None
    try:
        organization = await create_organization(
            name=slug,
            display_name=name,
            connection_ids=connection_ids,
            mfa_owner=body.mfa_owner,
            logo_url=logo_url,
        )
        provider_organization_id = organization.organization_id

        provider_domains = [
            await create_organization_discovery_domain(
                organization_id=organization.organization_id,
                domain=domain,
            )
            for domain in discovery_domains
        ]

        now = datetime.now(UTC)
        tenant = TenantRow(
            name=name,
            slug=slug,
            plan=plan,
            is_active=True,
            auth0_org_id=organization.organization_id,
            settings={
                "branding": {"logo_url": logo_url} if logo_url else {},
                "onboarding": {
                    "state": "owner_invited",
                    "provisioned_at": now.isoformat(),
                    "provisioned_by": operator.user_id,
                },
                "identity": {
                    "connection_ids": list(connection_ids),
                    "discovery_domains": [
                        {
                            "id": item.discovery_domain_id,
                            "domain": item.domain,
                            "status": item.status,
                            "verification_host": item.verification_host,
                            "verification_txt": item.verification_txt,
                            "use_for_organization_discovery": (
                                item.use_for_organization_discovery
                            ),
                        }
                        for item in provider_domains
                    ],
                    "membership_mode": "invitation_only",
                    "mfa_owner": body.mfa_owner,
                },
            },
        )
        session.add(tenant)
        await session.flush()

        owner = UserRow(
            tenant_id=tenant.id,
            email=owner_email,
            username=owner_email.split("@", 1)[0],
            status="pending",
            role="owner",
            identity_provider="auth0",
            email_verified=False,
            profile={
                "first_name": body.owner_first_name.strip(),
                "last_name": body.owner_last_name.strip(),
                "display_name": " ".join(filter(None, (
                    body.owner_first_name.strip(),
                    body.owner_last_name.strip(),
                ))),
                "identity_lifecycle": {
                    "state": "invited",
                    "invited_at": now.isoformat(),
                },
            },
        )
        session.add(owner)
        await session.flush()

        workspace = WorkspaceRow(
            tenant_id=tenant.id,
            name=f"{name} Firm Knowledge",
            slug="firm",
            owner_id=owner.id,
            is_personal=False,
            is_active=True,
            settings={"system_managed": True, "firm_knowledge_store": True},
        )
        session.add(workspace)
        await session.flush()

        provider_invitation = await create_organization_invitation(
            organization_id=organization.organization_id,
            inviter_name="Cyrenza",
            invitee_email=owner_email,
            role="admin",
        )
        provider_invitation_id = provider_invitation.invitation_id
        invitation = InvitationRow(
            tenant_id=tenant.id,
            email=owner_email,
            role="admin",
            invited_by=owner.id,
            token=provider_invitation.ticket_id,
            provider_invitation_id=provider_invitation.invitation_id,
            status="pending",
            expires_at=now + timedelta(days=7),
        )
        session.add(invitation)
        await log_security_event(
            "firm.provisioned",
            tenant.id,
            operator.user_id,
            operator.email,
            "tenant",
            tenant.id,
            {
                "auth0_org_id": organization.organization_id,
                "owner_invited": True,
                "connection_count": len(connection_ids),
                "discovery_domains": list(discovery_domains),
                "plan": plan,
                "mfa_owner": body.mfa_owner,
            },
            session,
            principal_type="platform_operator",
            credential_id=operator.credential_id or None,
            request_id=operator.request_id or None,
        )
        await session.commit()
    # rationale: this boundary spans Auth0 and PostgreSQL; every failure must
    # enter the provider-compensation path before its typed form is re-raised.
    except Exception as exc:
        await session.rollback()
        if provider_invitation_id and provider_organization_id:
            try:
                await delete_organization_invitation(
                    organization_id=provider_organization_id,
                    invitation_id=provider_invitation_id,
                )
            except HTTPException:
                logger.error(
                    "firm_invitation_compensation_failed",
                    organization_id=provider_organization_id,
                )
        if provider_organization_id:
            try:
                await delete_organization(
                    organization_id=provider_organization_id,
                )
            except HTTPException:
                logger.critical(
                    "firm_organization_compensation_failed",
                    organization_id=provider_organization_id,
                )
        if isinstance(exc, HTTPException):
            raise
        logger.exception("firm_provisioning_failed", firm_slug=slug)
        raise HTTPException(503, "Firm onboarding could not be completed") from exc

    logger.info(
        "platform_tenant_provisioned",
        operator_id=operator.user_id,
        target_tenant_id=tenant.id,
        auth0_org_id=tenant.auth0_org_id,
    )
    return {
        "tenant_id": tenant.id,
        "name": tenant.name,
        "slug": tenant.slug,
        "auth0_organization_id": tenant.auth0_org_id,
        "discovery_domains": tenant.settings["identity"]["discovery_domains"],
        "owner": {
            "user_id": owner.id,
            "email": owner.email,
            "status": owner.status,
        },
        "invitation": {
            "invitation_id": invitation.id,
            "status": invitation.status,
            "expires_at": invitation.expires_at,
        },
        "workspace_id": workspace.id,
    }


@router.get("")
async def list_tenants(
    operator: AuthContext = Depends(get_platform_operator),
    session=Depends(get_platform_session),
):
    from cyrenza.models import TenantRow, UsageEventRow, UserRow

    stmt = select(TenantRow).order_by(TenantRow.created_at.desc()).limit(100)
    result = await session.execute(stmt)
    tenants = []
    month_start = datetime.now(UTC).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0,
    )

    for tenant in result.scalars().all():
        if is_platform_workforce(tenant):
            continue
        user_count = (await session.execute(
            select(func.count(UserRow.id)).where(UserRow.tenant_id == tenant.id)
        )).scalar() or 0
        token_sum = (await session.execute(
            select(func.coalesce(func.sum(UsageEventRow.total_tokens), 0))
            .where(
                UsageEventRow.tenant_id == tenant.id,
                UsageEventRow.created_at >= month_start,
            )
        )).scalar() or 0
        tenants.append({
            "tenant_id": tenant.id,
            "name": tenant.name,
            "plan": tenant.plan,
            "is_active": tenant.is_active,
            "user_count": user_count,
            "tokens_this_month": token_sum,
            "created_at": tenant.created_at,
        })

    logger.info(
        "platform_tenants_listed",
        operator_id=operator.user_id,
        result_count=len(tenants),
    )
    return tenants


@router.get("/{tenant_id}/usage")
async def tenant_usage(
    tenant_id: str,
    operator: AuthContext = Depends(get_platform_operator),
    session=Depends(get_platform_session),
):
    from cyrenza.billing.usage import get_usage_summary

    await _customer_tenant(session, tenant_id)
    result = await get_usage_summary(
        tenant_id=tenant_id,
        workspace_id=None,
        db=session,
    )
    logger.info(
        "platform_tenant_usage_read",
        operator_id=operator.user_id,
        target_tenant_id=tenant_id,
    )
    return result


@router.post("/{tenant_id}/quota")
async def set_tenant_quota(
    tenant_id: str,
    request: Request,
    operator: AuthContext = Depends(get_platform_operator),
    session=Depends(get_platform_session),
):
    from cyrenza.models import TenantQuotaRow

    await _customer_tenant(session, tenant_id)
    body = await request.json()
    monthly_limit = body.get("monthly_token_limit", 10_000_000)
    existing = (await session.execute(
        sqlalchemy.select(TenantQuotaRow).where(
            TenantQuotaRow.tenant_id == tenant_id,
        )
    )).scalar_one_or_none()

    values = {
        "monthly_token_limit": monthly_limit,
        "upload_rpm_override": body.get("upload_rpm_override"),
        "bulk_max_override": body.get("bulk_max_override"),
        "upload_bytes_per_min_override": body.get(
            "upload_bytes_per_min_override",
        ),
    }
    if existing:
        for field, value in values.items():
            if field == "monthly_token_limit" or field in body:
                setattr(existing, field, value)
    else:
        existing = TenantQuotaRow(tenant_id=tenant_id, **values)
        session.add(existing)

    await session.commit()
    logger.warning(
        "platform_tenant_quota_changed",
        operator_id=operator.user_id,
        target_tenant_id=tenant_id,
        changed_fields=sorted(body),
    )
    return {"status": "updated", **values}
