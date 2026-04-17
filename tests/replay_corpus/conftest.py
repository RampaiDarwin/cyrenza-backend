"""Replay-corpus test scaffolding.

The replay suite runs against the real ``AgentRegistry`` (all 80+
production agents), but stubs out the one external dependency —
the OpenAI embedding call that powers routing — so PR CI doesn't
hit the network.

This fixture file is parameter-loaded by both
``test_replay_smoke.py`` and ``test_replay_full.py``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import pytest_asyncio


# Deterministic text → 1536-dim unit vector. The router's cosine
# similarity is content-driven, and because industries share
# topic-specific vocabulary across agents, the bag-of-character-
# trigrams below produces stable clustering: legal agents' embeddings
# cluster with legal queries, and so on. That's enough for the
# replay harness to exercise the real routing code path offline.
_EMBED_DIM = 1536


def _deterministic_embedding(text: str) -> list[float]:
    """Hash-based bag-of-words embedding. Deterministic AND semantic:
    identical words across two texts land on the same dimension, so
    a query that uses the same vocabulary as an agent's routing
    profile gets a positive cosine similarity. That's enough for the
    replay harness to exercise the real routing code path offline
    with meaningful industry→agent matching."""
    import re
    text = (text or "").lower()
    # Split on any non-alphanumeric; drop 1-char tokens ("a", "i").
    tokens = [t for t in re.split(r"[^a-z0-9]+", text) if len(t) >= 2]
    vec = np.zeros(_EMBED_DIM, dtype=np.float64)
    for tok in tokens:
        h = int(hashlib.md5(tok.encode()).hexdigest()[:8], 16)
        idx = h % _EMBED_DIM
        vec[idx] += 1.0
    norm = np.linalg.norm(vec)
    if norm > 0:
        vec /= norm
    return vec.tolist()


@pytest.fixture(scope="session")
def replay_registry():
    """Load the real agent registry once per session.

    Uses the on-disk YAML definitions, not a synthetic test registry,
    because the whole point of the replay corpus is to catch
    regressions in the *real* agent set.
    """
    from cyrenza.agents.registry import AgentRegistry

    definitions_path = str(
        Path(__file__).parents[2] / "cyrenza" / "agents" / "definitions",
    )
    reg = AgentRegistry(definitions_path)
    reg.load()

    # Prime per-agent embeddings once per session. compute_agent_embeddings
    # takes a sync embed_fn that maps list[str] -> list[list[float]].
    from cyrenza.agents.router import compute_agent_embeddings

    def _embed_many(texts: list[str]) -> list[list[float]]:
        return [_deterministic_embedding(t) for t in texts]

    compute_agent_embeddings(reg, embed_fn=_embed_many)
    return reg


@pytest_asyncio.fixture
async def replay_tenant_context():
    from cyrenza.agents.router import TenantContext

    return TenantContext(
        tenant_id="replay-test-tenant",
        enabled_industries=[],      # empty = all industries allowed
        disabled_agents=[],
        workspace_id="replay-workspace",
        workspace_industry=None,
        workspace_default_agent=None,
        attachment_industry_hint=None,
        user_id="replay-user",
        conversation_id=None,
    )


@pytest_asyncio.fixture
async def stub_embeddings(replay_registry):
    """Patch ``cyrenza.rag.embeddings.embed_text`` so the router's
    per-query embedding call uses the same deterministic function as
    the per-agent embeddings. Without this the router would try to
    hit OpenAI and either hang or degrade.
    """
    def _embed_text_stub(text: str) -> list[float]:
        return _deterministic_embedding(text)

    with patch(
        "cyrenza.rag.embeddings.embed_text",
        new=_embed_text_stub,
    ):
        yield
