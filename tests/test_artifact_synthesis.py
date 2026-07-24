"""Artifact synthesis engine tests — Phase 1.

Covers:
  * spec.py — dataclass construction, Findings shaping, defaults
  * templates.py — every registered type has required sections, min-word floor is sane
  * prompts.py — message construction includes sections, findings, domain/type guidance
  * quality_gate.py — pass/fail behavior on word count, missing sections, ratio, citations
  * synthesizer.py — JSON parsing tolerance + failure surfaces
  * engine.py — pass on first try, retry escalation, fail on double-rejection
  * create_artifact tool — schema includes new fields, _should_run_synthesis routing,
    backwards compat when synthesis disabled, metadata persisted on artifact row

The engine is exercised end-to-end with a mocked provider so tests run fast
and deterministic — no live LLM keys.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza import models as _models  # noqa: F401 — register tables for fixtures

# ---------------------------------------------------------------------------
# spec.py
# ---------------------------------------------------------------------------


class TestSpec:
    def test_artifact_type_enum_has_expected_values(self):
        from cyrenza.tools.artifact_synthesis import ArtifactType

        all_types = ArtifactType.all()
        assert "cre_investment_memo" in all_types
        assert "cre_valuation" in all_types
        assert "lease_abstract" in all_types
        assert "report" in all_types  # generic fallback
        # No duplicates
        assert len(all_types) == len(set(all_types))

    def test_audience_has_word_targets(self):
        from cyrenza.tools.artifact_synthesis import Audience

        for a in Audience.all():
            assert a in Audience.MIN_WORDS
            assert a in Audience.TARGET_RANGE
            assert Audience.MIN_WORDS[a] >= 1000  # real deliverables are substantial

    def test_findings_from_dict_accepts_empty(self):
        from cyrenza.tools.artifact_synthesis import Findings

        f = Findings.from_dict(None)
        assert f.is_empty()
        f2 = Findings.from_dict({})
        assert f2.is_empty()

    def test_findings_from_dict_roundtrip(self):
        from cyrenza.tools.artifact_synthesis import Findings

        raw = {
            "key_metrics": [{"name": "IRR", "value": "22%"}],
            "risks": [{"risk": "FX exposure", "probability": "med"}],
            "unknown_field": {"a": 1},  # should land in extras
        }
        f = Findings.from_dict(raw)
        assert not f.is_empty()
        assert f.key_metrics[0]["name"] == "IRR"
        assert f.risks[0]["probability"] == "med"
        assert f.extras.get("unknown_field") == {"a": 1}

    def test_findings_prompt_json_omits_empty_buckets(self):
        from cyrenza.tools.artifact_synthesis import Findings

        f = Findings(key_metrics=[{"name": "x"}])
        j = f.to_prompt_json()
        assert "key_metrics" in j
        assert "tables" not in j
        assert "risks" not in j

    def test_artifact_spec_from_tool_args_defaults(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec

        spec = ArtifactSpec.from_tool_args(
            {"title": "Thing", "format": "docx"},
            fallback_narrative="agent chat",
            agent_name="Credit Analyst",
        )
        assert spec.title == "Thing"
        assert spec.format == "docx"
        assert spec.artifact_type == "report"  # default
        assert spec.audience == "executive"
        assert spec.domain == "general"
        assert spec.narrative == "agent chat"
        assert spec.agent_name == "Credit Analyst"

    def test_artifact_spec_has_structured_input(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec

        plain = ArtifactSpec.from_tool_args(
            {"title": "x", "format": "docx"},
            fallback_narrative="chat",
        )
        # No findings, no type, no domain — bare legacy call
        assert not plain.has_structured_input()

        typed = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx",
            "artifact_type": "cre_investment_memo",
        })
        assert typed.has_structured_input()

        with_findings = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx",
            "findings": {"key_metrics": [{"name": "a"}]},
        })
        assert with_findings.has_structured_input()

    def test_synthesized_section_word_count(self):
        from cyrenza.tools.artifact_synthesis import SynthesizedSection

        s = SynthesizedSection(heading="H", body="one two three four", order=1)
        assert s.word_count() == 4
        assert SynthesizedSection("H", "", 1).word_count() == 0

    def test_synthesis_result_markdown_preserves_order(self):
        from cyrenza.tools.artifact_synthesis import (
            SynthesisResult,
            SynthesizedSection,
        )

        r = SynthesisResult(
            title="T",
            sections=[
                SynthesizedSection("Second", "second body", order=2),
                SynthesizedSection("First", "first body", order=1),
            ],
            model_used="x", input_tokens=0, output_tokens=0,
            latency_ms=0.0, quality_score=1.0,
        )
        md = r.to_markdown()
        assert md.index("First") < md.index("Second")
        rs = r.to_renderer_sections()
        assert rs[0]["title"] == "First"


# ---------------------------------------------------------------------------
# templates.py
# ---------------------------------------------------------------------------


class TestTemplates:
    def test_all_artifact_types_have_templates(self):
        from cyrenza.tools.artifact_synthesis import ArtifactType
        from cyrenza.tools.artifact_synthesis.templates import (
            TEMPLATES,
            resolve_template,
        )

        for t in ArtifactType.all():
            assert t in TEMPLATES
            assert resolve_template(t), f"no template for {t}"

    def test_every_template_has_at_least_one_required_section(self):
        from cyrenza.tools.artifact_synthesis.templates import TEMPLATES

        for artifact_type, sections in TEMPLATES.items():
            required = [s for s in sections if s.required]
            assert required, f"{artifact_type} has no required sections"

    def test_unknown_type_falls_back_to_report(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            TEMPLATES,
            resolve_template,
        )

        unknown = resolve_template("this_is_not_a_real_type")
        report = TEMPLATES["report"]
        assert unknown == report

    def test_required_headings_is_subset_of_template(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            required_headings,
            resolve_template,
        )

        for t in ("cre_investment_memo", "cre_valuation", "lease_abstract", "report"):
            req = required_headings(t)
            template_headings = [s.heading for s in resolve_template(t)]
            assert set(req).issubset(set(template_headings))
            assert req  # not empty

    def test_template_min_words_is_substantial(self):
        """Templates floor at a serious word count — no trivial artifacts.

        Exception: genuinely short-form NAMED documents (e.g. an
        event-driven SEC Form 8-K current report, which is often half a
        page) are legitimately brief — forcing them to a 1000-word floor
        would pad them, which is anti-professional. Those are allowlisted
        with a lower floor that still catches truly trivial templates.
        """
        from cyrenza.tools.artifact_synthesis.templates import (
            TEMPLATES,
            template_min_words,
        )

        # Short-form named documents — legitimately brief by their nature.
        short_form = {"form_8k"}
        for artifact_type in TEMPLATES.keys():
            m = template_min_words(artifact_type)
            floor = 300 if artifact_type in short_form else 1000
            assert m >= floor, (
                f"{artifact_type} sums to only {m} min words — too thin"
            )


# ---------------------------------------------------------------------------
# prompts.py
# ---------------------------------------------------------------------------


class TestPrompts:
    def test_system_prompt_forbids_copy_paste(self):
        from cyrenza.tools.artifact_synthesis.prompts import SYSTEM_PROMPT

        assert "never copy-paste" in SYSTEM_PROMPT.lower() or \
               "do not copy" in SYSTEM_PROMPT.lower() or \
               "not the body" in SYSTEM_PROMPT.lower()
        # It also requires citations
        assert "cite" in SYSTEM_PROMPT.lower() or "source" in SYSTEM_PROMPT.lower()

    def test_build_messages_contains_required_headings(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.prompts import build_synthesis_messages

        spec = ArtifactSpec.from_tool_args({
            "title": "Atlantic Quarter Valuation",
            "format": "docx",
            "artifact_type": "cre_valuation",
            "audience": "client",
            "domain": "commercial_real_estate",
            "findings": {
                "key_metrics": [{"name": "R/sqm", "value": "R45,000"}],
            },
            "narrative": "I've analyzed 6 comparable sales...",
        })
        sys_p, msgs = build_synthesis_messages(spec)
        combined = sys_p + "\n".join(m["content"] for m in msgs)
        # Every CRE valuation required heading must appear in the user prompt
        for heading in [
            "Summary of Value",
            "Property Description",
            "Market Overview",
            "Income Approach (DCF / Direct Cap)",
            "Sales Comparison Approach",
            "Cost Approach",
            "Reconciliation",
            "Assumptions and Limiting Conditions",
            "Certification",
        ]:
            assert heading in combined

    def test_build_messages_injects_findings_json(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.prompts import build_synthesis_messages

        spec = ArtifactSpec.from_tool_args({
            "title": "Memo",
            "format": "docx",
            "artifact_type": "memo",
            "findings": {"key_metrics": [{"name": "IRR", "value": "22%"}]},
        })
        _, msgs = build_synthesis_messages(spec)
        combined = "\n".join(m["content"] for m in msgs)
        assert "IRR" in combined
        assert "22%" in combined

    def test_build_messages_domain_specific_guidance(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.prompts import build_synthesis_messages

        spec = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx",
            "artifact_type": "cre_investment_memo",
            "domain": "commercial_real_estate",
        })
        _, msgs = build_synthesis_messages(spec)
        combined = "\n".join(m["content"] for m in msgs)
        assert "commercial_real_estate" in combined.lower()
        assert "rent roll" in combined.lower() or "cap-rate" in combined.lower()

    def test_retry_messages_include_failure_reasons(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.prompts import build_retry_messages

        spec = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx", "artifact_type": "memo",
        })
        sys_p, msgs = build_retry_messages(
            spec,
            failure_reasons=["missing section: Recommendation", "below word floor"],
            previous_output="prior bad output",
        )
        assert any("missing section" in m["content"] for m in msgs)
        assert any("word floor" in m["content"] for m in msgs)


# ---------------------------------------------------------------------------
# quality_gate.py
# ---------------------------------------------------------------------------


def _make_result(sections, narrative=""):
    """Factory: build a SynthesisResult with given (heading, body) pairs."""
    from cyrenza.tools.artifact_synthesis import (
        SynthesisResult,
        SynthesizedSection,
    )

    return SynthesisResult(
        title="Test",
        sections=[
            SynthesizedSection(heading=h, body=b, order=i + 1)
            for i, (h, b) in enumerate(sections)
        ],
        model_used="test-model",
        input_tokens=0, output_tokens=0,
        latency_ms=0.0, quality_score=0.0,
    )


def _rich_memo_body(word_target: int = 400) -> str:
    """Build a body with AT LEAST ``word_target`` words, all numeric
    claims PROV-marked so it passes the synthesis quality gate.

    Every numeric claim carries a
    ``[PROV:chunk_id:source_file_id:page]`` marker — the only
    citation format the synthesiser emits. One ``[ASSUMPTION: ...]``
    flag is included so the helper also exercises the flag vocabulary.

    ``word_target`` defaults to 400 so the ``internal_peer`` audience
    floor (1500 words across 4 memo sections = 375/section) is met
    without caller-side over-allocation.
    """
    base = (
        "We recommend proceeding with the transaction at $45 million "
        "[PROV:c1:f-term-sheet:1]. Revenue grew 22% YoY "
        "[PROV:c2:f-q3-financials:3] and gross margin expanded 350 bps "
        "[PROV:c3:f-mgmt-deck:7]. Customer concentration is 40% top-10 "
        "[ASSUMPTION: based on CY24 ARR schedule]. The 3.5x Debt/EBITDA "
        "[PROV:c4:f-lender-model:12] is within covenant headroom. "
    )
    words_per = len(base.split())
    # Ceiling division — produce >= word_target words.
    reps = max(1, -(-word_target // words_per))
    return base * reps


class TestQualityGate:
    def test_passes_on_rich_document(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.quality_gate import evaluate
        from cyrenza.tools.artifact_synthesis.templates import required_headings

        spec = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx",
            "artifact_type": "memo",
            "audience": "internal_peer",  # lowest floor (1500)
        })
        # Memo Analysis section needs ≥ 600 words per template; give
        # every section at least 700 so the per-section floor is
        # comfortably cleared.
        sections = [
            (h, _rich_memo_body(700)) for h in required_headings("memo")
        ]
        result = _make_result(sections, narrative="short chat")
        report = evaluate(result, spec)
        assert report.passed, f"Expected pass; issues: {report.error_messages()}"
        assert report.score > 0.7

    def test_fails_on_missing_required_section(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.quality_gate import evaluate

        spec = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx",
            "artifact_type": "memo", "audience": "internal_peer",
        })
        # Deliberately drop the Recommendation section.
        result = _make_result([
            ("Summary", _rich_memo_body(500)),
            ("Background", _rich_memo_body(500)),
            ("Analysis", _rich_memo_body(700)),
            # Recommendation missing
        ])
        report = evaluate(result, spec)
        assert not report.passed
        assert any("Recommendation" in m for m in report.error_messages())

    def test_fails_below_audience_word_floor(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.quality_gate import evaluate
        from cyrenza.tools.artifact_synthesis.templates import required_headings

        spec = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx",
            "artifact_type": "memo", "audience": "board",  # 4000 word floor
        })
        sections = [(h, "tiny body with some words here") for h in required_headings("memo")]
        result = _make_result(sections)
        report = evaluate(result, spec)
        assert not report.passed
        assert any("word" in m.lower() for m in report.error_messages())

    def test_fails_on_low_ratio_vs_narrative(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.quality_gate import evaluate
        from cyrenza.tools.artifact_synthesis.templates import required_headings

        spec = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx",
            "artifact_type": "memo", "audience": "internal_peer",
        })
        # Narrative is long; artifact is only 1.5x — fails ratio check.
        narrative = " ".join(["token"] * 1200)
        spec.narrative = narrative
        sections = [(h, _rich_memo_body(500)) for h in required_headings("memo")]
        result = _make_result(sections)
        report = evaluate(result, spec)
        assert not report.passed
        assert any("narrative" in m.lower() or "ratio" in m.lower()
                   for m in report.error_messages())

    def test_fuzzy_heading_match(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.quality_gate import evaluate

        spec = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx",
            "artifact_type": "cre_investment_memo", "audience": "internal_peer",
        })
        # Use "Risks and Mitigants" vs template's "Risks & Mitigants" — fuzzy match should accept.
        from cyrenza.tools.artifact_synthesis.templates import required_headings
        headings = [
            h.replace("&", "and") for h in required_headings("cre_investment_memo")
        ]
        sections = [(h, _rich_memo_body(500)) for h in headings]
        result = _make_result(sections)
        report = evaluate(result, spec)
        # Should not fail for missing sections (fuzzy match saves it).
        assert all("Missing required sections" not in m
                   for m in report.error_messages())


# ---------------------------------------------------------------------------
# synthesizer.py — JSON parsing
# ---------------------------------------------------------------------------


class TestJsonParsing:
    def test_parses_fenced_json(self):
        from cyrenza.tools.artifact_synthesis.synthesizer import (
            _parse_synthesis_json,
        )

        raw = 'preamble\n```json\n{"title": "T", "sections": [{"heading": "H", "body": "B"}]}\n```\nafter'
        parsed = _parse_synthesis_json(raw)
        assert parsed["title"] == "T"
        assert parsed["sections"][0]["heading"] == "H"

    def test_parses_unfenced_json(self):
        from cyrenza.tools.artifact_synthesis.synthesizer import (
            _parse_synthesis_json,
        )

        raw = '{"title": "T", "sections": [{"heading": "H", "body": "B"}]}'
        parsed = _parse_synthesis_json(raw)
        assert parsed["title"] == "T"

    def test_parses_with_surrounding_prose(self):
        from cyrenza.tools.artifact_synthesis.synthesizer import (
            _parse_synthesis_json,
        )

        raw = 'Sure! Here you go:\n{"title": "T", "sections": [{"heading": "H", "body": "B"}]}\nHope that helps.'
        parsed = _parse_synthesis_json(raw)
        assert parsed["sections"][0]["body"] == "B"

    def test_strips_trailing_commas(self):
        from cyrenza.tools.artifact_synthesis.synthesizer import (
            _parse_synthesis_json,
        )

        raw = '{"title": "T", "sections": [{"heading": "H", "body": "B",},],}'
        parsed = _parse_synthesis_json(raw)
        assert parsed["title"] == "T"

    def test_raises_on_no_json(self):
        from cyrenza.tools.artifact_synthesis.synthesizer import (
            SynthesizerError,
            _parse_synthesis_json,
        )

        with pytest.raises(SynthesizerError):
            _parse_synthesis_json("no json here, just words")

    def test_raises_on_missing_sections(self):
        from cyrenza.tools.artifact_synthesis.synthesizer import (
            SynthesizerError,
            _parse_synthesis_json,
        )

        with pytest.raises(SynthesizerError):
            _parse_synthesis_json('{"title": "T"}')

    def test_raises_on_empty_sections(self):
        from cyrenza.tools.artifact_synthesis.synthesizer import (
            SynthesizerError,
            _parse_synthesis_json,
        )

        with pytest.raises(SynthesizerError):
            _parse_synthesis_json('{"title": "T", "sections": []}')


# ---------------------------------------------------------------------------
# engine.py — end-to-end with mocked LLM
# ---------------------------------------------------------------------------


def _mock_synthesis_response(
    *, title: str = "Artifact", headings: list[str], body_per_section: str
) -> str:
    """Build a plausible LLM response as fenced JSON."""
    sections = [
        {"heading": h, "body": body_per_section, "order": i + 1}
        for i, h in enumerate(headings)
    ]
    return "```json\n" + json.dumps({"title": title, "sections": sections}) + "\n```"


class TestEngine:
    @pytest.mark.asyncio
    async def test_engine_passes_on_first_try(self):
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.engine import synthesize_artifact
        from cyrenza.tools.artifact_synthesis.templates import required_headings

        spec = ArtifactSpec.from_tool_args({
            "title": "IC Memo",
            "format": "docx",
            "artifact_type": "memo",
            "audience": "internal_peer",
            "findings": {"key_metrics": [{"name": "IRR", "value": "22%"}]},
            "narrative": "short",
        })
        headings = required_headings("memo")
        raw = _mock_synthesis_response(
            title="IC Memo",
            headings=headings,
            body_per_section=_rich_memo_body(700),
        )
        with patch(
            "cyrenza.tools.artifact_synthesis.engine.synthesize",
            AsyncMock(return_value=_make_result_from_raw(raw)),
        ):
            result = await synthesize_artifact(spec)

        assert result.quality_score > 0.5
        assert not result.retried
        assert len(result.sections) == len(headings)

    @pytest.mark.asyncio
    async def test_engine_retries_then_passes(self):
        """First attempt thin; retry adds depth and passes."""
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.templates import required_headings

        spec = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx",
            "artifact_type": "memo", "audience": "internal_peer",
            "narrative": "short",
        })
        headings = required_headings("memo")
        thin_raw = _mock_synthesis_response(
            title="x", headings=headings[:1],  # missing sections
            body_per_section="tiny",
        )
        rich_raw = _mock_synthesis_response(
            title="x", headings=headings,
            body_per_section=_rich_memo_body(700),
        )
        from cyrenza.tools.artifact_synthesis.engine import synthesize_artifact as _entry
        # Sequence: first call returns thin; second (retry) returns rich.
        responses = [_make_result_from_raw(thin_raw), _make_result_from_raw(rich_raw)]
        mock_synth = AsyncMock(side_effect=responses)
        with patch(
            "cyrenza.tools.artifact_synthesis.engine.synthesize",
            mock_synth,
        ):
            result = await _entry(spec)

        assert result.retried
        assert mock_synth.await_count == 2

    @pytest.mark.asyncio
    async def test_engine_ships_best_draft_on_double_quality_failure(self):
        # NEVER-FAIL-ARTIFACT (2026-06-06): a quality-gate miss on BOTH
        # attempts must NOT raise / produce no deliverable. The engine ships
        # the best-scoring draft with quality_gate_failed=True + caveats.
        from cyrenza.tools.artifact_synthesis import ArtifactSpec
        from cyrenza.tools.artifact_synthesis.engine import synthesize_artifact
        from cyrenza.tools.artifact_synthesis.templates import required_headings

        spec = ArtifactSpec.from_tool_args({
            "title": "x", "format": "docx",
            "artifact_type": "memo", "audience": "board",  # high floor
        })
        # Both attempts return same thin output → both fail gate.
        thin_raw = _mock_synthesis_response(
            title="x", headings=required_headings("memo")[:1],
            body_per_section="tiny",
        )
        mock_synth = AsyncMock(side_effect=[
            _make_result_from_raw(thin_raw),
            _make_result_from_raw(thin_raw),
        ])
        with patch(
            "cyrenza.tools.artifact_synthesis.engine.synthesize",
            mock_synth,
        ):
            result = await synthesize_artifact(spec)

        assert result is not None, "engine must ship a draft, not nothing"
        assert result.quality_gate_failed is True
        assert result.quality_notes, "shipped draft must carry quality caveats"
        assert mock_synth.await_count == 2  # initial + escalated retry


def _make_result_from_raw(raw: str):
    """Helper — turn a raw LLM JSON string into a SynthesisResult without
    going through the provider stack."""
    from cyrenza.tools.artifact_synthesis.spec import (
        SynthesisResult,
    )
    from cyrenza.tools.artifact_synthesis.synthesizer import (
        _parse_synthesis_json,
        _to_sections,
    )

    parsed = _parse_synthesis_json(raw)
    sections = _to_sections(parsed)
    return SynthesisResult(
        title=parsed.get("title") or "Test",
        sections=sections,
        model_used="claude-opus-4-6",
        input_tokens=500, output_tokens=3000, latency_ms=1500.0,
        quality_score=0.0,
    )


# ---------------------------------------------------------------------------
# create_artifact tool — schema + routing + backwards compat
# ---------------------------------------------------------------------------


class TestCreateArtifactSchema:
    def test_schema_has_synthesis_fields(self):
        from cyrenza.tools.create_artifact import CreateArtifactTool

        params = CreateArtifactTool().parameters
        props = params["properties"]
        assert "artifact_type" in props
        assert "audience" in props
        assert "domain" in props
        assert "findings" in props
        assert "narrative" in props
        # Legacy fields preserved
        assert "content" in props
        assert "sections" in props
        # Artifact types include domain-specific ones
        assert "cre_investment_memo" in props["artifact_type"]["enum"]
        assert "cre_valuation" in props["artifact_type"]["enum"]
        assert "cma" not in props["artifact_type"]["enum"]
        # Audiences complete
        assert set(props["audience"]["enum"]) >= {
            "executive", "board", "client", "internal_peer", "regulator",
        }

    def test_description_mentions_two_part_model(self):
        from cyrenza.tools.create_artifact import CreateArtifactTool

        desc = CreateArtifactTool().description.lower()
        # The description should explicitly refer to findings + narrative + synthesis.
        assert "findings" in desc
        assert "narrative" in desc
        assert "synthesi" in desc  # "synthesis" / "synthesizes" / "synthesized"


class TestShouldRunSynthesis:
    def test_legacy_bare_call_opts_in(self):
        from cyrenza.tools.create_artifact import _should_run_synthesis

        assert _should_run_synthesis({"title": "x", "format": "docx"})

    def test_with_findings_opts_in(self):
        from cyrenza.tools.create_artifact import _should_run_synthesis

        assert _should_run_synthesis({
            "title": "x", "format": "docx",
            "findings": {"key_metrics": [{"name": "a"}]},
        })

    def test_explicit_type_opts_in(self):
        from cyrenza.tools.create_artifact import _should_run_synthesis

        assert _should_run_synthesis({
            "title": "x", "format": "docx",
            "artifact_type": "cre_investment_memo",
        })

    def test_hand_authored_sections_opts_out(self):
        from cyrenza.tools.create_artifact import _should_run_synthesis

        assert not _should_run_synthesis({
            "title": "x", "format": "docx",
            "sections": [{"title": "H", "content": "body"}],
        })


class TestGlobalPromptInjection:
    def test_system_prompt_steers_agent_to_findings_model(self):
        """All 160 specialist agents pick up this guidance via build_system_prompt.

        The ARTIFACT CREATION block now renders only for agents whose
        tools include ``create_artifact`` — i.e. the 160 specialists.
        Reviewers (35 _system agents) don't have the tool and don't
        need the block.
        """
        from cyrenza.pipeline.prompt import build_system_prompt

        spec = {
            "agent_id": "test",
            "name": "Test",
            "system_prompt": "You are a test agent.",
            "tools": ["create_artifact", "vault_search"],
            "produces": ["credit_analysis"],
        }
        out = build_system_prompt(spec)
        lowered = out.lower()
        assert "two-part" in lowered or "two distinct" in lowered
        assert "findings" in lowered
        assert "narrative" in lowered
        assert "synthesi" in lowered
        # And it should explicitly tell agents NOT to dump the whole doc in chat
        assert "3-10x" in out or "3x" in out
