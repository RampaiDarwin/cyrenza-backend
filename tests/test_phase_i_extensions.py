"""Phase I — five extensions on Phase H matter primitives.

Locks the contract for:

  A. Engagement KPIs — `compute_matter_kpis` aggregates audit log
     correctly; daily-snapshot persistence is idempotent.
  B. Matter sharing — token hashing, permission gating, expiry, revoke,
     view-counter audit, redaction layer.
  C. Predictive surfacing — `get_tenant_thresholds` returns defaults
     when no row; `recompute_tenant_thresholds` writes observed +
     proposed values; insufficient signal keeps NULL ceilings.
  D. Co-owners — sidecar add/remove, `active_owner_agents_for_matter`
     returns primary + co_owners (excludes observers); trigger enqueue
     produces one queue item per active owner.
  E. Cross-matter intelligence — decision_recurrence, deadline_clustering,
     blocker_recurrence patterns surface above the recurrence threshold
     and stay quiet below it.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import select

from cyrenza.learning.surfacing_thresholds import (
    DEFAULT_SURFACE_RATE_CEILING,
    get_tenant_thresholds,
    recompute_tenant_thresholds,
)
from cyrenza.matters import (
    active_owner_agents_for_matter,
    add_matter_owner,
    analyse_workspace,
    compute_matter_kpis,
    list_matter_owners,
    persist_daily_snapshot,
    persist_findings_as_memories,
    remove_matter_owner,
    resolve_matter,
)
from cyrenza.matters.sharing import (
    _hash_token,
    create_share,
    render_external_matter_view,
    resolve_share_by_token,
    revoke_share,
)
from cyrenza.matters.workplan import (
    WorkplanUpdate,
    load_or_create_workplan,
    update_workplan,
)
from cyrenza.models import (
    AgentInitiativeDecisionRow,
    AsyncWorkQueueRow,
    MatterKpiSnapshotRow,
    MatterShareRow,
    MemoryRow,
    TenantRow,
    UserRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)


async def _seed(db_session, tenant_id: str = "t1") -> None:
    db_session.add(TenantRow(
        id=tenant_id, name="t", slug=tenant_id,
        plan="enterprise",
        enabled_industries=["legal", "finance"],
    ))
    db_session.add(UserRow(
        id="u1", tenant_id=tenant_id,
        email="u@cyrenza.com", username="u",
        password_hash="x", role="admin", status="active",
        email_verified=True,
    ))
    db_session.add(WorkspaceRow(
        id="ws-1", tenant_id=tenant_id, name="ws", slug="ws",
        owner_id="u1", is_personal=True,
    ))


# =============================================================================
# A — Engagement KPIs
# =============================================================================


@pytest.mark.asyncio
async def test_kpis_zero_for_quiet_matter(db_session) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    await db_session.commit()
    kpis = await compute_matter_kpis(
        matter=matter, db=db_session,
        period_start=datetime.now(timezone.utc) - timedelta(days=7),
    )
    assert kpis.cycles_run == 0
    assert kpis.surfaces_count == 0
    assert kpis.surface_precision is None
    assert kpis.followon_delivery_rate is None
    assert kpis.cost_total_usd == 0.0


@pytest.mark.asyncio
async def test_kpis_count_cycles_and_surfaces(db_session) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    now = datetime.now(timezone.utc)
    # 4 silent updates + 3 surfaces (2 acked, 1 dismissed under 60s).
    for i in range(4):
        db_session.add(AgentInitiativeDecisionRow(
            id=f"sil-{i}", tenant_id="t1", matter_id=matter.id,
            trigger_kind="vault_upload", trigger_payload={},
            work_done_summary="x", decision="silent_update",
            decision_reason="r",
        ))
    surf_rows = []
    for i in range(3):
        row = AgentInitiativeDecisionRow(
            id=f"surf-{i}", tenant_id="t1", matter_id=matter.id,
            trigger_kind="vault_upload", trigger_payload={},
            work_done_summary="x", decision="surfaced_now",
            decision_reason="r", surfaced_via="in_app",
        )
        db_session.add(row)
        surf_rows.append(row)
    await db_session.flush()
    # surf-0: read-acked (5 min after creation)
    surf_rows[0].created_at = now - timedelta(hours=1)
    surf_rows[0].acked_at = surf_rows[0].created_at + timedelta(seconds=300)
    surf_rows[0].acked_by = "u1"
    # surf-1: dismissed (10s after creation)
    surf_rows[1].created_at = now - timedelta(hours=1)
    surf_rows[1].acked_at = surf_rows[1].created_at + timedelta(seconds=10)
    surf_rows[1].acked_by = "u1"
    # surf-2: unacked
    surf_rows[2].created_at = now - timedelta(hours=1)
    await db_session.commit()

    kpis = await compute_matter_kpis(
        matter=matter, db=db_session,
        period_start=now - timedelta(days=7),
    )
    assert kpis.cycles_run == 7
    assert kpis.surfaces_count == 3
    assert kpis.surfaces_acked_count == 2
    assert kpis.surfaces_dismissed_under_60s == 1
    # 2 acked, 1 dismissed under 60s → precision = (2-1)/2 = 0.5
    assert kpis.surface_precision == 0.5


@pytest.mark.asyncio
async def test_persist_daily_snapshot_is_idempotent(db_session) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    db_session.add(AgentInitiativeDecisionRow(
        id="d1", tenant_id="t1", matter_id=matter.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="x", decision="silent_update",
        decision_reason="r",
    ))
    await db_session.commit()
    yesterday = datetime.now(timezone.utc) - timedelta(days=1)
    snap1 = await persist_daily_snapshot(
        matter=matter, db=db_session, day=yesterday,
    )
    snap2 = await persist_daily_snapshot(
        matter=matter, db=db_session, day=yesterday,
    )
    # Same row, not a duplicate.
    assert snap1.id == snap2.id


# =============================================================================
# B — Customer-facing matter sharing
# =============================================================================


@pytest.mark.asyncio
async def test_create_share_returns_raw_token_only_once(db_session) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    expires = datetime.now(timezone.utc) + timedelta(days=7)
    share = await create_share(
        matter=matter,
        audience_label="client",
        expires_at=expires,
        created_by_user_id="u1",
        db=db_session,
        invited_label="ACME General Counsel",
    )
    await db_session.commit()
    # Raw token returned in CreatedShare.
    assert share.raw_token
    assert len(share.raw_token) >= 32
    # Database row only has the hash, never the raw token.
    row = (await db_session.execute(
        select(MatterShareRow).where(MatterShareRow.id == share.share_id)
    )).scalar_one()
    assert row.token_hash == _hash_token(share.raw_token)
    assert share.raw_token not in row.token_hash


@pytest.mark.asyncio
async def test_resolve_share_returns_none_for_expired_share(
    db_session,
) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    # Create a share, then backdate its expires_at.
    share = await create_share(
        matter=matter,
        audience_label="client",
        expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        created_by_user_id="u1",
        db=db_session,
    )
    await db_session.flush()
    # Backdate.
    row = (await db_session.execute(
        select(MatterShareRow).where(MatterShareRow.id == share.share_id)
    )).scalar_one()
    row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    await db_session.commit()

    assert await resolve_share_by_token(
        raw_token=share.raw_token, db=db_session,
    ) is None


@pytest.mark.asyncio
async def test_revoke_share_makes_token_unresolvable(db_session) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    share = await create_share(
        matter=matter,
        audience_label="client",
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        created_by_user_id="u1",
        db=db_session,
    )
    await db_session.commit()
    revoked = await revoke_share(
        share_id=share.share_id,
        tenant_id="t1",
        revoked_by_user_id="u1",
        db=db_session,
    )
    await db_session.commit()
    assert revoked is True
    assert await resolve_share_by_token(
        raw_token=share.raw_token, db=db_session,
    ) is None


@pytest.mark.asyncio
async def test_render_external_view_redacts_unauthorised_fields(
    db_session,
) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    workplan = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=matter.id, expected_revision=workplan.revision,
        update_payload=WorkplanUpdate(
            summary="Litigation against ACME",
            decisions=[{
                "decision_id": "d1",
                "decision": "Settle by Q3 if offer >= $4M.",
                "rationale": "internal note", "made_at": "2026-05-10",
            }],
        ),
        db=db_session,
    )
    # Default permissions only include workplan_summary + artifacts.
    share = await create_share(
        matter=matter,
        audience_label="client",
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        created_by_user_id="u1",
        db=db_session,
    )
    await db_session.commit()
    row = (await db_session.execute(
        select(MatterShareRow).where(MatterShareRow.id == share.share_id)
    )).scalar_one()

    payload = await render_external_matter_view(share=row, db=db_session)
    assert payload["matter"]["name"] == matter.name
    # Decisions are NOT in default permissions — must be redacted.
    assert "decisions" not in payload.get("workplan", {})
    # Summary IS in default permissions.
    assert (
        payload.get("workplan", {}).get("summary") == "Litigation against ACME"
    )


# =============================================================================
# C — Predictive surfacing (learned thresholds)
# =============================================================================


@pytest.mark.asyncio
async def test_get_tenant_thresholds_returns_defaults_when_no_row(
    db_session,
) -> None:
    await _seed(db_session)
    await db_session.commit()
    thresholds = await get_tenant_thresholds(
        tenant_id="t1", db=db_session,
    )
    assert thresholds.surface_rate_ceiling == DEFAULT_SURFACE_RATE_CEILING
    assert thresholds.source == "default"


@pytest.mark.asyncio
async def test_recompute_with_insufficient_signal_keeps_defaults(
    db_session,
) -> None:
    """A tenant with < 20 acked surfaces in the window has insufficient
    signal — the recompute writes observed values but leaves the
    ceiling columns NULL (defaults still apply)."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    # Only 5 acked surfaces — below the 20-signal floor.
    for i in range(5):
        db_session.add(AgentInitiativeDecisionRow(
            id=f"s-{i}", tenant_id="t1", matter_id=matter.id,
            trigger_kind="vault_upload", trigger_payload={},
            work_done_summary="x", decision="surfaced_now",
            decision_reason="r", surfaced_via="in_app",
            acked_at=datetime.now(timezone.utc),
            acked_by="u1",
        ))
    await db_session.commit()

    thresholds = await recompute_tenant_thresholds(
        tenant_id="t1", db=db_session,
    )
    await db_session.commit()
    # Defaults still apply (ceilings are NULL in the row).
    assert thresholds.surface_rate_ceiling == DEFAULT_SURFACE_RATE_CEILING


@pytest.mark.asyncio
async def test_recompute_with_signal_writes_proposed_ceilings(
    db_session,
) -> None:
    """Sufficient ack signal → ceilings derived from observed rates,
    clipped to safe range."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    now = datetime.now(timezone.utc)
    # 100 silent + 25 surfaced (all acked, none under 60s).
    for i in range(100):
        db_session.add(AgentInitiativeDecisionRow(
            id=f"sil-{i}", tenant_id="t1", matter_id=matter.id,
            trigger_kind="vault_upload", trigger_payload={},
            work_done_summary="x", decision="silent_update",
            decision_reason="r",
        ))
    surf_rows = []
    for i in range(25):
        r = AgentInitiativeDecisionRow(
            id=f"sf-{i}", tenant_id="t1", matter_id=matter.id,
            trigger_kind="vault_upload", trigger_payload={},
            work_done_summary="x", decision="surfaced_now",
            decision_reason="r", surfaced_via="in_app",
        )
        db_session.add(r)
        surf_rows.append(r)
    await db_session.flush()
    for r in surf_rows:
        r.created_at = now - timedelta(hours=2)
        r.acked_at = r.created_at + timedelta(minutes=5)
        r.acked_by = "u1"
    await db_session.commit()

    thresholds = await recompute_tenant_thresholds(
        tenant_id="t1", db=db_session,
    )
    await db_session.commit()
    # 25/125 = 0.20 surface rate, × 1.5 = 0.30 ceiling (within safe range).
    assert thresholds.surface_rate_ceiling == pytest.approx(0.30, abs=0.01)
    assert thresholds.source == "learned"


# =============================================================================
# D — Co-owners
# =============================================================================


@pytest.mark.asyncio
async def test_active_owner_agents_falls_back_to_primary(db_session) -> None:
    """A matter with no sidecar rows but an assigned_agent_id returns
    the primary as the only active owner — Phase H.5 contract preserved."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
        assigned_agent_id="legal_litigation",
    )
    await db_session.commit()
    owners = await active_owner_agents_for_matter(
        matter_id=matter.id, db=db_session,
    )
    assert owners == ["legal_litigation"]


@pytest.mark.asyncio
async def test_add_co_owner_makes_it_active(db_session) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
        assigned_agent_id="legal_litigation",
    )
    await add_matter_owner(
        matter=matter, agent_id="legal_litigation", role="primary",
        db=db_session,
    )
    await add_matter_owner(
        matter=matter, agent_id="legal_corporate", role="co_owner",
        db=db_session,
    )
    await db_session.commit()

    owners = await active_owner_agents_for_matter(
        matter_id=matter.id, db=db_session,
    )
    assert set(owners) == {"legal_litigation", "legal_corporate"}


@pytest.mark.asyncio
async def test_observers_excluded_from_active_owners(db_session) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
        assigned_agent_id="legal_litigation",
    )
    await add_matter_owner(
        matter=matter, agent_id="legal_litigation", role="primary",
        db=db_session,
    )
    await add_matter_owner(
        matter=matter, agent_id="legal_compliance", role="observer",
        db=db_session,
    )
    await db_session.commit()
    owners = await active_owner_agents_for_matter(
        matter_id=matter.id, db=db_session,
    )
    assert owners == ["legal_litigation"]


@pytest.mark.asyncio
async def test_remove_primary_owner_is_refused(db_session) -> None:
    """Primary is rotated via PATCH /v1/matters/{id} — direct removal
    via the owner endpoint is refused to keep MatterRow.assigned_agent_id
    in sync."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
        assigned_agent_id="legal_litigation",
    )
    await add_matter_owner(
        matter=matter, agent_id="legal_litigation", role="primary",
        db=db_session,
    )
    await db_session.commit()
    removed = await remove_matter_owner(
        matter_id=matter.id, agent_id="legal_litigation", db=db_session,
    )
    assert removed is False


@pytest.mark.asyncio
async def test_trigger_enqueue_produces_one_item_per_active_owner(
    db_session,
) -> None:
    """Phase I (D) — when co-owners exist, the trigger plumbing
    enqueues one queue item per active owner so each runs its own
    cycle."""
    from cyrenza.workers.triggers import TriggerKind, enqueue_trigger
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
        assigned_agent_id="legal_litigation",
    )
    await add_matter_owner(
        matter=matter, agent_id="legal_litigation", role="primary",
        db=db_session,
    )
    await add_matter_owner(
        matter=matter, agent_id="legal_corporate", role="co_owner",
        db=db_session,
    )
    await add_matter_owner(
        matter=matter, agent_id="legal_compliance", role="observer",
        db=db_session,
    )
    await db_session.commit()

    await enqueue_trigger(
        matter=matter,
        trigger_kind=TriggerKind.VAULT_UPLOAD,
        trigger_payload={"file_id": "f-1"},
        db=db_session,
    )
    await db_session.commit()

    items = (await db_session.execute(
        select(AsyncWorkQueueRow).where(AsyncWorkQueueRow.matter_id == matter.id)
    )).scalars().all()
    queued_agents = {it.agent_id for it in items}
    # Primary + co_owner; observer excluded.
    assert queued_agents == {"legal_litigation", "legal_corporate"}


# =============================================================================
# E — Cross-matter intelligence
# =============================================================================


@pytest.mark.asyncio
async def test_cross_matter_silent_when_below_recurrence_threshold(
    db_session,
) -> None:
    await _seed(db_session)
    # Create one matter with a single decision — below min_recurrence=3.
    m = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="m-1", db=db_session, workspace_id="ws-1",
    )
    wp = await load_or_create_workplan(
        matter_id=m.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=m.id, expected_revision=wp.revision,
        update_payload=WorkplanUpdate(decisions=[{
            "decision_id": "d", "decision": "Use the conservative model",
        }]),
        db=db_session,
    )
    await db_session.commit()
    findings = await analyse_workspace(
        workspace_id="ws-1", tenant_id="t1", db=db_session,
    )
    assert findings == []


@pytest.mark.asyncio
async def test_cross_matter_decision_recurrence_fires_above_threshold(
    db_session,
) -> None:
    """The same decision text on >= 3 matters surfaces as a
    decision_recurrence finding."""
    await _seed(db_session)
    decision_text = "Use the conservative valuation model."
    for entity in ("m-1", "m-2", "m-3"):
        m = await resolve_matter(
            tenant_id="t1", entity_type="matter",
            entity_id=entity, db=db_session, workspace_id="ws-1",
        )
        wp = await load_or_create_workplan(
            matter_id=m.id, tenant_id="t1", db=db_session,
        )
        await update_workplan(
            matter_id=m.id, expected_revision=wp.revision,
            update_payload=WorkplanUpdate(decisions=[{
                "decision_id": "d", "decision": decision_text,
            }]),
            db=db_session,
        )
    await db_session.commit()

    findings = await analyse_workspace(
        workspace_id="ws-1", tenant_id="t1", db=db_session,
    )
    assert len(findings) >= 1
    decision_findings = [f for f in findings if f.kind == "decision_recurrence"]
    assert len(decision_findings) == 1
    assert decision_findings[0].evidence["matter_count"] == 3


@pytest.mark.asyncio
async def test_cross_matter_blocker_recurrence(db_session) -> None:
    await _seed(db_session)
    blocker_desc = "Awaiting client signature on engagement letter."
    for entity in ("m-1", "m-2", "m-3", "m-4"):
        m = await resolve_matter(
            tenant_id="t1", entity_type="matter",
            entity_id=entity, db=db_session, workspace_id="ws-1",
        )
        wp = await load_or_create_workplan(
            matter_id=m.id, tenant_id="t1", db=db_session,
        )
        await update_workplan(
            matter_id=m.id, expected_revision=wp.revision,
            update_payload=WorkplanUpdate(blockers=[{
                "blocker_id": "b1", "description": blocker_desc,
                "since": "2026-05-09", "source": "matter",
            }]),
            db=db_session,
        )
    await db_session.commit()

    findings = await analyse_workspace(
        workspace_id="ws-1", tenant_id="t1", db=db_session,
    )
    blocker_findings = [
        f for f in findings if f.kind == "blocker_recurrence"
    ]
    assert len(blocker_findings) == 1
    assert blocker_findings[0].evidence["matter_count"] == 4


@pytest.mark.asyncio
async def test_persist_findings_as_memories_dedups(db_session) -> None:
    """Persisting the same finding twice writes only one memory."""
    await _seed(db_session)
    finding = type("F", (), {})()
    finding.workspace_id = "ws-1"
    finding.tenant_id = "t1"
    finding.kind = "decision_recurrence"
    finding.summary = "Pattern detected on three matters."
    finding.matter_ids = ["m-1", "m-2", "m-3"]
    finding.evidence = {}

    n1 = await persist_findings_as_memories(
        findings=[finding], user_id="u1", db=db_session,
    )
    await db_session.commit()
    n2 = await persist_findings_as_memories(
        findings=[finding], user_id="u1", db=db_session,
    )
    await db_session.commit()
    assert n1 == 1
    assert n2 == 0

    rows = (await db_session.execute(
        select(MemoryRow).where(
            MemoryRow.memory_type == "cross_matter_finding"
        )
    )).scalars().all()
    assert len(rows) == 1
