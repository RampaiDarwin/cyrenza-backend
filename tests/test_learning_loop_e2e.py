"""Capability 2 — learning-loop end-to-end integration test.

Closes the "code-complete but integration dark" gap the audit surfaced.
Exercises the full firm-knowledge Loop B pipeline:

    (seeded edits) → edit_clustering → refine_tenant_edits →
    TenantPromptOverrideRow (status=candidate) → admin approves
    → load_live_overrides_for_agent → build_system_prompt shows
    the directive

No mocks of DB state — only the Haiku call itself is stubbed so the
test runs without an API key. Every other step exercises real
production code paths.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import Base
from cyrenza.learning.overrides import load_live_overrides_for_agent
from cyrenza.learning.refinement import refine_tenant_edits
from cyrenza.models import (
    MessageRow,
    ConversationRow,
    TenantPromptOverrideRow,
    TenantRow,
    UserRow,
    WorkflowOutputEditRow,
    WorkflowRow,
    WorkflowRunRow,
    WorkspaceRow,
)
from cyrenza.pipeline.prompt import build_system_prompt


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    db_path = tmp_path / "learning_loop_e2e.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


async def _seed_tenant(db, tenant_id="t-loop", user_id="u-loop", workspace_id="ws-loop"):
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
    return tenant_id, user_id, workspace_id


async def _seed_workflow_run(db, *, tenant_id, user_id, workspace_id, workflow_id, run_id):
    db.add(WorkflowRow(
        id=workflow_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        created_by=user_id,
        name="test workflow",
        status="active",
    ))
    db.add(WorkflowRunRow(
        id=run_id,
        tenant_id=tenant_id,
        workflow_id=workflow_id,
        revision_id="rev-1",
        status="completed",
        triggered_by=user_id,
    ))


async def _seed_edit(
    db,
    *,
    tenant_id,
    workflow_id,
    run_id,
    message_id,
    conversation_id,
    edited_content: str,
    additions_hint: bool = True,
):
    """Seed one WorkflowOutputEditRow + its MessageRow companion.

    ``additions_hint=True`` makes the diff_summary classify as
    ``additions`` so the cluster meets the ``min_cluster`` floor.
    """
    # sequence is a NOT NULL column; use a stable per-message value.
    db.add(MessageRow(
        id=message_id,
        conversation_id=conversation_id,
        tenant_id=tenant_id,
        role="assistant",
        content=edited_content,
        agent_id="finance-credit-risk",
        sequence=int(message_id.split("-")[-1]),
    ))
    diff = (
        {"chars_added": 600, "chars_removed": 20, "net_change": 580}
        if additions_hint
        else {"chars_added": 100, "chars_removed": 100, "net_change": 0}
    )
    db.add(WorkflowOutputEditRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        workflow_id=workflow_id,
        run_id=run_id,
        message_id=message_id,
        edited_by="u-loop",
        diff_summary=diff,
    ))


@pytest.mark.asyncio
async def test_learning_loop_end_to_end(isolated_db):
    """A week of edits → candidate override → admin approve →
    override appears in the assembled prompt for the agent."""
    tenant_id, user_id, workspace_id = await _seed_tenant(isolated_db)

    # One conversation that ties the messages to an agent.
    conv_id = "conv-loop"
    isolated_db.add(ConversationRow(
        id=conv_id, tenant_id=tenant_id,
        workspace_id=workspace_id, user_id=user_id,
        agent_id="finance-credit-risk",
    ))
    await isolated_db.commit()

    # Seed one workflow + 6 edit rows, all classified as "additions".
    # The default learning_edit_cluster_min is 5, so 6 clusters.
    workflow_id = "wf-loop"
    run_id = "run-loop"
    await _seed_workflow_run(
        isolated_db,
        tenant_id=tenant_id, user_id=user_id,
        workspace_id=workspace_id,
        workflow_id=workflow_id, run_id=run_id,
    )
    # 10 near-identical rewrites so TF-IDF cosine > SIMILARITY_THRESHOLD
    # groups them all into one sub-cluster of size 10, giving
    # confidence_from_count(10) ≈ 0.63 which passes MIN_CONFIDENCE=0.4.
    user_rewrites = [
        f"The DSCR provides adequate cushion. Recommend APPROVE with standard covenants. Note {i}."
        for i in range(10)
    ]
    for i, content in enumerate(user_rewrites):
        await _seed_edit(
            isolated_db,
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            run_id=run_id,
            message_id=f"msg-{i}",
            conversation_id=conv_id,
            edited_content=content,
        )
    await isolated_db.commit()

    # Stub the Haiku refiner — we're testing pipeline wiring, not
    # LLM output quality.
    expected_directive = (
        "Always state DSCR to two decimal places and close credit memos "
        "with an explicit APPROVE/DECLINE recommendation."
    )

    async def _stub_refine(samples, *, edit_type):  # noqa: ARG001
        return expected_directive

    with patch(
        "cyrenza.learning.prompt_refiner.llm_refine_cluster",
        new=_stub_refine,
    ):
        candidates = await refine_tenant_edits(
            tenant_id=tenant_id, db=isolated_db,
            window_days=7, min_cluster=5,
        )

    # The pipeline should have produced ≥1 candidate AND persisted it.
    assert candidates, "Expected at least one refinement candidate"
    assert expected_directive in candidates[0].override_text

    # The candidate lives on tenant_prompt_overrides with status='candidate'.
    stored = (await isolated_db.execute(
        select(TenantPromptOverrideRow).where(
            TenantPromptOverrideRow.tenant_id == tenant_id,
        )
    )).scalars().all()
    assert len(stored) == 1
    row = stored[0]
    assert row.status == "candidate"
    assert expected_directive in row.override_text

    # --- Admin approves ---
    await isolated_db.execute(
        update(TenantPromptOverrideRow)
        .where(TenantPromptOverrideRow.id == row.id)
        .values(status="live")
    )
    await isolated_db.commit()

    # --- Retrieval path: load_live_overrides_for_agent returns it ---
    overrides = await load_live_overrides_for_agent(
        tenant_id=tenant_id,
        agent_id="finance-credit-risk",
        db=isolated_db,
    )
    assert len(overrides) == 1
    assert overrides[0].override_text == row.override_text

    # --- Prompt path: build_system_prompt actually renders the directive ---
    agent_spec = {
        "agent_id": "finance-credit-risk",
        "name": "Credit Risk",
        "industry": "finance",
        "system_prompt": "You are the Cyrenza Credit Risk agent.",
    }
    prompt = build_system_prompt(
        agent_spec=agent_spec,
        prompt_overrides=overrides,
    )
    assert expected_directive in prompt, (
        "The approved override must appear in the assembled system prompt"
    )
