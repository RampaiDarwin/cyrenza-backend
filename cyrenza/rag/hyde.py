"""
HyDE — Hypothetical Document Embeddings.
Generate a hypothetical answer to the query, embed that instead of the raw query.
Improves retrieval for complex questions by bridging the query-document vocabulary gap.
"""

from __future__ import annotations

from typing import Any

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
) -> str | None:
    """
    Generate a short hypothetical answer to the query using a fast/cheap model.
    Returns the hypothetical answer text, or None if HyDE shouldn't be used.
    """
    if not _should_use_hyde(query):
        return None

    settings = get_settings()
    if not settings.rag_use_hyde:
        return None

    try:
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)

        domain_context = f" in the {domain} domain" if domain else ""
        system = (
            f"You are a technical writer{domain_context}. Given a question, write a short "
            "paragraph (3-5 sentences) that would be the ideal passage in a document "
            "answering this question. Write factually and specifically. Do not say "
            "'the document says' — write as if you ARE the document."
        )

        # Phase D4 — model-tier discipline: HyDE uses the shared
        # background-task model so the concrete ID stays in registry.py.
        from cyrenza.llm.registry import BACKGROUND_MODEL
        response = await client.messages.create(
            model=BACKGROUND_MODEL,
            max_tokens=300,
            system=system,
            messages=[{"role": "user", "content": query}],
        )

        hypothetical = response.content[0].text
        logger.debug("hyde_generated", query_len=len(query), answer_len=len(hypothetical))
        return hypothetical

    # rationale: HyDE best-effort; absence of hypothetical document falls back to raw query
    except Exception as e:
        logger.warning("hyde_generation_failed", error=str(e))
        return None
