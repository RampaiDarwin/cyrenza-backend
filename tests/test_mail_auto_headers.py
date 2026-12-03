"""Suppression preferences do not establish automatic message authorship."""
from __future__ import annotations

import httpx
import pytest

from cyrenza.assistant.email import _connection
from tests.test_email_instructions import _HTTP_CLIENT, mail_case  # noqa: F401

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("suppression", ["None", "RN, NRN", "OOF"])
@pytest.mark.parametrize("submitted,automatic", [("no", False), ("auto-replied", True)])
async def test_response_suppression_does_not_replace_auto_submitted(
    mail_case, monkeypatch, suppression, submitted, automatic,  # noqa: F811
):
    case = mail_case

    async def handler(call):
        response = await case.handler(call)
        if call.url.path.endswith("/messages/message-one"):
            body = response.json()
            headers = (body["payload"]["headers"] if case.state.provider == "gmail"
                else body["internetMessageHeaders"])
            headers.extend([
                {"name": "Auto-Submitted", "value": submitted},
                {"name": "X-Auto-Response-Suppress", "value": suppression},
            ])
            return httpx.Response(200, json=body)
        return response

    monkeypatch.setattr("cyrenza.connectors.email.channel.httpx.AsyncClient",
        lambda **kwargs: _HTTP_CLIENT(transport=httpx.MockTransport(handler), **kwargs))
    async with case.factory() as session:
        channel, _, _ = await _connection(auth=case.actor, session=session, connector_id="mail-connection")
        source = await channel.read_instruction("message-one")
    assert source.sent_by_owner
    assert source.automatic is automatic
    assert case.model.count() == 0 and not case.state.posts
