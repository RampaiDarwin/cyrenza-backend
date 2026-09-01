"""Pre-turn intent classifier — Phase A3.

Covers :mod:`cyrenza.pipeline.intent_classifier`:

* Regex short-circuits on trivially small / chat-only messages (no LLM call).
* Classifier output parsing — JSON fence stripping, intent coercion,
  tool-name filtering against the agent's allowlist.
* Fallback / fail-open behaviour when the Haiku call raises.
* Metric recording at the provider boundary.

The LLM call itself is mocked at the provider layer so the tests run
deterministically without a real model.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from cyrenza.pipeline.intent_classifier import (
    _parse_classifier_output,
    _regex_shortcircuit,
    classify_intent,
)

# ---------------------------------------------------------------------------
# Regex short-circuit
# ---------------------------------------------------------------------------


class TestRegexShortcircuit:
    def test_tiny_message_is_chat(self):
        result = _regex_shortcircuit("ok")
        assert result is not None
        assert result.intent == "chat"
        assert result.source == "regex_shortcircuit"

    def test_single_word_ack_is_chat(self):
        result = _regex_shortcircuit("thanks!")
        assert result is not None
        assert result.intent == "chat"

    def test_substantial_message_goes_to_llm(self):
        result = _regex_shortcircuit(
            "Produce a credit analysis report for Acme Corp, "
            "covering Debt/EBITDA, revenue growth, and covenants."
        )
        assert result is None

    def test_self_contained_cre_question_starts_without_classifier_latency(self):
        result = _regex_shortcircuit("what is a cap rate")
        assert result is not None
        assert result.intent == "question"
        assert result.source == "regex_shortcircuit"

    @pytest.mark.parametrize(
        "message",
        (
            "What changed in this Deal?",
            "Explain the attached lease amendment.",
            "What does our acquisition Standard require?",
            "Where is the rent roll in Vault?",
        ),
    )
    def test_customer_context_questions_still_receive_tool_intent_classification(
        self,
        message: str,
    ):
        assert _regex_shortcircuit(message) is None

    def test_empty_string_is_chat(self):
        result = _regex_shortcircuit("")
        assert result is not None
        assert result.intent == "chat"


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


class TestParser:
    def test_fenced_json_deliverable(self):
        raw = (
            "```json\n"
            '{"intent": "deliverable", "required_tools": ["vault_evidence", '
            '"professional_production"], "artifact_expected": true, '
            '"confidence": 0.9}\n'
            "```"
        )
        result = _parse_classifier_output(
            raw, available_tools={"vault_evidence", "professional_production", "deal_analysis"},
        )
        assert result.intent == "deliverable"
        assert result.required_tools == ["vault_evidence", "professional_production"]
        assert result.artifact_expected is True
        assert result.confidence == 0.9
        assert result.source == "classifier"

    def test_bare_json_without_fence(self):
        raw = '{"intent": "chat", "required_tools": [], "confidence": 0.6}'
        result = _parse_classifier_output(raw, available_tools={"deal_analysis"})
        assert result.intent == "chat"
        assert result.required_tools == []
        assert result.confidence == 0.6

    def test_hallucinated_tools_filtered(self):
        """Classifier that names a tool the agent doesn't have → filtered."""
        raw = (
            "```json\n"
            '{"intent": "analysis", "required_tools": ["vault_evidence", '
            '"nonexistent_tool"], "artifact_expected": false, '
            '"confidence": 0.7}\n'
            "```"
        )
        result = _parse_classifier_output(
            raw, available_tools={"vault_evidence", "deal_analysis"},
        )
        # Only the available domain action remains; the hallucinated one is dropped.
        assert result.required_tools == ["vault_evidence"]

    def test_unknown_intent_coerces_to_chat(self):
        raw = '{"intent": "explode_universe", "required_tools": []}'
        result = _parse_classifier_output(raw, available_tools=set())
        assert result.intent == "chat"

    def test_malformed_json_returns_fallback(self):
        result = _parse_classifier_output(
            "{not valid json", available_tools=set(),
        )
        assert result.source == "fallback"
        assert result.intent == "chat"

    def test_non_object_json_returns_fallback(self):
        result = _parse_classifier_output(
            '["this", "is", "a", "list"]', available_tools=set(),
        )
        assert result.source == "fallback"

    def test_confidence_clamped_to_0_1(self):
        raw = '{"intent": "chat", "required_tools": [], "confidence": 5.0}'
        result = _parse_classifier_output(raw, available_tools=set())
        assert result.confidence == 1.0
        raw2 = '{"intent": "chat", "required_tools": [], "confidence": -2.0}'
        result2 = _parse_classifier_output(raw2, available_tools=set())
        assert result2.confidence == 0.0

    def test_non_list_required_tools_becomes_empty(self):
        raw = '{"intent": "chat", "required_tools": "vault_evidence"}'
        result = _parse_classifier_output(
            raw, available_tools={"vault_evidence"},
        )
        assert result.required_tools == []

    def test_extra_fields_ignored(self):
        raw = (
            '{"intent": "deliverable", "required_tools": [], '
            '"artifact_expected": true, "confidence": 0.8, '
            '"explanation": "user wants a memo", "foo": "bar"}'
        )
        result = _parse_classifier_output(raw, available_tools=set())
        assert result.intent == "deliverable"


# ---------------------------------------------------------------------------
# classify_intent — end-to-end with mocked provider
# ---------------------------------------------------------------------------


async def _mock_classifier_stream(text: str):
    """Yield provider events that end with a text_delta chunk containing
    ``text`` — mirrors the real provider's event shape so the classifier's
    text accumulation path runs unchanged."""
    from cyrenza.llm.providers import BlockDelta

    yield BlockDelta(delta_type="text_delta", text=text)


class _SWFRecorder:
    """Stands in for ``cyrenza.llm.providers.stream_with_fallback`` — the
    seam ``_call_classifier`` now uses for provider failover. Records each
    call and returns ``(stream, model, provider)`` where the stream yields a
    single text_delta carrying ``payload``. Patching here keeps these tests
    on the classifier's parse/coerce logic, isolated from the failover +
    circuit-breaker machinery (which is covered by the providers tests)."""

    def __init__(self, payload: str):
        self.payload = payload
        self.calls: list[dict] = []

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return _mock_classifier_stream(self.payload), kwargs.get("model"), "anthropic"


def _patch_swf(recorder: _SWFRecorder):
    return patch("cyrenza.llm.providers.stream_with_fallback", new=recorder)


@pytest.mark.asyncio
async def test_classify_intent_shortcircuits_on_ack():
    """'ok' never reaches the LLM — no provider calls."""
    rec = _SWFRecorder("ignored")
    with _patch_swf(rec):
        result = await classify_intent(
            user_message="ok", available_tools=["vault_evidence"],
        )
    assert result.source == "regex_shortcircuit"
    assert result.intent == "chat"
    assert rec.calls == []  # LLM never called


@pytest.mark.asyncio
async def test_classify_intent_returns_deliverable_from_llm():
    payload = (
        "```json\n"
        '{"intent": "deliverable", "required_tools": '
        '["vault_evidence", "professional_production"], '
        '"artifact_expected": true, "confidence": 0.9}\n'
        "```"
    )
    rec = _SWFRecorder(payload)
    with _patch_swf(rec):
        result = await classify_intent(
            user_message="Produce a credit analysis report for Acme Corp",
            available_tools=["vault_evidence", "professional_production", "deal_analysis"],
        )
    assert result.intent == "deliverable"
    assert "professional_production" in result.required_tools
    assert result.artifact_expected is True
    assert result.source == "classifier"
    assert len(rec.calls) == 1


@pytest.mark.asyncio
async def test_classify_intent_agent_without_tools_shortcircuits():
    """When the agent has no tools there's no point classifying — skip LLM."""
    rec = _SWFRecorder("ignored")
    with _patch_swf(rec):
        result = await classify_intent(
            user_message="Produce a detailed analysis please.",
            available_tools=[],
        )
    assert result.source == "regex_shortcircuit"
    assert rec.calls == []


@pytest.mark.asyncio
async def test_classify_intent_fails_open_on_all_providers_down():
    """stream_with_fallback raises only when EVERY provider failed →
    classify_intent fail-opens to the heuristic default."""

    async def _all_down(**kwargs):
        raise RuntimeError("all providers down (anthropic+openai+google)")

    with patch("cyrenza.llm.providers.stream_with_fallback", new=_all_down):
        result = await classify_intent(
            user_message="Produce a detailed report on something.",
            available_tools=["vault_evidence"],
        )
    assert result.source == "fallback"
    assert result.intent == "chat"
    assert result.has_required_tools is False
    # artifact_expected defaults False on fallback; pipeline treats it
    # the same as classifier returning {intent: chat}.


@pytest.mark.asyncio
async def test_classify_intent_falls_back_on_garbage_output():
    """Provider returns unparseable text → fallback."""
    rec = _SWFRecorder("the model said some prose instead of json")
    with _patch_swf(rec):
        result = await classify_intent(
            user_message="Something substantial that needs classifying.",
            available_tools=["vault_evidence"],
        )
    assert result.source == "fallback"


@pytest.mark.asyncio
async def test_classify_intent_filters_hallucinated_tools():
    """Classifier hallucinates a tool not in available_tools → filtered."""
    payload = (
        '```json\n'
        '{"intent": "analysis", "required_tools": '
        '["vault_evidence", "ghost_tool"], '
        '"artifact_expected": false, "confidence": 0.8}\n'
        '```'
    )
    rec = _SWFRecorder(payload)
    with _patch_swf(rec):
        result = await classify_intent(
            user_message="Analyse my balance sheet in depth please.",
            available_tools=["vault_evidence", "deal_analysis"],
        )
    assert result.required_tools == ["vault_evidence"]
    assert "ghost_tool" not in result.required_tools


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_intent_classifier_records_metric_per_call():
    """record_intent_classification is called for each classify_intent."""
    with patch(
        "cyrenza.observability.metrics.record_intent_classification",
        new=MagicMock(),
    ) as mock_rec:
        await classify_intent(
            user_message="ok", available_tools=["vault_evidence"],
        )
    # At least one call — the recorder may be a sync no-op; what matters
    # is the wrap wasn't swallowed by exception.
    assert mock_rec.call_count >= 1
