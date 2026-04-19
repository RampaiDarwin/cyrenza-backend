"""Pure-function helpers extracted from
:mod:`cyrenza.tools.vault_analyze_corpus` (PR4.E3).

Keeps the tool module under the Core Principle #5 300-line limit
without changing behaviour. Same extraction pattern as the
``_artifact_*`` private helpers under ``tools/``.
"""

from __future__ import annotations

from typing import Any


def build_corpus_success_payload(
    *,
    corpus,  # cyrenza.tools.batch.hierarchical.HierarchicalBatchResult
    corpus_run_id: str,
    corpus_stream_id: str,
) -> dict[str, Any]:
    """Project the corpus orchestration result into the dict shape
    the agent sees on ``ToolResult.data``.

    Per-cluster summaries are flattened to the four fields the agent
    needs to narrate the result; the full ``batch_result`` (which can
    be huge) is intentionally NOT echoed inline — the agent inspects
    individual clusters via the ``batch_run_ids`` if needed.
    """
    return {
        "corpus_run_id": corpus_run_id,
        "total_documents": corpus.total_documents,
        "cluster_count": corpus.cluster_count,
        "recursion_depth": corpus.recursion_depth,
        "aggregate": corpus.aggregate,
        "clusters": [
            {
                "cluster_id": cr.cluster_id,
                "file_count": len(cr.file_ids),
                "batch_run_ids": cr.batch_run_ids,
                "error": cr.error,
                "narrative": cr.narrative,
                "total_processed": (
                    (cr.batch_result or {}).get("total_processed", 0)
                    if cr.batch_result else 0
                ),
                "total_failed": (
                    (cr.batch_result or {}).get("total_failed", 0)
                    if cr.batch_result else 0
                ),
            }
            for cr in corpus.clusters
        ],
        "timings_ms": corpus.timings_ms,
        # Tier E4 — FE subscribes here for live progress.
        "stream_id": corpus_stream_id,
        "stream_url": f"/v1/batches/{corpus_stream_id}/events",
    }


def build_corpus_run_completion_state(corpus) -> dict[str, Any]:
    """Project the corpus result into the ``CorpusRunRow.result_data``
    JSONB column. Smaller than the agent-facing payload — only the
    rollup fields persist; per-cluster details are stored on the
    individual ``BatchRunRow`` rows."""
    return {
        "total_documents": corpus.total_documents,
        "cluster_count": corpus.cluster_count,
        "recursion_depth": corpus.recursion_depth,
        "aggregate": corpus.aggregate,
        "timings_ms": corpus.timings_ms,
    }
