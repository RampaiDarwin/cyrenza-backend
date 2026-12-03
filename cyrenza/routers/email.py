"""One Assistant entrance; provider-authenticated notifications are transport."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import async_sessionmaker

from cyrenza.app_deps import AuthContext, get_current_user, get_redis, get_session
from cyrenza.assistant.email import (
    EmailDeliveryOut,
    EmailInstructionIn,
    EmailInstructionOut,
    deliver_email_result,
    receive_email_instruction,
)

router = APIRouter(tags=["assistant-email"])


def _factory(session):
    if session.get_bind().dialect.name == "sqlite":
        return async_sessionmaker(session.bind, expire_on_commit=False)
    from cyrenza.db import get_worker_session_factory

    return get_worker_session_factory()


@router.post("/chat/email/instructions", response_model=EmailInstructionOut)
async def email_instruction(body: EmailInstructionIn, request: Request,
        auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    return await receive_email_instruction(body=body, auth=auth,
        registry=request.app.state.agent_registry, session_factory=_factory(session), redis_factory=get_redis)


@router.post("/chat/email/instructions/{instruction_id}/deliver", response_model=EmailDeliveryOut)
async def email_result_delivery(instruction_id: str,
        auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    return await deliver_email_result(instruction_id=instruction_id, auth=auth, session_factory=_factory(session))


class MailNotificationOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["status", "activate", "renew", "reconcile", "deactivate"]
    confirmed_address: str | None = Field(default=None, max_length=254)


@router.post("/email/notifications/manage")
async def manage_mail_notifications(body: MailNotificationOperation, auth: AuthContext = Depends(get_current_user)):
    from cyrenza.assistant.mail_notifications import operate_notifications

    return await operate_notifications(auth=auth, action=body.action, confirmed_address=body.confirmed_address)


async def _notification_body(request):
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 65536:
            raise HTTPException(413, "Mail notification exceeds the size limit")
        payload.extend(chunk)
    try:
        return json.loads(payload)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(422, "Invalid mail notification JSON") from exc


@router.post("/email/notifications/gmail", status_code=202)
async def gmail_notification(request: Request):
    from cyrenza.assistant.mail_notifications import (
        accept_google_notification,
        recover_mail_notifications,
        verify_google_push,
    )

    await verify_google_push(request.headers.get("authorization", ""))
    await accept_google_notification(await _notification_body(request))
    await recover_mail_notifications()
    return Response(status_code=202)


@router.post("/email/notifications/outlook", status_code=202)
async def outlook_notification(request: Request, validation_token: str | None = Query(None, alias="validationToken", max_length=2048)):
    from cyrenza.assistant.mail_notifications import (
        accept_outlook_notification,
        outlook_validation,
        recover_mail_notifications,
    )

    if validation_token is not None:
        return PlainTextResponse(await outlook_validation(validation_token))
    await accept_outlook_notification(await _notification_body(request))
    await recover_mail_notifications()
    return Response(status_code=202)
