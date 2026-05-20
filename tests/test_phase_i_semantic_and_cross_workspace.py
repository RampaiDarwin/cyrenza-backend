"""Phase I extension — semantic decision clustering + cross-workspace
patterns with ethical-wall enforcement.

Locks the contract for:

  Semantic clustering
    * ``cluster_decisions_semantically`` groups paraphrased decisions
      under one cluster when cosine similarity exceeds the threshold.
    * Distinct decisions stay in distinct clusters.
    * The integration in ``analyse_workspace`` falls back to hash
      matching when embeddings are unavailable.
    * Hash-mode preserves the legacy contract for back-compat
      consumers.

  Cross-workspace pattern detection with walls
    * ``analyse_user_cross_workspace`` collects matters across every
      workspace the user can see.
    * Matters whose entity_id is in the user's wall exclusion set
      are dropped before analysis.
    * Patterns whose contributing matters span multiple workspaces
      label as ``workspace_id="cross_workspace"`` with
      ``evidence.workspaces_involved`` listing each.
    * Single-workspace patterns label with that workspace_id.
    * Wall-respect: a walled matter never contributes to a finding
      shown to the walled user.
"""
from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from cyrenza.matters import (
    analyse_user_cross_workspace,
    analyse_workspace,
    resolve_matter,
)
from cyrenza.matters._decision_clustering import (
    DEFAULT_SIMILARITY_THRESHOLD,
    EmbeddingsUnavailableError,
    cluster_decisions_semantically,
)
from cyrenza.matters.workplan import (
    WorkplanUpdate,
    load_or_create_workplan,
    update_workplan,
)
from cyrenza.models import (
    TenantRow,
    UserRow,
    WallRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)


# =============================================================================
# Mock embedder — deterministic, gradient-based for predictable clustering.
# =============================================================================


def _mock_embed_factory(text_to_vec: dict[str, list[float]]):
    """Returns an async embed_fn that returns pre-defined vectors per
    text. Lets tests assert specific cluster outcomes without calling
    OpenAI."""

    async def _embed(texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            vec = text_to_vec.get(t)
            if vec is None:
                # Default: zero-ish vector so unknown texts don't
                # accidentally cluster with anything.
                vec = [0.001] * 8
            out.append(list(vec))
        return out

    return _embed


# Vectors crafted so:
#   "settle by Q3"-ish texts cluster together (similarity > 0.85)
#   "use conservative model"-ish texts cluster separately
#   distinct ideas don't cross-cluster
_SETTLE_VEC_A = [1.0, 0.0, 0.0, 0.1, 0.0, 0.0, 0.0, 0.0]
_SETTLE_VEC_B = [0.95, 0.0, 0.0, 0.31, 0.0, 0.0, 0.0, 0.0]
_SETTLE_VEC_C = [0.97, 0.0, 0.0, 0.24, 0.0, 0.0, 0.0, 0.0]
_VALUE_VEC_A = [0.0, 1.0, 0.0, 0.0, 0.1, 0.0, 0.0, 0.0]
_VALUE_VEC_B = [0.0, 0.95, 0.0, 0.0, 0.31, 0.0, 0.0, 0.0]
_OUTLIER_VEC = [0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0]


_TEST_VECTORS = {
    "Settle by Q3 if offer >= $4M": _SETTLE_VEC_A,
    "Will accept settlement above $4 million by end of Q3": _SETTLE_VEC_B,
    "Q3 settlement window; floor $4M": _SETTLE_VEC_C,
    "Use the conservative valuation model": _VALUE_VEC_A,
    "Apply conservative valuation methodology": _VALUE_VEC_B,
    "Defer trial scheduling until next quarter": _OUTLIER_VEC,
}


# =============================================================================
# Helpers
# =============================================================================


async def _seed(db_session, tenant_id: str = "t1") -> None:
    db_session.add(TenantRow(
        id=tenant_id, name="t", slug=tenant_id,
        plan="enterprise",
        enabled_industries=["legal", "finance"],
    ))
    db_session.add(UserRow(
        id="alice", tenant_id=tenant_id,
        email="alice@cyrenza.com", username="alice",
        password_hash="x", role="member", status="active",
        email_verified=True,
    ))
    db_session.add(WorkspaceRow(
        id="ws-alice", tenant_id=tenant_id,
        name="alice personal", slug="alice-personal",
        owner_id="alice", is_personal=True,
    ))


async def _add_matter_with_decision(
    *, entity_id, db_session, decision_text, workspace_id="ws-alice",
):
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id=entity_id, db=db_session,
        workspace_id=workspace_id,
    )
    wp = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=matter.id, expected_revision=wp.revision,
        update_payload=WorkplanUpdate(decisions=[{
            "decision": decision_text,
        }]),
        db=db_session,
    )
    return matter


# =============================================================================
# Semantic clustering — pure unit tests
# =============================================================================


@pytest.mark.asyncio
async def test_semantic_clustering_groups_paraphrases() -> None:
    """Three paraphrases of "settle by Q3" cluster into one group."""
    embed = _mock_embed_factory(_TEST_VECTORS)
    clusters = await cluster_decisions_semantically(
        decision_texts=[
            "Settle by Q3 if offer >= $4M",
            "Will accept settlement above $4 million by end of Q3",
            "Q3 settlement window; floor $4M",
        ],
        embed_fn=embed,
    )
    assert len(clusters) == 1
    assert clusters[0].member_count == 3
    assert clusters[0].decision_indices == [0, 1, 2]


@pytest.mark.asyncio
async def test_semantic_clustering_keeps_distinct_ideas_separate() -> None:
    """Two paraphrases of one idea + one paraphrase of another →
    two clusters."""
    embed = _mock_embed_factory(_TEST_VECTORS)
    clusters = await cluster_decisions_semantically(
        decision_texts=[
            "Settle by Q3 if offer >= $4M",
            "Will accept settlement above $4 million by end of Q3",
            "Use the conservative valuation model",
        ],
        embed_fn=embed,
    )
    assert len(clusters) == 2
    assert {c.member_count for c in clusters} == {2, 1}


@pytest.mark.asyncio
async def test_semantic_clustering_handles_outliers() -> None:
    """A semantically distinct decision lands in its own singleton
    cluster; doesn't pollute the dominant cluster."""
    embed = _mock_embed_factory(_TEST_VECTORS)
    clusters = await cluster_decisions_semantically(
        decision_texts=[
            "Settle by Q3 if offer >= $4M",
            "Defer trial scheduling until next quarter",
            "Q3 settlement window; floor $4M",
        ],
        embed_fn=embed,
    )
    # Two clusters: settle paraphrases (size 2) + outlier (size 1).
    assert len(clusters) == 2
    member_counts = sorted(c.member_count for c in clusters)
    assert member_counts == [1, 2]


@pytest.mark.asyncio
async def test_clustering_respects_threshold() -> None:
    """A higher threshold produces more clusters (less merging)."""
    embed = _mock_embed_factory(_TEST_VECTORS)
    # At default 0.85, the three paraphrases merge.
    base = await cluster_decisions_semantically(
        decision_texts=[
            "Settle by Q3 if offer >= $4M",
            "Will accept settlement above $4 million by end of Q3",
            "Q3 settlement window; floor $4M",
        ],
        embed_fn=embed,
    )
    assert len(base) == 1
    # At 0.99, even close paraphrases stay separate.
    strict = await cluster_decisions_semantically(
        decision_texts=[
            "Settle by Q3 if offer >= $4M",
            "Will accept settlement above $4 million by end of Q3",
            "Q3 settlement window; floor $4M",
        ],
        embed_fn=embed,
        similarity_threshold=0.99,
    )
    assert len(strict) > 1


@pytest.mark.asyncio
async def test_clustering_raises_on_embed_failure() -> None:
    """When the embedder raises (no API key, network blip), the
    helper raises EmbeddingsUnavailableError so the analyser knows to
    fall through to hash matching."""

    async def _broken(_texts):
        raise RuntimeError("no API key")

    with pytest.raises(EmbeddingsUnavailableError):
        await cluster_decisions_semantically(
            decision_texts=["a", "b"], embed_fn=_broken,
        )


# =============================================================================
# Integration: analyse_workspace with semantic clustering
# =============================================================================


@pytest.mark.asyncio
async def test_analyse_workspace_clusters_paraphrased_decisions(
    db_session,
) -> None:
    """Three matters with paraphrased decisions → one finding via
    semantic clustering. Hash matching would miss this."""
    await _seed(db_session)
    await _add_matter_with_decision(
        entity_id="m-1", db_session=db_session,
        decision_text="Settle by Q3 if offer >= $4M",
    )
    await _add_matter_with_decision(
        entity_id="m-2", db_session=db_session,
        decision_text="Will accept settlement above $4 million by end of Q3",
    )
    await _add_matter_with_decision(
        entity_id="m-3", db_session=db_session,
        decision_text="Q3 settlement window; floor $4M",
    )
    await db_session.commit()

    findings = await analyse_workspace(
        workspace_id="ws-alice", tenant_id="t1", db=db_session,
        embed_fn=_mock_embed_factory(_TEST_VECTORS),
    )
    decision_findings = [
        f for f in findings if f.kind == "decision_recurrence"
    ]
    assert len(decision_findings) == 1
    assert decision_findings[0].evidence["detection"] == "semantic"
    assert decision_findings[0].evidence["matter_count"] == 3


@pytest.mark.asyncio
async def test_analyse_workspace_falls_back_to_hash_on_embed_failure(
    db_session,
) -> None:
    """When the embedder raises, the analyser still produces findings
    via the hash-based path (legacy behaviour preserved)."""
    await _seed(db_session)
    # Three matters with EXACT same decision text → hash matches.
    for entity in ("m-1", "m-2", "m-3"):
        await _add_matter_with_decision(
            entity_id=entity, db_session=db_session,
            decision_text="Use the conservative model.",
        )
    await db_session.commit()

    async def _broken(_texts):
        raise RuntimeError("synthetic embedding outage")

    findings = await analyse_workspace(
        workspace_id="ws-alice", tenant_id="t1", db=db_session,
        embed_fn=_broken,
    )
    decision_findings = [
        f for f in findings if f.kind == "decision_recurrence"
    ]
    assert len(decision_findings) == 1
    assert decision_findings[0].evidence["detection"] == "hash"


@pytest.mark.asyncio
async def test_analyse_workspace_use_semantic_clustering_off(
    db_session,
) -> None:
    """Operators / tests can disable semantic clustering explicitly;
    falls through to hash matching."""
    await _seed(db_session)
    for entity in ("m-1", "m-2", "m-3"):
        await _add_matter_with_decision(
            entity_id=entity, db_session=db_session,
            decision_text="Settle by Q3 if offer >= $4M",
        )
    await db_session.commit()

    findings = await analyse_workspace(
        workspace_id="ws-alice", tenant_id="t1", db=db_session,
        use_semantic_clustering=False,
    )
    # Still produces findings — same exact text on 3 matters.
    decision_findings = [
        f for f in findings if f.kind == "decision_recurrence"
    ]
    assert len(decision_findings) == 1
    assert decision_findings[0].evidence["detection"] == "hash"


# =============================================================================
# Cross-workspace pattern detection
# =============================================================================


async def _seed_alice_with_two_workspaces(db_session) -> None:
    """Alice in workspace A (personal) + workspace B (shared)."""
    await _seed(db_session)
    db_session.add(WorkspaceRow(
        id="ws-shared", tenant_id="t1",
        name="Litigation Team", slug="lit-team",
        owner_id="alice", is_personal=False,
    ))


@pytest.mark.asyncio
async def test_cross_workspace_finds_patterns_across_visible_workspaces(
    db_session,
) -> None:
    """Two matters in workspace A + one in workspace B → cluster
    spans both workspaces; finding labels with cross_workspace."""
    await _seed_alice_with_two_workspaces(db_session)
    await _add_matter_with_decision(
        entity_id="m-1", db_session=db_session,
        decision_text="Settle by Q3 if offer >= $4M",
        workspace_id="ws-alice",
    )
    await _add_matter_with_decision(
        entity_id="m-2", db_session=db_session,
        decision_text="Will accept settlement above $4 million by end of Q3",
        workspace_id="ws-alice",
    )
    await _add_matter_with_decision(
        entity_id="m-3", db_session=db_session,
        decision_text="Q3 settlement window; floor $4M",
        workspace_id="ws-shared",
    )
    await db_session.commit()

    findings = await analyse_user_cross_workspace(
        user_id="alice", tenant_id="t1", db=db_session,
        embed_fn=_mock_embed_factory(_TEST_VECTORS),
    )
    decision_findings = [
        f for f in findings if f.kind == "decision_recurrence"
    ]
    assert len(decision_findings) == 1
    f = decision_findings[0]
    assert f.workspace_id == "cross_workspace"
    assert set(f.evidence["workspaces_involved"]) == {"ws-alice", "ws-shared"}
    assert len(f.matter_ids) == 3


@pytest.mark.asyncio
async def test_cross_workspace_single_workspace_pattern_keeps_workspace_label(
    db_session,
) -> None:
    """When a pattern's contributing matters all come from one
    workspace, the finding labels with that workspace (not
    cross_workspace)."""
    await _seed_alice_with_two_workspaces(db_session)
    for entity in ("m-1", "m-2", "m-3"):
        await _add_matter_with_decision(
            entity_id=entity, db_session=db_session,
            decision_text="Settle by Q3 if offer >= $4M",
            workspace_id="ws-alice",
        )
    await db_session.commit()
    findings = await analyse_user_cross_workspace(
        user_id="alice", tenant_id="t1", db=db_session,
        embed_fn=_mock_embed_factory(_TEST_VECTORS),
    )
    decision_findings = [
        f for f in findings if f.kind == "decision_recurrence"
    ]
    assert len(decision_findings) == 1
    assert decision_findings[0].workspace_id == "ws-alice"


@pytest.mark.asyncio
async def test_cross_workspace_excludes_workspaces_user_is_not_in(
    db_session,
) -> None:
    """A user only sees patterns from workspaces they own + are members
    of. Workspaces they aren't in are invisible — even within the same
    tenant."""
    await _seed_alice_with_two_workspaces(db_session)
    # Bob — separate user with separate personal workspace.
    db_session.add(UserRow(
        id="bob", tenant_id="t1",
        email="bob@cyrenza.com", username="bob",
        password_hash="x", role="member", status="active",
        email_verified=True,
    ))
    db_session.add(WorkspaceRow(
        id="ws-bob", tenant_id="t1",
        name="bob personal", slug="bob-personal",
        owner_id="bob", is_personal=True,
    ))
    # Bob's personal workspace has matters Alice should NOT see.
    for entity in ("bob-1", "bob-2", "bob-3"):
        await _add_matter_with_decision(
            entity_id=entity, db_session=db_session,
            decision_text="Settle by Q3 if offer >= $4M",
            workspace_id="ws-bob",
        )
    await db_session.commit()

    findings = await analyse_user_cross_workspace(
        user_id="alice", tenant_id="t1", db=db_session,
        embed_fn=_mock_embed_factory(_TEST_VECTORS),
    )
    # Alice has no matters in her own workspaces; Bob's are walled
    # by workspace membership. No findings.
    assert findings == []


# =============================================================================
# Ethical-wall enforcement during cross-workspace analysis
# =============================================================================


@pytest.mark.asyncio
async def test_walls_drop_matters_before_pattern_detection(db_session) -> None:
    """Alice is on side A of a wall that walls off matter "m-acme".
    The cross-workspace analyser must NOT include m-acme in any
    pattern shown to Alice — even though she has workspace access to
    it."""
    await _seed_alice_with_two_workspaces(db_session)

    # Three matters with the same decision; one of them is walled
    # for Alice.
    await _add_matter_with_decision(
        entity_id="m-1", db_session=db_session,
        decision_text="Settle by Q3 if offer >= $4M",
        workspace_id="ws-alice",
    )
    await _add_matter_with_decision(
        entity_id="m-2", db_session=db_session,
        decision_text="Will accept settlement above $4 million by end of Q3",
        workspace_id="ws-alice",
    )
    await _add_matter_with_decision(
        entity_id="m-acme", db_session=db_session,
        decision_text="Q3 settlement window; floor $4M",
        workspace_id="ws-alice",
    )

    # Wall: Alice on side A. m-acme on side B → Alice can't see it.
    db_session.add(WallRow(
        tenant_id="t1",
        name="ACME conflict",
        entity_type="matter",
        side_a_user_ids=["alice"],
        side_a_entity_ids=[],
        side_b_user_ids=[],
        side_b_entity_ids=["m-acme"],
        active=True,
    ))
    await db_session.commit()

    findings = await analyse_user_cross_workspace(
        user_id="alice", tenant_id="t1", db=db_session,
        embed_fn=_mock_embed_factory(_TEST_VECTORS),
    )
    decision_findings = [
        f for f in findings if f.kind == "decision_recurrence"
    ]
    # Two unwalled matters → below the default min_recurrence=3.
    # No finding shown to Alice.
    assert decision_findings == []


@pytest.mark.asyncio
async def test_walls_dont_block_users_not_on_either_side(db_session) -> None:
    """A wall between users X and Y doesn't restrict user Z. Alice (Z)
    sees every matter even though a wall exists between Bob (X) and
    Charlie (Y)."""
    await _seed_alice_with_two_workspaces(db_session)
    db_session.add(UserRow(
        id="bob", tenant_id="t1",
        email="bob@cyrenza.com", username="bob",
        password_hash="x", role="member", status="active",
        email_verified=True,
    ))
    db_session.add(UserRow(
        id="charlie", tenant_id="t1",
        email="charlie@cyrenza.com", username="charlie",
        password_hash="x", role="member", status="active",
        email_verified=True,
    ))

    # Three matters, all settling-pattern.
    await _add_matter_with_decision(
        entity_id="m-1", db_session=db_session,
        decision_text="Settle by Q3 if offer >= $4M",
        workspace_id="ws-alice",
    )
    await _add_matter_with_decision(
        entity_id="m-2", db_session=db_session,
        decision_text="Will accept settlement above $4 million by end of Q3",
        workspace_id="ws-alice",
    )
    await _add_matter_with_decision(
        entity_id="m-3", db_session=db_session,
        decision_text="Q3 settlement window; floor $4M",
        workspace_id="ws-alice",
    )

    # Wall between Bob and Charlie — Alice is on neither side.
    db_session.add(WallRow(
        tenant_id="t1",
        name="Bob-Charlie",
        entity_type="matter",
        side_a_user_ids=["bob"],
        side_a_entity_ids=["m-3"],
        side_b_user_ids=["charlie"],
        side_b_entity_ids=["m-1"],
        active=True,
    ))
    await db_session.commit()

    findings = await analyse_user_cross_workspace(
        user_id="alice", tenant_id="t1", db=db_session,
        embed_fn=_mock_embed_factory(_TEST_VECTORS),
    )
    decision_findings = [
        f for f in findings if f.kind == "decision_recurrence"
    ]
    # Alice sees all 3 matters → finding fires.
    assert len(decision_findings) == 1
    assert len(decision_findings[0].matter_ids) == 3
