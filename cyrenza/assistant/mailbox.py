"""Cyrenza-owned mail transport into the existing authorized Assistant.

Company credentials/notification receipts are workforce operational records.
Client context/work stays in the resolved member's tenant and private account.
An inbound sender string is a lookup hint, not authority to execute or disclose.
"""
from __future__ import annotations

import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from cyrenza.auth.middleware import AuthContext
from cyrenza.auth.platform import is_platform_workforce, require_platform_operator
from cyrenza.config import get_settings
from cyrenza.connectors.base import ConnectorContext
from cyrenza.connectors.email.channel import InstructionEmail, MailboxIdentity, MailChannel, mailbox_address
from cyrenza.models import ConnectorConfigRow, TenantRow, UserRow


def require_company_mail_operator(auth, tenant):
    """A customer administrator is never a company-mailbox operator."""
    require_platform_operator(auth)
    allowed = {item.strip().casefold() for item in get_settings().platform_operator_emails.split(",") if item.strip()}
    if not is_platform_workforce(tenant) or not tenant.is_active or auth.email.casefold() not in allowed:
        raise HTTPException(403, "Current Cyrenza mailbox operator authority is required")


async def load_company_mailbox(session, *, provider=None, verify=True):
    settings = get_settings()
    if not settings.email_channel_enabled or not settings.assistant_mailbox_connector_id or not settings.assistant_mailbox_address:
        raise HTTPException(404, "The Cyrenza mailbox is not enabled")
    row = await session.get(ConnectorConfigRow, settings.assistant_mailbox_connector_id, populate_existing=True)
    if row is None or not row.is_active or row.connector_type not in {"gmail", "outlook"}:
        raise HTTPException(404, "The Cyrenza mailbox connection is unavailable")
    tenant = await session.get(TenantRow, row.tenant_id, populate_existing=True)
    if tenant is None or not tenant.is_active or not is_platform_workforce(tenant):
        raise HTTPException(403, "A client connection cannot be used as the Cyrenza mailbox")
    config = row.config or {}
    address = mailbox_address(settings.assistant_mailbox_address)
    account_id = config.get("assistant_mailbox_account_id")
    if (config.get("assistant_service_mailbox") is not True or config.get("assistant_mailbox_address") != address
            or not isinstance(account_id, str) or not account_id or (provider and provider != row.connector_type)):
        raise HTTPException(403, "The Cyrenza mailbox purpose or identity is unavailable")
    expected = MailboxIdentity(account_id, address)
    channel = MailChannel(row.connector_type, ConnectorContext(tenant_id=row.tenant_id,
        workspace_id=row.workspace_id, user_id=row.created_by, connector_id=row.id,
        db=session, redis=None, encryption_key=settings.connector_encryption_key), expected_mailbox=expected)
    if verify:
        await channel.identity()
    return channel, expected, row


@asynccontextmanager
async def company_mailbox(*, session_factory=None, provider=None, verify=True):
    if session_factory is None:
        from cyrenza.db import get_platform_session_factory

        session_factory = get_platform_session_factory()
    async with session_factory() as session:
        yield await load_company_mailbox(session, provider=provider, verify=verify)


def split_email_instruction(text: str) -> tuple[str, str]:
    """Conservative plain-text reply boundary; quoted mail remains evidence."""
    lines = text.splitlines()
    boundary = len(lines)
    for index, line in enumerate(lines):
        stripped = line.strip()
        outlook = (stripped.lower().startswith("from:") and any(
            following.strip().lower().startswith(("sent:", "date:", "to:", "subject:"))
            for following in lines[index + 1:index + 6]))
        if (stripped.startswith(">") or re.match(r"(?i)^on .{1,500}wrote:\s*$", stripped)
                or re.match(r"(?i)^[-_ ]*(?:original|forwarded) message[-_ :]*$", stripped) or outlook):
            boundary = index
            break
    instruction = "\n".join(lines[:boundary]).split("\n-- \n", 1)[0].strip()
    return instruction, "\n".join(lines[boundary:]).strip()


async def receive_company_message(*, message_id, registry, customer_factory, identity_factory,
    platform_factory=None, redis_factory):
    """Resolve a received ID through verified own-Sent proof, then shared admission.

    Do not use a caller-supplied tenant/user, notification body or From/domain
    as authority. Ambiguous membership is a stop, not a guessed workspace.
    """
    from cyrenza.assistant.email import EmailInstructionIn, _connection, receive_email_instruction
    from cyrenza.db import _current_tenant_id

    async with company_mailbox(session_factory=platform_factory) as (mail, identity, _):
        incoming = await mail.read_instruction(message_id)
        if (not incoming.received_in_inbox or incoming.sent_by_owner or incoming.automatic
                or incoming.sender == identity.address or identity.address not in incoming.to_addresses):
            return {"state": "ignored", "reason": "not_a_direct_instruction"}
    async with identity_factory() as discovery:
        candidates = (await discovery.execute(select(UserRow.id, UserRow.tenant_id, UserRow.email, UserRow.role,
            TenantRow.settings).join(TenantRow, TenantRow.id == UserRow.tenant_id).where(
            func.lower(UserRow.email) == incoming.sender, UserRow.email_verified.is_(True),
            UserRow.status == "active", TenantRow.is_active.is_(True),
        ).limit(3))).all()
    candidates = [candidate for candidate in candidates if isinstance(candidate.settings, dict)
        and candidate.settings.get("identity_boundary") != "platform_workforce"
        and isinstance(candidate.settings.get("assistant_email"), dict)
        and candidate.settings["assistant_email"].get("enabled") is True]
    if len(candidates) != 1:
        return {"state": "attention", "reason": "member_unavailable_or_ambiguous"}
    member = candidates[0]
    actor = AuthContext(user_id=member.id, tenant_id=member.tenant_id, email=member.email, role=member.role)
    token = _current_tenant_id.set(member.tenant_id)
    try:
        async with customer_factory() as customer:
            connections = (await customer.scalars(select(ConnectorConfigRow.id).where(
                ConnectorConfigRow.tenant_id == member.tenant_id, ConnectorConfigRow.created_by == member.id,
                ConnectorConfigRow.connector_type.in_(["gmail", "outlook"]), ConnectorConfigRow.is_active.is_(True),
                ConnectorConfigRow.config["assistant_instructions_enabled"].as_boolean().is_(True),
            ).limit(3))).all()
            if len(connections) > 2:
                return {"state": "attention", "reason": "mail_connection_ambiguous"}
            verified: list[tuple[str, InstructionEmail]] = []
            transient = False
            for identifier in connections:
                try:
                    personal, personal_identity, actor = await _connection(auth=actor, session=customer, connector_id=identifier)
                    sent = await personal.find_sent_instruction(incoming.internet_message_id)
                except HTTPException as exc:
                    if exc.status_code in {403, 404}:
                        continue  # A revoked optional connection is not authority and cannot poison the other provider.
                    if exc.status_code in {429, 503}:
                        transient = True
                        continue
                    raise
                if sent and sent.sender == personal_identity.address and identity.address in sent.to_addresses:
                    verified.append((identifier, sent))
            await customer.commit()
        if transient:
            raise HTTPException(503, "Sent-message verification is temporarily unavailable")
        if not verified:
            return {"state": "retry", "reason": "sent_instruction_not_verified"}
        if len(verified) != 1:
            return {"state": "attention", "reason": "sent_instruction_not_verified"}
        identifier, source = verified[0]
        if source.sent_at is None or source.sent_at.tzinfo is None or not (
                datetime.now(UTC) - timedelta(hours=24) <= source.sent_at <= datetime.now(UTC) + timedelta(minutes=5)):
            return {"state": "attention", "reason": "sent_instruction_not_current"}
        instruction, _ = split_email_instruction(source.body)
        if source.automatic or not instruction:
            return {"state": "attention", "reason": "no_current_professional_instruction"}
        result = await receive_email_instruction(body=EmailInstructionIn(connector_id=identifier,
            provider_message_id=source.message_id, instruction=instruction, deliver_to_requester=True),
            auth=actor, registry=registry, session_factory=customer_factory, redis_factory=redis_factory)
        return {"state": "accepted", "instruction_id": result.instruction_id}
    finally:
        _current_tenant_id.reset(token)
