"""Real PostgreSQL ownership fencing; no real provider or model dispatch."""
import asyncio
import json
import os
import sys
import time

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from cyrenza.assistant.email import deliver_email_result
from cyrenza.connectors.email.channel import MailChannel
from cyrenza.models import ConnectorConfigRow, MessageRow, PendingIngestionRow, UserRow, VaultFileRow
from tests.test_email_instructions import install_mail_case
from tests.test_instruction_native_work import native_instruction_store  # noqa: F401
from tests.test_stream_execution_postgres import isolated_stream_database  # noqa: F401

pytestmark = [pytest.mark.real_db, pytest.mark.usefixtures("controlled_prose_review")]


@pytest.fixture(params=["gmail", "outlook"])
async def postgres_mail_case(native_instruction_store, seed_storage_identity, agent_registry, mock_redis, monkeypatch, request):  # noqa: F811
    db, actor, factory, account_id = native_instruction_store
    await seed_storage_identity(db, tenant_id=actor.tenant_id, user_id=actor.user_id, workspace_id=account_id)
    user = await db.get(UserRow, actor.user_id)
    user.email_verified = True
    await db.commit()
    return await install_mail_case(factory=factory, actor=actor, account_id=account_id,
        agent_registry=agent_registry, mock_redis=mock_redis, monkeypatch=monkeypatch,
        provider=request.param, address=user.email)


async def test_concurrent_message_retries_cannot_dispatch_a_second_assignment(postgres_mail_case, monkeypatch):
    case = postgres_mail_case
    entered, release = asyncio.Event(), asyncio.Event()

    async def held_provider(**kwargs):
        entered.set()
        await release.wait()
        return await case.model(**kwargs)

    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", held_provider)
    original = asyncio.create_task(case.receive())
    try:
        await asyncio.wait_for(entered.wait(), 10)
        for _ in range(2):
            duplicate = await case.receive()
            assert duplicate.duplicate and duplicate.state == "pending"
    finally:
        release.set()
    result = await asyncio.wait_for(original, 10)
    assert (await case.receive()).instruction_id == result.instruction_id
    assert case.model.count() == 1
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(MessageRow)) == 2


async def test_live_mail_producer_is_not_reclaimed_as_a_dead_stream(postgres_mail_case, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from cyrenza.models import StreamingMessageSnapshotRow
    from cyrenza.pipeline.stream_persistence import recover_stale_stream_snapshots

    case = postgres_mail_case
    entered, release = asyncio.Event(), asyncio.Event()

    async def held(**kwargs):
        entered.set()
        await release.wait()
        return await case.model(**kwargs)

    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", held)
    original = asyncio.create_task(case.receive())
    try:
        await asyncio.wait_for(entered.wait(), 10)
        async with case.factory() as db:
            snapshot = await db.scalar(select(StreamingMessageSnapshotRow))
            snapshot.updated_at = datetime.now(UTC) - timedelta(minutes=10)
            await db.commit()
            assert await recover_stale_stream_snapshots(session=db, stale_after_seconds=30) == 0
            await db.refresh(snapshot)
            assert snapshot.status == "streaming"
    finally:
        release.set()
    assert (await original).state == "completed" and case.model.count() == 1


async def test_waiting_mail_evidence_resumes_on_worker_role_without_client(
    postgres_mail_case, agent_registry, mock_redis, monkeypatch, tmp_path,
):
    from datetime import UTC, datetime, timedelta

    from cyrenza.assistant.email import recover_email_instructions
    from cyrenza.config import get_settings
    from cyrenza.observability.task_manager import TASK_MANAGER, spawn

    case = postgres_mail_case
    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    monkeypatch.setattr("cyrenza.observability.task_manager.spawn",
        lambda name, coroutine: coroutine.close() if name.startswith("vault_ingest:") else spawn(name, coroutine))
    case.state.files = [{"id": "evidence-one", "filename": "terms.txt", "content": b"Explicit instruction evidence with an unknown fee."}]
    waiting = await case.receive(deliver=True)
    assert waiting.state == "pending" and case.model.count() == 0
    async with case.factory() as db:
        source = await db.scalar(select(VaultFileRow))
        assert source.status == "quarantined" and source.security_status == "pending"
        source.status, source.security_status, source.is_indexed = "ready", "clean", True
        source.indexing_status = "indexed"  # Controlled worker completion, not a scan-quality claim.
        row = await db.get(MessageRow, waiting.instruction_id)
        row.metadata_ = {**row.metadata_, "email_intake": {**row.metadata_["email_intake"],
            "retry_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat()}}
        await db.commit()
    assert await recover_email_instructions(session_factory=case.factory, registry=agent_registry,
        redis_factory=lambda: mock_redis) == 1
    await asyncio.wait_for(asyncio.gather(*[task for task in TASK_MANAGER._tasks
        if task.get_name() == "assistant_email_recovery"]), 10)
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(VaultFileRow)) == 1
        assert await db.scalar(select(func.count()).select_from(PendingIngestionRow)) == 1
        assert await db.scalar(select(func.count()).select_from(MessageRow)) == 2
        original = await db.get(MessageRow, waiting.instruction_id)
        assert original.metadata_["email_intake"]["state"] == "completed"
    assert case.model.count() == 1 and len(case.state.posts) == 1


_MAIL_PROCESS = r'''
import asyncio, json, os, sys
from unittest.mock import AsyncMock
import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from cyrenza.agents.registry import AgentRegistry
from cyrenza.auth.middleware import AuthContext
from cyrenza.db import TenantWorkerSession, set_current_tenant
from tests.test_email_instructions import install_mail_case

async def main():
    args = json.loads(sys.argv[1])
    set_current_tenant(args['tenant'])
    engine = create_async_engine(os.environ['CYRENZA_WORKER_TEST_DB_URL'])
    factory = async_sessionmaker(engine, class_=TenantWorkerSession, expire_on_commit=False)
    registry = AgentRegistry(args['definitions']); registry.load()
    redis = AsyncMock(); redis.incr.return_value = 1; redis.hgetall.return_value = {}
    redis.xadd.return_value = '1-0'
    patcher = pytest.MonkeyPatch()
    case = await install_mail_case(factory=factory, actor=AuthContext(user_id=args['user'],
        tenant_id=args['tenant'], role=args['role'], email=args['address']), account_id=args['account'],
        agent_registry=registry, mock_redis=redis, monkeypatch=patcher,
        provider=args['provider'], address=args['address'], reuse_connection=True)
    async def held(**kwargs):
        print('EMAIL_MODEL_CHECKPOINT', flush=True)
        await asyncio.Event().wait()
    patcher.setattr('cyrenza.pipeline.stream.stream_with_fallback', held)
    await case.receive(deliver=True)
asyncio.run(main())
'''


async def test_killed_mail_process_resumes_the_same_instruction_then_delivers_once(
    postgres_mail_case, agent_registry, mock_redis, monkeypatch,
):
    from datetime import UTC, datetime, timedelta

    from cyrenza.assistant.email import recover_email_instructions
    from cyrenza.models import StreamingMessageSnapshotRow
    from cyrenza.observability.task_manager import TASK_MANAGER
    from cyrenza.pipeline.stream_persistence import recover_stale_stream_snapshots

    case = postgres_mail_case
    async with case.factory() as db:
        connection = await db.get(ConnectorConfigRow, "mail-connection")
        user = await db.get(UserRow, case.actor.user_id)
        args = {"tenant": case.actor.tenant_id, "user": user.id, "role": user.role,
            "address": user.email, "account": connection.workspace_id, "provider": case.state.provider,
            "definitions": str(agent_registry._path)}
    process = await asyncio.create_subprocess_exec(sys.executable, "-c", _MAIL_PROCESS, json.dumps(args),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=dict(os.environ))
    transcript = []
    try:
        async with asyncio.timeout(30):
            while True:
                line = await process.stdout.readline()
                assert line, b"".join(transcript).decode(errors="replace")[-2500:]
                transcript.append(line)
                if b"EMAIL_MODEL_CHECKPOINT" in line:
                    break
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()
    async with case.factory() as db:
        instruction = await db.scalar(select(MessageRow).where(MessageRow.role == "user"))
        identifier, sequence = instruction.id, instruction.sequence
        assert instruction.metadata_["email_intake"]["state"] == "dispatched"
        assert instruction.metadata_["restart_slot_reserved"] is True
        snapshot = await db.scalar(select(StreamingMessageSnapshotRow))
        message_id = snapshot.message_id
        snapshot.updated_at = datetime.now(UTC) - timedelta(minutes=10)
        await db.commit()
    # Redis ledger and provider/model responses are controlled. PostgreSQL
    # ownership/process termination and persisted receipts are real.
    mock_redis.get.return_value = "1"
    mock_redis.ttl.return_value = 300
    mock_redis.hgetall.return_value = {}
    mock_redis.xadd.return_value = "1-0"
    monkeypatch.setattr("cyrenza.agents.registry.get_registry", lambda: agent_registry)
    monkeypatch.setattr("cyrenza.db.get_redis", lambda: mock_redis)
    async with case.factory() as db:
        assert await recover_stale_stream_snapshots(session=db, stale_after_seconds=30) == 1
    await asyncio.wait_for(asyncio.gather(*[task for task in TASK_MANAGER._tasks
        if task.get_name() == "assistant_stream"]), 15)
    async with case.factory() as db:
        original = await db.get(MessageRow, identifier)
        assert original.sequence == sequence and original.metadata_["email_intake"]["state"] == "produced"
        answer = await db.scalar(select(MessageRow).where(MessageRow.role == "assistant"))
        assert answer.id == message_id and answer.stop_reason == "end_turn"
        assert await db.scalar(select(func.count()).select_from(MessageRow)) == 2
    assert await recover_email_instructions(session_factory=case.factory, registry=agent_registry,
        redis_factory=lambda: mock_redis) == 1
    await asyncio.wait_for(asyncio.gather(*[task for task in TASK_MANAGER._tasks
        if task.get_name() == "assistant_email_recovery"]), 10)
    assert case.model.count() == 1 and len(case.state.posts) == 1
    assert await recover_email_instructions(session_factory=case.factory, registry=agent_registry,
        redis_factory=lambda: mock_redis) == 0


async def test_interrupted_admitted_message_is_not_dispatched_again(postgres_mail_case, monkeypatch):
    case = postgres_mail_case
    entered = asyncio.Event()

    async def interrupted_provider(**kwargs):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", interrupted_provider)
    original = asyncio.create_task(case.receive())
    await asyncio.wait_for(entered.wait(), 10)
    from cyrenza.observability.task_manager import TASK_MANAGER

    # Kill the producer, not merely its detached client (which now survives).
    for task in list(TASK_MANAGER._tasks):
        if task.get_name() == "assistant_email":
            task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await original
    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", case.model)
    recovered = await case.receive()
    assert recovered.duplicate and recovered.state in {"incomplete", "pending"}
    assert case.model.count() == 0
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(MessageRow).where(MessageRow.role == "user")) == 1


async def test_concurrent_delivery_cannot_submit_a_second_email(postgres_mail_case, monkeypatch):
    case = postgres_mail_case
    first = await case.receive()
    entered, release = asyncio.Event(), asyncio.Event()
    send = MailChannel.send

    async def held_send(self, *args, **kwargs):
        entered.set()
        await release.wait()
        return await send(self, *args, **kwargs)

    monkeypatch.setattr(MailChannel, "send", held_send)
    original = asyncio.create_task(deliver_email_result(instruction_id=first.instruction_id,
        auth=case.actor, session_factory=case.factory))
    try:
        await asyncio.wait_for(entered.wait(), 10)
        with pytest.raises(HTTPException) as conflict:
            await deliver_email_result(instruction_id=first.instruction_id, auth=case.actor, session_factory=case.factory)
        assert conflict.value.status_code == 409
    finally:
        release.set()
    assert (await asyncio.wait_for(original, 10)).state == "accepted"
    assert len(case.state.posts) == 1 and case.model.count() == 1


async def test_interrupted_attachment_intake_reuses_one_source_and_receipt(postgres_mail_case, monkeypatch, tmp_path):
    from cyrenza.config import get_settings
    from cyrenza.observability.task_manager import TASK_MANAGER, spawn
    from cyrenza.vault.storage import upload_bytes

    case = postgres_mail_case
    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    monkeypatch.setattr("cyrenza.observability.task_manager.spawn",
        lambda name, coroutine: coroutine.close() if name.startswith("vault_ingest:") else spawn(name, coroutine))
    case.state.files = [{"id": "attachment-one", "filename": "terms.txt", "content": b"Explicit source with an unknown fee."}]
    entered = asyncio.Event()

    async def held_upload(*args, **kwargs):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr("cyrenza.vault.storage.upload_bytes", held_upload)
    original = asyncio.create_task(case.receive())
    try:
        await asyncio.wait_for(entered.wait(), 10)
        with pytest.raises(HTTPException) as conflict:
            await case.receive()
        assert conflict.value.status_code == 409
    finally:
        for task in list(TASK_MANAGER._tasks):
            if task.get_name() == "assistant_email":
                task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await original
    async with case.factory() as db:
        reserved = await db.scalar(select(VaultFileRow))
        assert reserved.status == "pending"
        identifier = reserved.id
    monkeypatch.setattr("cyrenza.vault.storage.upload_bytes", upload_bytes)
    assert (await case.receive()).state == "pending"
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(VaultFileRow)) == 1
        assert (await db.get(VaultFileRow, identifier)).status == "quarantined"
        assert await db.scalar(select(func.count()).select_from(PendingIngestionRow)) == 1
        assert await db.scalar(select(func.count()).select_from(MessageRow)) == 1
    assert case.model.count() == 0


@pytest.mark.parametrize("delivery", [False, True])
async def test_mail_consent_updates_owned_connection_under_worker_rls(postgres_mail_case, monkeypatch, delivery):
    from unittest.mock import AsyncMock

    from cyrenza.models import ConnectorConfigRow
    from cyrenza.routers.connectors import oauth_callback

    case = postgres_mail_case
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        context = {"tenant_id": case.actor.tenant_id, "user_id": case.actor.user_id,
            "workspace_id": row.workspace_id, "connector_type": case.state.provider,
            "assistant_delivery": delivery, "code_verifier": "v" * 64}
    monkeypatch.setattr("cyrenza.db.get_redis", lambda: object())
    monkeypatch.setattr("cyrenza.connectors.oauth.validate_oauth_state", AsyncMock(return_value=context))
    scope = ("https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send"
        if case.state.provider == "gmail" else "Mail.Read Mail.Send")
    monkeypatch.setattr("cyrenza.connectors.oauth.exchange_code_for_tokens",
        AsyncMock(return_value={"access_token": "controlled-token", "scope": scope,
            "refresh_token": "controlled-refresh", "expires_at": time.time() + 3600}))
    monkeypatch.setattr("cyrenza.connectors.crypto.encrypt_credentials", lambda *_args: ("controlled-ciphertext", "controlled-key", 1))
    async with case.factory() as db:
        assert (await oauth_callback("controlled-code", "controlled-state", db)).status_code == 302
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(ConnectorConfigRow)) == 1
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert row.config["assistant_instructions_enabled"] is True
        assert row.config["assistant_requester_delivery_enabled"] is delivery
        assert row.credentials_encrypted == "controlled-ciphertext"
