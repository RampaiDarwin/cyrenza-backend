"""Phase H.2 (2026-05-16) — auto-classifier for firm-knowledge ingest.

Every ingest that lands with ``firm_knowledge_class='unclassified'``
gets a single Haiku-tier classification pass that reads the first
20K characters and assigns one of the five
:class:`cyrenza.knowledge.policies.FirmKnowledgeClass` values. The
result threads back into the chunk metadata so retrieval surfaces it
with the right boost + the firm-work denial check considers it.

Design notes:

  * **Fail-open on outage.** When the LLM call errors out (timeout,
    provider down, malformed response) the classifier returns
    ``UNCLASSIFIED`` with confidence 0.0. The chunk lands with that
    safe default; the next classifier pass (e.g. an admin re-tag run)
    can re-attempt without re-embedding.
  * **Deterministic.** ``temperature=0.0`` so the same content
    classifies the same way every call. This matters for the
    Verification-Before-Denial guardrail: a chunk's class shouldn't
    flicker between runs.
  * **Conservative.** When the model isn't confident it returns
    ``UNCLASSIFIED`` rather than guessing. False-negatives degrade
    retrieval recall (acceptable); false-positives degrade citation
    integrity (not acceptable).
  * **No DB dependency.** The classifier is a pure function of
    content + source_name. The caller (vault ingestion task or
    historical seeding job) is responsible for writing the result
    back to wherever the chunk metadata lives.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import structlog

from cyrenza.knowledge.policies import FIRM_KNOWLEDGE_CLASSES, FirmKnowledgeClass

logger = structlog.get_logger(__name__)


# How many characters of the document to send to the classifier.
# 20K is enough to read a memo's intro + first few sections — past
# that the classifier signal diminishes (a 200K-char contract still
# tells you it's a contract from the first page).
_CLASSIFIER_CHAR_LIMIT = 20_000


@dataclass
class ClassificationResult:
    """The auto-classifier's verdict for a single document."""
    firm_knowledge_class: str  # one of FIRM_KNOWLEDGE_CLASSES
    confidence: float          # 0.0 .. 1.0
    reason: str = ""           # short human-readable explanation
    used_fallback: bool = False  # True when LLM failed → unclassified


_SYSTEM = (
    "You classify documents for an enterprise legal/finance/insurance/"
    "real-estate intelligence platform. You decide ONE of:\n"
    "\n"
    "* firm_generated — The firm USED THIS PLATFORM (or an AI tool) "
    "to produce the document. Polished work product authored by the "
    "platform on behalf of the firm. Examples: a memo with a "
    "consistent template, an LBO model formatted by the system, a "
    "comparable-deals analysis.\n"
    "* firm_authored_legacy — The firm's own people authored the "
    "document BEFORE the platform existed. Pre-Cyrenza work product "
    "that the tenant uploaded at onboarding to seed the knowledge "
    "corpus. Examples: a partner's hand-drafted M&A memo from 2023, "
    "a working CFO deck from a prior quarter, internal training "
    "materials. Looks 'firm-authored' (consistent style, references "
    "the firm's clients / matters / deals) but doesn't have the "
    "platform's typical formatting fingerprints.\n"
    "* firm_received — The firm RECEIVED the document from a "
    "counterparty, regulator, auditor, or vendor. Examples: opposing "
    "counsel's redline of a draft contract, an audit letter, an RFP "
    "response from a vendor, a regulatory information request. "
    "Visible to the firm but NOT authored by them.\n"
    "* external_reference — Third-party reference material the firm "
    "indexes for retrieval but never authored. Examples: a Westlaw "
    "opinion, an SEC filing of a counterparty, a news article, a "
    "white paper, a published statute. Externally produced and "
    "publicly available.\n"
    "* unclassified — None of the above fit with confidence ≥ 0.7. "
    "When in doubt, return unclassified. The next pass can re-try.\n"
    "\n"
    "Respond with ONLY a JSON object inside a single fenced block:\n"
    "```json\n"
    '{"firm_knowledge_class": "...", "confidence": 0.0..1.0, '
    '"reason": "short explanation under 200 chars"}\n'
    "```\n"
    "No preamble. No commentary. Just the JSON."
)


async def classify_document(
    *,
    content: str,
    source_name: str = "",
) -> ClassificationResult:
    """Run the Haiku-tier auto-classifier on a document.

    Returns ``UNCLASSIFIED`` + ``used_fallback=True`` on any LLM
    outage so the caller can still proceed with the safe default.
    The next ingest pass (e.g. an admin re-tag run) can re-attempt.
    """
    if not content or not content.strip():
        return ClassificationResult(
            firm_knowledge_class=FirmKnowledgeClass.UNCLASSIFIED.value,
            confidence=0.0,
            reason="empty content",
            used_fallback=True,
        )

    snippet = content[:_CLASSIFIER_CHAR_LIMIT]
    try:
        raw = await _call_classifier(snippet=snippet, source_name=source_name)
    # rationale: auto-classifier is fail-open; LLM outage shouldn't
    # block ingest. The chunk lands as 'unclassified' and a future
    # pass can re-classify.
    except Exception as e:
        logger.warning(
            "auto_classifier_failed",
            source_name=source_name[:80],
            error=str(e)[:200],
        )
        return ClassificationResult(
            firm_knowledge_class=FirmKnowledgeClass.UNCLASSIFIED.value,
            confidence=0.0,
            reason="llm_outage",
            used_fallback=True,
        )

    return _parse_classifier_output(raw)


async def _call_classifier(*, snippet: str, source_name: str) -> str:
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import (
        BACKGROUND_MODEL,
        get_model,
        live_equivalent_model,
    )

    # Resolve the billing-dead -> live equivalent (e.g. the all-Bedrock
    # config maps the OpenAI BACKGROUND_MODEL to claude-sonnet-4-6 on
    # Bedrock). Without this the classifier calls a dead provider and
    # fails open on EVERY ingest, silently killing firm-knowledge
    # classification. stream_with_fallback does this for the main loop;
    # direct provider.stream() call sites must do it themselves.
    model = live_equivalent_model(get_model(BACKGROUND_MODEL))
    provider = get_provider(model.provider)
    user = (
        f"Filename: {source_name[:200]}\n\n"
        f"First {len(snippet)} characters of the document:\n---\n"
        f"{snippet}\n---"
    )
    parts: list[str] = []
    async for event in provider.stream(
        model=model, system_prompt=_SYSTEM,
        messages=[{"role": "user", "content": user}],
        tools=None, temperature=0.0, max_tokens=400,
    ):
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    return "".join(parts).strip()


_FENCE = re.compile(r"```(?:json)?\s*\n?(?P<body>\{.*?\})\s*\n?```", re.DOTALL)


def _parse_classifier_output(raw: str) -> ClassificationResult:
    """Parse the classifier's JSON response, conservatively falling
    back to UNCLASSIFIED on any shape error so the safety property
    holds."""
    m = _FENCE.search(raw)
    candidate = m.group("body") if m else raw.strip()
    try:
        data = json.loads(candidate)
    except (json.JSONDecodeError, ValueError):
        return ClassificationResult(
            firm_knowledge_class=FirmKnowledgeClass.UNCLASSIFIED.value,
            confidence=0.0,
            reason="invalid_json",
            used_fallback=True,
        )
    if not isinstance(data, dict):
        return ClassificationResult(
            firm_knowledge_class=FirmKnowledgeClass.UNCLASSIFIED.value,
            confidence=0.0,
            reason="not_a_dict",
            used_fallback=True,
        )
    cls_raw = str(data.get("firm_knowledge_class") or "").strip().lower()
    if cls_raw not in FIRM_KNOWLEDGE_CLASSES:
        return ClassificationResult(
            firm_knowledge_class=FirmKnowledgeClass.UNCLASSIFIED.value,
            confidence=0.0,
            reason=f"unknown_class:{cls_raw[:40]}",
            used_fallback=True,
        )
    try:
        confidence = float(data.get("confidence") or 0.0)
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = min(1.0, max(0.0, confidence))
    # Conservative threshold — when the model's own confidence is
    # below 0.7 we drop back to UNCLASSIFIED so the next pass can
    # retry with a fuller corpus signal. The model is instructed to
    # return ``unclassified`` itself at that threshold, but we
    # double-check on our side.
    if cls_raw != FirmKnowledgeClass.UNCLASSIFIED.value and confidence < 0.7:
        return ClassificationResult(
            firm_knowledge_class=FirmKnowledgeClass.UNCLASSIFIED.value,
            confidence=confidence,
            reason=f"low_confidence:{cls_raw}",
            used_fallback=False,
        )
    reason = str(data.get("reason") or "").strip()[:200]
    return ClassificationResult(
        firm_knowledge_class=cls_raw,
        confidence=confidence,
        reason=reason,
        used_fallback=False,
    )


__all__ = ["ClassificationResult", "classify_document"]
