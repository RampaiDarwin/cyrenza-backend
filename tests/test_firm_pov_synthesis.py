"""Capability 3 — firm-POV synthesis + draft-mode retrieval + prompt render.

Covers:
  * Below-volume-floor tenants are skipped.
  * LLM output with <3 supporting artifact_ids is dropped.
  * Candidates persist as drafts (``approved_at IS NULL``).
  * ``firm_pov_retrieve`` returns ONLY approved, non-superseded rows.
  * Supersede chain: a fresh synthesis with a changed stance marks
    the prior live row superseded and links the new draft via
    ``supersedes_id``.
  * ``build_system_prompt`` renders "## FIRM CURRENT THINKING" when
    approved rows are provided, and "## FIRM PREFERRED POSITIONS"
    when admin positions are provided.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import Base
from cyrenza.knowledge.pov_synthesis import (
    MIN_ARTIFACTS_PER_TENANT_INDUSTRY,
    POVCandidate,
    _parse_pov_output,
    _persist_candidates_with_supersede,
    synthesize_tenant_industry,
)
from cyrenza.knowledge.retrieval import (
    firm_pov_retrieve,
    render_firm_pov_block,
)
from cyrenza.models import (
    ArtifactRow,
    ConversationRow,
    FirmKnowledgePOVRow,
    TenantRow,
    UserRow,
    WorkspaceRow,
)
from cyrenza.pipeline.prompt import (
    _render_preferred_positions_block,
    build_system_prompt,
)


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    db_path = tmp_path / "pov_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


async def _seed_tenant(db, tenant_id="t1", user_id="u1", workspace_id="w1"):
    db.add(TenantRow(id=tenant_id, name=tenant_id, slug=tenant_id, plan="pro"))
    db.add(
        UserRow(
            id=user_id,
            tenant_id=tenant_id,
            email=f"{user_id}@x.test",
            username=user_id,
            password_hash="x",
            role="owner",
        )
    )
    db.add(
        WorkspaceRow(
            id=workspace_id,
            tenant_id=tenant_id,
            name="ws",
            slug="ws",
            owner_id=user_id,
            is_personal=True,
        )
    )


async def _seed_artifacts(
    db,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    agent_id: str,
    count: int,
):
    """Seed ``count`` artifacts tied to conversations with the given
    ``agent_id`` (which carries the industry prefix the synthesis
    query filters on)."""
    conv_id = f"conv-{agent_id}-{count}"
    db.add(
        ConversationRow(
            id=conv_id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            user_id=user_id,
            agent_id=agent_id,
        )
    )
    now = datetime.now(UTC)
    for i in range(count):
        db.add(
            ArtifactRow(
                id=f"a-{agent_id}-{i}",
                tenant_id=tenant_id,
                conversation_id=conv_id,
                title=f"Artifact {i}",
                format="docx",
                storage_path=f"/x/{i}",
                size_bytes=100,
                artifact_type="memo",
                created_at=now - timedelta(days=i),
            )
        )


# ---------------------------------------------------------------------------
# LLM output parsing
# ---------------------------------------------------------------------------


def test_parse_pov_drops_below_min_supporting_ids():
    """A POV with fewer than MIN_SUPPORTING_ARTIFACTS ids must be
    dropped at parse time — the admin review UI shouldn't see rows
    that cite fewer than 3 artifacts."""
    raw = """```json
[
  {"topic": "credit_spreads", "pov": "Spreads are widening in Q3.",
   "artifact_ids": ["a1", "a2"], "confidence": 0.8},
  {"topic": "lbo_financing_climate", "pov": "Banks remain cautious on unitranches.",
   "artifact_ids": ["a1", "a2", "a3", "a4"], "confidence": 0.75}
]
```"""
    results = _parse_pov_output(raw)
    assert len(results) == 1
    assert results[0].topic == "lbo_financing_climate"


def test_parse_pov_drops_no_pov_marker():
    raw = """```json
[{"topic": "credit_spreads", "pov": "NO_POV", "artifact_ids": []}]
```"""
    assert _parse_pov_output(raw) == []


def test_parse_pov_tolerates_malformed_json():
    assert _parse_pov_output("not json at all") == []
    assert _parse_pov_output("") == []


# ---------------------------------------------------------------------------
# Synthesis + draft-mode persistence
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_synthesis_skipped_below_volume_floor(isolated_db):
    """Tenants with <10 recent industry artifacts must be skipped."""
    await _seed_tenant(isolated_db)
    await _seed_artifacts(
        isolated_db,
        tenant_id="t1",
        workspace_id="w1",
        user_id="u1",
        agent_id="commercial_real_estate-credit-risk",
        count=3,
    )
    await isolated_db.commit()

    async def _fake_llm(**kwargs):
        # Should never be called because volume floor blocks.
        pytest.fail("LLM synthesis should not run below volume floor")

    with patch(
        "cyrenza.knowledge.pov_synthesis._llm_synthesize",
        new=_fake_llm,
    ):
        written = await synthesize_tenant_industry(
            isolated_db,
            tenant_id="t1",
            industry="commercial_real_estate",
        )
    assert written == 0


@pytest.mark.asyncio
async def test_synthesis_persists_drafts_not_approved(isolated_db):
    """Valid candidates land as drafts with approved_at NULL."""
    await _seed_tenant(isolated_db)
    await _seed_artifacts(
        isolated_db,
        tenant_id="t1",
        workspace_id="w1",
        user_id="u1",
        agent_id="commercial_real_estate-credit-risk",
        count=MIN_ARTIFACTS_PER_TENANT_INDUSTRY + 2,
    )
    await isolated_db.commit()

    async def _fake_llm(**kwargs):
        return [
            POVCandidate(
                topic="credit_spreads",
                pov_text="Spreads have widened ~40bps this quarter.",
                supporting_artifact_ids=[
                    "a-commercial_real_estate-credit-risk-0",
                    "a-commercial_real_estate-credit-risk-1",
                    "a-commercial_real_estate-credit-risk-2",
                ],
                confidence=0.75,
            ),
        ]

    with patch(
        "cyrenza.knowledge.pov_synthesis._llm_synthesize",
        new=_fake_llm,
    ):
        written = await synthesize_tenant_industry(
            isolated_db,
            tenant_id="t1",
            industry="commercial_real_estate",
        )
    await isolated_db.commit()

    assert written == 1
    rows = (
        (await isolated_db.execute(select(FirmKnowledgePOVRow).where(FirmKnowledgePOVRow.tenant_id == "t1")))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    row = rows[0]
    assert row.topic == "credit_spreads"
    assert row.approved_at is None  # DRAFT
    assert row.superseded_at is None
    assert len(row.supporting_artifact_ids) == 3
    assert row.confidence == pytest.approx(0.75)


@pytest.mark.asyncio
async def test_supersede_chain_on_stance_shift(isolated_db):
    """A stance shift marks the prior approved row superseded and the
    new draft points back via supersedes_id."""
    await _seed_tenant(isolated_db)
    old_row = FirmKnowledgePOVRow(
        id="pov-old",
        tenant_id="t1",
        topic="credit_spreads",
        pov_text="Spreads are tight.",
        supporting_artifact_ids=["a1", "a2", "a3"],
        confidence=0.7,
        approved_at=datetime.now(UTC) - timedelta(days=30),
        approved_by="u1",
    )
    isolated_db.add(old_row)
    await isolated_db.commit()

    new_candidate = POVCandidate(
        topic="credit_spreads",
        pov_text="Spreads have widened materially; caution on new unitranche deals.",
        supporting_artifact_ids=["a4", "a5", "a6"],
        confidence=0.82,
    )
    await _persist_candidates_with_supersede(
        isolated_db,
        tenant_id="t1",
        candidates=[new_candidate],
    )
    await isolated_db.commit()

    # Old row: superseded, still holds original text (audit trail)
    refreshed_old = (
        await isolated_db.execute(select(FirmKnowledgePOVRow).where(FirmKnowledgePOVRow.id == "pov-old"))
    ).scalar_one()
    assert refreshed_old.superseded_at is not None
    assert refreshed_old.pov_text == "Spreads are tight."

    # New row: draft, points at the superseded row
    new_rows = (
        (
            await isolated_db.execute(
                select(FirmKnowledgePOVRow).where(
                    FirmKnowledgePOVRow.topic == "credit_spreads",
                    FirmKnowledgePOVRow.id != "pov-old",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(new_rows) == 1
    assert new_rows[0].supersedes_id == "pov-old"
    assert new_rows[0].approved_at is None


@pytest.mark.asyncio
async def test_supersede_no_dup_when_stance_identical(isolated_db):
    """When a fresh synthesis produces identical text for a live
    topic, the live row stays untouched and no new draft is written."""
    await _seed_tenant(isolated_db)
    live_row = FirmKnowledgePOVRow(
        id="pov-live",
        tenant_id="t1",
        topic="credit_spreads",
        pov_text="Spreads are tight.",
        supporting_artifact_ids=["a1", "a2", "a3"],
        confidence=0.7,
        approved_at=datetime.now(UTC) - timedelta(days=5),
        approved_by="u1",
    )
    isolated_db.add(live_row)
    await isolated_db.commit()

    duplicate_candidate = POVCandidate(
        topic="credit_spreads",
        pov_text="Spreads are tight.",
        supporting_artifact_ids=["a4", "a5", "a6"],
        confidence=0.85,
    )
    await _persist_candidates_with_supersede(
        isolated_db,
        tenant_id="t1",
        candidates=[duplicate_candidate],
    )
    await isolated_db.commit()

    all_rows = (
        (await isolated_db.execute(select(FirmKnowledgePOVRow).where(FirmKnowledgePOVRow.tenant_id == "t1")))
        .scalars()
        .all()
    )
    assert len(all_rows) == 1
    assert all_rows[0].id == "pov-live"
    assert all_rows[0].superseded_at is None


# ---------------------------------------------------------------------------
# Retrieval: draft rows stay invisible
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_retrieval_hides_draft_rows(isolated_db):
    await _seed_tenant(isolated_db)
    # One draft, one approved, one superseded — only approved should surface.
    isolated_db.add(
        FirmKnowledgePOVRow(
            id="pov-draft",
            tenant_id="t1",
            topic="draft_topic",
            pov_text="Drafty.",
            supporting_artifact_ids=["a1", "a2", "a3"],
            confidence=0.7,
        )
    )
    isolated_db.add(
        FirmKnowledgePOVRow(
            id="pov-live",
            tenant_id="t1",
            topic="live_topic",
            pov_text="Live.",
            supporting_artifact_ids=["a4", "a5", "a6"],
            confidence=0.8,
            approved_at=datetime.now(UTC),
            approved_by="u1",
        )
    )
    isolated_db.add(
        FirmKnowledgePOVRow(
            id="pov-superseded",
            tenant_id="t1",
            topic="old_topic",
            pov_text="Old.",
            supporting_artifact_ids=["a7", "a8", "a9"],
            confidence=0.7,
            approved_at=datetime.now(UTC) - timedelta(days=30),
            approved_by="u1",
            superseded_at=datetime.now(UTC) - timedelta(days=1),
        )
    )
    await isolated_db.commit()

    rows = await firm_pov_retrieve(
        tenant_id="t1",
        db=isolated_db,
    )
    ids = {r.id for r in rows}
    assert ids == {"pov-live"}


@pytest.mark.asyncio
async def test_retrieval_tenant_isolated(isolated_db):
    await _seed_tenant(isolated_db, tenant_id="tA", user_id="uA", workspace_id="wA")
    await _seed_tenant(isolated_db, tenant_id="tB", user_id="uB", workspace_id="wB")
    for tid in ("tA", "tB"):
        isolated_db.add(
            FirmKnowledgePOVRow(
                id=f"pov-{tid}",
                tenant_id=tid,
                topic="shared_topic",
                pov_text=f"{tid} stance.",
                supporting_artifact_ids=["a1", "a2", "a3"],
                confidence=0.8,
                approved_at=datetime.now(UTC),
                approved_by=f"u{tid}",
            )
        )
    await isolated_db.commit()

    rows_a = await firm_pov_retrieve(
        tenant_id="tA",
        db=isolated_db,
    )
    assert [r.id for r in rows_a] == ["pov-tA"]


# ---------------------------------------------------------------------------
# Prompt rendering
# ---------------------------------------------------------------------------


def test_firm_pov_block_rendered_in_system_prompt():
    pov = FirmKnowledgePOVRow(
        id="pov-1",
        tenant_id="t1",
        topic="credit_spreads",
        pov_text="This firm favours 50bps cushion on unitranche spreads.",
        supporting_artifact_ids=["a1", "a2", "a3"],
        confidence=0.8,
        approved_at=datetime.now(UTC),
    )
    agent_spec = {
        "agent_id": "commercial_real_estate-credit-risk",
        "industry": "commercial_real_estate",
        "system_prompt": "You are the Credit Risk agent.",
        "name": "Credit Risk",
    }
    prompt = build_system_prompt(agent_spec=agent_spec, firm_povs=[pov])
    assert "FIRM CURRENT THINKING" in prompt
    assert "credit_spreads" in prompt
    assert "50bps cushion" in prompt


def test_preferred_positions_block_rendered():
    positions = [
        {"topic": "boilerplate", "position": "We use 'must' not 'shall'."},
        {"topic": "venue", "position": "Delaware by default.", "rationale": "familiar precedent"},
        {"topic": "", "position": "incomplete"},  # filtered out
    ]
    block = _render_preferred_positions_block(positions)
    assert "FIRM PREFERRED POSITIONS" in block
    assert "boilerplate" in block
    assert "Delaware" in block
    assert "familiar precedent" in block
    assert block.count("- **") == 2  # incomplete entry dropped


def test_firm_pov_block_empty_when_no_rows():
    assert render_firm_pov_block([]) == ""
