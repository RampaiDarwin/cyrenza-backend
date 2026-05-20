"""Phase G6 — per-workflow learning aggregator + endpoint tests.

Two layers:

1. **Pure aggregator** — exercise
   ``cyrenza.workflows.learning_aggregator.compute_workflow_learning_report``
   against synthetic ``WorkflowRunRow`` + ``WorkflowOutputEditRow``
   fixtures so we can validate the bucketing, edit-rate math, and
   trend classification logic without hitting the LLM or any external
   dependency.

2. **Endpoint integration** — drive
   ``GET /v1/admin/workflows/{workflow_id}/learning`` via the test
   client. Verifies admin auth gate, 404 on unknown workflow, tenant
   isolation on user-saved workflows, and the response shape.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from cyrenza.workflows.learning_aggregator import (
    ClusterSummary,
    WeeklyTrendCell,
    _bucket_week_start,
    _classify_trend,
    compute_workflow_learning_report,
)
from tests.conftest import auth_headers


# ---------------------------------------------------------------------------
# Pure aggregator helper tests
# ---------------------------------------------------------------------------


class TestWeekStartBucketing:
    def test_buckets_to_monday_midnight_utc(self):
        # Wed 2026-04-15T14:30 UTC → Mon 2026-04-13T00:00 UTC
        when = datetime(2026, 4, 15, 14, 30, tzinfo=timezone.utc)
        out = _bucket_week_start(when)
        assert out.year == 2026 and out.month == 4 and out.day == 13
        assert out.hour == 0 and out.minute == 0

    def test_naive_datetime_treated_as_utc(self):
        when = datetime(2026, 4, 15, 14, 30)  # no tzinfo
        out = _bucket_week_start(when)
        assert out.tzinfo is timezone.utc


class TestTrendClassification:
    def test_insufficient_data_with_short_history(self):
        weekly = [
            WeeklyTrendCell(week_start=datetime.now(timezone.utc), runs=10, edits=2),
            WeeklyTrendCell(week_start=datetime.now(timezone.utc), runs=10, edits=3),
        ]
        assert _classify_trend(weekly) == "insufficient_data"

    def test_insufficient_data_with_low_volume(self):
        # 8 weeks but only 3 runs total in each half
        weekly = [
            WeeklyTrendCell(
                week_start=datetime.now(timezone.utc) - timedelta(days=i * 7),
                runs=0, edits=0,
            )
            for i in range(8)
        ]
        # Make first week of each half have a single run so total is 1, not 0
        weekly[0].runs = 1
        weekly[4].runs = 1
        assert _classify_trend(weekly) == "insufficient_data"

    def test_declining_trend_with_falling_edit_rate(self):
        weekly: list[WeeklyTrendCell] = []
        # Prior 4 weeks: edit rate ~ 50%
        for i in range(4):
            weekly.append(WeeklyTrendCell(
                week_start=datetime.now(timezone.utc) - timedelta(days=(7 - i) * 7),
                runs=10, edits=5,
            ))
        # Recent 4 weeks: edit rate ~ 20%
        for i in range(4):
            weekly.append(WeeklyTrendCell(
                week_start=datetime.now(timezone.utc) - timedelta(days=(3 - i) * 7),
                runs=10, edits=2,
            ))
        assert _classify_trend(weekly) == "declining"

    def test_improving_trend_with_rising_edit_rate(self):
        # Bad signal — workflow is producing more edits over time
        weekly: list[WeeklyTrendCell] = []
        for i in range(4):
            weekly.append(WeeklyTrendCell(
                week_start=datetime.now(timezone.utc) - timedelta(days=(7 - i) * 7),
                runs=10, edits=2,
            ))
        for i in range(4):
            weekly.append(WeeklyTrendCell(
                week_start=datetime.now(timezone.utc) - timedelta(days=(3 - i) * 7),
                runs=10, edits=5,
            ))
        assert _classify_trend(weekly) == "improving"

    def test_stable_trend_within_two_points(self):
        weekly: list[WeeklyTrendCell] = []
        for i in range(8):
            weekly.append(WeeklyTrendCell(
                week_start=datetime.now(timezone.utc) - timedelta(days=(7 - i) * 7),
                runs=10, edits=3,
            ))
        assert _classify_trend(weekly) == "stable"


# ---------------------------------------------------------------------------
# Aggregator end-to-end with seeded data
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestAggregatorEndToEnd:
    async def _seed_workflow_with_runs_and_edits(
        self, session, *,
        tenant_id: str = "test-tenant-456",
        workflow_id: str = "test-workflow-1",
        run_count: int = 10,
        edit_count: int = 3,
        edit_diff: dict | None = None,
    ) -> None:
        """Create a workflow + N runs + M edits, all in the test tenant."""
        from cyrenza.models import (
            WorkflowOutputEditRow,
            WorkflowRevisionRow,
            WorkflowRow,
            WorkflowRunRow,
        )

        existing = await session.get(WorkflowRow, workflow_id)
        if existing is None:
            session.add(WorkflowRow(
                id=workflow_id,
                tenant_id=tenant_id,
                workspace_id="test-ws-001",
                created_by="test-user-123",
                name="Test Learning Workflow",
                description="x" * 50,
                status="active",
                is_catalog_entry=False,
            ))
            await session.flush()
            rev = WorkflowRevisionRow(
                id=f"rev-{workflow_id}",
                workflow_id=workflow_id,
                revision_number=1,
                created_by="test-user-123",
                spec={
                    "intent": "test", "agent_id": "test-analyst",
                    "house_rules": "",
                },
            )
            session.add(rev)
            await session.flush()
            existing = await session.get(WorkflowRow, workflow_id)
            existing.current_revision_id = rev.id

        # Seed N runs spread evenly across the last 7 days.
        now = datetime.now(timezone.utc)
        for i in range(run_count):
            session.add(WorkflowRunRow(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                workflow_id=workflow_id,
                revision_id=existing.current_revision_id,
                triggered_by="test-user-123",
                trigger_type="manual",
                status="completed",
                started_at=now - timedelta(hours=i * 2),
                completed_at=now - timedelta(hours=i * 2) + timedelta(minutes=3),
                duration_ms=180_000,
                input_params={},
                total_tokens=500,
                cost_usd=0.05,
            ))

        # Seed M edits — substantial-additions diff to land in the
        # "additions" cluster.
        diff = edit_diff or {
            "chars_added": 600,
            "chars_removed": 30,
            "net_change": 570,
        }
        for i in range(edit_count):
            session.add(WorkflowOutputEditRow(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                workflow_id=workflow_id,
                run_id=str(uuid.uuid4()),  # FK to workflow_runs.id
                message_id=str(uuid.uuid4()),
                edited_by="test-user-123",
                original_length=1_000,
                edited_length=1_570,
                diff_summary=diff,
                created_at=now - timedelta(hours=i * 4),
            ))

        await session.commit()

    async def test_empty_history_returns_zero_counts(self, db_session):
        report = await compute_workflow_learning_report(
            session=db_session,
            workflow_id="nonexistent-workflow",
            tenant_id="test-tenant-456",
            window_days=30,
        )
        assert report.total_runs == 0
        assert report.total_edits == 0
        assert report.edit_rate == 0.0
        assert report.clusters == []
        assert report.trend_direction == "insufficient_data"

    async def test_aggregator_counts_runs_and_edits(self, db_session):
        await self._seed_workflow_with_runs_and_edits(
            db_session, run_count=10, edit_count=3,
        )
        report = await compute_workflow_learning_report(
            session=db_session,
            workflow_id="test-workflow-1",
            tenant_id="test-tenant-456",
            window_days=30,
        )
        assert report.total_runs == 10
        assert report.total_edits == 3
        assert report.edit_rate == 0.3

    async def test_aggregator_clusters_by_edit_type(self, db_session):
        # Three edits classified as "additions" (the seeder default)
        await self._seed_workflow_with_runs_and_edits(
            db_session, run_count=10, edit_count=6,
        )
        report = await compute_workflow_learning_report(
            session=db_session,
            workflow_id="test-workflow-1",
            tenant_id="test-tenant-456",
            window_days=30,
            min_cluster=5,
        )
        assert any(c.edit_type == "additions" for c in report.clusters)
        additions = next(c for c in report.clusters if c.edit_type == "additions")
        assert additions.count == 6
        assert additions.eligible_for_override_review is True  # >= 5

    async def test_aggregator_excludes_minor_edits_from_clusters(
        self, db_session,
    ):
        await self._seed_workflow_with_runs_and_edits(
            db_session,
            run_count=5, edit_count=3,
            edit_diff={
                "chars_added": 10, "chars_removed": 5, "net_change": 5,
            },  # minor classification
        )
        report = await compute_workflow_learning_report(
            session=db_session,
            workflow_id="test-workflow-1",
            tenant_id="test-tenant-456",
            window_days=30,
        )
        # Total edits still counted toward edit rate, but no clusters
        # surfaced.
        assert report.total_edits == 3
        assert report.clusters == []

    async def test_aggregator_tenant_isolation(self, db_session):
        """An edit logged against tenant A must not appear in tenant B's
        report for the same workflow_id."""
        await self._seed_workflow_with_runs_and_edits(
            db_session, run_count=5, edit_count=3,
            tenant_id="test-tenant-456",
        )
        # Different tenant calls in
        report = await compute_workflow_learning_report(
            session=db_session,
            workflow_id="test-workflow-1",
            tenant_id="other-tenant",
            window_days=30,
        )
        assert report.total_runs == 0
        assert report.total_edits == 0


# ---------------------------------------------------------------------------
# Endpoint integration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestEndpointBehaviour:
    async def _seed_workflow(self, test_client, *, is_catalog: bool = False):
        from cyrenza import db as _db_module
        from cyrenza.models import WorkflowRevisionRow, WorkflowRow

        wid = "endpoint-test-wf"
        async for session in _db_module.get_session():
            existing = await session.get(WorkflowRow, wid)
            if existing is None:
                session.add(WorkflowRow(
                    id=wid,
                    tenant_id="test-tenant-456" if not is_catalog else "platform-catalog",
                    workspace_id="test-ws-001",
                    created_by="test-user-123",
                    name="Endpoint Test WF",
                    description="x" * 50,
                    status="active",
                    is_catalog_entry=is_catalog,
                    catalog_vertical="legal" if is_catalog else None,
                    catalog_practice_area="m_and_a" if is_catalog else None,
                    catalog_deliverable_type="memo" if is_catalog else None,
                ))
                await session.flush()
                rev = WorkflowRevisionRow(
                    id=f"rev-{wid}",
                    workflow_id=wid,
                    revision_number=1,
                    created_by="test-user-123",
                    spec={"intent": "x", "agent_id": "test-analyst"},
                )
                session.add(rev)
                await session.flush()
                existing = await session.get(WorkflowRow, wid)
                existing.current_revision_id = rev.id
                await session.commit()
            break
        return wid

    async def test_returns_report_for_user_workflow(self, test_client):
        wid = await self._seed_workflow(test_client)
        r = await test_client.get(
            f"/v1/admin/workflows/{wid}/learning",
            headers=auth_headers(role="admin"),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["workflow_id"] == wid
        assert body["workflow_name"] == "Endpoint Test WF"
        assert body["is_catalog_entry"] is False
        assert body["tenant_id"] == "test-tenant-456"
        assert body["window_days"] == 30
        assert "weekly_trend" in body
        assert "clusters" in body
        assert "trend_direction" in body

    async def test_404_on_unknown_workflow(self, test_client):
        r = await test_client.get(
            "/v1/admin/workflows/never-exists/learning",
            headers=auth_headers(role="admin"),
        )
        assert r.status_code == 404

    async def test_403_when_caller_not_admin(self, test_client):
        wid = await self._seed_workflow(test_client)
        r = await test_client.get(
            f"/v1/admin/workflows/{wid}/learning",
            headers=auth_headers(role="user"),
        )
        assert r.status_code == 403

    async def test_window_days_bounds_enforced(self, test_client):
        wid = await self._seed_workflow(test_client)
        # Too small
        r1 = await test_client.get(
            f"/v1/admin/workflows/{wid}/learning?window_days=3",
            headers=auth_headers(role="admin"),
        )
        assert r1.status_code == 422
        # Too large
        r2 = await test_client.get(
            f"/v1/admin/workflows/{wid}/learning?window_days=400",
            headers=auth_headers(role="admin"),
        )
        assert r2.status_code == 422

    async def test_user_saved_workflow_in_other_tenant_returns_404(
        self, test_client,
    ):
        """Non-catalog workflows in a different tenant must 404 (not
        leak existence). We verify by creating a user-saved workflow
        under a different tenant_id and asserting our admin caller
        can't see it."""
        from cyrenza import db as _db_module
        from cyrenza.models import WorkflowRow

        wid_other = "other-tenant-workflow"
        async for session in _db_module.get_session():
            existing = await session.get(WorkflowRow, wid_other)
            if existing is None:
                session.add(WorkflowRow(
                    id=wid_other,
                    tenant_id="some-other-tenant",
                    workspace_id="other-ws",
                    created_by="other-user",
                    name="Other tenant's workflow",
                    status="active",
                    is_catalog_entry=False,
                ))
                await session.commit()
            break

        r = await test_client.get(
            f"/v1/admin/workflows/{wid_other}/learning",
            headers=auth_headers(role="admin"),
        )
        # Either 404 (workflow visible in test DB but tenant mismatch) or
        # 404 (RLS hides it on Postgres). Either way, must not 200.
        assert r.status_code == 404
