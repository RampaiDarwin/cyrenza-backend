"""
HyDE — Hypothetical Document Embeddings.
Generate a hypothetical answer to the query, embed that instead of the raw query.
Improves retrieval for complex questions by bridging the query-document vocabulary gap.
"""

from __future__ import annotations

import uuid

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)

# Only use HyDE for queries that are complex enough to benefit
MIN_WORDS_FOR_HYDE = 8


def _should_use_hyde(query: str) -> bool:
    """Only use HyDE for complex queries (>8 words or contains ?)."""
    word_count = len(query.split())
    return word_count >= MIN_WORDS_FOR_HYDE or "?" in query


async def generate_hypothetical_answer(
    query: str,
    domain: str | None = None,
    *,
    tenant_id: str | None = None,
    workspace_id: str | None = None,
    user_id: str | None = None,
    db=None,
) -> str | None:
    """
    Generate a short hypothetical answer to the query using a fast/cheap model.
    Returns the hypothetical answer text, or None if HyDE shouldn't be used.

    R5: routes through the shared provider layer (``stream_with_fallback``) so
    HyDE gets the per-provider circuit breaker, the anthropic→openai→google
    fallback chain, the ``llm.stream`` OTel span, and — when the caller threads
    a db session + tenant_id through — ``record_usage`` spend visibility. The
    billing kwargs are optional, so legacy 2-arg call sites keep working.
    """
    if not _should_use_hyde(query):
        return None

    settings = get_settings()
    if not settings.rag_use_hyde:
        return None
    occurrence_id = f"hyde:{uuid.uuid4()}"

    domain_context = f" in the {domain} domain" if domain else ""
    system = (
        f"You are a technical writer{domain_context}. Given a question, write a short "
        "paragraph (3-5 sentences) that would be the ideal passage in a document "
        "answering this question. Write factually and specifically. Do not say "
        "'the document says' — write as if you ARE the document."
    )

    try:
        # Phase D4 — model-tier discipline: HyDE uses the shared background-task
        # model so the concrete ID stays in registry.py.
        from cyrenza.llm.providers import (
            BlockDelta,
            MessageEnd,
            stream_with_fallback,
        )
        from cyrenza.llm.registry import BACKGROUND_MODEL, get_model

        events, active_model, _provider = await stream_with_fallback(
            model=get_model(BACKGROUND_MODEL),
            system_prompt=system,
            messages=[{"role": "user", "content": query}],
            tools=None,
            temperature=0.0,
            max_tokens=300,
        )

        parts: list[str] = []
        input_tokens = 0
        output_tokens = 0
        async for event in events:
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                parts.append(event.text)
            elif isinstance(event, MessageEnd):
                input_tokens = event.input_tokens or 0
                output_tokens = event.output_tokens or 0
        hypothetical = "".join(parts)

        # HyDE spend visibility — only when the caller threaded billing context
        # through. Legacy call sites (no db/tenant) skip it silently.
        if db is not None and tenant_id:
            from cyrenza.billing.usage import record_usage
            await record_usage(
                tenant_id=tenant_id,
                workspace_id=workspace_id or "",
                user_id=user_id or "",
                agent_id="_hyde_",
                conversation_id=None,
                model_id=active_model.model_id,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                db=db,
                message_id=occurrence_id,
                source="chat",
            )

        logger.debug("hyde_generated", query_len=len(query), answer_len=len(hypothetical))
        return hypothetical

    # rationale: HyDE best-effort; absence of hypothetical document falls back to raw query
    except Exception as e:
        logger.warning("hyde_generation_failed", error=str(e))
        return None
