"""Tier E2 #E2.4 — corpus-level DOCX deliverable renderer.

After the hierarchical pipeline produces its aggregate + per-cluster
narratives + optional pyramid synthesis, this module turns the
structured result into a **reviewer-facing DOCX** using the existing
``synthesize_artifact`` engine + ``_create_docx`` renderer.

Why a dedicated module:

* ``create_artifact`` is an agent-facing tool — invoking it
  programmatically would drag in ToolContext shape quirks,
  template-override resolution, branding lookup, etc. We only need
  the narrow happy-path: spec → synthesis → DOCX bytes → store +
  persist + enqueue.
* The corpus run has already paid for per-cluster narratives; the
  DOCX pass is the *aggregation* synthesis, not a fresh analysis.
  Reviewer is skipped — corpus artifacts are internal deliverables,
  not tenant-reviewable work product.
* Idempotent enough to re-render if the first pass integrity-fails
  (the artifact_id is fresh each time).

Best-effort: every failure path returns ``(None, None, str)`` with
the failure reason. The outer corpus run completes regardless —
losing the DOCX is a downgrade, not a break.
"""

from __future__ import annotations

import json
import uuid as _uuid
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# Cap on findings text per section — keeps the synthesis prompt
# bounded even for 500-cluster runs. 3000 chars ≈ 750 tokens, so 6
# findings fields × 3000 = ~4500 tokens of findings + the template
# + instruction overhead stays under 10K input tokens.
_FINDINGS_CAP_CHARS = 3000


def _build_findings(
    *, total_documents: int, cluster_count: int,
    aggregate: dict[str, Any],
    cluster_narratives: list[dict[str, Any]],
    recursion_depth: int,
    timings_ms: dict[str, float],
    corpus_run_id: str, stream_id: str,
    budget_usd_approved: float | None,
    top_entities: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble the ``findings`` dict the synthesis engine expects.

    Each top-level key maps to one of the template's sections (see
    ``template_specs/corpus_analysis.yaml``). The synthesis engine
    uses these as authoritative source material for the generated
    prose — it does not invent facts outside them.
    """
    themes = aggregate.get("themes") or {}
    top_flags = aggregate.get("top_flags") or []
    numeric_presence = aggregate.get("numeric_field_presence") or {}

    # Cluster summaries — top 10 by file_count when we have more than 10.
    top_clusters = sorted(
        cluster_narratives,
        key=lambda c: -int(c.get("file_count") or 0),
    )[:10]

    executive_summary_input = {
        "total_documents": total_documents,
        "cluster_count": cluster_count,
        "themes": {
            k: v[:5] for k, v in themes.items() if v
        },
        "flag_count": aggregate.get("flag_count", 0),
        "budget_usd_approved": budget_usd_approved,
    }

    corpus_overview_input = {
        "total_documents": total_documents,
        "total_processed": aggregate.get("total_processed", 0),
        "total_failed": aggregate.get("total_failed", 0),
        "cluster_count": cluster_count,
        "recursion_depth": recursion_depth,
        "timings_ms": timings_ms,
        "numeric_field_presence": numeric_presence,
    }

    key_themes_input = {
        "patterns": (themes.get("patterns") or [])[:30],
        "anomalies": (themes.get("anomalies") or [])[:30],
        "recommendations": (themes.get("recommendations") or [])[:30],
    }

    top_flags_input = {
        "count": aggregate.get("flag_count", 0),
        "samples": top_flags[:20],
    }

    cluster_summaries_input = [
        {
            "cluster_id": c.get("cluster_id"),
            "file_count": c.get("file_count"),
            "narrative": (c.get("narrative") or "")[:_FINDINGS_CAP_CHARS],
            "batch_run_ids": c.get("batch_run_ids") or [],
        }
        for c in top_clusters
    ]

    findings: dict[str, Any] = {
        "executive_summary": executive_summary_input,
        "corpus_overview": corpus_overview_input,
        "key_themes": key_themes_input,
        "top_flags": top_flags_input,
        "cluster_summaries": cluster_summaries_input,
        "appendix": {
            "corpus_run_id": corpus_run_id,
            "stream_id": stream_id,
            "cluster_batch_run_ids_count": sum(
                len(c.get("batch_run_ids") or []) for c in cluster_narratives
            ),
            "timings_ms": timings_ms,
            "budget_usd_approved": budget_usd_approved,
            "pyramid": (aggregate.get("pyramid") or {}),
        },
    }
    if top_entities:
        findings["top_entities"] = top_entities[:50]
    return findings


def _render_docx_from_synthesis(
    *, synthesis_result, title: str, corpus_run_id: str,
) -> bytes:
    """Convert a :class:`SynthesisResult` into DOCX bytes.

    Reuses ``create_artifact._create_docx`` — the renderer expects a
    list of ``{heading, body}`` dicts, which is exactly what the
    engine emits on ``synthesis_result.sections``.
    """
    from cyrenza.tools.create_artifact import _create_docx

    sections = [
        {"heading": s.heading, "body": s.body}
        for s in synthesis_result.sections
    ]
    # Emit a minimal markdown overview at the top so the DOCX isn't
    # purely section-by-section. Useful for a reader scanning the
    # first page.
    content_md = f"# {title}\n\n_Corpus analysis — run {corpus_run_id[:8]}_\n\n"
    return _create_docx(
        title=title,
        content=content_md,
        sections=sections,
        branding=None,
        charts=None,
        agent_name="corpus-analyst",
        professional_format=True,
    )


async def render_corpus_artifact(
    *,
    corpus_run_id: str,
    stream_id: str,
    total_documents: int,
    cluster_count: int,
    recursion_depth: int,
    aggregate: dict[str, Any],
    cluster_narratives: list[dict[str, Any]],
    timings_ms: dict[str, float],
    budget_usd_approved: float | None,
    ctx,
    instruction: str,
    top_entities: list[dict[str, Any]] | None = None,
) -> tuple[str | None, str | None, str | None]:
    """Render the corpus-level DOCX + persist via the canonical
    artifact path. Returns ``(artifact_id, download_url, error_reason)``.

    On success: ``(id, url, None)``. On failure: ``(None, None, reason)``
    — caller (the hierarchical orchestrator) logs + carries on.
    """
    from cyrenza.knowledge.ingest import (
        ArtifactIngestInput,
        enqueue_firm_knowledge_ingest,
    )
    from cyrenza.tools._artifact_persistence import persist_artifact
    from cyrenza.tools.artifact_integrity import verify_artifact_produced
    from cyrenza.tools.artifact_synthesis.engine import synthesize_artifact
    from cyrenza.tools.artifact_synthesis.spec import (
        ArtifactSpec,
        Audience,
        Findings,
    )
    from cyrenza.vault.storage import store_artifact

    try:
        findings_dict = _build_findings(
            total_documents=total_documents,
            cluster_count=cluster_count,
            aggregate=aggregate,
            cluster_narratives=cluster_narratives,
            recursion_depth=recursion_depth,
            timings_ms=timings_ms,
            corpus_run_id=corpus_run_id, stream_id=stream_id,
            budget_usd_approved=budget_usd_approved,
            top_entities=top_entities,
        )

        title = (
            f"Corpus Analysis — {total_documents:,} documents "
            f"across {cluster_count} clusters"
        )
        spec = ArtifactSpec(
            title=title,
            format="docx",
            artifact_type="corpus_analysis",
            audience=Audience.EXECUTIVE,
            domain="general",
            findings=Findings.from_dict(findings_dict),
            narrative=(instruction or "")[:500],
            agent_name="corpus-analyst",
            tenant_id=ctx.tenant_id,
        )
        synthesis_result = await synthesize_artifact(spec)
        docx_bytes = _render_docx_from_synthesis(
            synthesis_result=synthesis_result,
            title=title, corpus_run_id=corpus_run_id,
        )

        integrity = verify_artifact_produced(
            file_bytes=docx_bytes, synthesis_used=True,
            synthesis_word_count=synthesis_result.total_words(),
            format="docx",
        )
        if not integrity.ok:
            logger.error(
                "corpus_artifact_integrity_failed",
                corpus_run_id=corpus_run_id, detail=integrity.detail,
            )
            return (None, None, f"integrity_failed: {integrity.detail}")

        artifact_id = str(_uuid.uuid4())
        filename = f"corpus_analysis_{artifact_id[:8]}.docx"
        storage_path, download_url = await store_artifact(
            artifact_id=artifact_id, filename=filename,
            content=docx_bytes, tenant_id=ctx.tenant_id,
        )

        await persist_artifact(
            ctx=ctx, artifact_id=artifact_id, title=title, fmt="docx",
            storage_path=storage_path, download_url=download_url,
            file_bytes=docx_bytes,
            content=synthesis_result.to_markdown(),
            args={
                "artifact_type": "corpus_analysis",
                "audience": Audience.EXECUTIVE,
            },
            synthesis_used=True, synthesis_result=synthesis_result,
            review_status="not_reviewed", reviewer_model_used=None,
            review_issues_payload=None, review_retry_count_value=0,
            prov_resolution_report=None,
            metadata={
                "source": "vault_analyze_corpus",
                "corpus_run_id": corpus_run_id,
                "cluster_count": cluster_count,
                "recursion_depth": recursion_depth,
                "total_documents": total_documents,
            },
        )

        await enqueue_firm_knowledge_ingest(
            ArtifactIngestInput(
                artifact_id=artifact_id, tenant_id=ctx.tenant_id,
                user_id=ctx.user_id, workspace_id=ctx.workspace_id,
                agent_id=ctx.agent_name or "corpus-analyst",
                title=title, content=synthesis_result.to_markdown(),
                artifact_type="corpus_analysis",
                audience=Audience.EXECUTIVE, format="docx",
                had_user_edits=False, was_rejected=False,
                conversation_id=ctx.conversation_id,
            ),
            db=ctx.db,
        )

        try:
            from cyrenza.observability.metrics import (
                record_corpus_artifact_rendered,
            )
            record_corpus_artifact_rendered(
                agent_industry=ctx.agent_industry or "unknown",
            )
        # rationale: metric best-effort
        except Exception:
            pass

        logger.info(
            "corpus_artifact_rendered",
            corpus_run_id=corpus_run_id,
            artifact_id=artifact_id,
            total_documents=total_documents,
            cluster_count=cluster_count,
        )
        return (artifact_id, download_url, None)
    # rationale: corpus DOCX is additive — every failure degrades to
    # a return without an artifact; the outer corpus result still
    # ships.
    except Exception as exc:
        logger.warning(
            "corpus_artifact_render_failed",
            corpus_run_id=corpus_run_id, error=str(exc)[:300],
        )
        return (None, None, str(exc)[:300])


__all__ = ["render_corpus_artifact"]
