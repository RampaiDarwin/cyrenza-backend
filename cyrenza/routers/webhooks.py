"""Webhook registration endpoints."""

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from cyrenza.app_deps import get_current_user, get_session, AuthContext
from cyrenza.app_utils import require_org_role

router = APIRouter(tags=["webhooks"])


@router.post("/webhooks", status_code=201)
async def register_webhook(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import WebhookRow

    body = await request.json()
    url = body.get("url")
    events = body.get("events", [])
    if not url:
        raise HTTPException(400, "URL is required")

    # SSRF prevention: validate webhook URL before storing
    from cyrenza.security.validators import validate_webhook_url
    validate_webhook_url(url)

    valid_events = {"conversation.completed", "artifact.created", "quota.warning", "quota.exceeded"}
    invalid = set(events) - valid_events
    if invalid:
        raise HTTPException(400, f"Invalid events: {invalid}. Valid: {sorted(valid_events)}")

    secret = secrets.token_urlsafe(32)
    webhook = WebhookRow(
        tenant_id=auth.tenant_id,
        url=url,
        events=events,
        secret=secret,
    )
    session.add(webhook)
    await session.commit()
    return {"webhook_id": webhook.id, "secret": secret, "url": url, "events": events}


@router.get("/webhooks")
async def list_webhooks(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import WebhookRow
    stmt = select(WebhookRow).where(WebhookRow.tenant_id == auth.tenant_id)
    result = await session.execute(stmt)
    return [
        {"id": w.id, "url": w.url, "events": w.events, "is_active": w.is_active,
         "failure_count": w.failure_count, "last_delivered_at": w.last_delivered_at}
        for w in result.scalars().all()
    ]


@router.delete("/webhooks/{webhook_id}", status_code=204)
async def delete_webhook(
    webhook_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import WebhookRow
    webhook = await session.get(WebhookRow, webhook_id)
    if not webhook or webhook.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Webhook not found")
    webhook.is_active = False
    await session.commit()
