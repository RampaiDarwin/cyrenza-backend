"""Capability 5 — daily brief composer + materiality + suppression + delivery.

Covers every branching decision without hitting a real email / Slack
endpoint — the delivery layer is stubbed at the ``dispatch_webhook``
seam for Slack and the ``_send_email`` closure for email. Signal
inputs (watcher firings, connector syncs, artifact edits, POV
supersessions) are seeded directly against the isolated SQLite DB.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import Base
from cyrenza.models import (
    AgentWatcherRow,
    ArtifactRow,
    ConnectorConfigRow,
    ConnectorSyncLogRow,
    ConversationRow,
    DailyBriefPreferencesRow,
    DailyBriefRow,
    FirmKnowledgePOVRow,
    TenantRow,
    UserRow,
    WatcherFiringRow,
    WorkspaceRow,
)
from cyrenza.scheduler.brief_composer import (
    MAX_CONSECUTIVE_UNOPENED,
    apply_suppression_on_delivery,
    compose_for_user,
    record_brief_opened,
)
from cyrenza.scheduler.brief_delivery import (
    STATUS_FAILED_PREFIX,
    STATUS_SENT,
    deliver,
)
from cyrenza.scheduler.daily_brief import run_for_user


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    db_path = tmp_path / "daily_brief_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


async def _seed_tenant(db, tenant_id="t1", user_id="u1", workspace_id="w1"):
    db.add(TenantRow(id=tenant_id, name=tenant_id, slug=tenant_id, plan="pro"))
    db.add(UserRow(
        id=user_id, tenant_id=tenant_id,
        email=f"{user_id}@x.test", username=user_id,
        password_hash="x", role="owner",
    ))
    db.add(WorkspaceRow(
        id=workspace_id, tenant_id=tenant_id, name="ws", slug="ws",
        owner_id=user_id, is_personal=True,
    ))
    await db.commit()
    return tenant_id, user_id, workspace_id


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _seed_watcher(
    db, *, tenant_id, user_id, watcher_id="wt1",
    fired_minutes_ago=30,
):
    db.add(AgentWatcherRow(
        id=watcher_id,
        tenant_id=tenant_id,
        workspace_id="w1",
        user_id=user_id,
        agent_id="finance-credit-risk",
        watcher_type="topic_change",
        label="Acme 10-Q watcher",
        config={},
        active=True,
    ))
    db.add(WatcherFiringRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        watcher_id=watcher_id,
        user_id=user_id,
        message="Acme filed a new 10-Q.",
        severity="normal",
        result_payload={"filings": 1},
        ack_status="unacked",
        fired_at=_now() - timedelta(minutes=fired_minutes_ago),
    ))


async def _seed_connector_sync(
    db, *, tenant_id, user_id, workspace_id,
    files_synced=3, hours_ago=2,
):
    cid = str(uuid.uuid4())
    db.add(ConnectorConfigRow(
        id=cid,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        connector_type="quickbooks",
        display_name="QuickBooks (Acme)",
        credentials_encrypted=None,
        created_by=user_id,
    ))
    db.add(ConnectorSyncLogRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        connector_id=cid,
        status="success",
        files_synced=files_synced,
        files_failed=0,
        started_at=_now() - timedelta(hours=hours_ago),
        completed_at=_now() - timedelta(hours=hours_ago, minutes=-15),
    ))


async def _seed_recent_artifact(
    db, *, tenant_id, user_id, workspace_id, hours_ago=4,
):
    conv_id = str(uuid.uuid4())
    db.add(ConversationRow(
        id=conv_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        user_id=user_id,
        agent_id="finance-credit-risk",
        title="Acme credit memo",
    ))
    db.add(ArtifactRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        conversation_id=conv_id,
        title="Acme credit memo draft",
        format="docx",
        storage_path=f"/{tenant_id}/acme.docx",
        size_bytes=12_000,
        artifact_type="credit_memo",
        created_at=_now() - timedelta(hours=hours_ago),
    ))


async def _seed_pov_supersession(
    db, *, tenant_id, industry="finance", topic="credit_spreads",
    hours_ago=6,
):
    db.add(FirmKnowledgePOVRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        industry=industry,
        topic=topic,
        pov_text="Spreads are tightening; appetite for unitranche up.",
        supporting_artifact_ids=["a1", "a2", "a3"],
        confidence=0.7,
        approved_at=_now() - timedelta(days=30),
        approved_by="u1",
        superseded_at=_now() - timedelta(hours=hours_ago),
    ))


# ---------------------------------------------------------------------------
# Composer: materiality gate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_composer_skips_when_below_floor(isolated_db):
    tid, uid, wid = await _seed_tenant(isolated_db)
    await _seed_watcher(isolated_db, tenant_id=tid, user_id=uid)
    await isolated_db.commit()

    # Default floor is 2, only 1 item seeded → brief is suppressed.
    brief = await compose_for_user(
        isolated_db, tenant_id=tid, user_id=uid, workspace_id=wid,
    )
    assert brief is None


@pytest.mark.asyncio
async def test_composer_produces_brief_when_floor_met(isolated_db):
    tid, uid, wid = await _seed_tenant(isolated_db)
    await _seed_watcher(isolated_db, tenant_id=tid, user_id=uid)
    await _seed_connector_sync(
        isolated_db, tenant_id=tid, user_id=uid, workspace_id=wid,
    )
    await _seed_pov_supersession(isolated_db, tenant_id=tid)
    await isolated_db.commit()

    brief = await compose_for_user(
        isolated_db, tenant_id=tid, user_id=uid, workspace_id=wid,
    )
    assert brief is not None
    kinds = {it.kind for it in brief.items}
    assert "watcher_firing" in kinds
    assert "connector_sync" in kinds
    assert "pov_supersession" in kinds
    # Headline includes item counts in a deterministic shape.
    assert "Today:" in brief.headline


@pytest.mark.asyncio
async def test_composer_honors_unsubscribe(isolated_db):
    tid, uid, wid = await _seed_tenant(isolated_db)
    await _seed_watcher(isolated_db, tenant_id=tid, user_id=uid)
    await _seed_connector_sync(
        isolated_db, tenant_id=tid, user_id=uid, workspace_id=wid,
    )
    # Pre-create prefs with unsubscribed_at set.
    isolated_db.add(DailyBriefPreferencesRow(
        id=str(uuid.uuid4()),
        tenant_id=tid, user_id=uid,
        enabled=True,
        unsubscribed_at=_now(),
    ))
    await isolated_db.commit()

    brief = await compose_for_user(
        isolated_db, tenant_id=tid, user_id=uid, workspace_id=wid,
    )
    assert brief is None


@pytest.mark.asyncio
async def test_composer_honors_snooze(isolated_db):
    tid, uid, wid = await _seed_tenant(isolated_db)
    await _seed_watcher(isolated_db, tenant_id=tid, user_id=uid)
    await _seed_connector_sync(
        isolated_db, tenant_id=tid, user_id=uid, workspace_id=wid,
    )
    isolated_db.add(DailyBriefPreferencesRow(
        id=str(uuid.uuid4()),
        tenant_id=tid, user_id=uid,
        enabled=True,
        snoozed_until=_now() + timedelta(days=5),
    ))
    await isolated_db.commit()
    assert await compose_for_user(
        isolated_db, tenant_id=tid, user_id=uid, workspace_id=wid,
    ) is None


# ---------------------------------------------------------------------------
# Smart suppression
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_suppression_auto_snoozes_after_threshold(isolated_db):
    tid, uid, _ = await _seed_tenant(isolated_db)
    for _ in range(MAX_CONSECUTIVE_UNOPENED):
        await apply_suppression_on_delivery(
            isolated_db, tenant_id=tid, user_id=uid,
            brief_was_delivered=True,
        )
    await isolated_db.commit()

    prefs = (await isolated_db.execute(
        select(DailyBriefPreferencesRow).where(
            DailyBriefPreferencesRow.user_id == uid,
        )
    )).scalar_one()
    assert prefs.snoozed_until is not None
    assert prefs.consecutive_unopened == 0  # reset on auto-snooze


@pytest.mark.asyncio
async def test_open_resets_suppression(isolated_db):
    tid, uid, _ = await _seed_tenant(isolated_db)
    # Seed a brief + prefs row in mid-suppression.
    prefs = DailyBriefPreferencesRow(
        id=str(uuid.uuid4()),
        tenant_id=tid, user_id=uid,
        enabled=True,
        consecutive_unopened=3,
        snoozed_until=_now() + timedelta(days=7),
    )
    isolated_db.add(prefs)
    brief = DailyBriefRow(
        id="b1",
        tenant_id=tid, user_id=uid,
        headline="Today: 2 watcher firings.",
        items=[{"kind": "watcher_firing", "title": "x", "summary": "y",
                "source_id": "w", "delta": "new", "citation": None,
                "extra": {}}],
    )
    isolated_db.add(brief)
    await isolated_db.commit()

    opened = await record_brief_opened(
        isolated_db, tenant_id=tid, user_id=uid,
        brief_id="b1", opened_via="inapp",
    )
    await isolated_db.commit()
    assert opened

    refreshed = (await isolated_db.execute(
        select(DailyBriefPreferencesRow).where(
            DailyBriefPreferencesRow.user_id == uid,
        )
    )).scalar_one()
    assert refreshed.consecutive_unopened == 0
    assert refreshed.snoozed_until is None


# ---------------------------------------------------------------------------
# Delivery fan-out
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delivery_fans_out_inapp_email_slack():
    from cyrenza.scheduler.brief_composer import BriefItem, ComposedBrief
    brief = ComposedBrief(
        user_id="u1", tenant_id="t1", workspace_id="w1",
        items=[BriefItem(
            kind="watcher_firing", title="x", summary="y",
            source_id="wf1", delta="new",
        )],
        headline="Today: 1 watcher firing.",
    )
    with patch(
        "cyrenza.scheduler.brief_delivery.dispatch_webhook",
        new=AsyncMock(return_value=None),
        create=True,
    ) as slack_stub:
        status = await deliver(
            brief,
            channels=["inapp", "email", "slack"],
            to_email="user@x.test",
            db=None,
        )
    assert status["inapp"] == STATUS_SENT
    assert status["email"] == STATUS_SENT
    assert status["slack"] == STATUS_SENT


@pytest.mark.asyncio
async def test_delivery_reports_no_email_when_missing_address():
    from cyrenza.scheduler.brief_composer import BriefItem, ComposedBrief
    brief = ComposedBrief(
        user_id="u1", tenant_id="t1", workspace_id="w1",
        items=[BriefItem(
            kind="watcher_firing", title="x", summary="y",
            source_id="wf1", delta="new",
        )],
        headline="Today: 1 watcher firing.",
    )
    status = await deliver(
        brief, channels=["email"], to_email=None, db=None,
    )
    assert status["email"].startswith(STATUS_FAILED_PREFIX)
    assert "no_email_on_user" in status["email"]


@pytest.mark.asyncio
async def test_delivery_reports_unknown_channel():
    from cyrenza.scheduler.brief_composer import BriefItem, ComposedBrief
    brief = ComposedBrief(
        user_id="u1", tenant_id="t1", workspace_id="w1",
        items=[BriefItem(
            kind="watcher_firing", title="x", summary="y",
            source_id="wf1", delta="new",
        )],
        headline="h",
    )
    status = await deliver(
        brief, channels=["carrier_pigeon"], to_email="u@x.test", db=None,
    )
    assert "unknown_channel" in status["carrier_pigeon"]


# ---------------------------------------------------------------------------
# End-to-end: run_for_user
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_for_user_persists_brief_and_delivery_status(isolated_db):
    tid, uid, wid = await _seed_tenant(isolated_db)
    await _seed_watcher(isolated_db, tenant_id=tid, user_id=uid)
    await _seed_connector_sync(
        isolated_db, tenant_id=tid, user_id=uid, workspace_id=wid,
    )
    await _seed_pov_supersession(isolated_db, tenant_id=tid)
    await isolated_db.commit()

    with patch(
        "cyrenza.scheduler.brief_delivery.dispatch_webhook",
        new=AsyncMock(return_value=None),
        create=True,
    ):
        row = await run_for_user(
            isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            user_email="user@x.test",
            channels=["inapp", "email"],
        )
    await isolated_db.commit()

    assert row is not None
    assert row.headline
    assert len(row.items) >= 2
    assert row.delivery_status.get("inapp") == STATUS_SENT
    assert row.delivery_status.get("email") == STATUS_SENT
    # Persisted row survives a re-read.
    stored = (await isolated_db.execute(
        select(DailyBriefRow).where(DailyBriefRow.id == row.id)
    )).scalar_one()
    assert stored.user_id == uid
