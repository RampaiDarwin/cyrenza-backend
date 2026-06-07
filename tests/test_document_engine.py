"""DE Phase 1 — named-document engine + Phase 0.5 provider-resolution tests.

Pure registry / prompt / model-resolution tests — no LLM, no DB. These lock
the contracts that make Cyrenza resolve and shape NAMED documents (the fix
for "generic deliverables"):

  * alias-aware, formatting-insensitive type resolution
  * loud generic fallback (observable, not silent)
  * the document blueprint (DNA + required inputs) reaching the synthesis prompt
  * the Form 10-K flagship's canonical structure
  * back-compat for the 295 pre-upgrade specs
  * billing-dead provider ids routing to the live OpenAI equivalent
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from cyrenza.llm.registry import get_model
from cyrenza.tools.artifact_synthesis import templates as T


def test_registry_loads_and_form_10k_registered():
    types = T.all_artifact_types()
    assert "report" in types
    assert "form_10k" in types
    assert len(types) >= 296


@pytest.mark.parametrize(
    "name,expected",
    [
        ("form_10k", "form_10k"),
        ("Form 10-K", "form_10k"),
        ("10-K", "form_10k"),
        ("10k", "form_10k"),
        ("annual report on Form 10-K", "form_10k"),
        ("Form 10-K annual report", "form_10k"),
        ("credit_memo", "credit_memo"),
        ("credit memo", "credit_memo"),
        ("Credit Memo", "credit_memo"),
        ("pitchbook", "pitch_book"),
        ("CMA", "cma"),
    ],
)
def test_alias_resolution(name, expected):
    assert T.resolve_artifact_type(name) == expected


def test_near_miss_no_longer_degrades_to_generic():
    # Pre-upgrade, exact-string matching degraded these to the generic
    # 'report' skeleton (the silent root cause of generic deliverables).
    for n in ["credit memo", "Credit Memo", "Form 10-K", "10-K", "pitchbook"]:
        assert not T.is_generic_fallback(n), n


def test_unknown_type_is_loud_generic_fallback():
    assert T.is_generic_fallback("totally_made_up_doc_xyz")
    secs = T.resolve_template("totally_made_up_doc_xyz")
    assert [s.heading for s in secs] == [
        s.heading for s in T.TEMPLATES["report"]
    ]


def test_form_10k_blueprint_metadata():
    m = T.doc_meta("Form 10-K")  # alias-resolved
    assert m is not None
    assert m.artifact_type == "form_10k"
    assert m.vertical == "finance"
    assert m.region == "US"
    assert len(m.aliases) >= 8
    assert len(m.document_dna) > 500
    assert len(m.required_inputs) >= 8


def test_form_10k_canonical_items_present():
    headings = [s.heading for s in T.resolve_template("form_10k")]
    for item in [
        "Item 1. Business",
        "Item 1A. Risk Factors",
        "Item 1C. Cybersecurity",
        "Item 7. Management's Discussion and Analysis of Financial "
        "Condition and Results of Operations",
        "Item 8. Financial Statements and Supplementary Data",
        "Item 9A. Controls and Procedures",
        "Item 15. Exhibit and Financial Statement Schedules",
    ]:
        assert item in headings, item
    # A real 10-K is comprehensive: many required Items.
    assert len(T.required_headings("form_10k")) >= 15


def test_existing_specs_back_compat():
    # A pre-upgrade spec with no blueprint authored loads with an empty
    # DocMeta + unchanged sections. 'memo' is a generic spec we have not
    # enriched (credit_memo now carries a blueprint).
    m = T.doc_meta("memo")
    assert m is not None
    assert m.aliases == ()
    assert m.document_dna == ""
    assert m.required_inputs == ()
    assert len(T.resolve_template("memo")) >= 1


def test_blueprint_reaches_synthesis_prompt():
    from cyrenza.tools.artifact_synthesis.prompts import build_synthesis_messages
    from cyrenza.tools.artifact_synthesis.spec import Audience, Domain

    spec = SimpleNamespace(
        artifact_type="Form 10-K",  # user-typed form, not the canonical id
        title="Acme Robotics Inc. FY2025 Annual Report",
        audience=Audience.EXECUTIVE,
        domain=Domain.FINANCE,
        narrative="draft the 10-K",
        findings=SimpleNamespace(to_prompt_json=lambda: {"note": "test"}),
        resolved_template=None,
        resolved_type_guidance=None,
    )
    _sys, msgs = build_synthesis_messages(spec)
    user = msgs[0]["content"]
    assert "DOCUMENT DNA" in user
    assert "REQUIRED INPUTS" in user
    assert "[MISSING INPUT:" in user
    assert "Item 1A. Risk Factors" in user
    assert "forward-looking" in user.lower()


def test_section_inputs_parsed():
    # The blueprint's per-section inputs are parsed onto SectionSpec.
    secs = {s.heading: s for s in T.resolve_template("form_10k")}
    biz = secs["Item 1. Business"]
    assert isinstance(biz.inputs, tuple)
    assert len(biz.inputs) >= 1


@pytest.mark.parametrize(
    "dead_id",
    [
        "claude-opus-4-6",
        "claude-sonnet-4-6",
        "claude-haiku-4-5-20251001",
        "gemini-2.5-pro",
    ],
)
def test_dead_provider_ids_route_to_openai_at_call_time(dead_id):
    # Phase 0.5 R2 — get_model stays a pure lookup (pricing/eval keep real
    # identity), but the call-time redirect routes a billing-dead model to
    # the live OpenAI equivalent so no request tries a dead provider.
    from cyrenza.llm.registry import live_equivalent_model

    assert get_model(dead_id).provider in ("anthropic", "google")  # pure lookup
    assert live_equivalent_model(get_model(dead_id)).provider == "openai"


def test_unknown_model_resolves_live_to_openai():
    from cyrenza.llm.registry import live_equivalent_model

    # Unknown -> safe default (sonnet, dead) -> live equivalent -> openai.
    assert live_equivalent_model(
        get_model("some-nonexistent-model-zzz")
    ).provider == "openai"


def test_generic_fallback_metric_helper_importable():
    from cyrenza.observability.metrics import record_artifact_generic_fallback

    # Must not raise whether or not prometheus_client is installed.
    record_artifact_generic_fallback("form_10k")
