"""Phase H.2 (2026-05-16) — auto-classifier tests.

Covers the Haiku-tier classifier in
``cyrenza.knowledge.auto_classifier``:

  1. Happy path: a model that returns a clean JSON verdict produces
     the expected ClassificationResult.
  2. Fail-open on LLM outage: provider crash → UNCLASSIFIED + safe
     default, never raises.
  3. Conservative threshold: confidence < 0.7 drops to UNCLASSIFIED.
  4. Defensive parsing: unknown class name / malformed JSON / wrong
     shape all return UNCLASSIFIED.
  5. Empty content short-circuits without an LLM call.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from cyrenza.knowledge.auto_classifier import (
    ClassificationResult,
    classify_document,
)
from cyrenza.knowledge.policies import FirmKnowledgeClass


# ---------------------------------------------------------------------------
# Empty + short-circuit paths.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_classify_empty_content_short_circuits_without_llm_call():
    """Empty body returns UNCLASSIFIED without ever invoking the LLM."""
    called = []

    async def _spy_call(**kwargs):
        called.append(kwargs)
        return ""

    with patch(
        "cyrenza.knowledge.auto_classifier._call_classifier", _spy_call,
    ):
        result = await classify_document(content="", source_name="x.txt")

    assert called == [], "LLM was called for empty content"
    assert result.firm_knowledge_class == FirmKnowledgeClass.UNCLASSIFIED.value
    assert result.used_fallback is True


# ---------------------------------------------------------------------------
# Happy path.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_classify_recognises_firm_generated_with_high_confidence():
    async def _fake_call(**kwargs):
        return (
            '```json\n'
            '{"firm_knowledge_class": "firm_generated", '
            '"confidence": 0.92, '
            '"reason": "Cyrenza-formatted memo with section template"}\n'
            "```"
        )

    with patch(
        "cyrenza.knowledge.auto_classifier._call_classifier", _fake_call,
    ):
        r = await classify_document(
            content="Some long memo body about an LBO model.",
            source_name="lbo-memo.docx",
        )

    assert r.firm_knowledge_class == "firm_generated"
    assert r.confidence == 0.92
    assert r.used_fallback is False
    assert "Cyrenza-formatted" in r.reason


@pytest.mark.asyncio
async def test_classify_recognises_external_reference_for_westlaw_opinion():
    async def _fake_call(**kwargs):
        return (
            '{"firm_knowledge_class": "external_reference", '
            '"confidence": 0.88, '
            '"reason": "appellate decision text with case citation"}'
        )

    with patch(
        "cyrenza.knowledge.auto_classifier._call_classifier", _fake_call,
    ):
        r = await classify_document(
            content=(
                "OPINION OF THE COURT — In this matter the Court of "
                "Appeals reviews the lower court's ruling in re ABC v. "
                "DEF, 2024 WL 12345..."
            ),
            source_name="opinion-2024-12345.txt",
        )
    assert r.firm_knowledge_class == "external_reference"
    assert r.confidence == 0.88


# ---------------------------------------------------------------------------
# Fail-open path.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_classify_returns_unclassified_when_llm_call_raises():
    """Provider crash → UNCLASSIFIED + used_fallback=True. The call
    must NOT propagate the exception — fail-open is the safety
    property the rest of the pipeline relies on."""
    async def _failing_call(**kwargs):
        raise RuntimeError("simulated provider timeout")

    with patch(
        "cyrenza.knowledge.auto_classifier._call_classifier", _failing_call,
    ):
        r = await classify_document(
            content="Any body.", source_name="x.txt",
        )

    assert r.firm_knowledge_class == FirmKnowledgeClass.UNCLASSIFIED.value
    assert r.used_fallback is True
    assert r.confidence == 0.0
    assert r.reason == "llm_outage"


# ---------------------------------------------------------------------------
# Conservative threshold.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_classify_drops_low_confidence_to_unclassified():
    """When the model's own confidence is below 0.7 the classifier
    returns UNCLASSIFIED so the firm-work denial check doesn't get a
    false positive."""
    async def _fake_call(**kwargs):
        return (
            '{"firm_knowledge_class": "firm_generated", '
            '"confidence": 0.45, "reason": "ambiguous"}'
        )

    with patch(
        "cyrenza.knowledge.auto_classifier._call_classifier", _fake_call,
    ):
        r = await classify_document(content="x", source_name="x")

    assert r.firm_knowledge_class == FirmKnowledgeClass.UNCLASSIFIED.value
    assert r.confidence == 0.45  # preserved for debugging
    assert "low_confidence:firm_generated" in r.reason


@pytest.mark.asyncio
async def test_classify_respects_explicit_unclassified_with_any_confidence():
    """The model can return UNCLASSIFIED itself; that result passes
    through (and is treated as a legit verdict, not a fallback)."""
    async def _fake_call(**kwargs):
        return (
            '{"firm_knowledge_class": "unclassified", '
            '"confidence": 0.30, "reason": "not enough signal"}'
        )

    with patch(
        "cyrenza.knowledge.auto_classifier._call_classifier", _fake_call,
    ):
        r = await classify_document(content="x", source_name="x")

    assert r.firm_knowledge_class == "unclassified"
    assert r.used_fallback is False


# ---------------------------------------------------------------------------
# Defensive parsing.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_classify_handles_unknown_class_name():
    async def _fake_call(**kwargs):
        return (
            '{"firm_knowledge_class": "totally_made_up", '
            '"confidence": 0.9, "reason": "x"}'
        )

    with patch(
        "cyrenza.knowledge.auto_classifier._call_classifier", _fake_call,
    ):
        r = await classify_document(content="x", source_name="x")

    assert r.firm_knowledge_class == FirmKnowledgeClass.UNCLASSIFIED.value
    assert r.used_fallback is True
    assert "unknown_class" in r.reason


@pytest.mark.asyncio
async def test_classify_handles_malformed_json():
    async def _fake_call(**kwargs):
        return "not even close to JSON"

    with patch(
        "cyrenza.knowledge.auto_classifier._call_classifier", _fake_call,
    ):
        r = await classify_document(content="x", source_name="x")

    assert r.firm_knowledge_class == FirmKnowledgeClass.UNCLASSIFIED.value
    assert r.used_fallback is True


@pytest.mark.asyncio
async def test_classify_handles_wrong_shape():
    """JSON array instead of object → fallback."""
    async def _fake_call(**kwargs):
        return '["firm_generated", 0.9]'

    with patch(
        "cyrenza.knowledge.auto_classifier._call_classifier", _fake_call,
    ):
        r = await classify_document(content="x", source_name="x")

    assert r.firm_knowledge_class == FirmKnowledgeClass.UNCLASSIFIED.value
    assert r.used_fallback is True


# ---------------------------------------------------------------------------
# Determinism.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_classify_uses_temperature_zero():
    """Determinism property — the classifier sends temperature=0 to
    the provider so the same content classifies the same way every
    call."""
    captured: dict = {}

    async def _spy(**kwargs):
        # The fake here is _call_classifier itself; we need to inspect
        # the inner provider.stream call instead. Substitute provider.stream
        # directly to capture temperature.
        return '{"firm_knowledge_class": "firm_generated", "confidence": 0.9, "reason": "x"}'

    # Easier: patch provider.stream so we can read the temperature it
    # got. Less brittle than mocking _call_classifier.
    from cyrenza.knowledge import auto_classifier

    async def _fake_stream(*args, **kwargs):
        captured["temperature"] = kwargs.get("temperature")
        # Yield a single BlockDelta-shaped event.
        from cyrenza.llm.providers import BlockDelta
        yield BlockDelta(
            block_index=0, delta_type="text_delta",
            text='{"firm_knowledge_class": "firm_generated", "confidence": 0.9, "reason": "x"}',
        )

    class _FakeProv:
        async def stream(self, *args, **kwargs):
            captured["temperature"] = kwargs.get("temperature")
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(
                block_index=0, delta_type="text_delta",
                text=(
                    '{"firm_knowledge_class": "firm_generated", '
                    '"confidence": 0.9, "reason": "x"}'
                ),
            )

    with patch(
        "cyrenza.llm.providers.get_provider", lambda _p: _FakeProv(),
    ):
        await auto_classifier.classify_document(
            content="Some content", source_name="x",
        )

    assert captured.get("temperature") == 0.0, (
        "Auto-classifier must call provider.stream with "
        "temperature=0 for determinism"
    )
