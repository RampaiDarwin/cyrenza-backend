"""Tier B1 — corpus-scale map-reduce analysis.

``batch_process`` caps at 100 documents per invocation.
``vault_analyze_corpus`` lifts that to 10K (v1) by:

1. **Cluster** — embed a 2KB preview of each doc, run mini-batch
   k-means over the embedding matrix, produce ``k = ceil(N / 200)``
   semantic groups of ≤ ~200 docs each.
2. **Map** — split each cluster into ≤100-doc chunks, dispatch each
   chunk to the existing ``run_batch_pipeline`` (with per-cluster
   :class:`BatchRunRow` durability).
3. **Reduce** — per-cluster summaries get aggregated into a
   corpus-level finding set (stats roll-up, cross-cluster insight
   themes).

For v1 we stop at one level of reduction (50 clusters @ 10K docs).
A pyramid-synthesis second level lands in v2 when we cross 100K — the
hooks are here (``_summarise_cluster`` + ``_should_recurse``) but the
loop is gated on the input size.

Uses numpy only (no scikit-learn dep add). k-means implementation is
~50 lines of dense-vector math.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import structlog
from sqlalchemy import select

from cyrenza.config import get_settings
from cyrenza.models import VaultFileRow
from cyrenza.observability.metrics import (
    record_corpus_cluster_count,
    record_corpus_recursion_depth,
    record_corpus_total_documents,
)

logger = structlog.get_logger(__name__)


# Preview window used for clustering embeddings. Short enough to keep
# embedding cost bounded (2KB ≈ 500 tokens × $0.02/M = $0.00001 per
# doc), long enough to capture signal beyond the filename.
_PREVIEW_CHARS = 2000

# Upper bound on cluster size. The planner caps batch_process at 100
# files, so a cluster that lands above this gets split into ≤100-doc
# sub-batches. 150 lets k-means wobble a bit without triggering a
# split for every cluster.
_CLUSTER_SIZE_CAP = 100


@dataclass
class ClusterResult:
    """Outcome of one cluster's batch_process dispatch."""
    cluster_id: int
    file_ids: list[str]
    batch_result: dict[str, Any] | None = None
    error: str | None = None
    batch_run_ids: list[str] = field(default_factory=list)
    # Tier E1 — 2-paragraph executive narrative generated after the
    # cluster's batch_process completes. Empty string when narrative
    # generation was skipped (cluster had no substantive findings) or
    # failed — the aggregate path treats it as purely additive.
    narrative: str = ""


@dataclass
class CorpusResult:
    """Return shape of :func:`run_hierarchical_batch`."""
    total_documents: int
    cluster_count: int
    recursion_depth: int
    clusters: list[ClusterResult]
    # Aggregated top-level findings (stats roll-up + themes).
    aggregate: dict[str, Any] = field(default_factory=dict)
    # Wall-clock phase timings for observability.
    timings_ms: dict[str, float] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Clustering
# ---------------------------------------------------------------------------


async def _load_previews(
    file_rows: list[VaultFileRow],
    concurrency: int,
) -> dict[str, str]:
    """Read the first :data:`_PREVIEW_CHARS` of every file with a
    concurrency cap. Returns ``{file_id: preview_text}``. Missing /
    failed reads are silently dropped — clustering falls back to
    filename for those docs.
    """
    from cyrenza.vault.reader import read_file_content

    sem = asyncio.Semaphore(concurrency)

    async def _one(row: VaultFileRow) -> tuple[str, str] | None:
        async with sem:
            try:
                text = await read_file_content(
                    storage_path=row.storage_path,
                    document_type=row.document_type,
                )
                if text:
                    return (row.id, text[:_PREVIEW_CHARS])
            # rationale: clustering preview reads best-effort; falls back to filename
            except Exception as exc:
                logger.debug(
                    "corpus_preview_read_failed",
                    file_id=row.id, error=str(exc)[:200],
                )
            return None

    pairs = await asyncio.gather(*[_one(r) for r in file_rows])
    return {fid: text for pair in pairs if pair for fid, text in [pair]}


def _kmeans(
    vectors: np.ndarray, k: int, max_iter: int = 10,
    seed: int = 42,
) -> np.ndarray:
    """Mini-batch k-means over L2-normalised vectors — returns the
    cluster label for each row. Deterministic (seeded) for test
    reproducibility. Early-stops on < 1% centroid movement.

    Uses cosine similarity (equivalent to euclidean on L2-normalised
    unit vectors), which is what matters for embedding similarity.
    """
    n, d = vectors.shape
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    if k <= 1:
        return np.zeros(n, dtype=np.int64)
    if k >= n:
        return np.arange(n, dtype=np.int64)

    rng = np.random.default_rng(seed)
    # L2-normalise once — cosine sim == dot on unit vectors.
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    unit = vectors / norms

    # Init centroids by sampling k distinct rows.
    init_ids = rng.choice(n, size=k, replace=False)
    centroids = unit[init_ids].copy()

    labels = np.zeros(n, dtype=np.int64)
    for _ in range(max_iter):
        # Cosine sim: (N, d) @ (d, k) → (N, k). Argmax = nearest centroid.
        sims = unit @ centroids.T
        new_labels = np.argmax(sims, axis=1)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels

        # Recompute centroids as mean of assigned members, re-normalise.
        new_centroids = np.zeros_like(centroids)
        for c in range(k):
            mask = labels == c
            if mask.any():
                mean_vec = unit[mask].mean(axis=0)
                norm = np.linalg.norm(mean_vec)
                new_centroids[c] = mean_vec / norm if norm > 0 else centroids[c]
            else:
                # Empty cluster — re-seed from a random member.
                new_centroids[c] = unit[rng.integers(0, n)]
        shift = float(np.linalg.norm(new_centroids - centroids))
        centroids = new_centroids
        if shift < 0.01:
            break

    return labels


# Tier E6 — supported clustering modes. ``semantic`` is the default
# (embedding-based k-means); ``temporal`` groups docs chronologically
# by ``VaultFileRow.created_at`` and skips the embedding call entirely
# — the right choice for legal discovery sets spanning multiple years
# where document age matters more than topic.
_CLUSTERING_MODES = frozenset({"semantic", "temporal"})


def _temporal_cluster(
    ordered_rows: list[VaultFileRow], target: int,
) -> list[list[str]]:
    """Split chronologically-sorted rows into ``k`` equal-size windows.

    No embedding call. Used when the caller passes
    ``clustering_mode="temporal"`` — typical for discovery sets spanning
    years where document age is the dominant organising signal.

    Sorts by ``created_at`` ascending (oldest first). Files with a
    missing timestamp sort to the end (treated as "unknown / latest").
    The resulting clusters cover contiguous time windows so each
    cluster's narrative is anchored in one temporal slice.
    """
    def _sort_key(row):
        ts = getattr(row, "created_at", None)
        # None sorts LAST so rows with unknown dates don't pollute the
        # oldest window. Use a far-future sentinel.
        return (ts is None, ts)

    sorted_rows = sorted(ordered_rows, key=_sort_key)
    n = len(sorted_rows)
    k = max(1, math.ceil(n / target))
    window = max(1, math.ceil(n / k))
    clusters: list[list[str]] = []
    for i in range(0, n, window):
        clusters.append([r.id for r in sorted_rows[i:i + window]])
    return [c for c in clusters if c]


async def cluster_documents(
    file_ids: list[str], tenant_id: str, workspace_id: str, db,
    target_cluster_size: int | None = None,
    clustering_mode: str = "semantic",
) -> list[list[str]]:
    """Produce ``k = ceil(N / target_cluster_size)`` clusters.

    ``clustering_mode`` (Tier E6):

    * ``"semantic"`` (default) — embedding-based k-means over preview
      text. Topic-coherent clusters; what most corpora want.
    * ``"temporal"`` — chronological windows by
      :attr:`VaultFileRow.created_at`. No embedding cost. Use for
      discovery sets spanning long time ranges where doc age is the
      dominant organising signal.

    Returns ``list[list[file_id]]`` — each inner list a cluster.
    Files whose preview read failed are placed in a final fallback
    cluster ranked by filename to keep them processable (semantic
    mode only).
    """
    settings = get_settings()
    target = target_cluster_size or settings.corpus_target_cluster_size

    if clustering_mode not in _CLUSTERING_MODES:
        # Fail open to the default — an unknown mode from a new client
        # shouldn't break the pipeline, just log.
        logger.warning(
            "corpus_unknown_clustering_mode",
            clustering_mode=clustering_mode,
        )
        clustering_mode = "semantic"

    # Fetch rows + ACL-scoped.
    stmt = select(VaultFileRow).where(
        VaultFileRow.id.in_(file_ids),
        VaultFileRow.tenant_id == tenant_id,
        VaultFileRow.workspace_id == workspace_id,
    )
    rows = (await db.execute(stmt)).scalars().all()
    by_id = {r.id: r for r in rows}
    ordered = [by_id[fid] for fid in file_ids if fid in by_id]
    if not ordered:
        return []

    # Small N: no need to embed + cluster.
    if len(ordered) <= target:
        return [[r.id for r in ordered]]

    # Temporal branch — cheap, deterministic, no embedding IO.
    if clustering_mode == "temporal":
        temporal_clusters = _temporal_cluster(ordered, target)
        # Cap at _CLUSTER_SIZE_CAP so downstream batch_process never
        # exceeds its 100-file ceiling — same invariant as the
        # semantic branch.
        temporal_capped: list[list[str]] = []
        for c in temporal_clusters:
            if len(c) <= _CLUSTER_SIZE_CAP:
                temporal_capped.append(c)
                continue
            for i in range(0, len(c), _CLUSTER_SIZE_CAP):
                temporal_capped.append(c[i:i + _CLUSTER_SIZE_CAP])
        return [c for c in temporal_capped if c]

    previews = await _load_previews(
        ordered, concurrency=settings.corpus_preview_read_concurrency,
    )
    # Compose embedding inputs: preview if available, else filename.
    preview_texts: list[str] = []
    preview_ids: list[str] = []
    fallback_ids: list[str] = []
    for row in ordered:
        text = previews.get(row.id)
        if text:
            preview_ids.append(row.id)
            preview_texts.append(text)
        else:
            fallback_ids.append(row.id)

    # Embed previews.
    vectors = np.zeros((0, 0))
    if preview_texts:
        from cyrenza.rag.embeddings import async_embed_batch
        vectors_list = await async_embed_batch(preview_texts)
        vectors = np.asarray(vectors_list, dtype=np.float32)

    k = max(1, math.ceil(len(preview_ids) / target))
    labels = _kmeans(vectors, k=k)

    # Materialise clusters.
    clusters_dict: dict[int, list[str]] = {}
    for fid, label in zip(preview_ids, labels, strict=True):
        clusters_dict.setdefault(int(label), []).append(fid)
    clusters: list[list[str]] = list(clusters_dict.values())

    if fallback_ids:
        clusters.append(fallback_ids)

    # Split any cluster > _CLUSTER_SIZE_CAP into ≤cap chunks so the
    # downstream batch_process ceiling is never exceeded.
    capped: list[list[str]] = []
    for c in clusters:
        if len(c) <= _CLUSTER_SIZE_CAP:
            capped.append(c)
            continue
        for i in range(0, len(c), _CLUSTER_SIZE_CAP):
            capped.append(c[i:i + _CLUSTER_SIZE_CAP])
    return [c for c in capped if c]


# ---------------------------------------------------------------------------
# Map-reduce orchestrator
# ---------------------------------------------------------------------------


async def _run_one_cluster(
    *, cluster_id: int, file_ids: list[str], instruction: str,
    ctx, session_factory,
) -> ClusterResult:
    """Dispatch one cluster to the existing batch_process pipeline
    via a dedicated ``BatchRunRow``. Each cluster gets its own durable
    row so a failure in cluster 12 doesn't lose 11's progress."""
    from cyrenza.models import BatchRunRow
    from cyrenza.tools.batch.orchestrator import (
        IntegrityGateFailure,
        OrchestratorContext,
        run_batch_pipeline,
    )

    if session_factory is None:
        # Worker invocation path (no fresh session factory) — reuse
        # the ctx's session. Not ideal under load but correct.
        session = ctx.db
        own_session = False
    else:
        session = session_factory()
        own_session = True

    try:
        batch_run = BatchRunRow(
            tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id,
            user_id=ctx.user_id,
            conversation_id=ctx.conversation_id,
            status="processing",
            attempts=1,
            payload={
                "file_ids": file_ids,
                "instruction": instruction,
                "generate_spreadsheet": False,
                "corpus_cluster_id": cluster_id,
            },
            agent_context={
                "agent_name": ctx.agent_name,
                "agent_industry": ctx.agent_industry,
                "agent_prompt": ctx.agent_prompt,
            },
        )
        session.add(batch_run)
        await session.flush()

        cluster_ctx = OrchestratorContext(
            tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
            user_id=ctx.user_id, conversation_id=ctx.conversation_id,
            message_id=ctx.message_id,
            db=session, redis=ctx.redis,
            agent_prompt=ctx.agent_prompt, agent_name=ctx.agent_name,
            agent_industry=ctx.agent_industry,
            tool_results_this_turn={},
            emit_progress=ctx.emit_progress,
        )

        try:
            result_data = await run_batch_pipeline(
                batch_run_id=batch_run.id, ctx=cluster_ctx,
                file_ids=file_ids, instruction=instruction,
                generate_spreadsheet=False,
            )
            batch_run.status = "completed"
            batch_run.result_data = result_data
            await session.flush()
            return ClusterResult(
                cluster_id=cluster_id, file_ids=file_ids,
                batch_result=result_data,
                batch_run_ids=[batch_run.id],
            )
        except IntegrityGateFailure as exc:
            batch_run.status = "failed"
            batch_run.last_error = str(exc)[:500]
            await session.flush()
            return ClusterResult(
                cluster_id=cluster_id, file_ids=file_ids,
                error=f"integrity: {exc}",
                batch_run_ids=[batch_run.id],
            )
        # rationale: cluster best-effort — one cluster failure does not kill the corpus
        except Exception as exc:
            batch_run.last_error = str(exc)[:500]
            await session.flush()
            return ClusterResult(
                cluster_id=cluster_id, file_ids=file_ids,
                error=str(exc)[:300],
                batch_run_ids=[batch_run.id],
            )
    finally:
        if own_session:
            await session.commit()
            await session.close()


def _aggregate_cluster_findings(
    clusters: list[ClusterResult],
) -> dict[str, Any]:
    """Roll up per-cluster stats into corpus-level aggregate.

    Cheap reduce (no LLM): sums + flag union. A second-pass LLM
    synthesis over the aggregate is deferred to v2 (the pyramid
    step) — the v1 agent gets structured numbers it can narrate over.
    """
    total_processed = 0
    total_failed = 0
    all_flags: list[dict[str, Any]] = []
    patterns: list[str] = []
    anomalies: list[str] = []
    recommendations: list[str] = []
    numeric_field_counts: dict[str, int] = {}
    # Tier E1 — per-cluster narratives surfaced for the template
    # renderer + the reviewer. Order matches cluster_id order so the
    # FE can render them alongside the batch_run_ids in the same
    # sequence.
    cluster_narratives: list[dict[str, Any]] = []

    for cr in clusters:
        if cr.narrative:
            cluster_narratives.append({
                "cluster_id": cr.cluster_id,
                "file_count": len(cr.file_ids),
                "narrative": cr.narrative,
                "batch_run_ids": list(cr.batch_run_ids),
            })
        if not cr.batch_result:
            continue
        total_processed += int(cr.batch_result.get("total_processed") or 0)
        total_failed += int(cr.batch_result.get("total_failed") or 0)
        all_flags.extend(cr.batch_result.get("consistency_flags") or [])
        ci = cr.batch_result.get("cross_document_intelligence") or {}
        insights = ci.get("insights") or {}
        patterns.extend(insights.get("patterns") or [])
        anomalies.extend(insights.get("anomalies") or [])
        recommendations.extend(insights.get("recommendations") or [])
        stats = ci.get("statistical_summary") or {}
        for field_name in (stats.get("field_distributions") or {}):
            numeric_field_counts[field_name] = (
                numeric_field_counts.get(field_name, 0) + 1
            )

    # Dedup textual themes while preserving order of first appearance.
    def _dedup(xs: list[str], cap: int = 30) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for x in xs:
            key = x.strip()
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(key)
            if len(out) >= cap:
                break
        return out

    return {
        "total_processed": total_processed,
        "total_failed": total_failed,
        "cluster_count": len(clusters),
        "themes": {
            "patterns": _dedup(patterns),
            "anomalies": _dedup(anomalies),
            "recommendations": _dedup(recommendations),
        },
        "numeric_field_presence": numeric_field_counts,
        "flag_count": len(all_flags),
        "top_flags": all_flags[:20],
        "cluster_narratives": cluster_narratives,
    }


def _should_recurse(cluster_count: int) -> bool:
    """Tier E2 — pyramid synthesis fires when the cluster count
    exceeds ``settings.corpus_pyramid_threshold`` (default 50).

    At low cluster counts (< 50) the flat aggregate + per-cluster
    narratives are already readable; recursing adds LLM cost for no
    depth gain. Past the threshold the aggregate becomes illegible
    (500 theme strings, 500 flag entries), so a second-pass reduce
    synthesises cluster summaries into meta-cluster narratives —
    giving the reviewer a navigable tree instead of a flat 500-row
    dump.
    """
    settings = get_settings()
    threshold = int(getattr(settings, "corpus_pyramid_threshold", 50))
    return cluster_count > threshold


_PYRAMID_MAX_DEPTH = 3


def _serialise_cluster_for_pyramid(cr: ClusterResult) -> str:
    """Convert one cluster's structured findings + narrative into a
    plain-text 'synthetic document' the pyramid reduce can re-extract
    from. Kept compact (≤ 3000 chars) so the second-pass LLM call
    sees the whole meta-cluster in context.

    Preference order: narrative first (human-readable prose the
    model can quote), then key stats + flags for grounding. Raw
    extracted_data is intentionally excluded — the pyramid operates
    at summary granularity, not per-doc detail.
    """
    parts: list[str] = []
    parts.append(f"Cluster {cr.cluster_id} — {len(cr.file_ids)} documents")
    if cr.narrative:
        parts.append("Narrative:\n" + cr.narrative.strip())
    if cr.error:
        parts.append(f"Cluster error (partial / failed): {cr.error}")
    batch = cr.batch_result or {}
    ci = batch.get("cross_document_intelligence") or {}
    stats = ci.get("statistical_summary") or {}
    fdist = stats.get("field_distributions") or {}
    if fdist:
        parts.append(
            "Field distributions (top 10):\n"
            + json.dumps(
                dict(list(fdist.items())[:10]), default=str, indent=1,
            )
        )
    insights = ci.get("insights") or {}
    if insights:
        parts.append(
            "Cross-doc insights:\n"
            + json.dumps(insights, default=str, indent=1)[:1500]
        )
    flags = batch.get("consistency_flags") or []
    if flags:
        parts.append(
            "Top consistency flags:\n"
            + json.dumps(flags[:5], default=str, indent=1)
        )
    body = "\n\n".join(parts)
    # Cap per-synthetic-doc at 3000 chars so 500 clusters × 3KB =
    # 1.5MB of prompt input — well within the pyramid second-pass
    # extractor's per-doc 40K char budget.
    return body[:3000]


async def _pyramid_reduce(
    *,
    cluster_results: list[ClusterResult],
    instruction: str,
    ctx,
    depth: int,
    corpus_stream_id: str | None,
) -> dict[str, Any]:
    """Tier E2 second-pass reduce.

    Turn each successful cluster's narrative + stats into a synthetic
    document, feed the set through a fresh ``run_batch_pipeline``
    call — which re-clusters the meta-docs, re-extracts per synthetic
    doc, and aggregates. The returned aggregate is attached to the
    corpus result under ``pyramid_aggregate`` so the reviewer gets
    BOTH the flat cluster-level aggregate AND the pyramid-level
    synthesis.

    Recurses up to ``_PYRAMID_MAX_DEPTH`` levels. At 500 clusters,
    one level typically collapses to 3–5 meta-clusters — enough for
    the final artifact renderer to quote directly.
    """
    if depth >= _PYRAMID_MAX_DEPTH:
        return {}

    # Build synthetic docs from successful clusters only — a failed
    # cluster has nothing to synthesise.
    synthetic_content: dict[str, str] = {}
    synthetic_file_ids: list[str] = []
    for cr in cluster_results:
        if cr.error and not cr.batch_result:
            continue
        body = _serialise_cluster_for_pyramid(cr)
        if not body:
            continue
        synth_id = f"synthetic_cluster_{cr.cluster_id}"
        synthetic_content[synth_id] = body
        synthetic_file_ids.append(synth_id)

    if not synthetic_file_ids:
        return {}

    # Each pyramid pass gets its own BatchRunRow for durability +
    # observability. Use a disposable fresh row — corpus-level
    # accounting already happens on CorpusRunRow.
    from cyrenza.models import BatchRunRow
    from cyrenza.tools.batch.orchestrator import (
        IntegrityGateFailure,
        OrchestratorContext,
        run_batch_pipeline,
    )
    pyramid_meta_run = BatchRunRow(
        id=str(uuid.uuid4()),
        tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
        user_id=ctx.user_id, conversation_id=ctx.conversation_id,
        status="processing", attempts=1,
        payload={
            "file_ids": synthetic_file_ids,
            "instruction": instruction,
            "generate_spreadsheet": False,
            "pyramid_depth": depth,
        },
        agent_context={
            "agent_name": ctx.agent_name,
            "agent_industry": ctx.agent_industry,
            "agent_prompt": ctx.agent_prompt,
        },
    )
    ctx.db.add(pyramid_meta_run)
    await ctx.db.flush()

    pyramid_ctx = OrchestratorContext(
        tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
        user_id=ctx.user_id, conversation_id=ctx.conversation_id,
        message_id=ctx.message_id,
        db=ctx.db, redis=ctx.redis,
        agent_prompt=ctx.agent_prompt, agent_name=ctx.agent_name,
        agent_industry=ctx.agent_industry,
        tool_results_this_turn={},
        emit_progress=ctx.emit_progress,
    )

    try:
        result = await run_batch_pipeline(
            batch_run_id=pyramid_meta_run.id, ctx=pyramid_ctx,
            file_ids=synthetic_file_ids, instruction=instruction,
            generate_spreadsheet=False,
            synthetic_content=synthetic_content,
        )
        pyramid_meta_run.status = "completed"
        pyramid_meta_run.result_data = result
        await ctx.db.flush()
        return {
            "meta_batch_run_id": pyramid_meta_run.id,
            "depth": depth,
            "synthetic_doc_count": len(synthetic_file_ids),
            "meta_aggregate": result.get("cross_document_intelligence") or {},
            "meta_total_processed": result.get("total_processed") or 0,
        }
    # rationale: pyramid is best-effort — a failed second-pass must
    # not break the outer aggregate path. The flat cluster aggregate
    # still ships.
    except (IntegrityGateFailure, Exception) as exc:
        pyramid_meta_run.status = "failed"
        pyramid_meta_run.last_error = str(exc)[:500]
        try:
            await ctx.db.flush()
        # rationale: row-update best-effort during failure path
        except Exception:
            pass
        logger.warning(
            "corpus_pyramid_reduce_failed",
            depth=depth, error=str(exc)[:300],
        )
        return {
            "meta_batch_run_id": pyramid_meta_run.id,
            "depth": depth,
            "error": str(exc)[:300],
        }


async def _emit_corpus_progress(
    *, redis, stream_id: str | None,
    event_type: str, data: dict[str, Any] | None = None,
) -> None:
    """Tier E4 — direct XADD to the corpus run's own SSE stream.

    Bypasses the buffered ``emit_progress`` queue that the chat
    stream layer wires up so corpus events arrive live to any client
    subscribed via ``/v1/batches/{stream_id}/events``. Safe no-op
    when ``stream_id`` is None (stream wasn't initialised — e.g.
    scheduler-recovery path).
    """
    if not stream_id or redis is None:
        return
    try:
        from cyrenza.pipeline.sse_accumulator import xadd_external_event
        await xadd_external_event(
            redis, stream_id=stream_id,
            event_type=event_type, data=data or {},
        )
    # rationale: corpus progress events are best-effort; a dropped
    # progress emit must not break the pipeline.
    except Exception as exc:
        logger.debug(
            "corpus_progress_emit_failed",
            event_type=event_type, stream_id=stream_id,
            error=str(exc)[:200],
        )


async def run_hierarchical_batch(
    *, file_ids: list[str], instruction: str, ctx,
    session_factory=None, corpus_stream_id: str | None = None,
    corpus_run_id: str | None = None,
    clustering_mode: str = "semantic",
) -> CorpusResult:
    """Corpus-scale entry point. ``ctx`` is an
    :class:`~cyrenza.tools.batch.orchestrator.OrchestratorContext` so
    the tool (live SSE) and worker (recovery) paths share one shape.

    ``corpus_stream_id`` (Tier E4) — when supplied, the orchestrator
    emits progress events directly to ``sse:stream:{corpus_stream_id}``
    so a FE subscribed via the ``/v1/batches/.../events`` resume
    endpoint sees cluster-level progress live. None disables emission
    (recovery path, tests).

    ``corpus_run_id`` (Tier E2) — links the corpus DOCX artifact's
    metadata to its parent :class:`~cyrenza.models.CorpusRunRow` and
    the cluster ``BatchRunRow`` chain. None disables artifact render
    (recovery path, tests).

    ``clustering_mode`` (Tier E6) — ``"semantic"`` (default,
    embedding-based k-means) or ``"temporal"`` (chronological windows
    by ``created_at``). Temporal mode is the right pick for legal
    discovery sets spanning years where document age matters more than
    topic.
    """
    settings = get_settings()
    industry = ctx.agent_industry or "unknown"
    total_documents = len(file_ids)
    record_corpus_total_documents(count=total_documents, agent_industry=industry)

    await _emit_corpus_progress(
        redis=getattr(ctx, "redis", None),
        stream_id=corpus_stream_id,
        event_type="corpus_started",
        data={"total_documents": total_documents, "agent_industry": industry},
    )

    if not file_ids:
        await _emit_corpus_progress(
            redis=getattr(ctx, "redis", None),
            stream_id=corpus_stream_id,
            event_type="corpus_completed",
            data={"cluster_count": 0, "reason": "empty_file_ids"},
        )
        return CorpusResult(
            total_documents=0, cluster_count=0, recursion_depth=1,
            clusters=[], aggregate=_aggregate_cluster_findings([]),
        )

    timings: dict[str, float] = {}

    # Cluster.
    t0 = time.monotonic()
    clusters_ids = await cluster_documents(
        file_ids=file_ids,
        tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
        db=ctx.db, clustering_mode=clustering_mode,
    )
    timings["cluster_ms"] = round((time.monotonic() - t0) * 1000, 1)
    cluster_count = len(clusters_ids)
    record_corpus_cluster_count(
        count=cluster_count, agent_industry=industry,
    )
    logger.info(
        "corpus_clustered",
        total=total_documents, clusters=cluster_count,
        cluster_ms=timings["cluster_ms"],
    )
    await _emit_corpus_progress(
        redis=getattr(ctx, "redis", None),
        stream_id=corpus_stream_id,
        event_type="corpus_clustering_done",
        data={"cluster_count": cluster_count, "cluster_ms": timings["cluster_ms"]},
    )

    # Map: run each cluster through batch_process with bounded concurrency.
    t0 = time.monotonic()
    sem = asyncio.Semaphore(settings.corpus_cluster_concurrency)
    clusters_done = {"n": 0}
    clusters_lock = asyncio.Lock()

    async def _guarded(cid: int, fids: list[str]) -> ClusterResult:
        async with sem:
            result = await _run_one_cluster(
                cluster_id=cid, file_ids=fids, instruction=instruction,
                ctx=ctx, session_factory=session_factory,
            )
        # Emit outside the per-cluster semaphore so a slow emit
        # doesn't starve the next cluster's dispatch.
        async with clusters_lock:
            clusters_done["n"] += 1
            done_count = clusters_done["n"]
        await _emit_corpus_progress(
            redis=getattr(ctx, "redis", None),
            stream_id=corpus_stream_id,
            event_type="cluster_done",
            data={
                "cluster_id": cid,
                "file_count": len(fids),
                "batch_run_ids": result.batch_run_ids,
                "error": result.error,
                "done_count": done_count,
                "total_clusters": cluster_count,
            },
        )
        return result

    cluster_results: list[ClusterResult] = await asyncio.gather(
        *[_guarded(cid, fids) for cid, fids in enumerate(clusters_ids)],
    )
    timings["map_ms"] = round((time.monotonic() - t0) * 1000, 1)

    # Tier E1 — per-cluster narrative pass. One LLM call per cluster
    # with bounded concurrency (reuses corpus_cluster_concurrency).
    # Narratives are additive — every failure path yields an empty
    # string so the aggregate still ships.
    t0 = time.monotonic()
    narrative_sem = asyncio.Semaphore(settings.corpus_cluster_concurrency)

    async def _narrate(cr: ClusterResult) -> None:
        if cr.error or not cr.batch_result:
            return
        from cyrenza.tools.batch.cluster_narrative import summarise_cluster
        async with narrative_sem:
            cr.narrative = await summarise_cluster(
                cluster_id=cr.cluster_id,
                file_count=len(cr.file_ids),
                batch_result=cr.batch_result,
                agent_prompt=ctx.agent_prompt or "",
                agent_industry=industry,
            )

    await asyncio.gather(
        *[_narrate(cr) for cr in cluster_results], return_exceptions=True,
    )
    timings["narrative_ms"] = round((time.monotonic() - t0) * 1000, 1)

    # Reduce.
    await _emit_corpus_progress(
        redis=getattr(ctx, "redis", None),
        stream_id=corpus_stream_id,
        event_type="corpus_reducing",
        data={"cluster_count": cluster_count},
    )
    t0 = time.monotonic()
    aggregate = _aggregate_cluster_findings(cluster_results)
    timings["reduce_ms"] = round((time.monotonic() - t0) * 1000, 1)

    # Tier E3 — entity-graph enrichment. Cheap SQL aggregation over
    # DocumentEntityMentionRow for the input file_ids. Best-effort:
    # any failure falls back to empty list so downstream artifact
    # render still happens.
    top_entities: list[dict[str, Any]] = []
    try:
        from cyrenza.knowledge.document_graph import (
            top_entities_across_documents,
        )
        t0 = time.monotonic()
        top_entities = await top_entities_across_documents(
            file_ids=file_ids, tenant_id=ctx.tenant_id, db=ctx.db,
            limit=50, min_mentions=2,
        )
        timings["entity_enrichment_ms"] = round(
            (time.monotonic() - t0) * 1000, 1,
        )
        if top_entities:
            aggregate["top_entities"] = top_entities
    # rationale: entity enrichment is additive — failure never blocks
    # the aggregate path.
    except Exception as exc:
        logger.debug(
            "corpus_top_entities_failed",
            error=str(exc)[:200], file_count=len(file_ids),
        )

    # Tier E2 — pyramid synthesis. Past the pyramid threshold the flat
    # aggregate stops being readable, so we run a second-pass reduce
    # over cluster narratives. Best-effort: any failure falls back to
    # the flat aggregate without breaking the outer path.
    recursion_depth = 1
    if _should_recurse(cluster_count):
        t0 = time.monotonic()
        pyramid_result = await _pyramid_reduce(
            cluster_results=cluster_results,
            instruction=instruction,
            ctx=ctx, depth=1,
            corpus_stream_id=corpus_stream_id,
        )
        timings["pyramid_ms"] = round((time.monotonic() - t0) * 1000, 1)
        if pyramid_result:
            aggregate["pyramid"] = pyramid_result
            recursion_depth = 2
    record_corpus_recursion_depth(
        depth=recursion_depth, agent_industry=industry,
    )

    # Tier E2 — render the reviewer-facing DOCX. Best-effort: a
    # synthesis / render failure degrades to aggregate-only; the
    # corpus run still ships.
    corpus_artifact_id: str | None = None
    corpus_artifact_url: str | None = None
    corpus_artifact_error: str | None = None
    if corpus_stream_id and cluster_count > 0 and corpus_run_id:
        t0 = time.monotonic()
        from cyrenza.tools.batch.corpus_artifact import (
            render_corpus_artifact,
        )
        (
            corpus_artifact_id, corpus_artifact_url, corpus_artifact_error,
        ) = await render_corpus_artifact(
            corpus_run_id=corpus_run_id,
            stream_id=corpus_stream_id,
            total_documents=total_documents,
            cluster_count=cluster_count,
            recursion_depth=recursion_depth,
            aggregate=aggregate,
            cluster_narratives=aggregate.get("cluster_narratives") or [],
            timings_ms=timings,
            budget_usd_approved=None,
            ctx=ctx,
            instruction=instruction,
            top_entities=top_entities,
        )
        timings["artifact_ms"] = round((time.monotonic() - t0) * 1000, 1)
        if corpus_artifact_id:
            aggregate["corpus_artifact"] = {
                "artifact_id": corpus_artifact_id,
                "download_url": corpus_artifact_url,
            }
            await _emit_corpus_progress(
                redis=getattr(ctx, "redis", None),
                stream_id=corpus_stream_id,
                event_type="corpus_artifact_ready",
                data={
                    "artifact_id": corpus_artifact_id,
                    "download_url": corpus_artifact_url,
                },
            )

    await _emit_corpus_progress(
        redis=getattr(ctx, "redis", None),
        stream_id=corpus_stream_id,
        event_type="corpus_completed",
        data={
            "cluster_count": cluster_count,
            "total_processed": aggregate.get("total_processed", 0),
            "recursion_depth": recursion_depth,
            "timings_ms": timings,
            "artifact_id": corpus_artifact_id,
            "artifact_error": corpus_artifact_error,
        },
    )

    return CorpusResult(
        total_documents=total_documents,
        cluster_count=cluster_count,
        recursion_depth=recursion_depth,
        clusters=cluster_results,
        aggregate=aggregate,
        timings_ms=timings,
    )


__all__ = [
    "ClusterResult",
    "CorpusResult",
    "cluster_documents",
    "run_hierarchical_batch",
]
