"""Tier C1 — entity-graph retrieval for legal discovery.

During vault ingestion, a Haiku-tier classifier extracts mentions of
people, organisations, contracts, matters, and jurisdictions from
each document. Mentions land in :class:`DocumentEntityMentionRow` as
an adjacency list; the query helpers below answer:

* ``find_documents_mentioning("Acme Corp")`` — every doc in the
  tenant that mentions the entity.
* ``entities_in_document(doc_id)`` — reverse lookup.
* ``related_documents(doc_id, max_hops=2)`` — documents sharing
  entities with the given doc (graph traversal).

Mirrors :mod:`cyrenza.watchers.deadline_extraction` exactly: regex
pre-filter to skip LLM on obvious-no-entity docs, background-tier
Haiku call, structured JSON output, best-effort (all failures →
empty list + logged at debug).

ACL: the query helpers join ``VaultFileRow`` and filter on
``tenant_id``; the caller layers per-user ACL via
``cyrenza.vault.acl.apply_vault_acl`` on top when needed.
"""

from __future__ import annotations

import json
import re
import string
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import DocumentEntityMentionRow, VaultFileRow

logger = structlog.get_logger(__name__)


# Pre-filter — skip the classifier when the content clearly has no
# capitalised bigrams or legal-org suffixes. Catches most boilerplate
# and tiny docs without burning a Haiku call. Per the template in
# deadline_extraction.py, ~60% skip rate is typical.
_ENTITY_HINT_RE = re.compile(
    # Capitalised bigram ("Acme Corp", "John Smith")
    r"\b[A-Z][a-z]{1,}\s+[A-Z][a-z]{1,}\b"
    # OR legal-org suffix with preceding capitalised word
    r"|\b[A-Z][A-Za-z]+\s+(?:Inc|LLC|L\.?L\.?C\.?|Corp|Corporation|Ltd|LLP|PLC|GmbH|S\.A\.)\b"
    # OR legal matter number ("Case No. 22-cv-1234")
    r"|\b(?:Case|Matter|Docket)\s+(?:No\.?\s+)?[\dA-Z-]+\b",
)

# Accepted entity types. Anything else → "other".
_ENTITY_TYPES = frozenset({
    "person", "org", "contract", "matter", "jurisdiction",
})


@dataclass
class ExtractedEntity:
    """One entity mention pre-persistence."""
    entity_text: str             # normalised (lowercase + stripped)
    entity_text_display: str     # original casing
    entity_type: str
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_text": self.entity_text,
            "entity_text_display": self.entity_text_display,
            "entity_type": self.entity_type,
            "confidence": round(self.confidence, 2),
        }


def _normalise(text: str) -> str:
    """Lowercase + collapse whitespace + strip leading/trailing
    punctuation. Good enough for exact-match lookup without building
    a full lemmatiser."""
    t = text.strip().lower()
    t = re.sub(r"\s+", " ", t)
    t = t.strip(string.punctuation + string.whitespace)
    return t


_CLASSIFIER_SYSTEM = (
    "You are an entity extractor for legal document discovery. Read "
    "the document and extract every mentioned PERSON, ORGANISATION, "
    "CONTRACT, MATTER (case/docket), or JURISDICTION. Ignore generic "
    "nouns and boilerplate footer content.\n\n"
    "Return ONLY a fenced JSON array:\n"
    "```json\n"
    "[{\"entity_text\": \"Acme Corporation\","
    " \"entity_type\": \"org\", \"confidence\": 0.9}]\n"
    "```\n"
    "Types: person | org | contract | matter | jurisdiction. "
    "Return `[]` when the doc has no substantive entities. "
    "Confidence 0.0–1.0; skip anything below 0.5."
)


async def _classify_entities(content: str) -> list[ExtractedEntity]:
    """Haiku-tier extraction. Returns `[]` on any failure — classifier
    is best-effort infrastructure."""
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import (
        BACKGROUND_MODEL,
        get_model,
        live_equivalent_model,
    )

    try:
        # Redirect the billing-dead model id to the live equivalent so a
        # direct provider.stream() call never hits a dead provider (the
        # all-Bedrock config maps the OpenAI BACKGROUND_MODEL to Claude on
        # Bedrock). stream_with_fallback does this for the main loop.
        model = live_equivalent_model(get_model(BACKGROUND_MODEL))
        provider = get_provider(model.provider)
        user = f"Document:\n---\n{content[:20_000]}\n---"
        parts: list[str] = []
        async for event in provider.stream(
            model=model, system_prompt=_CLASSIFIER_SYSTEM,
            messages=[{"role": "user", "content": user}],
            tools=None, temperature=0.0, max_tokens=1500,
        ):
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                parts.append(event.text)
        return _parse_classifier(_strip_fence("".join(parts).strip()))
    # rationale: entity extraction is best-effort — never block ingest on a classifier failure
    except Exception as exc:
        logger.debug(
            "entity_classifier_failed", error=str(exc)[:200],
        )
        return []


_FENCE = re.compile(r"```(?:json)?\s*\n?(?P<body>.+?)\s*\n?```", re.DOTALL)


def _strip_fence(raw: str) -> str:
    m = _FENCE.search(raw)
    return m.group("body") if m else raw


def _parse_classifier(raw: str) -> list[ExtractedEntity]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    seen: set[tuple[str, str]] = set()
    out: list[ExtractedEntity] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        raw_text = str(item.get("entity_text") or "").strip()
        normalised = _normalise(raw_text)
        if not normalised or len(normalised) < 2:
            continue
        raw_type = str(item.get("entity_type") or "other").strip().lower()
        entity_type = raw_type if raw_type in _ENTITY_TYPES else "other"
        try:
            confidence = float(item.get("confidence") or 0.7)
        except (TypeError, ValueError):
            confidence = 0.7
        if confidence < 0.5:
            continue
        # Dedup within a single extraction call.
        dedup_key = (normalised, entity_type)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        out.append(ExtractedEntity(
            entity_text=normalised,
            entity_text_display=raw_text[:300],
            entity_type=entity_type,
            confidence=max(0.0, min(1.0, confidence)),
        ))
    return out


# ---------------------------------------------------------------------------
# Ingestion hook
# ---------------------------------------------------------------------------


async def extract_and_store_entities(
    *, file_row: VaultFileRow, content: str, db: AsyncSession,
) -> list[ExtractedEntity]:
    """Called from :mod:`cyrenza.vault.ingestion_task` right after a
    file is chunked + indexed. Runs the classifier (skipped via
    regex pre-filter when the doc has no obvious entity surface) and
    upserts :class:`DocumentEntityMentionRow` rows.

    Idempotent on re-ingest: replays delete prior rows for the same
    ``document_id`` before re-inserting. That means a re-extraction
    run always reflects the *current* classifier output, never
    accumulates stale mentions.
    """
    if not content or not content.strip():
        return []
    if not _ENTITY_HINT_RE.search(content[:20_000]):
        return []

    extracted = await _classify_entities(content)
    if not extracted:
        # Still clear any prior mentions — re-ingest that now finds
        # none should not leave stale rows behind.
        await db.execute(
            delete(DocumentEntityMentionRow).where(
                DocumentEntityMentionRow.document_id == file_row.id,
            )
        )
        return []

    # Replace-on-ingest: delete then insert. The unique-triple
    # constraint prevents silent duplicates if this task races itself
    # (concurrent retries on the same pending row).
    await db.execute(
        delete(DocumentEntityMentionRow).where(
            DocumentEntityMentionRow.document_id == file_row.id,
        )
    )
    for ent in extracted:
        db.add(DocumentEntityMentionRow(
            tenant_id=file_row.tenant_id,
            document_id=file_row.id,
            entity_text=ent.entity_text,
            entity_text_display=ent.entity_text_display,
            entity_type=ent.entity_type,
            confidence=ent.confidence,
        ))
    await db.flush()
    try:
        from cyrenza.observability.metrics import (
            record_document_entities_extracted,
        )
        record_document_entities_extracted(
            count=len(extracted), tenant_id=file_row.tenant_id,
        )
    # rationale: metric best-effort
    except Exception:
        pass
    return extracted


# ---------------------------------------------------------------------------
# Query API
# ---------------------------------------------------------------------------


async def find_documents_mentioning(
    *, entity: str, tenant_id: str, db: AsyncSession,
    entity_type: str | None = None, limit: int = 100,
) -> list[dict[str, Any]]:
    """Return documents that mention ``entity``. Results are ranked
    by max(confidence) and capped at ``limit``.

    Caller is responsible for ACL — pass the result through
    :func:`cyrenza.vault.acl.apply_vault_acl` when scoping to a
    specific user's visible files.
    """
    normalised = _normalise(entity)
    if not normalised:
        return []

    conf_agg = func.max(DocumentEntityMentionRow.confidence).label("confidence")
    stmt = (
        select(
            DocumentEntityMentionRow.document_id,
            DocumentEntityMentionRow.entity_text_display,
            DocumentEntityMentionRow.entity_type,
            conf_agg,
            VaultFileRow.filename,
            VaultFileRow.workspace_id,
        )
        .join(
            VaultFileRow,
            VaultFileRow.id == DocumentEntityMentionRow.document_id,
        )
        .where(
            DocumentEntityMentionRow.tenant_id == tenant_id,
            DocumentEntityMentionRow.entity_text == normalised,
            VaultFileRow.deleted_at.is_(None),
        )
    )
    if entity_type:
        stmt = stmt.where(DocumentEntityMentionRow.entity_type == entity_type)
    stmt = (
        stmt.group_by(
            DocumentEntityMentionRow.document_id,
            DocumentEntityMentionRow.entity_text_display,
            DocumentEntityMentionRow.entity_type,
            VaultFileRow.filename,
            VaultFileRow.workspace_id,
        )
        .order_by(conf_agg.desc())
        .limit(max(1, int(limit)))
    )
    rows = (await db.execute(stmt)).all()
    return [
        {
            "document_id": r.document_id,
            "filename": r.filename,
            "workspace_id": r.workspace_id,
            "entity_text_display": r.entity_text_display,
            "entity_type": r.entity_type,
            "confidence": round(float(r.confidence), 2),
        }
        for r in rows
    ]


async def entities_in_document(
    *, document_id: str, tenant_id: str, db: AsyncSession,
    min_confidence: float = 0.5,
) -> list[dict[str, Any]]:
    """Return every entity the extractor found in the given doc."""
    stmt = select(
        DocumentEntityMentionRow.entity_text_display,
        DocumentEntityMentionRow.entity_text,
        DocumentEntityMentionRow.entity_type,
        DocumentEntityMentionRow.confidence,
    ).where(
        DocumentEntityMentionRow.document_id == document_id,
        DocumentEntityMentionRow.tenant_id == tenant_id,
        DocumentEntityMentionRow.confidence >= min_confidence,
    ).order_by(DocumentEntityMentionRow.confidence.desc())
    rows = (await db.execute(stmt)).all()
    return [
        {
            "entity_text_display": r.entity_text_display,
            "entity_text": r.entity_text,
            "entity_type": r.entity_type,
            "confidence": round(float(r.confidence), 2),
        }
        for r in rows
    ]


async def top_entities_across_documents(
    *,
    file_ids: list[str], tenant_id: str, db: AsyncSession,
    limit: int = 50, min_mentions: int = 2,
    chunk_size: int = 5000,
) -> list[dict[str, Any]]:
    """Tier E3 #E3.1 — corpus-scoped top-entity query.

    Aggregates ``DocumentEntityMentionRow`` across the given
    ``file_ids`` into a ranked list: most-mentioned entities first,
    with a document count + mean confidence + up to 5 sample
    document ids for grounding. Drops entities mentioned in fewer
    than ``min_mentions`` documents — singleton mentions are noise
    at corpus scale.

    Chunking: ``file_ids`` lists above ``chunk_size`` are split into
    windows and the per-window rows merged in Python. 5K per chunk
    keeps the ``IN (...)`` planner cheap at the Postgres side.

    Best-effort: a DB error returns ``[]`` so the hierarchical
    aggregate's top_entities enrichment never blocks the corpus
    run.
    """
    if not file_ids or not tenant_id:
        return []

    # Accumulator: (entity_text, entity_type) → running stats.
    accum: dict[tuple[str, str], dict[str, Any]] = {}

    try:
        for start in range(0, len(file_ids), max(1, chunk_size)):
            window = file_ids[start:start + chunk_size]
            count_col = func.count(
                func.distinct(DocumentEntityMentionRow.document_id),
            ).label("document_count")
            avg_conf = func.avg(
                DocumentEntityMentionRow.confidence,
            ).label("mean_confidence")
            stmt = (
                select(
                    DocumentEntityMentionRow.entity_text,
                    DocumentEntityMentionRow.entity_text_display,
                    DocumentEntityMentionRow.entity_type,
                    count_col,
                    avg_conf,
                )
                .where(
                    DocumentEntityMentionRow.tenant_id == tenant_id,
                    DocumentEntityMentionRow.document_id.in_(window),
                )
                .group_by(
                    DocumentEntityMentionRow.entity_text,
                    DocumentEntityMentionRow.entity_text_display,
                    DocumentEntityMentionRow.entity_type,
                )
            )
            rows = (await db.execute(stmt)).all()
            for row in rows:
                key = (row.entity_text, row.entity_type)
                prev = accum.get(key)
                if prev is None:
                    accum[key] = {
                        "entity_text": row.entity_text,
                        "entity_text_display": row.entity_text_display,
                        "entity_type": row.entity_type,
                        "document_count": int(row.document_count or 0),
                        "confidence_sum": (
                            float(row.mean_confidence or 0.0)
                            * int(row.document_count or 0)
                        ),
                    }
                else:
                    prev["document_count"] += int(row.document_count or 0)
                    prev["confidence_sum"] += (
                        float(row.mean_confidence or 0.0)
                        * int(row.document_count or 0)
                    )
    # rationale: enrichment is best-effort — a broken query falls back
    # to an empty list so the corpus aggregate path still completes.
    except Exception as exc:
        logger.debug(
            "top_entities_query_failed", error=str(exc)[:200],
        )
        return []

    if not accum:
        return []

    # Pull sample document ids for the surviving entities — one small
    # query per top entity is cheap and grounds the enrichment.
    ranked = sorted(
        (v for v in accum.values() if v["document_count"] >= min_mentions),
        key=lambda v: (-v["document_count"], -v["confidence_sum"]),
    )[:max(1, int(limit))]

    out: list[dict[str, Any]] = []
    for entry in ranked:
        mean_confidence = (
            entry["confidence_sum"] / entry["document_count"]
            if entry["document_count"] > 0 else 0.0
        )
        sample_ids: list[str] = []
        try:
            sample_stmt = (
                select(DocumentEntityMentionRow.document_id)
                .where(
                    DocumentEntityMentionRow.tenant_id == tenant_id,
                    DocumentEntityMentionRow.entity_text == entry["entity_text"],
                    DocumentEntityMentionRow.entity_type == entry["entity_type"],
                    DocumentEntityMentionRow.document_id.in_(
                        file_ids[:10_000],
                    ),
                )
                .distinct()
                .limit(5)
            )
            sample_ids = [
                r[0] for r in (await db.execute(sample_stmt)).all()
            ]
        # rationale: sample ids best-effort; absence doesn't invalidate the aggregate
        except Exception:
            sample_ids = []

        out.append({
            "entity_text_display": entry["entity_text_display"],
            "entity_type": entry["entity_type"],
            "document_count": entry["document_count"],
            "mean_confidence": round(mean_confidence, 2),
            "sample_document_ids": sample_ids,
        })
    return out


async def related_documents(
    *, document_id: str, tenant_id: str, db: AsyncSession,
    limit: int = 20, min_shared: int = 1,
) -> list[dict[str, Any]]:
    """Find other documents that share entities with ``document_id``.

    Two-hop traversal:
    1. Entities mentioned in the seed doc.
    2. Other docs that mention any of those entities.

    Ranked by count of shared entities (descending), tied broken by
    sum of confidence. Filters out the seed doc itself.
    """
    seed_entities_stmt = select(DocumentEntityMentionRow.entity_text).where(
        DocumentEntityMentionRow.document_id == document_id,
        DocumentEntityMentionRow.tenant_id == tenant_id,
    )
    seed_entities = {
        r[0] for r in (await db.execute(seed_entities_stmt)).all()
    }
    if not seed_entities:
        return []

    shared_count = func.count(DocumentEntityMentionRow.entity_text).label("shared")
    conf_sum = func.sum(DocumentEntityMentionRow.confidence).label("conf_sum")
    stmt = (
        select(
            DocumentEntityMentionRow.document_id,
            shared_count,
            conf_sum,
            VaultFileRow.filename,
            VaultFileRow.workspace_id,
        )
        .join(
            VaultFileRow,
            VaultFileRow.id == DocumentEntityMentionRow.document_id,
        )
        .where(
            DocumentEntityMentionRow.tenant_id == tenant_id,
            DocumentEntityMentionRow.entity_text.in_(seed_entities),
            DocumentEntityMentionRow.document_id != document_id,
            VaultFileRow.deleted_at.is_(None),
        )
        .group_by(
            DocumentEntityMentionRow.document_id,
            VaultFileRow.filename,
            VaultFileRow.workspace_id,
        )
        .having(shared_count >= min_shared)
        .order_by(shared_count.desc(), conf_sum.desc())
        .limit(max(1, int(limit)))
    )
    rows = (await db.execute(stmt)).all()
    return [
        {
            "document_id": r.document_id,
            "filename": r.filename,
            "workspace_id": r.workspace_id,
            "shared_entities": int(r.shared),
            "confidence_sum": round(float(r.conf_sum), 2),
        }
        for r in rows
    ]


__all__ = [
    "ExtractedEntity",
    "entities_in_document",
    "extract_and_store_entities",
    "find_documents_mentioning",
    "related_documents",
    "top_entities_across_documents",
]
