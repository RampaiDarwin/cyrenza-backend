"""Phase H Week 9 — initiative-decider drift + per-tenant async cost.

Locks:
  * compute_initiative_drift returns the right counts + ack metrics
  * evaluate_drift_alerts fires for over-surfacing, auto-dismiss spam,
    and per-matter spam
  * GET /v1/admin/async-work/drift returns snapshot + alerts
  * GET /v1/admin/async-work/cost returns estimated cost in window
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from cyrenza.matters import resolve_matter
from cyrenza.models import AgentInitiativeDecisionRow
from cyrenza.workers.drift import (
    compute_initiative_drift,
    evaluate_drift_alerts,
)


# =============================================================================
# compute_initiative_drift
# =============================================================================


@pytest.mark.asyncio
async def test_drift_returns_zeros_for_empty_window(db_session) -> None:
    snap = await compute_initiative_drift(
        tenant_id="t1", db=db_session, window_hours=168,
    )
    assert snap.tenant_id == "t1"
    assert snap.total_decisions == 0
    assert snap.surface_rate() == 0.0
    assert snap.ack_rate() == 0.0
    assert snap.matters_touched == 0


@pytest.mark.asyncio
async def test_drift_counts_decisions_by_action(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    # Seed 3 surfaced + 5 silent + 2 queued_for_brief = 10 total
    for i in range(3):
        db_session.add(AgentInitiativeDecisionRow(
            id=f"s-{i}", tenant_id="t1", matter_id=matter.id,
            trigger_kind="vault_upload", trigger_payload={},
            work_done_summary="x", decision="surfaced_now",
            decision_reason="r", surfaced_via="in_app",
        ))
    for i in range(5):
        db_session.add(AgentInitiativeDecisionRow(
            id=f"si-{i}", tenant_id="t1", matter_id=matter.id,
            trigger_kind="vault_upload", trigger_payload={},
            work_done_summary="x", decision="silent_update",
            decision_reason="r",
        ))
    for i in range(2):
        db_session.add(AgentInitiativeDecisionRow(
            id=f"q-{i}", tenant_id="t1", matter_id=matter.id,
            trigger_kind="vault_upload", trigger_payload={},
            work_done_summary="x", decision="queued_for_brief",
            decision_reason="r",
        ))
    await db_session.commit()

    snap = await compute_initiative_drift(
        tenant_id="t1", db=db_session, window_hours=168,
    )
    assert snap.total_decisions == 10
    assert snap.decisions_by_action["surfaced_now"] == 3
    assert snap.decisions_by_action["silent_update"] == 5
    assert snap.decisions_by_action["queued_for_brief"] == 2
    assert snap.surfaced_count == 3
    assert snap.surface_rate() == 0.3
    assert snap.matters_touched == 1
    assert snap.matters_with_surface == 1
    assert snap.max_surfaces_per_matter == 3


@pytest.mark.asyncio
async def test_drift_counts_ack_metrics(db_session) -> None:
    """Of the surfaced rows, ack-rate + auto-dismiss-rate should
    track real ack timestamps. A row acked within 60s of creation is
    an auto-dismiss flick (the user reflexively cleared it)."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    now = datetime.now(timezone.utc)

    # 4 surfaced — 2 auto-dismiss (acked < 60s after creation),
    # 1 read-and-acked (acked 5 min after creation), 1 unacked.
    for i, ack_offset in enumerate([5, 30, 300, None]):
        row = AgentInitiativeDecisionRow(
            id=f"s-{i}", tenant_id="t1", matter_id=matter.id,
            trigger_kind="vault_upload", trigger_payload={},
            work_done_summary="x", decision="surfaced_now",
            decision_reason="r", surfaced_via="in_app",
        )
        db_session.add(row)
        await db_session.flush()
        # Backdate created_at by 1h so the test isn't sensitive to wall
        # clock; ack_offset (when not None) is seconds AFTER created_at.
        row.created_at = now - timedelta(hours=1)
        if ack_offset is not None:
            row.acked_at = row.created_at + timedelta(seconds=ack_offset)
            row.acked_by = "u1"
    await db_session.commit()

    snap = await compute_initiative_drift(
        tenant_id="t1", db=db_session, window_hours=168,
    )
    assert snap.surfaced_count == 4
    assert snap.surfaces_acked_count == 3
    assert snap.surfaces_acked_within_60s == 2  # 5s and 30s
    assert snap.ack_rate() == 0.75
    assert snap.auto_dismiss_rate() == pytest.approx(2 / 3, abs=1e-3)


@pytest.mark.asyncio
async def test_drift_isolates_tenants(db_session) -> None:
    matter_a = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    matter_b = await resolve_matter(
        tenant_id="t2", entity_type="matter",
        entity_id="polaris", db=db_session,
    )
    db_session.add(AgentInitiativeDecisionRow(
        id="d1", tenant_id="t1", matter_id=matter_a.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="x", decision="surfaced_now",
        decision_reason="r", surfaced_via="in_app",
    ))
    db_session.add(AgentInitiativeDecisionRow(
        id="d2", tenant_id="t2", matter_id=matter_b.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="x", decision="surfaced_now",
        decision_reason="r", surfaced_via="in_app",
    ))
    await db_session.commit()

    snap_a = await compute_initiative_drift(
        tenant_id="t1", db=db_session, window_hours=168,
    )
    snap_b = await compute_initiative_drift(
        tenant_id="t2", db=db_session, window_hours=168,
    )
    assert snap_a.total_decisions == 1
    assert snap_b.total_decisions == 1


# =============================================================================
# evaluate_drift_alerts
# =============================================================================


def _snap(**kwargs) -> object:
    from cyrenza.workers.drift import InitiativeDriftSnapshot
    base = {
        "tenant_id": "t1",
        "window_hours": 168,
        "total_decisions": 100,
        "decisions_by_action": {},
        "surfaced_count": 10,
        "surfaces_acked_count": 5,
        "surfaces_acked_within_60s": 1,
        "median_ack_seconds": 120,
        "matters_touched": 5,
        "matters_with_surface": 5,
        "max_surfaces_per_matter": 2,
    }
    base.update(kwargs)
    return InitiativeDriftSnapshot(**base)


def test_alerts_empty_when_no_drift() -> None:
    alerts = evaluate_drift_alerts(_snap())
    assert alerts == []


def test_alerts_fires_on_over_surfacing() -> None:
    # 50 surfaced of 100 total → surface_rate 0.5 > 0.30 ceiling
    alerts = evaluate_drift_alerts(_snap(surfaced_count=50))
    kinds = {a["kind"] for a in alerts}
    assert "initiative_decider_over_surfacing" in kinds


def test_alerts_fires_on_auto_dismiss_spam() -> None:
    # 8 of 10 acked surfaces auto-dismissed → 0.8 > 0.50 ceiling
    alerts = evaluate_drift_alerts(_snap(
        surfaces_acked_count=10,
        surfaces_acked_within_60s=8,
    ))
    kinds = {a["kind"] for a in alerts}
    assert "initiative_decider_auto_dismiss_spam" in kinds


def test_alerts_skips_auto_dismiss_below_minimum_volume() -> None:
    """Auto-dismiss alert needs ≥ 5 acked surfaces — too few signal a
    sample-size problem, not a drift problem."""
    alerts = evaluate_drift_alerts(_snap(
        surfaces_acked_count=2,
        surfaces_acked_within_60s=2,
    ))
    kinds = {a["kind"] for a in alerts}
    assert "initiative_decider_auto_dismiss_spam" not in kinds


def test_alerts_fires_on_per_matter_spam() -> None:
    alerts = evaluate_drift_alerts(_snap(max_surfaces_per_matter=15))
    kinds = {a["kind"] for a in alerts}
    assert "initiative_decider_per_matter_spam" in kinds


def test_alerts_returns_empty_for_zero_decisions() -> None:
    alerts = evaluate_drift_alerts(_snap(total_decisions=0, surfaced_count=0))
    assert alerts == []


# =============================================================================
# Admin endpoints — drift + cost
# =============================================================================


@pytest.mark.asyncio
async def test_drift_endpoint_returns_snapshot_and_alerts(test_client) -> None:
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora", db=session,
        )
        # Seed 50 surfaced of 100 total to trip over-surfacing alert.
        for i in range(50):
            session.add(AgentInitiativeDecisionRow(
                id=f"s-{i}", tenant_id="test-tenant-456",
                matter_id=matter.id, trigger_kind="vault_upload",
                trigger_payload={}, work_done_summary="x",
                decision="surfaced_now", decision_reason="r",
                surfaced_via="in_app",
            ))
        for i in range(50):
            session.add(AgentInitiativeDecisionRow(
                id=f"si-{i}", tenant_id="test-tenant-456",
                matter_id=matter.id, trigger_kind="vault_upload",
                trigger_payload={}, work_done_summary="x",
                decision="silent_update", decision_reason="r",
            ))
        await session.commit()

    response = await test_client.get(
        "/v1/admin/async-work/drift", headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["snapshot"]["total_decisions"] == 100
    assert body["snapshot"]["surfaced_count"] == 50
    assert body["snapshot"]["surface_rate"] == 0.5
    # Over-surfacing AND per-matter spam should both fire.
    kinds = {a["kind"] for a in body["alerts"]}
    assert "initiative_decider_over_surfacing" in kinds
    assert "initiative_decider_per_matter_spam" in kinds


@pytest.mark.asyncio
async def test_cost_endpoint_returns_estimated_cost(test_client) -> None:
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora", db=session,
        )
        for i in range(10):
            session.add(AgentInitiativeDecisionRow(
                id=f"d-{i}", tenant_id="test-tenant-456",
                matter_id=matter.id, trigger_kind="vault_upload",
                trigger_payload={}, work_done_summary="x",
                decision="silent_update", decision_reason="r",
            ))
        await session.commit()

    response = await test_client.get(
        "/v1/admin/async-work/cost", headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["cycles"] == 10
    assert body["estimated_cost_usd"] == 0.08  # 10 * 0.008
    assert body["decisions_by_action"]["silent_update"] == 10


@pytest.mark.asyncio
async def test_drift_endpoint_requires_admin_role(test_client) -> None:
    from tests.conftest import auth_headers

    response = await test_client.get(
        "/v1/admin/async-work/drift",
        headers=auth_headers(role="user"),
    )
    # Non-admin gets 403.
    assert response.status_code in (401, 403)
