"""Phase H.7 — final deferred items.

Locks the contract that:

  * The audience block instructs the agent to emit
    ``[AUDIENCE_VARIANT:<name>]`` blocks when ``requested_audience_variants``
    is set on the request, and the parser strips them from visible text
    while exposing them as a name → text dict.
  * The DLQ path on the matter async loop sets
    ``MessageRow.followup_status='failed'`` on the parent of an
    exhausted multi-stage / incomplete / re-evaluate item.
  * The brief composer surfaces failed-followon promises and
    reassignment suggestions as priority items.
  * The connector-sync release helper supports resource-level matching:
    ``connector:clio:court_filings`` only fires when ``court_filings``
    is in ``resources_synced``; resource-specific waits stay queued
    when the connector reports None.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from cyrenza.matters import resolve_matter
from cyrenza.matters.workplan import (
    load_or_create_workplan,
    update_workplan,
    WorkplanUpdate,
)
from cyrenza.models import (
    AgentConsultationRow,
    AsyncWorkQueueRow,
    ConversationRow,
    MatterConversationLinkRow,
    MessageRow,
    TenantRow,
    UserRow,
    WorkspaceRow,
)
from cyrenza.pipeline._response_followups import parse_followup_intents
from cyrenza.pipeline.prompt import _render_audience_block
from cyrenza.workers.followup_release import (
    release_incomplete_followups_for_connector,
)


# =============================================================================
# Audience variants tests REMOVED 2026-05-11. The audience-variants
# feature was deleted (CLAUDE.md principle #1: it was plumbed end-
# to-end but had no composer-side UI affordance, so it never fired
# in production). Tests pinning the deleted prompt block + marker
# parser + variant dict were removed in the same commit.


def test_audience_variants_feature_is_gone() -> None:
    """Regression pin — confirm the deleted feature stays deleted.
    A future re-introduction must consciously add the composer
    affordance first."""
    from cyrenza.pipeline import _response_followups
    from cyrenza.tools import dynamic_response
    # No marker regex
    assert not hasattr(_response_followups, "_AUDIENCE_VARIANT_RE")
    # No FollowupIntents.has_variants property
    intents = parse_followup_intents("plain text")
    assert not hasattr(intents, "has_variants")
    assert not hasattr(intents, "audience_variants")
    # No tool class
    assert not hasattr(dynamic_response, "EmitAudienceVariantTool")
    assert not hasattr(dynamic_response, "CapturedAudienceVariant")


# =============================================================================
# Failed-followon DLQ → MessageRow.followup_status='failed'
# =============================================================================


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


@pytest.mark.asyncio
async def test_dlq_path_marks_parent_message_followup_failed(
    db_session,
) -> None:
    """When a multi_stage_followup item exhausts max_attempts and lands
    in DLQ, the parent message's followup_status flips to 'failed'."""
    from cyrenza.workers.matter_async_loop import _record_failure

    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    db_session.add(ConversationRow(
        id="c1", tenant_id="t1", workspace_id="ws-1",
        user_id="u1", agent_id="legal_litigation",
    ))
    parent = MessageRow(
        id="m-parent", conversation_id="c1", tenant_id="t1",
        role="assistant", content="x", sequence=1,
        followup_status="pending",
    )
    db_session.add(parent)

    # Item already at attempts = max - 1; one more failure DLQs it.
    item = AsyncWorkQueueRow(
        id="job-1",
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="multi_stage_followup",
        trigger_payload={
            "parent_message_id": "m-parent",
            "conversation_id": "c1",
            "stage_index": 2,
        },
        status="claimed",
        attempts=2,        # next failure will trigger DLQ
        max_attempts=3,
    )
    db_session.add(item)
    await db_session.commit()

    # One more failure pushes it past max_attempts → DLQ + parent flipped.
    await _record_failure(
        item=item, db=db_session,
        error=RuntimeError("synthetic exhaustion"),
        now=datetime.now(timezone.utc),
    )
    await db_session.commit()

    refreshed = (await db_session.execute(
        select(MessageRow).where(MessageRow.id == "m-parent")
    )).scalar_one()
    assert refreshed.followup_status == "failed"

    refreshed_item = (await db_session.execute(
        select(AsyncWorkQueueRow).where(AsyncWorkQueueRow.id == "job-1")
    )).scalar_one()
    assert refreshed_item.status == "failed"


@pytest.mark.asyncio
async def test_dlq_does_not_touch_non_followon_triggers(
    db_session,
) -> None:
    """Non-followon trigger kinds (vault_upload, watcher_firing, etc.)
    don't carry a parent_message_id; the DLQ path is a no-op for them."""
    from cyrenza.workers.matter_async_loop import _record_failure

    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    item = AsyncWorkQueueRow(
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="vault_upload",
        trigger_payload={"file_id": "v-1"},
        status="claimed",
        attempts=2,
        max_attempts=3,
    )
    db_session.add(item)
    await db_session.commit()

    # Doesn't raise (no parent message to update — no-op gracefully).
    await _record_failure(
        item=item, db=db_session,
        error=RuntimeError("x"),
        now=datetime.now(timezone.utc),
    )
    await db_session.commit()


# =============================================================================
# Brief composer — failed promises + reassignment suggestions
# =============================================================================


@pytest.mark.asyncio
async def test_brief_collects_failed_followon_promises(db_session) -> None:
    from cyrenza.scheduler.brief_composer import (
        _collect_failed_followon_promises,
    )

    await _seed(db_session)
    db_session.add(ConversationRow(
        id="c1", tenant_id="t1", workspace_id="ws-1",
        user_id="u1", agent_id="legal_litigation",
        title="Aurora Litigation",
    ))
    db_session.add(MessageRow(
        id="m-failed",
        conversation_id="c1", tenant_id="t1",
        role="assistant", content="x", sequence=1,
        followup_status="failed",
    ))
    # Conversation owned by a different user — must NOT show up.
    db_session.add(UserRow(
        id="u-other", tenant_id="t1",
        email="o@cyrenza.com", username="o",
        password_hash="x", role="admin", status="active",
        email_verified=True,
    ))
    db_session.add(ConversationRow(
        id="c2", tenant_id="t1", workspace_id="ws-1",
        user_id="u-other", agent_id="legal_litigation",
        title="Other user's matter",
    ))
    db_session.add(MessageRow(
        id="m-failed-other",
        conversation_id="c2", tenant_id="t1",
        role="assistant", content="x", sequence=1,
        followup_status="failed",
    ))
    await db_session.commit()

    items = await _collect_failed_followon_promises(
        db_session,
        tenant_id="t1",
        user_id="u1",
        window_start=datetime.now(timezone.utc) - timedelta(days=1),
    )
    assert len(items) == 1
    assert items[0].kind == "failed_followon_promise"
    assert items[0].source_id == "m-failed"
    assert items[0].title == "Aurora Litigation"


@pytest.mark.asyncio
async def test_brief_collects_reassignment_suggestions(db_session) -> None:
    from cyrenza.scheduler.brief_composer import (
        _collect_matter_reassignment_suggestions,
    )

    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="legal_litigation",
        workspace_id="ws-1",
    )
    db_session.add(MatterConversationLinkRow(
        matter_id=matter.id, conversation_id="c1", tenant_id="t1",
    ))
    # Seed 8 consultations to legal_corporate to trip the 60% threshold.
    for i in range(8):
        db_session.add(AgentConsultationRow(
            id=f"con-{i}", tenant_id="t1", conversation_id="c1",
            user_id="u1",
            from_agent="legal_litigation",
            to_agent="legal_corporate",
            sub_question="?", answer_text="x",
        ))
    await db_session.commit()

    items = await _collect_matter_reassignment_suggestions(
        db_session, tenant_id="t1", user_id="u1",
    )
    assert len(items) == 1
    item = items[0]
    assert item.kind == "matter_reassignment_suggestion"
    assert item.extra["suggested_agent_id"] == "legal_corporate"
    assert item.extra["current_agent_id"] == "legal_litigation"


@pytest.mark.asyncio
async def test_brief_no_reassignment_suggestion_when_below_threshold(
    db_session,
) -> None:
    from cyrenza.scheduler.brief_composer import (
        _collect_matter_reassignment_suggestions,
    )

    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="legal_litigation",
        workspace_id="ws-1",
    )
    db_session.add(MatterConversationLinkRow(
        matter_id=matter.id, conversation_id="c1", tenant_id="t1",
    ))
    # 2 consultations — below min_consultations=5.
    for i in range(2):
        db_session.add(AgentConsultationRow(
            id=f"con-{i}", tenant_id="t1", conversation_id="c1",
            user_id="u1",
            from_agent="legal_litigation",
            to_agent="legal_corporate",
            sub_question="?", answer_text="x",
        ))
    await db_session.commit()

    items = await _collect_matter_reassignment_suggestions(
        db_session, tenant_id="t1", user_id="u1",
    )
    assert items == []


# =============================================================================
# Granular connector sync release
# =============================================================================


@pytest.mark.asyncio
async def test_resource_specific_wait_fires_on_matching_resource(
    db_session,
) -> None:
    """``connector:clio:court_filings`` releases when the sync's
    ``resources_synced`` includes ``court_filings``."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    future = datetime.now(timezone.utc) + timedelta(minutes=30)
    db_session.add(AsyncWorkQueueRow(
        id="job-court",
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="incomplete_followup",
        trigger_payload={
            "parent_message_id": "p1", "conversation_id": "c1",
            "waiting_on": "connector:clio:court_filings",
            "promised_delivery": "x",
        },
        status="queued",
        claim_after_at=future,
    ))
    await db_session.commit()

    released = await release_incomplete_followups_for_connector(
        tenant_id="t1", connector_type="clio",
        resources_synced=["court_filings"],
        db=db_session,
    )
    assert released == 1


@pytest.mark.asyncio
async def test_resource_specific_wait_silent_on_other_resource(
    db_session,
) -> None:
    """``connector:clio:court_filings`` does NOT release on a clio sync
    that only touched ``deposition_transcripts``."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    future = datetime.now(timezone.utc) + timedelta(minutes=30)
    db_session.add(AsyncWorkQueueRow(
        id="job-court",
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="incomplete_followup",
        trigger_payload={
            "parent_message_id": "p1", "conversation_id": "c1",
            "waiting_on": "connector:clio:court_filings",
            "promised_delivery": "x",
        },
        status="queued",
        claim_after_at=future,
    ))
    await db_session.commit()

    released = await release_incomplete_followups_for_connector(
        tenant_id="t1", connector_type="clio",
        resources_synced=["deposition_transcripts"],
        db=db_session,
    )
    assert released == 0


@pytest.mark.asyncio
async def test_resource_specific_wait_silent_when_connector_omits_resources(
    db_session,
) -> None:
    """A connector that doesn't report ``resources_synced`` (None) leaves
    resource-specific waits queued — caller can't confirm the resource
    moved, so we keep waiting."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    future = datetime.now(timezone.utc) + timedelta(minutes=30)
    db_session.add(AsyncWorkQueueRow(
        id="job-court",
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="incomplete_followup",
        trigger_payload={
            "parent_message_id": "p1", "conversation_id": "c1",
            "waiting_on": "connector:clio:court_filings",
            "promised_delivery": "x",
        },
        status="queued",
        claim_after_at=future,
    ))
    await db_session.commit()

    released = await release_incomplete_followups_for_connector(
        tenant_id="t1", connector_type="clio",
        resources_synced=None,
        db=db_session,
    )
    assert released == 0


@pytest.mark.asyncio
async def test_type_level_wait_still_fires_without_resources(
    db_session,
) -> None:
    """``connector:clio`` (no resource specified) releases regardless
    of whether the connector reports resources — back-compat."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    future = datetime.now(timezone.utc) + timedelta(minutes=30)
    db_session.add(AsyncWorkQueueRow(
        id="job-type",
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="incomplete_followup",
        trigger_payload={
            "parent_message_id": "p1", "conversation_id": "c1",
            "waiting_on": "connector:clio",
            "promised_delivery": "x",
        },
        status="queued",
        claim_after_at=future,
    ))
    await db_session.commit()

    released = await release_incomplete_followups_for_connector(
        tenant_id="t1", connector_type="clio",
        resources_synced=None,
        db=db_session,
    )
    assert released == 1


@pytest.mark.asyncio
async def test_explicit_resource_wildcard_releases_on_any_sync(
    db_session,
) -> None:
    """``connector:clio:*`` matches every clio sync regardless of
    reported resources."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    future = datetime.now(timezone.utc) + timedelta(minutes=30)
    db_session.add(AsyncWorkQueueRow(
        id="job-wild",
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="incomplete_followup",
        trigger_payload={
            "parent_message_id": "p1", "conversation_id": "c1",
            "waiting_on": "connector:clio:*",
            "promised_delivery": "x",
        },
        status="queued",
        claim_after_at=future,
    ))
    await db_session.commit()

    released = await release_incomplete_followups_for_connector(
        tenant_id="t1", connector_type="clio",
        resources_synced=None,
        db=db_session,
    )
    assert released == 1
