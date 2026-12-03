"""One accepted instruction survives intake and client departure.

Provider/model responses are controlled. Persistence, canonical execution and
evidence reservations are real; PostgreSQL process-loss proof is separate.
"""
from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import func, select

from cyrenza.models import ConnectorConfigRow, MessageRow, UserRow
from tests.test_email_attachments import _mark_processed, attachment_case  # noqa: F401
from tests.test_email_instructions import mail_case  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("controlled_prose_review")]


async def _due(case, identifier, *, expired=False):
    from datetime import UTC, datetime, timedelta

    async with case.factory() as db:
        row = await db.get(MessageRow, identifier)
        intake = {**row.metadata_["email_intake"], "retry_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat()}
        if expired:
            intake["deadline"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
        row.metadata_ = {**row.metadata_, "email_intake": intake}
        await db.commit()


async def _drain(case, agent_registry, mock_redis):
    from cyrenza import db as database
    from cyrenza.assistant.email import recover_email_instructions
    from cyrenza.observability.task_manager import TASK_MANAGER

    database.set_current_tenant(case.actor.tenant_id)
    try:
        count = await recover_email_instructions(session_factory=case.factory,
            registry=agent_registry, redis_factory=lambda: mock_redis)
        await asyncio.wait_for(asyncio.gather(*[task for task in TASK_MANAGER._tasks
            if task.get_name() == "assistant_email_recovery"]), 10)
        return count
    finally:
        database.clear_current_tenant()


async def test_attachment_wait_is_an_accepted_instruction_resumed_without_client(attachment_case, agent_registry, mock_redis):  # noqa: F811
    from datetime import UTC, datetime, timedelta

    from cyrenza import db as database
    from cyrenza.assistant.email import recover_email_instructions

    case = attachment_case
    waiting = await case.receive(deliver=True)
    assert waiting.state == "pending" and waiting.response is None
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(MessageRow)) == 1
    await _mark_processed(case)
    database.clear_current_tenant()
    assert await recover_email_instructions(session_factory=case.factory,
        registry=agent_registry, redis_factory=lambda: mock_redis) == 0
    async with case.factory() as db:
        row = await db.get(MessageRow, waiting.instruction_id)
        row.metadata_ = {**row.metadata_, "email_intake": {**row.metadata_["email_intake"],
            "retry_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat()}}
        await db.commit()
    database.set_current_tenant(case.actor.tenant_id)
    try:
        assert await recover_email_instructions(session_factory=case.factory,
            registry=agent_registry, redis_factory=lambda: mock_redis) == 1
        from cyrenza.observability.task_manager import TASK_MANAGER

        await asyncio.gather(*[task for task in TASK_MANAGER._tasks if task.get_name() == "assistant_email_recovery"])
    finally:
        database.clear_current_tenant()
    result = await case.receive(deliver=True)
    assert result.instruction_id == waiting.instruction_id and result.state == "completed"
    assert result.delivery.state == "accepted" and len(case.state.posts) == 1 and case.model.count() == 1


async def test_client_departure_does_not_cancel_the_owned_email_production(mail_case, monkeypatch):  # noqa: F811
    from cyrenza.observability.task_manager import TASK_MANAGER

    case = mail_case
    entered, release = asyncio.Event(), asyncio.Event()

    async def held(**kwargs):
        entered.set()
        await release.wait()
        return await case.model(**kwargs)

    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", held)
    client = asyncio.create_task(case.receive(deliver=True))
    try:
        await asyncio.wait_for(entered.wait(), 10)
        client.cancel()
        with pytest.raises(asyncio.CancelledError):
            await client
        release.set()
        # Await the actual owned producer, not a retry that could mask a lost
        # assignment. The process task manager retains it after client departure.
        owned = [task for task in TASK_MANAGER._tasks if task.get_name() == "assistant_email"]
        assert owned
        await asyncio.wait_for(asyncio.gather(*owned), 10)
        result = await case.receive(deliver=True)
        assert result.state == "completed" and result.delivery.state == "accepted"
        assert case.model.count() == 1 and len(case.state.posts) == 1
    finally:
        release.set()


@pytest.mark.parametrize("problem", ["revoked", "role_changed", "expired"])
async def test_waiting_instruction_cannot_inherit_new_authority_or_outlive_scope(
    attachment_case, agent_registry, mock_redis, problem,  # noqa: F811
):  # noqa: F811
    case = attachment_case
    pending = await case.receive()
    await _mark_processed(case)
    await _due(case, pending.instruction_id, expired=problem == "expired")
    async with case.factory() as db:
        if problem == "revoked":
            (await db.get(ConnectorConfigRow, "mail-connection")).is_active = False
        elif problem == "role_changed":
            (await db.get(UserRow, case.actor.user_id)).role = "admin"
        await db.commit()
    assert await _drain(case, agent_registry, mock_redis) == 1
    assert case.model.count() == 0 and not case.state.posts
    async with case.factory() as db:
        row = await db.get(MessageRow, pending.instruction_id)
        assert row.metadata_["email_intake"]["state"] in {"blocked", "failed", "completed"}


async def test_pending_instruction_is_not_duplicated_in_prompt_or_replaced_by_followup(
    attachment_case, agent_registry, mock_redis, monkeypatch,  # noqa: F811
):  # noqa: F811
    from fastapi import HTTPException

    case, observed = attachment_case, []
    pending = await case.receive()
    with pytest.raises(HTTPException) as blocked:
        await case.receive("message-two", "Start a different task in this conversation.")
    assert blocked.value.status_code == 409

    async def observing(**kwargs):
        observed.extend(kwargs["messages"])
        return await case.model(**kwargs)

    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", observing)
    await _mark_processed(case)
    await _due(case, pending.instruction_id)
    assert await _drain(case, agent_registry, mock_redis) == 1
    assert sum(message["content"] == "Explain the supplied context." for message in observed) == 1
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(MessageRow)) == 2


@pytest.mark.parametrize("lost_at", ["before_delivery", "after_send_intent"])
async def test_completed_production_recovers_only_delivery_not_another_model_call(
    mail_case, agent_registry, mock_redis, monkeypatch, lost_at,  # noqa: F811
):  # noqa: F811
    from cyrenza.assistant import email
    from cyrenza.connectors.email.channel import MailChannel

    case = mail_case
    original = email.deliver_email_result if lost_at == "before_delivery" else MailChannel.send

    async def cancelled(*args, **kwargs):
        raise asyncio.CancelledError

    if lost_at == "before_delivery":
        monkeypatch.setattr(email, "deliver_email_result", cancelled)
    else:
        monkeypatch.setattr(MailChannel, "send", cancelled)
    with pytest.raises(asyncio.CancelledError):
        await case.receive(deliver=True)
    assert case.model.count() == 1 and not case.state.posts
    if lost_at == "before_delivery":
        monkeypatch.setattr(email, "deliver_email_result", original)
    else:
        monkeypatch.setattr(MailChannel, "send", original)
    assert await _drain(case, agent_registry, mock_redis) == 1
    assert case.model.count() == 1 and len(case.state.posts) == (1 if lost_at == "before_delivery" else 0)
    result = await case.receive(deliver=True)
    assert result.delivery.state == ("accepted" if lost_at == "before_delivery" else "uncertain")
    assert await _drain(case, agent_registry, mock_redis) == 0


async def test_unavailable_execution_coordination_keeps_one_ready_instruction(
    mail_case, agent_registry, mock_redis,  # noqa: F811
):  # noqa: F811
    from fastapi import HTTPException

    case = mail_case
    mock_redis.incr.side_effect = RuntimeError("Controlled Redis outage")
    with pytest.raises(HTTPException) as denied:
        await case.receive()
    assert denied.value.status_code == 503 and case.model.count() == 0
    async with case.factory() as db:
        row = await db.scalar(select(MessageRow))
        assert row.metadata_["email_intake"]["state"] == "ready"
    mock_redis.incr.side_effect = None
    assert await _drain(case, agent_registry, mock_redis) == 1
    assert case.model.count() == 1


async def test_screening_failure_can_be_emailed_without_claiming_completed_work(attachment_case):  # noqa: F811
    case = attachment_case
    pending = await case.receive(deliver=True)
    await _mark_processed(case, security="rejected")
    failure = await case.receive(deliver=True)
    assert failure.instruction_id == pending.instruction_id and failure.state == "incomplete"
    assert failure.response.metadata.partial and failure.response.metadata.error
    assert "screening" in failure.response.content
    assert failure.delivery.state == "accepted" and len(case.state.posts) == 1 and case.model.count() == 0
    repeat = await case.receive(deliver=True)
    assert repeat.state == "incomplete" and repeat.delivery.state == "accepted" and len(case.state.posts) == 1
