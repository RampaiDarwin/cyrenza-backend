"""
Memory storage — extract and persist key facts from conversations.
Supports: chunked extraction, entity tagging, embedding storage, deduplication.

Phase 5 additions:
  * MEMORY_TYPES — canonical enumeration of supported memory_type values
    (the column is a free String(30) but this constant documents what we
    actually write and provides runtime validation).
  * _build_extraction_text — helper that digests very long assistant
    responses via a cheap LLM before passing them to the extractor, so
    mid-conversation facts aren't lost to the old 4K truncation.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import MemoryRow

logger = structlog.get_logger(__name__)

# Entity suffixes to strip for normalization
_ENTITY_SUFFIXES = re.compile(
    r'\s*(?:Inc\.?|Corp\.?|Corporation|Ltd\.?|LLC|LLP|PLC|Co\.?|Company|Group|Holdings?)\.?\s*$',
    re.IGNORECASE,
)


# Canonical list of supported memory_type values. The DB column is
# String(30) with no enum constraint, so this constant is documentary +
# runtime-validation. New types are added by appending here.
MEMORY_TYPES: tuple[str, ...] = (
    "fact",
    "entity",
    "decision",
    "numeric_fact",
    "preference",
    "task_status",
    # Phase 5 — synthesized identity of the user, produced weekly by
    # cyrenza.memory.profile.synthesize_user_profile.
    "user_profile",
    # Tranche 8 Loop C — user correction captured by the pipeline's
    # correction_detector. Treated as high-signal by recall.
    "user_correction",
    # M3.3 — distilled agent-learned lesson (the firm's "how we like our
    # work done", distilled from learning/ edit-clusters). Lives in the
    # agent_learned memory layer; industry/practice-scoped via
    # entity_type='industry'. Recalled by context._fetch_agent_lessons.
    "lesson",
)

# Canonical scope values for :class:`MemoryRow.scope`.
# ``consultation`` (network-effects PR-1) scopes the memory to a specific
# (from_agent, to_agent) pair; it is exempt from dedup + consolidation
# because repetition is the point — two agents consulting twice on the
# same topic is a valuable signal, not noise.
MEMORY_SCOPES: tuple[str, ...] = (
    "conversation",
    "workspace",
    "tenant",
    "consultation",
)

# Canonical trigger values for :class:`MemoryRow.trigger` (Tranche 8).
MEMORY_TRIGGERS: tuple[str, ...] = (
    "extraction",       # conversation extractor (existing pipeline)
    "user_correction",  # correction_detector captured an explicit correction
    "consolidation",    # entity consolidation job merged prior memories
    "remember_tool",    # agent invoked the ``remember`` tool voluntarily
    # Network-effects PR-1: consultation completion writes a
    # scope='consultation' MemoryRow so subsequent pair recalls can
    # surface it via semantic search.
    "consultation",
)


# Phase 5 — Thresholds for extraction text assembly.
_EXTRACTION_FULL_CUTOFF = 20_000          # below this → pass through verbatim
_EXTRACTION_DIGEST_TARGET = 8_000          # target char count for LLM digest
_EXTRACTION_FALLBACK_CUTOFF = 15_000       # on LLM failure, truncate here (not 4K)


async def _build_extraction_text(
    user_message: str,
    assistant_text: str,
) -> str:
    """Assemble the `conversation_text` that goes into the memory extractor.

    Strategy:
      * Assistant response ≤ 20 KB → use it verbatim.
      * Otherwise → digest via the cheapest available model, preserving
        every fact, number, decision, and entity.
      * On digest failure → truncate at 15 KB (still far better than the
        pre-Phase-5 4 KB silent truncation).

    Keeps the existing `"User: ...\\n\\nAssistant: ..."` format so the
    downstream `_chunk_conversation` + `_extract_from_chunk` pipeline
    doesn't need any changes.
    """
    user_block = (user_message or "").strip()
    asst = (assistant_text or "").strip()

    if len(asst) <= _EXTRACTION_FULL_CUTOFF:
        return f"User: {user_block}\n\nAssistant: {asst}"

    try:
        digest = await _summarize_assistant_for_extraction(asst)
        if digest and digest.strip():
            return (
                f"User: {user_block}\n\n"
                f"Assistant (digest of {len(asst):,} chars): {digest.strip()}"
            )
    # rationale: memory save best-effort; never block the user turn on a memory write
    except Exception as e:
        logger.warning(
            "extraction_digest_failed",
            assistant_chars=len(asst),
            error=str(e),
        )

    # Fallback — truncate at the Phase 5 window, NOT the legacy 4 KB.
    truncated = asst[:_EXTRACTION_FALLBACK_CUTOFF]
    return (
        f"User: {user_block}\n\n"
        f"Assistant (truncated to {len(truncated):,} of {len(asst):,} chars): "
        f"{truncated}"
    )


async def _summarize_assistant_for_extraction(assistant_text: str) -> str:
    """Cheap LLM pass that compresses a long assistant response into a
    fact-preserving digest suitable for memory extraction.

    Uses BACKGROUND_MODEL (Haiku) with a tight prompt. The caller wraps
    this in try/except — a failure here is non-fatal.
    """
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import BACKGROUND_MODEL, get_model, live_equivalent_model

    # Route through live_equivalent_model so a redirect mode (chat_provider=
    # gemini / local) uses the live model, not a raw OpenAI id that 404s on the
    # redirected endpoint.
    model = live_equivalent_model(get_model(BACKGROUND_MODEL))
    provider = get_provider(model.provider)

    prompt = (
        f"You are compressing a long assistant response into a "
        f"{_EXTRACTION_DIGEST_TARGET:,}-character digest for downstream memory "
        f"extraction. Preserve EVERY fact, number, decision, entity name, "
        f"date, and quoted value. Drop: preamble, apologies, transitions, "
        f"filler. Return ONLY the digest text.\n\n"
        f"Response to digest:\n---\n{assistant_text}\n---"
    )

    digest_parts: list[str] = []
    event_iter = provider.stream(
        model=model,
        system_prompt=(
            "You are a fact-preserving compressor. Return a dense digest "
            "that a downstream extractor can turn into structured memories."
        ),
        messages=[{"role": "user", "content": prompt}],
        tools=None,
        temperature=0.1,
        max_tokens=3_500,
    )
    async for event in event_iter:
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            digest_parts.append(event.text)

    return "".join(digest_parts)


async def store_memory(
    tenant_id: str,
    user_id: str,
    workspace_id: str,
    content: str,
    memory_type: str = "fact",
    importance: float = 0.5,
    entities: list[str] | None = None,
    agent_id: str | None = None,
    conversation_id: str | None = None,
    db: AsyncSession | None = None,
    *,
    # Tranche 8 — scope + provenance. Defaults preserve pre-T8 semantics
    # (workspace scope, no trigger label, not auto-generated).
    scope: str = "workspace",
    trigger: str | None = None,
    auto_generated: bool = False,
    # Network-effects PR-1 — consultation pointer + pair key. Only set
    # when scope='consultation'; silently stored for other scopes so the
    # caller doesn't need a conditional.
    consultation_id: str | None = None,
    consultation_pair_key: str | None = None,
    # T-AE Phase 1 P1.1 — vertical-specific entity scoping. Optional;
    # defaults preserve pre-T-AE un-scoped recall behaviour.
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> str:
    """Store a single memory and embed it in the vector store. Returns memory ID.

    Tranche 8 params:
      * ``scope``          — one of :data:`MEMORY_SCOPES`.
      * ``trigger``        — one of :data:`MEMORY_TRIGGERS`.
      * ``auto_generated`` — True when written by a pipeline hook.

    Network-effects PR-1 params (scope='consultation'):
      * ``consultation_id``       — AgentConsultationRow.id the memory summarises.
      * ``consultation_pair_key`` — ``"from_agent:to_agent"`` for pair-scoped recall.

    T-AE Phase 1 P1.1 params:
      * ``entity_type`` / ``entity_id`` — vertical-specific scoping
        (matter, deal, asset, policy, claim, treaty, listing,
        transaction, engagement, workflow, campaign, project). Pair
        must be both-or-neither; an incomplete pair is silently
        cleared via :func:`validate_entity_pair`. See
        :mod:`cyrenza.memory.entities` for the canonical vocabulary.
    """
    if scope not in MEMORY_SCOPES:
        scope = "workspace"
    if trigger is not None and trigger not in MEMORY_TRIGGERS:
        # Unknown trigger string — keep as-is but log; avoid hard fail
        # because callers may evolve the vocabulary.
        logger.debug("memory_store_unknown_trigger", trigger=trigger)

    # T-AE Phase 1 P1.1 — validate + normalise the entity pair.
    from cyrenza.memory.entities import validate_entity_pair
    entity_type, entity_id = validate_entity_pair(entity_type, entity_id)

    memory_id = str(uuid.uuid4())
    normalized_entities = [_normalize_entity(e) for e in (entities or [])]

    memory = MemoryRow(
        id=memory_id,
        tenant_id=tenant_id,
        user_id=user_id,
        workspace_id=workspace_id,
        agent_id=agent_id,
        content=content,
        memory_type=memory_type,
        importance=min(1.0, max(0.0, importance)),
        entities=normalized_entities,
        conversation_id=conversation_id,
        scope=scope,
        trigger=trigger,
        auto_generated=bool(auto_generated),
        consultation_id=consultation_id,
        consultation_pair_key=consultation_pair_key,
        entity_type=entity_type,
        entity_id=entity_id,
    )

    if db:
        db.add(memory)
        await db.flush()
    else:
        from cyrenza.db import _session_factory
        if _session_factory:
            async with _session_factory() as session:
                session.add(memory)
                await session.commit()

    # Embed and store in vector DB for semantic recall
    try:
        from cyrenza.rag.embeddings import async_embed_text
        from cyrenza.rag.vector_store import get_vector_store

        vector = await async_embed_text(content)
        store = await get_vector_store()
        await store.store_memory_vector(
            memory_id=memory_id,
            content=content,
            tenant_id=tenant_id,
            user_id=user_id,
            memory_type=memory_type,
            vector=vector,
        )
    # rationale: memory save best-effort; never block the user turn on a memory write
    except Exception as e:
        logger.warning("memory_embed_failed", memory_id=memory_id, error=str(e))

    return memory_id


async def extract_and_store_memories(
    conversation_id: str,
    tenant_id: str,
    user_id: str,
    workspace_id: str,
    agent_id: str,
    conversation_text: str,
) -> int:
    """
    Background task: chunk the full conversation, extract structured facts
    from each chunk, deduplicate, and store top 15 memories.
    """
    if len(conversation_text) < 100:
        return 0

    try:
        # Chunk the conversation for full coverage
        chunks = _chunk_conversation(conversation_text, chunk_size=4000, overlap=500)

        # Extract from each chunk
        all_extracted: list[dict] = []
        for chunk in chunks:
            facts = await _extract_from_chunk(chunk)
            all_extracted.extend(facts)

        if not all_extracted:
            return 0

        # Deduplicate extracted facts against each other
        unique = _deduplicate_facts(all_extracted)

        # Sort by importance descending, keep top 15
        unique.sort(key=lambda f: float(f.get("importance", 0.5)), reverse=True)
        unique = unique[:15]

        # Deduplicate against existing memories in DB
        stored = 0
        from cyrenza.db import _session_factory
        if _session_factory:
            async with _session_factory() as session:
                existing = await _get_recent_memories(session, tenant_id, user_id, days=30)

                for fact in unique:
                    content = fact.get("content", "")
                    if not content or _is_near_duplicate(content, existing):
                        continue

                    await store_memory(
                        tenant_id=tenant_id,
                        user_id=user_id,
                        workspace_id=workspace_id,
                        content=content,
                        memory_type=fact.get("type", "fact"),
                        importance=min(1.0, max(0.0, float(fact.get("importance", 0.5)))),
                        entities=fact.get("entities", []),
                        agent_id=agent_id,
                        conversation_id=conversation_id,
                        db=session,
                    )
                    existing.append(content)
                    stored += 1

                await session.commit()

        logger.info("memories_extracted", count=stored, chunks=len(chunks),
                     total_extracted=len(all_extracted), conversation_id=conversation_id)
        return stored

    # rationale: memory save best-effort; never block the user turn on a memory write
    except Exception as e:
        logger.warning("memory_extraction_failed", error=str(e))
        return 0


async def consolidate_entity_memories(
    tenant_id: str,
    user_id: str,
    entity_name: str,
    db: AsyncSession,
) -> str | None:
    """
    Merge 20+ memories about the same entity into one consolidated profile.
    Returns the consolidated memory ID, or None if not enough memories.
    """
    from cyrenza.memory.recall import recall_by_entity

    memories = await recall_by_entity(tenant_id, user_id, entity_name, db)
    # Network-effects PR-1: consultation memories are exempt from
    # consolidation. Each consultation is its own structured record; the
    # pair-scoped recall path reads them individually.
    memories = [m for m in memories if (m.scope or "workspace") != "consultation"]
    if len(memories) < 10:
        return None

    memory_text = "\n".join(f"- [{m.memory_type}] {m.content}" for m in memories[:30])

    try:
        from cyrenza.llm.providers import BlockDelta, get_provider
        from cyrenza.llm.registry import BACKGROUND_MODEL, get_model, live_equivalent_model

        # Route through live_equivalent_model so a redirect mode (chat_provider=
        # gemini / local) uses the live model, not a raw OpenAI id that 404s on
        # the redirected endpoint (the extraction_digest_failed gpt-5.4-mini noise).
        model = live_equivalent_model(get_model(BACKGROUND_MODEL))
        provider = get_provider(model.provider)

        prompt = (
            f"Consolidate these {len(memories)} facts about '{entity_name}' into a "
            f"comprehensive profile. Include all key facts, numbers, and decisions. "
            f"Format as a single detailed paragraph.\n\n{memory_text}"
        )

        summary = ""
        event_iter = provider.stream(
            model=model,
            system_prompt="You consolidate information into concise profiles.",
            messages=[{"role": "user", "content": prompt}],
            tools=None, temperature=0.1, max_tokens=500,
        )
        async for event in event_iter:
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                summary += event.text

        if not summary.strip():
            return None

        # Store consolidated memory with high importance
        memory_id = await store_memory(
            tenant_id=tenant_id,
            user_id=user_id,
            workspace_id=memories[0].workspace_id,
            content=f"[Consolidated profile] {summary.strip()}",
            memory_type="entity",
            importance=0.9,
            entities=[entity_name],
            db=db,
        )

        # Reduce importance of original memories (don't delete — keep for provenance)
        for mem in memories:
            if mem.importance > 0.3:
                mem.importance = 0.3
        await db.flush()

        logger.info("memories_consolidated", entity=entity_name,
                     original_count=len(memories), memory_id=memory_id)
        return memory_id

    # rationale: memory save best-effort; never block the user turn on a memory write
    except Exception as e:
        logger.warning("memory_consolidation_failed", entity=entity_name, error=str(e))
        return None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _chunk_conversation(text: str, chunk_size: int = 4000, overlap: int = 500) -> list[str]:
    """Split conversation into overlapping chunks for full extraction coverage."""
    if len(text) <= chunk_size:
        return [text]

    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start += chunk_size - overlap

    return chunks


async def _extract_from_chunk(chunk: str) -> list[dict]:
    """Extract structured facts from a single conversation chunk."""
    try:
        from cyrenza.llm.providers import BlockDelta, get_provider
        from cyrenza.llm.registry import BACKGROUND_MODEL, get_model, live_equivalent_model

        # Route through live_equivalent_model so a redirect mode (chat_provider=
        # gemini / local) uses the live model, not a raw OpenAI id that 404s on
        # the redirected endpoint (the extraction_digest_failed gpt-5.4-mini noise).
        model = live_equivalent_model(get_model(BACKGROUND_MODEL))
        provider = get_provider(model.provider)

        prompt = (
            "Analyze this conversation segment and extract ONLY concrete, reusable information.\n\n"
            "Return a JSON array. Each item must have:\n"
            '- "content": the specific fact (include names, numbers, dates — not vague summaries)\n'
            '- "type": one of "entity", "decision", "numeric_fact", "preference", "task_status"\n'
            '- "importance": 0.0-1.0 (1.0 = critical business fact, 0.1 = trivial)\n'
            '- "entities": list of entity names mentioned (companies, people, projects)\n\n'
            "Rules:\n"
            "- Do NOT extract greetings, meta-conversation, or obvious context\n"
            "- DO extract: company names, financial figures, deadlines, decisions, preferences\n"
            "- Each fact must be self-contained — understandable without the conversation\n"
            "- Maximum 5 items per chunk. Quality over quantity.\n\n"
            f"Conversation segment:\n{chunk}"
        )

        response_text = ""
        event_iter = provider.stream(
            model=model,
            system_prompt="You extract structured information from conversations.",
            messages=[{"role": "user", "content": prompt}],
            tools=None, temperature=0.1, max_tokens=600,
        )
        async for event in event_iter:
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                response_text += event.text

        # Parse JSON (handle markdown fences)
        clean = response_text.strip()
        if clean.startswith("```"):
            clean = clean.split("\n", 1)[1] if "\n" in clean else clean[3:]
        if clean.endswith("```"):
            clean = clean[:-3]

        facts = json.loads(clean.strip())
        return facts if isinstance(facts, list) else []

    # rationale: memory save best-effort; never block the user turn on a memory write
    except Exception as e:
        logger.debug("chunk_extraction_failed", error=str(e))
        return []


def _deduplicate_facts(facts: list[dict]) -> list[dict]:
    """Deduplicate extracted facts from multiple chunks."""
    unique = []
    seen_contents: list[str] = []

    for fact in facts:
        content = fact.get("content", "")
        if not content:
            continue
        if _is_near_duplicate(content, seen_contents, threshold=0.6):
            continue
        seen_contents.append(content)
        unique.append(fact)

    return unique


def _normalize_entity(name: str) -> str:
    """Normalize entity names for consistent storage and matching."""
    if not name:
        return name
    # Strip corporate suffixes
    cleaned = _ENTITY_SUFFIXES.sub("", name).strip()
    # Title case
    if cleaned.isupper() or cleaned.islower():
        cleaned = cleaned.title()
    return cleaned


async def _get_recent_memories(
    session: AsyncSession,
    tenant_id: str,
    user_id: str,
    days: int = 30,
) -> list[str]:
    """Load recent memory content strings for deduplication."""
    from datetime import datetime, timedelta

    from sqlalchemy import and_, select

    cutoff = datetime.now(UTC) - timedelta(days=days)
    stmt = (
        select(MemoryRow.content)
        .where(and_(
            MemoryRow.tenant_id == tenant_id,
            MemoryRow.user_id == user_id,
            MemoryRow.created_at >= cutoff,
        ))
        .limit(200)
    )
    result = await session.execute(stmt)
    return [row[0] for row in result.all()]


async def store_correction(
    *,
    detection: Any,           # CorrectionDetection from correction_detector
    tenant_id: str,
    user_id: str,
    workspace_id: str,
    conversation_id: str | None,
    agent_id: str | None,
    user_role: str = "member",
    entity_type: str | None = None,
    entity_id: str | None = None,
    db: AsyncSession | None = None,
) -> str | None:
    """Persist a user correction as a ``memory_type='user_correction'``
    memory. Returns the new memory_id, or None when the detection is
    negative / low-confidence.

    Tranche 8 Loop C entry point. Corrections carry high importance
    (0.9) and are scoped per the detection.

    PR2.B2: ``scope='tenant'`` corrections are firm-wide overrides — a
    single user phrasing a correction such that the LLM classifier
    returns ``scope='tenant'`` would otherwise reshape every other
    user's prompts. We cap the scope to ``workspace`` for callers whose
    ``user_role`` is not in ``{"admin", "owner"}``. Tick the downgrade
    metric so the rate is observable.
    """
    if not getattr(detection, "is_correction", False):
        return None
    content = getattr(detection, "correct_fact", "") or getattr(
        detection, "summarised", lambda: "",
    )()
    if not content or len(content.strip()) < 3:
        return None
    confidence = float(getattr(detection, "confidence", 0.0) or 0.0)
    if confidence < 0.3:
        return None
    scope = str(getattr(detection, "scope", "workspace") or "workspace")
    requested_scope = scope
    if scope == "tenant" and user_role not in ("admin", "owner"):
        scope = "workspace"
        try:
            from cyrenza.observability.metrics import (
                record_memory_scope_downgraded,
            )
            record_memory_scope_downgraded(
                from_scope=requested_scope,
                to_scope=scope,
                reason="non_admin_tenant_scope_blocked",
            )
        # rationale: metric save best-effort; never block the user turn on a metric write
        except Exception:
            pass
        logger.info(
            "memory_scope_downgraded",
            tenant_id=tenant_id, user_id=user_id, user_role=user_role,
            requested=requested_scope, applied=scope,
        )
    memory_id = await store_memory(
        tenant_id=tenant_id,
        user_id=user_id,
        workspace_id=workspace_id,
        content=content.strip(),
        memory_type="user_correction",
        importance=0.9,       # corrections are high-signal by design
        entities=[],
        agent_id=agent_id,
        conversation_id=conversation_id,
        db=db,
        scope=scope,
        trigger="user_correction",
        auto_generated=True,
        # Phase H.6 — anchor the correction to the matter so memory recall
        # on this matter preferentially surfaces the correction over
        # generic user-scoped corrections from other engagements.
        entity_type=entity_type,
        entity_id=entity_id,
    )
    try:
        from cyrenza.observability.metrics import (
            record_correction_memory_saved,
        )
        record_correction_memory_saved(
            tenant_id=tenant_id, scope=scope,
        )
    # rationale: memory save best-effort; never block the user turn on a memory write
    except Exception:
        pass
    logger.info(
        "user_correction_stored",
        tenant_id=tenant_id, memory_id=memory_id,
        scope=scope, confidence=round(confidence, 3),
    )
    return memory_id


def _is_near_duplicate(
    new_content: str,
    existing_contents: list[str],
    threshold: float = 0.7,
    *,
    scope: str | None = None,
) -> bool:
    """Check if new memory is a near-duplicate (keyword Jaccard overlap > threshold).

    Network-effects PR-1: when ``scope='consultation'`` we never dedupe.
    Repeat consultations between the same agent pair are load-bearing —
    two exchanges on the same sub_question are a signal, not noise, and
    the pair-scoped recall relies on seeing both.
    """
    if scope == "consultation":
        return False

    new_words = set(re.findall(r'\b\w{3,}\b', new_content.lower()))
    if not new_words:
        return False

    for existing in existing_contents:
        existing_words = set(re.findall(r'\b\w{3,}\b', existing.lower()))
        if not existing_words:
            continue
        overlap = len(new_words & existing_words)
        smaller = min(len(new_words), len(existing_words))
        if smaller > 0 and overlap / smaller >= threshold:
            return True

    return False
