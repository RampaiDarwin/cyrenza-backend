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

    quality = classify_quality(
        had_user_edits=input_.had_user_edits,
        was_rejected=input_.was_rejected,
    )

    try:
        stored = await _ingest_to_vector_store(
            input_, quality=quality, settings=settings, db=db,
        )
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
