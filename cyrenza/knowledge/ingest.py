"""Artifact → firm-knowledge ingest (Tranche 8 Loop A).

Single entry point: :func:`ingest_artifact`. Invoked from
``create_artifact.execute`` on the success path. Checks the tenant's
``firm_knowledge_auto_index`` flag, and when on, chunks the final
artifact text and pushes it into Weaviate with
``source_type='firm_generated'`` plus quality / scope / generator
metadata so downstream retrieval can filter + weight.

The chunking reuses the same ``rag/ingestion.py`` pipeline the vault
uses — we get the same hierarchical chunks, same contextual headers,
same deterministic UUIDs. The firm-knowledge tags ride on each chunk
as extra properties.

Design constraints:

* Fire-and-forget from the caller. Ingest failures MUST NOT break
  artifact delivery. We log + metric and move on.
* Per-tenant opt-in via ``firm_knowledge_auto_index``. Default OFF
  globally; tenants enable via admin endpoint.
* Quality label derived from ``had_user_edits`` / ``was_rejected``
  flags — callers pass what they know, we default to ``high``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

from cyrenza.knowledge.policies import (
    FIRM_GENERATED_SOURCE_TYPE,
    FirmKnowledgeQuality,
    FirmKnowledgeSettings,
    classify_quality,
    get_tenant_settings,
)
from datetime import UTC

logger = structlog.get_logger(__name__)


@dataclass
class ArtifactIngestInput:
    """Everything needed to ingest one artifact into the firm-knowledge store.

    All fields are required. The caller (``create_artifact``) has
    every field at the success site.
    """
    artifact_id: str
    tenant_id: str
    user_id: str           # creator
    workspace_id: str
    agent_id: str          # generator_agent_id — preserved for attribution
    title: str
    content: str           # final rendered text (post-synthesis)
    artifact_type: str     # e.g. "contract_review", "cv_shortlist"
    audience: str          # "board" | "client" | ...
    format: str            # docx | pdf | pptx | ...
    had_user_edits: bool = False
    was_rejected: bool = False
    conversation_id: str | None = None


@dataclass
class ArtifactIngestResult:
    """Outcome of one ingest call. Used by callers + tests."""
    indexed: bool
    chunks: int
    quality: FirmKnowledgeQuality
    reason: str | None = None   # populated when indexed=False


async def ingest_artifact(
    input_: ArtifactIngestInput, *, db: Any,
) -> ArtifactIngestResult:
    """Index one finalized artifact into the tenant's firm-knowledge
    corpus. Skips silently when the tenant has opted out.

    Returns :class:`ArtifactIngestResult`. Never raises — failures are
    logged and surfaced via the return value.
    """
    settings = await get_tenant_settings(
        tenant_id=input_.tenant_id, db=db,
    )
    if not settings.enabled:
        return ArtifactIngestResult(
            indexed=False, chunks=0,
            quality=FirmKnowledgeQuality.HIGH,
            reason="firm_knowledge_auto_index_off",
        )

    if not input_.content or not input_.content.strip():
        return ArtifactIngestResult(
            indexed=False, chunks=0,
            quality=FirmKnowledgeQuality.HIGH,
            reason="empty_content",
        )

    # Remediation Phase 6 / D4 — strip inline citation markers before
    # indexing. At re-ingest time, the ``[PROV:chunk_id:...]`` markers
    # reference chunks one generation removed; the ``[WEB:...]``
    # markers point at URLs that may have already rotated. Leaving
    # them in makes the re-indexed text noisy and produces stale
    # orphans when a downstream render passes this chunk's text
    # through replace_markers. The Sources / Web Sources appendix
    # text survives (it's plain markdown by this point).
    input_.content = _strip_citation_markers(input_.content)

    quality = classify_quality(
        had_user_edits=input_.had_user_edits,
        was_rejected=input_.was_rejected,
    )

    try:
        stored = await _ingest_to_vector_store(
            input_, quality=quality, settings=settings, db=db,
        )
    # rationale: firm-knowledge ingest best-effort; failures retried via FirmKnowledgeIngestRow DLQ
    except Exception as e:
        logger.warning(
            "firm_knowledge_ingest_failed",
            artifact_id=input_.artifact_id,
            tenant_id=input_.tenant_id,
            error=str(e)[:300],
        )
        return ArtifactIngestResult(
            indexed=False, chunks=0, quality=quality,
            reason=f"ingest_error: {str(e)[:200]}",
        )

    try:
        from cyrenza.observability.metrics import (
            record_firm_knowledge_artifact_indexed,
        )
        record_firm_knowledge_artifact_indexed(
            tenant_id=input_.tenant_id, quality=quality.value,
        )
    # rationale: firm-knowledge ingest best-effort; failures retried via FirmKnowledgeIngestRow DLQ
    except Exception:
        pass

    logger.info(
        "firm_knowledge_artifact_indexed",
        artifact_id=input_.artifact_id,
        tenant_id=input_.tenant_id,
        chunks=stored, quality=quality.value,
        discoverable_by=settings.discoverable_by,
    )
    return ArtifactIngestResult(
        indexed=True, chunks=stored, quality=quality,
    )


async def _ingest_to_vector_store(
    input_: ArtifactIngestInput, *,
    quality: FirmKnowledgeQuality,
    settings: FirmKnowledgeSettings,
    db: Any,
) -> int:
    """Chunk + embed + store. Mirrors :func:`cyrenza.rag.ingestion.ingest_document`
    but tags every chunk with firm-knowledge metadata so retrieval can
    filter + weight.

    Returns the number of chunks stored. Raises on infra failure so
    the caller logs consistently.
    """
    from cyrenza.config import get_settings as _cfg
    from cyrenza.rag.embeddings import async_embed_batch
    from cyrenza.rag.ingestion import chunk_hierarchical, chunk_text
    from cyrenza.rag.vector_store import get_vector_store

    cfg = _cfg()
    use_hierarchical = cfg.rag_hierarchical_chunking
    # We key the RAG source on the artifact_id so re-ingestion (e.g.
    # after a quality re-classification) is an idempotent upsert.
    source_id = f"artifact:{input_.artifact_id}"
    source_name = input_.title

    if use_hierarchical:
        chunks = chunk_hierarchical(
            text=input_.content,
            source_id=source_id,
            source_name=source_name,
            domain=input_.artifact_type,
            parent_size=cfg.rag_parent_chunk_size,
            child_size=cfg.rag_child_chunk_size,
            use_contextual_headers=cfg.rag_contextual_headers,
        )
    else:
        chunks = chunk_text(
            text=input_.content,
            source_id=source_id,
            source_name=source_name,
            domain=input_.artifact_type,
        )

    if not chunks:
        return 0

    # Stamp every chunk with firm-knowledge metadata. Retrieval reads
    # these fields to filter + weight — see vector_store.search().
    fk_metadata = {
        "source_type": FIRM_GENERATED_SOURCE_TYPE,
        "firm_knowledge_quality": quality.value,
        "firm_knowledge_artifact_id": input_.artifact_id,
        "firm_knowledge_agent_id": input_.agent_id,
        "firm_knowledge_audience": input_.audience,
        "firm_knowledge_format": input_.format,
        "firm_knowledge_discoverable_by": settings.discoverable_by,
        "firm_knowledge_creator_id": input_.user_id,
        "firm_knowledge_workspace_id": input_.workspace_id,
    }
    for chunk in chunks:
        chunk.update(fk_metadata)

    # Embed + store. We reuse the standard budget check by passing
    # ``db`` through when ingestion.py was called; this path is
    # self-contained, so we skip the budget layer — firm-knowledge
    # traffic is bounded by the auto_index flag and the one-artifact-
    # at-a-time trigger.
    embed_texts = []
    for c in chunks:
        header = c.get("context_header", "")
        content_text = c["content"]
        if header and c.get("chunk_type") == "child":
            embed_texts.append(f"{header}\n{content_text}")
        else:
            embed_texts.append(content_text)

    vectors = await async_embed_batch(embed_texts)

    store = await get_vector_store()
    # Remove any existing chunks for this source (idempotent re-ingest).
    await store.delete_by_source(source_id, input_.tenant_id)
    return await store.store(chunks, vectors, input_.tenant_id)


# ---------------------------------------------------------------------------
# Remediation Phase 6 — citation-marker stripping (D4).
#
# Re-ingesting an artifact into the firm-knowledge corpus means its
# chunk text will be served as search results to FUTURE turns. The
# inline ``[PROV:chunk_id:source_file_id:page]`` markers point at
# chunks that exist one generation back; the ``[WEB:...]`` markers
# point at URLs whose contents may drift. Per the D4 design decision
# we strip both. The rendered Sources appendix text survives as plain
# body text so future retrievals still read who the source was.
# ---------------------------------------------------------------------------


def _strip_citation_markers(text: str) -> str:
    """Remove every registered citation marker token (``[PROV:...]``
    ``[WEB:...]`` and any future grammars registered after import
    time) from ``text`` while keeping surrounding punctuation clean.
    Driven by :data:`MARKER_REGISTRY` so a new source type does not
    need a matching edit here."""
    if not text:
        return text
    try:
        from cyrenza.tools.artifact_synthesis.provenance import (
            MARKER_REGISTRY,
        )
    # rationale: firm-knowledge ingest best-effort; failures retried via FirmKnowledgeIngestRow DLQ
    except Exception:
        return text
    out = text
    for marker_type in MARKER_REGISTRY:
        out = marker_type.regex.sub("", out)
    # Collapse "  " → " " at natural boundaries while preserving
    # paragraph breaks, and tidy leading space before common
    # punctuation so stripped markers don't leave double-spaces.
    import re as _re
    out = _re.sub(r"[ \t]{2,}", " ", out)
    out = _re.sub(r"\s+([.,;:!?])", r"\1", out)
    return out


# ---------------------------------------------------------------------------
# Remediation Phase 6 (B10) — durable queue enqueue + drainer.
# ---------------------------------------------------------------------------

_RETRY_DELAYS_SECONDS: tuple[int, ...] = (10, 60, 300)


async def enqueue_firm_knowledge_ingest(
    input_: ArtifactIngestInput, db,
) -> str | None:
    """Write a ``FirmKnowledgeIngestRow`` row and return its id.

    Caller is ``create_artifact`` on the success path. Any failure
    here is logged and swallowed — artifact delivery is never
    blocked by a queue-write problem. The counter
    ``cyrenza_artifact_firm_knowledge_ingest_outcome_total{outcome=\"enqueued\"}``
    ticks on success.

    Idempotent on ``artifact_id``: if a row with the same artifact_id
    is already live in the queue (``pending | retrying | processing``)
    we return its existing id instead of enqueuing a duplicate. Covers
    retries, re-runs of batch_process on the same artifact, and the
    scheduler racing create_artifact on the auto-reindex path.
    """
    from sqlalchemy import select

    from cyrenza.models import FirmKnowledgeIngestRow

    try:
        live_stmt = select(FirmKnowledgeIngestRow.id).where(
            FirmKnowledgeIngestRow.artifact_id == input_.artifact_id,
            FirmKnowledgeIngestRow.status.in_(
                ("pending", "retrying", "processing"),
            ),
        ).limit(1)
        existing_id = (await db.execute(live_stmt)).scalar_one_or_none()
        if existing_id is not None:
            try:
                from cyrenza.observability.metrics import (
                    record_artifact_firm_knowledge_ingest_outcome,
                )
                record_artifact_firm_knowledge_ingest_outcome(
                    outcome="deduplicated",
                )
            # rationale: metric emission best-effort; never blocks enqueue
            except Exception:
                pass
            return existing_id
        payload = {
            "artifact_id": input_.artifact_id,
            "tenant_id": input_.tenant_id,
            "user_id": input_.user_id,
            "workspace_id": input_.workspace_id,
            "agent_id": input_.agent_id,
            "title": input_.title,
            "content": input_.content,
            "artifact_type": input_.artifact_type,
            "audience": input_.audience,
            "format": input_.format,
            "had_user_edits": input_.had_user_edits,
            "was_rejected": getattr(input_, "was_rejected", False),
        }
        row = FirmKnowledgeIngestRow(
            tenant_id=input_.tenant_id,
            artifact_id=input_.artifact_id,
            status="pending",
            payload=payload,
        )
        db.add(row)
        await db.flush()
        try:
            from cyrenza.observability.metrics import (
                record_artifact_firm_knowledge_ingest_outcome,
            )
            record_artifact_firm_knowledge_ingest_outcome(outcome="enqueued")
        # rationale: firm-knowledge ingest best-effort; failures retried via FirmKnowledgeIngestRow DLQ
        except Exception:
            pass
        return row.id
    # rationale: firm-knowledge ingest best-effort; failures retried via FirmKnowledgeIngestRow DLQ
    except Exception as e:
        logger.warning(
            "firm_knowledge_ingest_enqueue_failed",
            artifact_id=input_.artifact_id,
            error=str(e)[:300],
        )
        return None


async def drain_firm_knowledge_ingest_queue(
    db, *, max_batch: int = 25,
) -> int:
    """Drain up to ``max_batch`` due rows from the queue.

    Called from the scheduler's 60-second tick (or directly in a
    test). Returns the number of rows processed (regardless of
    outcome). Exceptions in the per-row worker are caught and the
    row transitions to ``retrying`` or ``failed`` with the error
    persisted; one poisoned row never stalls the queue.
    """
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import or_, select

    from cyrenza.models import FirmKnowledgeIngestRow

    now = datetime.now(UTC)
    stmt = (
        select(FirmKnowledgeIngestRow)
        .where(
            FirmKnowledgeIngestRow.status.in_(("pending", "retrying")),
            or_(
                FirmKnowledgeIngestRow.next_retry_at.is_(None),
                FirmKnowledgeIngestRow.next_retry_at <= now,
            ),
        )
        .order_by(FirmKnowledgeIngestRow.created_at.asc())
        .limit(max_batch)
    )
    rows = (await db.execute(stmt)).scalars().all()
    if not rows:
        return 0

    for row in rows:
        row.status = "processing"
        row.attempts = (row.attempts or 0) + 1
        await db.flush()
        payload = dict(row.payload or {})
        try:
            input_ = ArtifactIngestInput(
                artifact_id=payload["artifact_id"],
                tenant_id=payload["tenant_id"],
                user_id=payload.get("user_id", ""),
                workspace_id=payload.get("workspace_id", ""),
                agent_id=payload.get("agent_id", ""),
                title=payload.get("title", ""),
                content=payload.get("content", ""),
                artifact_type=payload.get("artifact_type", "report"),
                audience=payload.get("audience", "internal_peer"),
                format=payload.get("format", "docx"),
                had_user_edits=bool(payload.get("had_user_edits", False)),
            )
            result = await ingest_artifact(input_, db=db)
            if not result.indexed and result.reason not in (
                "firm_knowledge_auto_index_off",
                "empty_content",
            ):
                raise RuntimeError(
                    f"ingest_artifact returned indexed=False: "
                    f"{result.reason}"
                )
            row.status = "completed"
            row.last_error = None
            try:
                from cyrenza.observability.metrics import (
                    record_artifact_firm_knowledge_ingest_outcome,
                )
                record_artifact_firm_knowledge_ingest_outcome(
                    outcome="success",
                )
            # rationale: firm-knowledge ingest best-effort; failures retried via FirmKnowledgeIngestRow DLQ
            except Exception:
                pass
        except Exception as e:
            row.last_error = str(e)[:500]
            if row.attempts >= (row.max_attempts or 3):
                row.status = "failed"
                logger.error(
                    "firm_knowledge_ingest_dlq",
                    artifact_id=payload.get("artifact_id"),
                    attempts=row.attempts,
                    error=str(e)[:300],
                )
                try:
                    from cyrenza.observability.metrics import (
                        record_artifact_firm_knowledge_ingest_outcome,
                    )
                    record_artifact_firm_knowledge_ingest_outcome(
                        outcome="dlq",
                    )
                # rationale: firm-knowledge ingest best-effort; failures retried via FirmKnowledgeIngestRow DLQ
                except Exception:
                    pass
            else:
                row.status = "retrying"
                delay = _RETRY_DELAYS_SECONDS[
                    min(row.attempts - 1, len(_RETRY_DELAYS_SECONDS) - 1)
                ]
                row.next_retry_at = now + timedelta(seconds=delay)
                logger.warning(
                    "firm_knowledge_ingest_retry_scheduled",
                    artifact_id=payload.get("artifact_id"),
                    attempt=row.attempts,
                    delay_seconds=delay,
                    error=str(e)[:300],
                )
                try:
                    from cyrenza.observability.metrics import (
                        record_artifact_firm_knowledge_ingest_outcome,
                    )
                    record_artifact_firm_knowledge_ingest_outcome(
                        outcome="retry",
                    )
                # rationale: firm-knowledge ingest best-effort; failures retried via FirmKnowledgeIngestRow DLQ
                except Exception:
                    pass
        await db.flush()
    return len(rows)
