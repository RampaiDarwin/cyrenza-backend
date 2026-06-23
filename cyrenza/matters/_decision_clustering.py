"""Phase I extension — semantic clustering for cross-matter decision
recurrence.

The original ``analyse_workspace`` matched decisions by content-hashed
``decision_id`` (exact text equality after whitespace normalisation).
That misses semantic recurrence: two decisions with the same intent
phrased differently never cluster.

Examples that should cluster but don't with hash matching:

  * "Settle by Q3 if offer >= $4M"
  * "Will accept settlement above $4 million by end of Q3"
  * "Settlement window: Q3, floor $4M"

This module fixes that with embedding-based clustering. Algorithm:

  1. Embed every decision text via ``async_embed_batch`` (one OpenAI
     call per workspace analysis run; cost is bounded by the matter
     count × ~1 decision per matter, typically < 200 texts).
  2. Greedy single-pass clustering: for each decision, find the
     closest existing cluster centroid; if cosine similarity is above
     the threshold, join that cluster; otherwise start a new cluster.
  3. Filter clusters to those with ``len >= min_recurrence``.

The helper is a pure function over decision text; the analyser wires
it in. When embeddings are unavailable (no OPENAI_API_KEY at runtime,
or the call fails), the helper raises ``EmbeddingsUnavailableError``
and the analyser falls through to hash-based matching — Phase I (E)'s
original behaviour. Backwards-compatible.

Privacy: clustering happens after the analyser has already filtered
matters to a single workspace. No cross-workspace contamination at
this layer.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import structlog

logger = structlog.get_logger(__name__)


# Cosine-similarity threshold for two decisions to cluster together.
# 0.85 is conservative — text-embedding-3-small produces ~0.5 baseline
# similarity on unrelated short texts, ~0.95+ on near-paraphrases.
# 0.85 captures genuine semantic equivalence while rejecting
# accidental lexical overlap.
DEFAULT_SIMILARITY_THRESHOLD = 0.85


class EmbeddingsUnavailableError(RuntimeError):
    """Raised when the embedding call fails or the API key is missing.
    The analyser catches this and falls through to hash-based
    matching."""


@dataclass
class _Cluster:
    """One semantic cluster of decisions during the clustering pass."""

    centroid: list[float]
    member_indices: list[int] = field(default_factory=list)
    canonical_text: str = ""

    def add(self, idx: int, embedding: list[float], text: str) -> None:
        self.member_indices.append(idx)
        # Running mean — cheap incremental centroid update.
        n = len(self.member_indices)
        for i in range(len(self.centroid)):
            self.centroid[i] = (
                (self.centroid[i] * (n - 1) + embedding[i]) / n
            )
        if not self.canonical_text:
            self.canonical_text = text


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity. Embeddings are pre-normalised by OpenAI, but
    we don't rely on that — explicit norms make the function pure +
    testable + safe under cluster-mean drift."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / ((na ** 0.5) * (nb ** 0.5))


@dataclass
class SemanticCluster:
    """One output cluster from :func:`cluster_decisions_semantically`.

    ``decision_indices`` indexes into the input list of texts the
    caller passed in. ``representative_text`` is the first decision
    that joined the cluster — the caller uses it as the human-readable
    summary anchor.
    """

    decision_indices: list[int]
    representative_text: str
    member_count: int


async def cluster_decisions_semantically(
    *,
    decision_texts: list[str],
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    embed_fn=None,
) -> list[SemanticCluster]:
    """Cluster ``decision_texts`` by semantic similarity.

    Args:
      decision_texts: list of decision strings to cluster. Order is
        preserved in cluster member indices.
      similarity_threshold: minimum cosine similarity for a decision
        to join an existing cluster's centroid. Default 0.85.
      embed_fn: optional async callable ``texts -> list[list[float]]``.
        Defaults to ``async_embed_batch`` from the RAG module. Tests
        inject a deterministic stub.

    Returns: list of :class:`SemanticCluster`, one per cluster of
    similar decisions. Single-decision clusters are returned too —
    the caller decides whether to filter on ``member_count``.

    Raises:
      EmbeddingsUnavailableError: when ``embed_fn`` raises (missing
      API key, network failure, etc). Caller is expected to fall
      through to hash-based matching.
    """
    if not decision_texts:
        return []

    if embed_fn is None:
        from cyrenza.rag.embeddings import async_embed_batch as embed_fn  # type: ignore

    try:
        embeddings = await embed_fn(decision_texts)
    # rationale: matter helper best-effort; degraded data is acceptable when alternate sources fill the gap
    except Exception as exc:
        raise EmbeddingsUnavailableError(str(exc)) from exc

    if (
        len(embeddings) != len(decision_texts)
        or any(not e for e in embeddings)
    ):
        raise EmbeddingsUnavailableError(
            "embedding result shape mismatch"
        )

    clusters: list[_Cluster] = []
    for idx, (text, emb) in enumerate(zip(decision_texts, embeddings)):
        # Find best existing cluster.
        best_score = -1.0
        best_cluster: _Cluster | None = None
        for c in clusters:
            sim = _cosine(c.centroid, emb)
            if sim > best_score:
                best_score = sim
                best_cluster = c

        if best_cluster is not None and best_score >= similarity_threshold:
            best_cluster.add(idx, list(emb), text)
        else:
            new_c = _Cluster(centroid=list(emb))
            new_c.add(idx, list(emb), text)
            clusters.append(new_c)

    return [
        SemanticCluster(
            decision_indices=list(c.member_indices),
            representative_text=c.canonical_text,
            member_count=len(c.member_indices),
        )
        for c in clusters
    ]


__all__ = [
    "DEFAULT_SIMILARITY_THRESHOLD",
    "EmbeddingsUnavailableError",
    "SemanticCluster",
    "cluster_decisions_semantically",
]
