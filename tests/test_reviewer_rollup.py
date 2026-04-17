"""T12.P6 — reviewer rollup + drift tests (shadow-start).

Covers:
  * rollup_reviewer_outcomes aggregates ArtifactRow fields correctly.
  * Severity counts are split from the review_issues JSONB payload.
  * Failure-class distribution surfaces issue codes.
  * persist_reviewer_rollup is idempotent under re-run.
  * reviewer_drift_check requires ≥8 baseline rows before firing.
  * Drift alerts are suppressed during the 8-week warmup window.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select

from cyrenza import models as _models  # noqa: F401 — register tables
from cyrenza.models import (
    ArtifactReviewRollupRow,
    ArtifactRow,
)
from cyrenza.observability.drift import (
    REVIEWER_DRIFT_SIGMA,
    REVIEWER_DRIFT_WARMUP_WEEKS,
    reviewer_drift_check,
)
from cyrenza.observability.rollups import (
    ReviewerRollupRow,
    persist_reviewer_rollup,
    rollup_reviewer_outcomes,
)


pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def setup_tenant(db_session):
    """Return opaque tenant/conversation ids. SQLite in-memory FK
    enforcement is off by default; this keeps the fixture tiny and
    focused on the actual rollup contract."""

    class _Ctx:
        id = "t-t12p6"

    class _Conv:
        id = "c-t12p6"

    return _Ctx(), _Conv()


def _mk_artifact(
    tenant_id: str, conv_id: str, *,
    idx: int,
    status: str,
    reviewer: str | None,
    issues: list[dict] | None = None,
    created_at: datetime | None = None,
) -> ArtifactRow:
    return ArtifactRow(
        id=f"a-{idx}",
        tenant_id=tenant_id,
        conversation_id=conv_id,
        title=f"Artifact {idx}",
        format="docx",
        storage_path=f"/path/{idx}",
        review_status=status,
        reviewed_by=reviewer,
        review_issues=issues,
        created_at=created_at or datetime.now(timezone.utc),
    )


class TestRollupAggregation:

    async def test_empty_window_returns_no_rows(
        self, db_session, setup_tenant,
    ):
        rows = await rollup_reviewer_outcomes(
            db_session,
            window_start=datetime(2026, 1, 1, tzinfo=timezone.utc),
            window_end=datetime(2026, 1, 8, tzinfo=timezone.utc),
        )
        assert rows == []

    async def test_pass_fail_counts(
        self, db_session, setup_tenant,
    ):
        tenant, conv = setup_tenant
        ts = datetime(2026, 4, 10, tzinfo=timezone.utc)
        for i, (status, reviewer) in enumerate([
            ("passed", "reviewer-opus"),
            ("passed", "reviewer-opus"),
            ("failed", "reviewer-opus"),
            ("not_reviewed", None),
        ]):
            db_session.add(_mk_artifact(
                tenant.id, conv.id, idx=i, status=status,
                reviewer=reviewer, created_at=ts,
            ))
        await db_session.commit()

        rows = await rollup_reviewer_outcomes(
            db_session,
            window_start=ts - timedelta(days=1),
            window_end=ts + timedelta(days=1),
        )
        # 2 buckets — reviewer-opus + "not_reviewed" bucket for
        # the null reviewer case.
        by_reviewer = {r.reviewer_model: r for r in rows}
        assert set(by_reviewer.keys()) == {"reviewer-opus", "not_reviewed"}
        opus = by_reviewer["reviewer-opus"]
        assert opus.passed_count == 2
        assert opus.failed_count == 1
        assert opus.not_reviewed_count == 0
        assert opus.total_reviews == 3
        nr = by_reviewer["not_reviewed"]
        assert nr.not_reviewed_count == 1

    async def test_severity_and_failure_class_distribution(
        self, db_session, setup_tenant,
    ):
        tenant, conv = setup_tenant
        ts = datetime(2026, 4, 10, tzinfo=timezone.utc)
        db_session.add(_mk_artifact(
            tenant.id, conv.id, idx=1, status="failed",
            reviewer="reviewer-opus",
            issues=[
                {"severity": "blocking", "code": "prov_orphan"},
                {"severity": "major", "code": "missing_section"},
                {"severity": "minor", "code": "filler_language"},
                {"severity": "major", "code": "prov_orphan"},
            ],
            created_at=ts,
        ))
        await db_session.commit()

        rows = await rollup_reviewer_outcomes(
            db_session,
            window_start=ts - timedelta(days=1),
            window_end=ts + timedelta(days=1),
        )
        assert len(rows) == 1
        r = rows[0]
        assert r.blocking_issues == 1
        assert r.major_issues == 2
        assert r.minor_issues == 1
        assert r.failure_class_distribution["prov_orphan"] == 2
        assert r.failure_class_distribution["missing_section"] == 1
        assert r.failure_class_distribution["filler_language"] == 1

    async def test_persist_is_idempotent(
        self, db_session, setup_tenant,
    ):
        tenant, conv = setup_tenant
        ts = datetime(2026, 4, 10, tzinfo=timezone.utc)
        db_session.add(_mk_artifact(
            tenant.id, conv.id, idx=1, status="passed",
            reviewer="reviewer-opus", created_at=ts,
        ))
        await db_session.commit()

        window_start = ts - timedelta(days=1)
        window_end = ts + timedelta(days=1)
        rows1 = await rollup_reviewer_outcomes(
            db_session,
            window_start=window_start, window_end=window_end,
        )
        n1 = await persist_reviewer_rollup(db_session, rows1)
        n2 = await persist_reviewer_rollup(db_session, rows1)
        assert n1 == 1
        assert n2 == 1
        persisted = (await db_session.execute(
            select(ArtifactReviewRollupRow).where(
                ArtifactReviewRollupRow.tenant_id == tenant.id,
            ),
        )).scalars().all()
        assert len(persisted) == 1, (
            "Re-persist must upsert, not duplicate — the unique "
            "index on (tenant_id, reviewer_model, window_start) "
            "enforces this."
        )


class TestReviewerDriftWarmup:
    """During the 8-week warmup, any alert shape is marked
    ``suppressed_warmup=True`` so the scheduler knows to log but
    not fire. After the warmup, alerts surface normally."""

    async def test_requires_baseline_window_plus_latest(
        self, db_session, setup_tenant,
    ):
        tenant, _ = setup_tenant
        # Seed only 3 rollups — far short of the 8 required.
        for i in range(3):
            db_session.add(ArtifactReviewRollupRow(
                id=f"r-{i}",
                tenant_id=tenant.id,
                reviewer_model="reviewer-opus",
                window_start=datetime(2026, 1, 1, tzinfo=timezone.utc)
                             + timedelta(weeks=i),
                window_end=datetime(2026, 1, 8, tzinfo=timezone.utc)
                           + timedelta(weeks=i),
                total_reviews=10, passed_count=10, failed_count=0,
                not_reviewed_count=0, blocking_issues=0,
                major_issues=0, minor_issues=0,
                failure_class_distribution={},
            ))
        await db_session.commit()
        alerts = await reviewer_drift_check(
            db_session,
            now=datetime(2026, 2, 1, tzinfo=timezone.utc),
        )
        assert alerts == []

    async def test_alert_suppressed_during_warmup(
        self, db_session, setup_tenant,
    ):
        tenant, _ = setup_tenant
        # Rollups are dated in the future relative to ``now`` so
        # first_rollup_at is near-simultaneous with now — the
        # warmup cutoff (+8w) hasn't passed yet.
        base = datetime(2030, 1, 1, tzinfo=timezone.utc)
        for i in range(8):
            db_session.add(ArtifactReviewRollupRow(
                id=f"r-b-{i}",
                tenant_id=tenant.id,
                reviewer_model="reviewer-opus",
                window_start=base + timedelta(weeks=i),
                window_end=base + timedelta(weeks=i + 1),
                total_reviews=20, passed_count=19, failed_count=1,
                not_reviewed_count=0,
                blocking_issues=0, major_issues=0, minor_issues=0,
                failure_class_distribution={},
            ))
        # Latest rollup with a dramatic pass-rate drop.
        db_session.add(ArtifactReviewRollupRow(
            id="r-latest",
            tenant_id=tenant.id,
            reviewer_model="reviewer-opus",
            window_start=base + timedelta(weeks=8),
            window_end=base + timedelta(weeks=9),
            total_reviews=20, passed_count=10, failed_count=10,
            not_reviewed_count=0,
            blocking_issues=5, major_issues=5, minor_issues=0,
            failure_class_distribution={"prov_orphan": 5},
        ))
        await db_session.commit()

        # now = base + 4 weeks → first_rollup_at = base, warmup
        # cutoff = base + 8w. now < cutoff → inside warmup window.
        alerts = await reviewer_drift_check(
            db_session,
            now=base + timedelta(weeks=4),
        )
        # The drift is real, but the warmup suppresses the alert.
        matching = [
            a for a in alerts if a["reviewer_model"] == "reviewer-opus"
        ]
        assert matching, (
            "Drift check must detect the pass-rate crash, even when "
            "it's going to be suppressed — we need the signal in the "
            "log."
        )
        assert all(
            a["suppressed_warmup"] is True for a in matching
        )

    async def test_alert_fires_after_warmup(
        self, db_session, setup_tenant,
    ):
        tenant, _ = setup_tenant
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for i in range(8):
            db_session.add(ArtifactReviewRollupRow(
                id=f"r-b-{i}",
                tenant_id=tenant.id,
                reviewer_model="reviewer-opus",
                window_start=base + timedelta(weeks=i),
                window_end=base + timedelta(weeks=i + 1),
                total_reviews=20, passed_count=19, failed_count=1,
                not_reviewed_count=0,
                blocking_issues=0, major_issues=0, minor_issues=0,
                failure_class_distribution={},
            ))
        db_session.add(ArtifactReviewRollupRow(
            id="r-latest",
            tenant_id=tenant.id,
            reviewer_model="reviewer-opus",
            window_start=base + timedelta(weeks=8),
            window_end=base + timedelta(weeks=9),
            total_reviews=20, passed_count=10, failed_count=10,
            not_reviewed_count=0,
            blocking_issues=5, major_issues=5, minor_issues=0,
            failure_class_distribution={"prov_orphan": 5},
        ))
        await db_session.commit()
        # Now is ≥8 weeks past the first rollup (base) — warmup
        # has elapsed.
        alerts = await reviewer_drift_check(
            db_session,
            now=base + timedelta(weeks=20),
        )
        matching = [
            a for a in alerts if a["reviewer_model"] == "reviewer-opus"
        ]
        assert matching
        assert all(
            a["suppressed_warmup"] is False for a in matching
        )
        # The pass rate really did tank from ~95% to 50%; sigmas_below
        # should be comfortably above the 2.0 threshold.
        assert matching[0]["sigmas_below"] >= REVIEWER_DRIFT_SIGMA

    async def test_stable_reviewer_no_alert(
        self, db_session, setup_tenant,
    ):
        tenant, _ = setup_tenant
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        # 9 rollups all with the same stable pass rate.
        for i in range(9):
            db_session.add(ArtifactReviewRollupRow(
                id=f"r-s-{i}",
                tenant_id=tenant.id,
                reviewer_model="reviewer-opus",
                window_start=base + timedelta(weeks=i),
                window_end=base + timedelta(weeks=i + 1),
                total_reviews=20, passed_count=18, failed_count=2,
                not_reviewed_count=0,
                blocking_issues=0, major_issues=0, minor_issues=0,
                failure_class_distribution={},
            ))
        await db_session.commit()
        alerts = await reviewer_drift_check(
            db_session,
            now=base + timedelta(weeks=20),
        )
        matching = [
            a for a in alerts if a["reviewer_model"] == "reviewer-opus"
        ]
        # No drift — no alert.
        assert matching == []


async def test_warmup_constants_sensible():
    assert REVIEWER_DRIFT_WARMUP_WEEKS == 8
    assert REVIEWER_DRIFT_SIGMA == 2.0
