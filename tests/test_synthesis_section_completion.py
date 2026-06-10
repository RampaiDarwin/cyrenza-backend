"""Self-healing section completion (synthesizer).

Capacity-limited models (free-tier Gemini Flash, local Ollama) truncate long
multi-section documents; the salvage parser keeps completed sections but the
rest are absent. The synthesizer must then ask the SAME model for ONLY the
missing required sections and merge — and stay inert for capable one-shot
models. LLM is stubbed at the _complete_once boundary throughout.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from cyrenza.tools.artifact_synthesis import synthesizer as syn
from cyrenza.tools.artifact_synthesis.spec import ArtifactSpec, Findings

# The 10 required headings of the authored cre_investment_memo template.
CRE_MEMO_HEADINGS = [
    "Executive Summary and Recommendation",
    "Asset Overview",
    "Market and Submarket",
    "Tenancy and Rent Roll",
    "Physical and Environmental Condition",
    "Business Plan and Hold Strategy",
    "Financial Returns (Levered/Unlevered)",
    "Sensitivity Analysis",
    "Risks and Mitigants",
    "Transaction Structure",
]


def _spec() -> ArtifactSpec:
    return ArtifactSpec(
        title="Test IC Memo",
        format="docx",
        artifact_type="cre_investment_memo",
        audience="board",
        domain="commercial_real_estate",
        findings=Findings(),
    )


def _payload(headings: list[str]) -> str:
    return json.dumps({
        "title": "Test IC Memo",
        "sections": [
            {"heading": h, "body": f"Substantive body for {h}."}
            for h in headings
        ],
    })


def _stub(responses: list[str], calls: list[dict]):
    async def fake_complete_once(*, model, system_prompt, messages, max_tokens):
        calls.append({"messages": messages, "max_tokens": max_tokens})
        idx = min(len(calls) - 1, len(responses) - 1)
        return syn._LLMResponse(
            raw_text=responses[idx],
            model_used=model.model_id,
            input_tokens=100,
            output_tokens=200,
            latency_ms=50.0,
        )
    return fake_complete_once


def test_truncated_first_pass_completes_missing_sections(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(
        syn,
        "_complete_once",
        _stub(
            [_payload(CRE_MEMO_HEADINGS[:6]), _payload(CRE_MEMO_HEADINGS[6:])],
            calls,
        ),
    )
    result = asyncio.run(
        syn.synthesize(_spec(), "system", [{"role": "user", "content": "go"}],
                       model_override="gpt-5.4")
    )

    assert len(calls) == 2, "expected exactly one completion pass"
    assert len(result.sections) == 10
    assert [s.heading for s in result.sections] == CRE_MEMO_HEADINGS
    assert [s.order for s in result.sections] == list(range(1, 11))
    # The completion turn must name the missing sections and forbid repeats.
    follow_up = calls[1]["messages"][-1]["content"]
    assert "Financial Returns (Levered/Unlevered)" in follow_up
    assert "Do NOT repeat" in follow_up
    # Token usage accumulates across passes.
    assert result.input_tokens == 200
    assert result.output_tokens == 400


def test_complete_first_pass_makes_no_extra_calls(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(
        syn, "_complete_once", _stub([_payload(CRE_MEMO_HEADINGS)], calls)
    )
    result = asyncio.run(
        syn.synthesize(_spec(), "system", [{"role": "user", "content": "go"}],
                       model_override="gpt-5.4")
    )
    assert len(calls) == 1, "capable one-shot model must not trigger completion"
    assert len(result.sections) == 10
    assert result.input_tokens == 100 and result.output_tokens == 200


def test_failed_follow_up_ships_first_pass_draft(monkeypatch):
    calls: list[dict] = []

    async def flaky(*, model, system_prompt, messages, max_tokens):
        calls.append(1)
        if len(calls) == 1:
            return syn._LLMResponse(
                raw_text=_payload(CRE_MEMO_HEADINGS[:6]),
                model_used=model.model_id,
                input_tokens=100, output_tokens=200, latency_ms=50.0,
            )
        raise RuntimeError("provider exploded mid-completion")

    monkeypatch.setattr(syn, "_complete_once", flaky)
    result = asyncio.run(
        syn.synthesize(_spec(), "system", [{"role": "user", "content": "go"}],
                       model_override="gpt-5.4")
    )
    # Never-fail: the 6-section first-pass draft ships rather than raising.
    assert len(result.sections) == 6
    assert [s.heading for s in result.sections] == CRE_MEMO_HEADINGS[:6]


def test_unproductive_pass_stops_loop(monkeypatch):
    # Follow-ups keep returning ONLY already-written sections — the loop must
    # stop after one unproductive pass instead of burning all passes.
    calls: list[dict] = []
    monkeypatch.setattr(
        syn,
        "_complete_once",
        _stub(
            [_payload(CRE_MEMO_HEADINGS[:6]), _payload(CRE_MEMO_HEADINGS[:2])],
            calls,
        ),
    )
    result = asyncio.run(
        syn.synthesize(_spec(), "system", [{"role": "user", "content": "go"}],
                       model_override="gpt-5.4")
    )
    assert len(calls) == 2, "loop must stop after an unproductive pass"
    assert len(result.sections) == 6


def test_heading_match_tolerates_paraphrase():
    assert syn._heading_matches(
        "Financial Returns (Levered/Unlevered)", "Financial Returns"
    )
    assert syn._heading_matches("Risks and Mitigants", "Risks & Mitigants")
    assert not syn._heading_matches("Asset Overview", "Sensitivity Analysis")
