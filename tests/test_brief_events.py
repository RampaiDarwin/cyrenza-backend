"""Option A — event-triggered brief emission.

Covers ``cyrenza.scheduler.brief_events.emit_brief_event`` end-to-end:
  * Six gates fire in the right order (unsubscribe / disabled /
    snoozed / below-floor / duplicate / rate-cap)
  * Successful emission persists a ``DailyBriefRow``
  * The persisted row carries ``trigger_kind`` + ``severity`` on
    ``items[0].extra`` so the FE can branch on event kind
  * Dedup by ``source_id`` collapses repeat calls within the
    24h window to one row
  * The 24h rate ceiling drops the eleventh event with a typed
    skip reason
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import Base
from cyrenza.models import (
    DailyBriefPreferencesRow,
    DailyBriefRow,
    TenantRow,
    UserRow,
    WorkspaceRow,
)
from cyrenza.scheduler.brief_composer import BriefItem
from cyrenza.scheduler.brief_events import (
    DEDUP_WINDOW_HOURS,
    MAX_BRIEFS_PER_USER_PER_24H,
    TRIGGER_DEADLINE_IMMINENT,
    TRIGGER_MATTER_UNBLOCKED,
    TRIGGER_REVIEWER_BLOCKING,
    TRIGGER_WATCHER_FIRED,
    emit_brief_event,
)


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    db_path = tmp_path / "brief_events_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


async def _seed(db, tenant_id="t1", user_id="u1", workspace_id="w1"):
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


def _item(source_id="src-1", title="Test event", **extra):
    return BriefItem(
        kind="watcher_firing",
        title=title,
        summary="An event of interest fired.",
        source_id=source_id,
        delta="new",
        extra=extra or {},
    )


@pytest.fixture(autouse=True)
def _stub_delivery():
    """Don't actually try to email/Slack from tests."""
    from cyrenza.scheduler.brief_delivery import STATUS_SENT, DeliveryResult

    async def _fake_deliver(*args, **kwargs):
        return {"inapp": {"status": STATUS_SENT, "detail": {}}}

    with patch(
        "cyrenza.scheduler.brief_events.deliver", new=AsyncMock(
            side_effect=_fake_deliver,
        ),
    ):
        yield


class TestEmitBriefEventGates:
    """Each of the six gates fires the right typed reason and never
    persists a row when blocked."""

    @pytest.mark.asyncio
    async def test_unsubscribed_user_skipped(self, isolated_db):
        tid, uid, wid = await _seed(isolated_db)
        # Pre-create prefs with unsubscribed_at set.
        prefs = DailyBriefPreferencesRow(
            tenant_id=tid, user_id=uid,
            unsubscribed_at=datetime.now(UTC),
        )
        isolated_db.add(prefs)
        await isolated_db.commit()

        result = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_WATCHER_FIRED,
            item=_item(),
        )
        assert result.delivered is False
        assert result.skipped_reason == "unsubscribed"
        assert result.brief_id is None
        # No row written.
        rows = (await isolated_db.execute(
            select(DailyBriefRow).where(DailyBriefRow.user_id == uid),
        )).scalars().all()
        assert rows == []

    @pytest.mark.asyncio
    async def test_disabled_skipped(self, isolated_db):
        tid, uid, wid = await _seed(isolated_db)
        prefs = DailyBriefPreferencesRow(
            tenant_id=tid, user_id=uid, enabled=False,
        )
        isolated_db.add(prefs)
        await isolated_db.commit()

        result = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_WATCHER_FIRED,
            item=_item(),
        )
        assert result.skipped_reason == "disabled"

    @pytest.mark.asyncio
    async def test_snoozed_skipped(self, isolated_db):
        tid, uid, wid = await _seed(isolated_db)
        prefs = DailyBriefPreferencesRow(
            tenant_id=tid, user_id=uid,
            snoozed_until=datetime.now(UTC) + timedelta(days=2),
        )
        isolated_db.add(prefs)
        await isolated_db.commit()

        result = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_WATCHER_FIRED,
            item=_item(),
        )
        assert result.skipped_reason == "snoozed"

    @pytest.mark.asyncio
    async def test_below_floor_skipped(self, isolated_db):
        """Severity 3 with floor 5 → skipped."""
        tid, uid, wid = await _seed(isolated_db)
        prefs = DailyBriefPreferencesRow(
            tenant_id=tid, user_id=uid, materiality_floor=5,
        )
        isolated_db.add(prefs)
        await isolated_db.commit()

        result = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_MATTER_UNBLOCKED,
            severity=3,
            item=_item(),
        )
        assert result.skipped_reason == "below_floor"
        # No row.
        rows = (await isolated_db.execute(
            select(DailyBriefRow).where(DailyBriefRow.user_id == uid),
        )).scalars().all()
        assert rows == []

    @pytest.mark.asyncio
    async def test_at_floor_emits(self, isolated_db):
        """Severity exactly equals floor → emits (>=, not >)."""
        tid, uid, wid = await _seed(isolated_db)
        prefs = DailyBriefPreferencesRow(
            tenant_id=tid, user_id=uid, materiality_floor=5,
        )
        isolated_db.add(prefs)
        await isolated_db.commit()

        result = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_WATCHER_FIRED,
            severity=5,
            item=_item(),
        )
        assert result.delivered is True
        assert result.skipped_reason is None


class TestEmitBriefEventDedup:
    @pytest.mark.asyncio
    async def test_repeat_source_id_within_window_dedups(self, isolated_db):
        tid, uid, wid = await _seed(isolated_db)
        # First call — emits.
        r1 = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_WATCHER_FIRED,
            item=_item(source_id="firing:abc"),
        )
        assert r1.delivered is True

        # Second call with SAME source_id — duplicate.
        r2 = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_WATCHER_FIRED,
            item=_item(source_id="firing:abc"),
        )
        assert r2.delivered is False
        assert r2.skipped_reason == "duplicate"
        # The dedup helper points the caller at the existing row.
        assert r2.brief_id == r1.brief_id

        # Only one row exists.
        rows = (await isolated_db.execute(
            select(DailyBriefRow).where(DailyBriefRow.user_id == uid),
        )).scalars().all()
        assert len(rows) == 1

    @pytest.mark.asyncio
    async def test_different_source_ids_both_emit(self, isolated_db):
        tid, uid, wid = await _seed(isolated_db)
        r1 = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_WATCHER_FIRED,
            item=_item(source_id="src-1"),
        )
        r2 = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_WATCHER_FIRED,
            item=_item(source_id="src-2"),
        )
        assert r1.delivered is True
        assert r2.delivered is True
        assert r1.brief_id != r2.brief_id


class TestEmitBriefEventRateCap:
    @pytest.mark.asyncio
    async def test_rate_cap_drops_excess_events(self, isolated_db):
        """The MAX_BRIEFS_PER_USER_PER_24H + 1th event in 24h is
        dropped. Pre-seed rows directly to isolate the rate-cap path
        from the auto-snooze counter — see CLAUDE.md note on the
        five-unopened auto-snooze, which trips on consecutive
        unopened deliveries.
        """
        import uuid as _uuid
        tid, uid, wid = await _seed(isolated_db)
        now = datetime.now(UTC)
        # Pre-seed MAX rows opened (so auto-snooze doesn't fire) but
        # all within the dedup/rate window.
        for i in range(MAX_BRIEFS_PER_USER_PER_24H):
            isolated_db.add(DailyBriefRow(
                id=str(_uuid.uuid4()),
                tenant_id=tid, user_id=uid, workspace_id=wid,
                headline=f"seed {i}",
                items=[{
                    "kind": "watcher_firing",
                    "title": f"seed {i}",
                    "summary": "seed",
                    "source_id": f"seed-{i}",
                    "delta": "new",
                    "extra": {},
                }],
                delivery_status={},
                generated_at=now - timedelta(minutes=10 + i),
                opened_at=now - timedelta(minutes=5 + i),
                opened_via="inapp",
            ))
        await isolated_db.commit()

        # MAX+1th — rate-capped because there are already MAX rows
        # in the 24h window.
        capped = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_WATCHER_FIRED,
            item=_item(source_id="src-overflow"),
        )
        assert capped.delivered is False
        assert capped.skipped_reason == "rate_capped"
        assert capped.brief_id is None

        # No new row written.
        rows = (await isolated_db.execute(
            select(DailyBriefRow).where(DailyBriefRow.user_id == uid),
        )).scalars().all()
        assert len(rows) == MAX_BRIEFS_PER_USER_PER_24H

    @pytest.mark.asyncio
    async def test_rate_cap_excludes_rows_outside_24h_window(
        self, isolated_db,
    ):
        """A row from 25h ago does NOT count against the rate cap."""
        import uuid as _uuid
        tid, uid, wid = await _seed(isolated_db)
        now = datetime.now(UTC)
        # MAX rows, but all 25h+ ago — outside the dedup window.
        for i in range(MAX_BRIEFS_PER_USER_PER_24H + 5):
            isolated_db.add(DailyBriefRow(
                id=str(_uuid.uuid4()),
                tenant_id=tid, user_id=uid, workspace_id=wid,
                headline=f"old {i}",
                items=[{
                    "kind": "watcher_firing",
                    "title": f"old {i}",
                    "summary": "stale",
                    "source_id": f"old-{i}",
                    "delta": "new",
                    "extra": {},
                }],
                delivery_status={},
                generated_at=now - timedelta(
                    hours=DEDUP_WINDOW_HOURS + 1 + i,
                ),
                opened_at=now - timedelta(
                    hours=DEDUP_WINDOW_HOURS + 1 + i,
                ),
                opened_via="inapp",
            ))
        await isolated_db.commit()

        # New event today — should emit, the old rows are out of window.
        result = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_WATCHER_FIRED,
            item=_item(source_id="src-fresh"),
        )
        assert result.delivered is True
        assert result.skipped_reason is None


class TestEmitBriefEventPersistence:
    @pytest.mark.asyncio
    async def test_persisted_row_carries_trigger_and_severity(
        self, isolated_db,
    ):
        """The FE branches on extra.trigger_kind and extra.severity —
        verify both make it into the JSONB."""
        tid, uid, wid = await _seed(isolated_db)
        result = await emit_brief_event(
            session=isolated_db,
            tenant_id=tid, user_id=uid, workspace_id=wid,
            trigger_kind=TRIGGER_REVIEWER_BLOCKING,
            severity=9,
            item=_item(source_id="art-1", title="My Memo"),
        )
        assert result.delivered is True

        row = (await isolated_db.execute(
            select(DailyBriefRow).where(
                DailyBriefRow.id == result.brief_id,
            )
        )).scalar_one()
        assert row.items
        first_item = row.items[0]
        assert first_item["extra"]["trigger_kind"] == TRIGGER_REVIEWER_BLOCKING
        assert first_item["extra"]["severity"] == 9
        assert "Reviewer flagged" in row.headline

    @pytest.mark.asyncio
    async def test_default_severities_per_kind(self, isolated_db):
        tid, uid, wid = await _seed(isolated_db)
        # Use a generous floor so each default passes.
        prefs = DailyBriefPreferencesRow(
            tenant_id=tid, user_id=uid, materiality_floor=1,
        )
        isolated_db.add(prefs)
        await isolated_db.commit()

        for kind, expected_min in [
            (TRIGGER_DEADLINE_IMMINENT, 8),
            (TRIGGER_WATCHER_FIRED, 7),
            (TRIGGER_REVIEWER_BLOCKING, 7),
            (TRIGGER_MATTER_UNBLOCKED, 4),
        ]:
            result = await emit_brief_event(
                session=isolated_db,
                tenant_id=tid, user_id=uid, workspace_id=wid,
                trigger_kind=kind,
                # Distinct source_id per kind to avoid dedup.
                item=_item(source_id=f"src:{kind}"),
            )
            assert result.delivered is True, kind
            row = (await isolated_db.execute(
                select(DailyBriefRow).where(
                    DailyBriefRow.id == result.brief_id,
                )
            )).scalar_one()
            assert row.items[0]["extra"]["severity"] == expected_min, kind

    @pytest.mark.asyncio
    async def test_headline_per_trigger_kind(self, isolated_db):
        tid, uid, wid = await _seed(isolated_db)
        prefs = DailyBriefPreferencesRow(
            tenant_id=tid, user_id=uid, materiality_floor=1,
        )
        isolated_db.add(prefs)
        await isolated_db.commit()

        cases = [
            (TRIGGER_DEADLINE_IMMINENT, "Deadline approaching"),
            (TRIGGER_WATCHER_FIRED, "Watcher fired"),
            (TRIGGER_MATTER_UNBLOCKED, "Matter unblocked"),
            (TRIGGER_REVIEWER_BLOCKING, "Reviewer flagged"),
        ]
        for kind, headline_prefix in cases:
            result = await emit_brief_event(
                session=isolated_db,
                tenant_id=tid, user_id=uid, workspace_id=wid,
                trigger_kind=kind,
                item=_item(source_id=f"hdr:{kind}", title="Apex Realty Q4"),
            )
            assert result.delivered is True
            row = (await isolated_db.execute(
                select(DailyBriefRow).where(
                    DailyBriefRow.id == result.brief_id,
                )
            )).scalar_one()
            assert headline_prefix in row.headline, (
                f"{kind}: {row.headline!r}"
            )
            assert "Apex Realty Q4" in row.headline


class TestDailyCronDisabled:
    """The runner's daily 06:00 sweep was retired in Option A. Pin
    that the trigger no longer fires by inspecting the source — a
    refactor that re-introduces the cron must update this test
    explicitly."""

    def test_runner_no_longer_fires_daily_brief_sweep(self):
        from pathlib import Path
        src = Path("cyrenza/scheduler/runner.py").read_text()
        # The OLD trigger pattern must be gone.
        assert "await _run_daily_brief_sweep()" not in src
        # The retirement marker must be present.
        assert "DISABLED 2026-05" in src
        # The function definition itself stays callable for admin
        # manual sweeps — not removed, just no longer scheduled.
        assert "async def _run_daily_brief_sweep" in src
