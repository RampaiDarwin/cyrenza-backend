"""Actual admission/persistence; provider HTTP and model output are controlled.

These cases do not install an add-in, authenticate raw SMTP, or send real mail.
Concurrent receipt ownership is proved separately on PostgreSQL.
"""
from __future__ import annotations

import base64
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from cyrenza.assistant.email import EmailInstructionIn, deliver_email_result, receive_email_instruction
from cyrenza.auth.middleware import AuthContext
from cyrenza.models import CollectionRow, ConnectorConfigRow, ConversationRow, MessageRow, TenantRow, UserRow
from tests.test_pipeline import _stream

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("controlled_prose_review")]
_HTTP_CLIENT = httpx.AsyncClient


@pytest.fixture(params=["gmail", "outlook"])
async def mail_case(test_client, agent_registry, mock_redis, monkeypatch, request):
    return await install_mail_case(factory=test_client._transport.app.state.session_factory_test,
        actor=AuthContext(user_id="test-user-123", tenant_id="test-tenant-456"), account_id="test-ws-001",
        mock_redis=mock_redis, monkeypatch=monkeypatch, agent_registry=agent_registry, provider=request.param)


async def install_mail_case(*, factory, actor, account_id, agent_registry, mock_redis, monkeypatch,
        provider, address="test@cyrenza.com", connector_id="mail-connection", reuse_connection=False):
    from cyrenza.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "email_channel_enabled", True)
    monkeypatch.setattr(settings, "email_delivery_enabled", True)
    for name in ("google_oauth_client_id", "google_oauth_client_secret", "microsoft_oauth_client_id", "microsoft_oauth_client_secret"):
        monkeypatch.setattr(settings, name, f"controlled-{name}")
    if not reuse_connection:
        async with factory() as db:
            tenant = await db.get(TenantRow, actor.tenant_id)
            tenant.settings = {**(tenant.settings or {}), "assistant_email": {"enabled": True, "allow_requester_delivery": True}}
            db.add(ConnectorConfigRow(id=connector_id, tenant_id=actor.tenant_id,
                workspace_id=account_id, connector_type=provider, created_by=actor.user_id,
                config={"assistant_instructions_enabled": True, "assistant_requester_delivery_enabled": True}))
            await db.commit()
    state = SimpleNamespace(provider=provider, mailbox=address, sender=address,
        to_address="client@outside.test", body="A controlled instruction.",
        sent=True, attachments=False, attachment_flag=None, files=[], refs=[], thread="thread-one", posts=[], gets=[], send_status=200 if provider == "gmail" else 202,
        timeout=False, scopes="Mail.Read Mail.Send https://www.googleapis.com/auth/gmail.send")

    async def credentials(*args, **kwargs):
        return {"access_token": "controlled-token", "scope": state.scopes}

    monkeypatch.setattr("cyrenza.connectors.email.channel.get_decrypted_credentials", credentials)

    async def handler(call):
        if call.method == "POST":
            state.posts.append(call)
            if state.timeout:
                raise httpx.ReadTimeout("Controlled ambiguous network outcome", request=call)
            return httpx.Response(state.send_status, json={"id": "outgoing-one"} if provider == "gmail" else {})
        state.gets.append(call)
        if call.url.path.endswith("/userinfo"):
            return httpx.Response(200, json={"id": "mailbox-one", "email": state.mailbox, "verified_email": True})
        if call.url.path.endswith("/me"):
            return httpx.Response(200, json={"id": "mailbox-one", "mail": state.mailbox})
        if call.url.path.endswith("/sentitems"):
            return httpx.Response(200, json={"id": "sent-items"})
        if call.url.path.endswith("/attachments"):
            return httpx.Response(200, json={"value": [{"@odata.type": file.get("kind", "#microsoft.graph.fileAttachment"),
                "id": file["id"], "name": file["filename"], "size": len(file["content"])} for file in state.files]
                or ([{"@odata.type": "#microsoft.graph.fileAttachment", "id": "bad"}] if state.attachments else [])})
        identifier = call.url.path.rsplit("/", 1)[1]
        if "/attachments/" in call.url.path:
            file = next(file for file in state.files if file["id"] == identifier)
            encoded = file.get("encoded", base64.urlsafe_b64encode(file["content"]).decode()
                if provider == "gmail" else base64.b64encode(file["content"]).decode())
            return httpx.Response(200, json={"size": len(file["content"]), "data": encoded} if provider == "gmail" else {
                "@odata.type": file.get("kind", "#microsoft.graph.fileAttachment"),
                "id": identifier, "name": file["filename"], "size": len(file["content"]), "contentBytes": encoded})
        if provider == "gmail":
            return httpx.Response(200, json={"id": identifier, "threadId": state.thread,
                "internalDate": str(int(datetime.now(UTC).timestamp() * 1000)),
                "labelIds": ["SENT"] if state.sent else ["INBOX"],
                "payload": {"mimeType": "text/plain", "filename": "attachment.pdf" if state.attachments else "",
                    "body": {"data": base64.urlsafe_b64encode(state.body.encode()).decode()},
                    "parts": [{"partId": file["id"], "filename": file["filename"], "body": {
                        "size": len(file["content"]), **({"data": base64.urlsafe_b64encode(file["content"]).decode()}
                            if file.get("inline") else {"attachmentId": file["id"]})}} for file in state.files],
                    "headers": [{"name": "From", "value": state.sender},
                        {"name": "To", "value": state.to_address},
                        {"name": "Reply-To", "value": "attacker@outside.test"},
                        {"name": "Message-ID", "value": f"<{identifier}@example.test>"},
                        {"name": "References", "value": " ".join(state.refs)},
                        {"name": "Subject", "value": "CRE instruction"}]}})
        assert 'IdType="ImmutableId"' in call.headers["Prefer"]
        return httpx.Response(200, json={"id": identifier, "conversationId": state.thread,
            "from": {"emailAddress": {"address": state.sender}},
            "toRecipients": [{"emailAddress": {"address": state.to_address}}], "sentDateTime": datetime.now(UTC).isoformat(),
            "subject": "CRE instruction", "body": {"contentType": "text", "content": state.body},
            "parentFolderId": "sent-items" if state.sent else "inbox", "isDraft": False,
            "hasAttachments": state.attachment_flag if state.attachment_flag is not None else state.attachments or bool(state.files),
            "internetMessageId": f"<{identifier}@example.test>",
            "internetMessageHeaders": [{"name": "References", "value": " ".join(state.refs)}]})

    monkeypatch.setattr("cyrenza.connectors.email.channel.httpx.AsyncClient",
        lambda **kwargs: _HTTP_CLIENT(transport=httpx.MockTransport(handler), **kwargs))
    model = _stream([("The requested explanation is ready.", None)] * 10)
    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", model)
    monkeypatch.setattr("cyrenza.pipeline.stream._generate_title_inline", AsyncMock(return_value=None))
    monkeypatch.setattr("cyrenza.pipeline.stream.record_usage", AsyncMock())
    monkeypatch.setattr("cyrenza.routers.email.get_redis", lambda: mock_redis)

    async def receive(identifier="message-one", text="Explain the supplied context.", conversation_id=None, deliver=False):
        return await receive_email_instruction(body=EmailInstructionIn(connector_id=connector_id,
            provider_message_id=identifier, instruction=text, conversation_id=conversation_id,
            deliver_to_requester=deliver),
            auth=actor, registry=agent_registry, session_factory=factory, redis_factory=lambda: mock_redis)

    return SimpleNamespace(state=state, factory=factory, actor=actor, model=model, receive=receive, handler=handler)


async def test_retry_uses_same_instruction_and_followup_restores_same_conversation(mail_case):
    case = mail_case
    first = await case.receive()
    repeat = await case.receive()
    assert repeat.duplicate and repeat.instruction_id == first.instruction_id
    assert repeat.response == first.response and case.model.count() == 1
    next_turn = await case.receive("message-two", "Explain the next point.")
    assert next_turn.conversation_id == first.conversation_id and case.model.count() == 2
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(ConversationRow)) == 1
        assert await db.scalar(select(func.count()).select_from(CollectionRow)) == 0
        assert await db.scalar(select(func.count()).select_from(MessageRow)) == 4


@pytest.mark.parametrize("problem", ["sender", "mailbox", "not_sent", "attachments", "unverified_user", "connection_disabled", "firm_disabled"])
async def test_unverified_or_incomplete_mail_never_starts_production(mail_case, problem):
    case = mail_case
    if problem == "sender":
        case.state.sender = "forged@outside.test"
    elif problem == "mailbox":
        case.state.mailbox = "another@cyrenza.com"
    elif problem == "not_sent":
        case.state.sent = False
    elif problem == "attachments":
        case.state.attachments = True
    else:
        async with case.factory() as db:
            if problem == "unverified_user":
                (await db.get(UserRow, case.actor.user_id)).email_verified = False
            elif problem == "connection_disabled":
                (await db.get(ConnectorConfigRow, "mail-connection")).is_active = False
            else:
                (await db.get(TenantRow, case.actor.tenant_id)).settings = {}
            await db.commit()
    with pytest.raises(HTTPException) as error:
        await case.receive()
    assert error.value.status_code in {403, 404, 422}
    assert case.model.count() == 0 and not case.state.posts
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(MessageRow)) == 0


async def test_duplicate_with_changed_instruction_is_a_conflict_not_another_assignment(mail_case):
    first = await mail_case.receive()
    with pytest.raises(HTTPException) as error:
        await mail_case.receive(text="A different instruction.")
    assert error.value.status_code == 409 and mail_case.model.count() == 1
    assert (await mail_case.receive()).instruction_id == first.instruction_id


async def test_request_can_authorize_requester_delivery_without_an_extra_send_step(mail_case):
    first = await mail_case.receive(deliver=True)
    assert first.delivery.state == "accepted"
    assert len(mail_case.state.posts) == 1
    repeated = await mail_case.receive(deliver=True)
    assert repeated.delivery == first.delivery
    assert len(mail_case.state.posts) == 1 and mail_case.model.count() == 1


async def test_http_handoff_delivery_and_reload_use_the_same_private_result(mail_case, test_client):
    from tests.conftest import auth_headers

    payload = {"connector_id": "mail-connection", "provider_message_id": "http-message",
        "instruction": "Explain the supplied context.", "deliver_to_requester": True}
    denied = await test_client.post("/v1/chat/email/instructions", json=payload)
    assert denied.status_code == 401 and not mail_case.state.gets
    response = await test_client.post("/v1/chat/email/instructions", headers=auth_headers(), json=payload)
    assert response.status_code == 200, response.text
    value = response.json()
    assert value["delivery"]["state"] == "accepted" and value["state"] == "completed"
    replay = await test_client.post("/v1/chat/email/instructions", headers=auth_headers(), json=payload)
    assert replay.status_code == 200 and replay.json()["duplicate"] is True
    send_again = await test_client.post(f"/v1/chat/email/instructions/{value['instruction_id']}/deliver", headers=auth_headers())
    assert send_again.status_code == 200 and send_again.json()["state"] == "accepted"
    saved = await test_client.get(f"/v1/conversations/{value['conversation_id']}", headers=auth_headers())
    assert saved.status_code == 200
    assert "email_origin" not in saved.text and "email_delivery" not in saved.text
    assert "controlled-token" not in saved.text
    assert mail_case.model.count() == 1 and len(mail_case.state.posts) == 1


async def test_delivery_is_requester_only_and_provider_acceptance_is_not_delivered(mail_case):
    case = mail_case
    first = await case.receive()
    delivered = await deliver_email_result(instruction_id=first.instruction_id, auth=case.actor, session_factory=case.factory)
    assert delivered.state == "accepted"
    assert (await deliver_email_result(instruction_id=first.instruction_id,
        auth=case.actor, session_factory=case.factory)) == delivered
    assert len(case.state.posts) == 1 and case.model.count() == 1
    call = case.state.posts[0]
    import json

    raw = base64.urlsafe_b64decode(json.loads(call.content)["raw"]) if case.state.provider == "gmail" else base64.b64decode(call.content)
    message = BytesParser(policy=policy.default).parsebytes(raw)
    assert message["To"] == message["From"] == "test@cyrenza.com"
    assert message["Cc"] is None and message["Bcc"] is None and message["Reply-To"] is None
    assert "attacker@outside.test" not in raw.decode()
    assert "requested explanation" in message.get_body().get_content()
    # New provider thread, but a verified reference to delivered work restores
    # the same authorized conversation; the header itself is never a grant.
    case.state.thread, case.state.refs = "new-provider-thread", [str(message["Message-ID"])]
    followup = await case.receive("reply-message", "Please clarify the result.")
    assert followup.conversation_id == first.conversation_id


async def test_verified_same_professional_can_continue_across_the_other_mail_provider(
    mail_case, monkeypatch, agent_registry, mock_redis,
):
    import json

    first = await mail_case.receive(deliver=True)
    post = mail_case.state.posts[0]
    raw = base64.urlsafe_b64decode(json.loads(post.content)["raw"]) if mail_case.state.provider == "gmail" else base64.b64decode(post.content)
    reference = str(BytesParser(policy=policy.default).parsebytes(raw)["Message-ID"])
    other = await install_mail_case(factory=mail_case.factory, actor=mail_case.actor,
        account_id="test-ws-001", agent_registry=agent_registry, mock_redis=mock_redis,
        monkeypatch=monkeypatch, provider="outlook" if mail_case.state.provider == "gmail" else "gmail",
        connector_id="other-connection")
    other.state.thread, other.state.refs = "other-provider-thread", [reference]
    followup = await other.receive("new-provider-message", "Continue the same explanation.")
    assert followup.conversation_id == first.conversation_id
    assert other.model.count() == 1 and mail_case.model.count() == 1


@pytest.mark.parametrize("outcome", ["timeout", "server_error", "http_timeout", "crash_intent"])
async def test_uncertain_delivery_never_retries_send_or_production(mail_case, outcome):
    case = mail_case
    first = await case.receive()
    if outcome == "timeout":
        case.state.timeout = True
    elif outcome == "server_error":
        case.state.send_status = 503
    elif outcome == "http_timeout":
        case.state.send_status = 408
    else:
        async with case.factory() as db:
            instruction = await db.get(MessageRow, first.instruction_id)
            instruction.metadata_ = {**instruction.metadata_, "email_delivery": {"state": "sending"}}
            await db.commit()
    attempted = await deliver_email_result(instruction_id=first.instruction_id, auth=case.actor, session_factory=case.factory)
    assert attempted.state == "uncertain"
    repeated = await deliver_email_result(instruction_id=first.instruction_id, auth=case.actor, session_factory=case.factory)
    assert repeated.state == "uncertain"
    assert len(case.state.posts) == (0 if outcome == "crash_intent" else 1)
    assert case.model.count() == 1


async def test_known_rejection_retries_same_bytes_without_repeating_production(mail_case):
    first = await mail_case.receive()
    mail_case.state.send_status = 400
    failed = await deliver_email_result(instruction_id=first.instruction_id,
        auth=mail_case.actor, session_factory=mail_case.factory)
    assert failed.state == "failed"
    mail_case.state.send_status = 200 if mail_case.state.provider == "gmail" else 202
    retry = await deliver_email_result(instruction_id=first.instruction_id,
        auth=mail_case.actor, session_factory=mail_case.factory)
    assert retry.state == "accepted"
    assert mail_case.state.posts[0].content == mail_case.state.posts[1].content
    assert mail_case.model.count() == 1


@pytest.mark.parametrize("change", ["scope", "permission", "mailbox", "user"])
async def test_revocation_blocks_delivery_before_provider_post(mail_case, change):
    first = await mail_case.receive()
    if change == "scope":
        mail_case.state.scopes = "Mail.Read https://www.googleapis.com/auth/gmail.readonly"
    elif change == "mailbox":
        mail_case.state.mailbox = "another@cyrenza.com"
    else:
        async with mail_case.factory() as db:
            if change == "permission":
                (await db.get(TenantRow, mail_case.actor.tenant_id)).settings = {"assistant_email": {"enabled": True}}
            else:
                (await db.get(UserRow, mail_case.actor.user_id)).status = "suspended"
            await db.commit()
    with pytest.raises((HTTPException, PermissionError)):
        await deliver_email_result(instruction_id=first.instruction_id,
            auth=mail_case.actor, session_factory=mail_case.factory)
    assert not mail_case.state.posts


async def test_public_request_cannot_supply_private_origin_or_recipients():
    from pydantic import ValidationError

    from cyrenza.models import ChatRequest

    with pytest.raises(ValidationError):
        ChatRequest.model_validate({"workspace_id": "w", "message": "x", "_email_origin": {"receipt_key": "forged"}})
    with pytest.raises(ValidationError):
        EmailInstructionIn.model_validate({"connector_id": "c", "provider_message_id": "m",
            "instruction": "x", "recipient": "outside@example.test"})


async def test_disabled_channel_does_not_read_a_provider_or_execute_work(mail_case, monkeypatch):
    from cyrenza.config import get_settings

    monkeypatch.setattr(get_settings(), "email_channel_enabled", False)
    with pytest.raises(HTTPException) as error:
        await mail_case.receive()
    assert error.value.status_code == 404
    assert not mail_case.state.gets and not mail_case.state.posts and mail_case.model.count() == 0


async def test_unknown_reply_reference_does_not_guess_context_or_start_work(mail_case):
    mail_case.state.refs = ["<cyrenza-" + "0" * 64 + "@example.test>"]
    with pytest.raises(HTTPException) as error:
        await mail_case.receive()
    assert error.value.status_code == 404 and mail_case.model.count() == 0


async def test_incomplete_result_cannot_be_emailed_as_completed_work(mail_case):
    first = await mail_case.receive()
    async with mail_case.factory() as db:
        answer = await db.get(MessageRow, first.response.message_id)
        answer.stop_reason = "interrupted"
        await db.commit()
    with pytest.raises(HTTPException) as error:
        await deliver_email_result(instruction_id=first.instruction_id, auth=mail_case.actor, session_factory=mail_case.factory)
    assert error.value.status_code == 409 and not mail_case.state.posts


async def test_corrupt_prepared_message_cannot_be_resent(mail_case):
    first = await mail_case.receive()
    mail_case.state.send_status = 400
    assert (await deliver_email_result(instruction_id=first.instruction_id,
        auth=mail_case.actor, session_factory=mail_case.factory)).state == "failed"
    async with mail_case.factory() as db:
        instruction = await db.get(MessageRow, first.instruction_id)
        receipt = {**instruction.metadata_["email_delivery"], "mime": "corrupt"}
        instruction.metadata_ = {**instruction.metadata_, "email_delivery": receipt}
        await db.commit()
    with pytest.raises(HTTPException) as error:
        await deliver_email_result(instruction_id=first.instruction_id, auth=mail_case.actor, session_factory=mail_case.factory)
    assert error.value.status_code == 409 and len(mail_case.state.posts) == 1


async def test_permission_loss_after_intent_commit_still_blocks_dispatch(mail_case, monkeypatch):
    from cyrenza.connectors.email.channel import MailChannel

    first = await mail_case.receive()
    send = MailChannel.send

    async def revoke_then_send(self, *args, **kwargs):
        async with mail_case.factory() as db:
            (await db.get(ConnectorConfigRow, "mail-connection")).is_active = False
            await db.commit()
        return await send(self, *args, **kwargs)

    monkeypatch.setattr(MailChannel, "send", revoke_then_send)
    with pytest.raises(HTTPException):
        await deliver_email_result(instruction_id=first.instruction_id,
            auth=mail_case.actor, session_factory=mail_case.factory)
    assert not mail_case.state.posts
    async with mail_case.factory() as db:
        instruction = await db.get(MessageRow, first.instruction_id)
        assert instruction.metadata_["email_delivery"]["state"] == "failed"


async def test_delivery_reloads_current_role_instead_of_carrying_old_admin_authority(mail_case, monkeypatch):
    from cyrenza.assistant import email as service

    first = await mail_case.receive()
    mail_case.actor.role = "admin"  # stale admission-time authority
    checked = []
    original = service._result_basis

    async def record_current_role(**kwargs):
        checked.append(kwargs["auth"].role)
        return await original(**kwargs)

    monkeypatch.setattr(service, "_result_basis", record_current_role)
    assert (await deliver_email_result(instruction_id=first.instruction_id,
        auth=mail_case.actor, session_factory=mail_case.factory)).state == "accepted"
    assert checked == ["user", "user"]


async def test_firm_email_authorization_is_admin_only_and_strict(test_client, firm_admin_actor):
    from tests.conftest import auth_headers

    response = await test_client.patch("/v1/org/settings", headers=auth_headers(role="admin"),
        json={"assistant_email": {"enabled": True, "allow_requester_delivery": True}})
    assert response.status_code == 200, response.text
    current = await test_client.get("/v1/org/settings", headers=auth_headers(role="admin"))
    assert current.json()["settings"]["assistant_email"] == {"enabled": True, "allow_requester_delivery": True}
    invalid = await test_client.patch("/v1/org/settings", headers=auth_headers(role="admin"),
        json={"assistant_email": {"enabled": "true"}})
    assert invalid.status_code == 422
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        (await db.get(UserRow, "test-user-123")).role = "user"
        await db.commit()
    denied = await test_client.patch("/v1/org/settings", headers=auth_headers(),
        json={"assistant_email": {"enabled": True}})
    assert denied.status_code == 403
