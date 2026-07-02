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
from cyrenza.tools.artifact_synthesis import templates as tmpl


def test_registry_loads_and_form_10k_registered():
    types = tmpl.all_artifact_types()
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
    assert tmpl.resolve_artifact_type(name) == expected


def test_near_miss_no_longer_degrades_to_generic():
    # Pre-upgrade, exact-string matching degraded these to the generic
    # 'report' skeleton (the silent root cause of generic deliverables).
    for n in ["credit memo", "Credit Memo", "Form 10-K", "10-K", "pitchbook"]:
        assert not tmpl.is_generic_fallback(n), n


def test_unknown_type_is_loud_generic_fallback():
    assert tmpl.is_generic_fallback("totally_made_up_doc_xyz")
    secs = tmpl.resolve_template("totally_made_up_doc_xyz")
    assert [s.heading for s in secs] == [
        s.heading for s in tmpl.TEMPLATES["report"]
    ]


def test_form_10k_blueprint_metadata():
    m = tmpl.doc_meta("Form 10-K")  # alias-resolved
    assert m is not None
    assert m.artifact_type == "form_10k"
    assert m.vertical == "finance"
    assert m.region == "US"
    assert len(m.aliases) >= 8
    assert len(m.document_dna) > 500
    assert len(m.required_inputs) >= 8


def test_form_10k_canonical_items_present():
    headings = [s.heading for s in tmpl.resolve_template("form_10k")]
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
    assert len(tmpl.required_headings("form_10k")) >= 15


def test_existing_specs_back_compat():
    # A pre-upgrade spec with no blueprint authored loads with an empty
    # DocMeta + unchanged sections. 'memo' is a generic spec we have not
    # enriched (credit_memo now carries a blueprint).
    m = tmpl.doc_meta("memo")
    assert m is not None
    assert m.aliases == ()
    assert m.document_dna == ""
    assert m.required_inputs == ()
    assert len(tmpl.resolve_template("memo")) >= 1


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
    secs = {s.heading: s for s in tmpl.resolve_template("form_10k")}
    biz = secs["Item 1. Business"]
    assert isinstance(biz.inputs, tuple)
    assert len(biz.inputs) >= 1


@pytest.mark.parametrize(
    "dead_id",
    [
        "claude-opus-4-6",
        "claude-sonnet-4-6",
        "claude-haiku-4-5-20251001",
        # "gemini-2.5-pro" removed 2026-07-02: Gemini was deliberately taken
        # OFF the dead-provider redirect on 2026-06-10 ("Gemini is ALIVE
        # again" — see _DEAD_PROVIDER_REDIRECT); redirecting it capped
        # synthesis at the mini model's 4096 tokens. The stale expectation
        # here predated that decision. Gemini liveness is asserted below.
    ],
)
def test_dead_provider_ids_route_to_openai_at_call_time(dead_id):
    # Phase 0.5 R2 — get_model stays a pure lookup (pricing/eval keep real
    # identity), but the call-time redirect routes a billing-dead model to
    # the live OpenAI equivalent so no request tries a dead provider.
    from cyrenza.llm.registry import live_equivalent_model

    assert get_model(dead_id).provider in ("anthropic", "google")  # pure lookup
    assert live_equivalent_model(get_model(dead_id)).provider == "openai"


def test_gemini_ids_stay_live_not_redirected():
    """2026-06-10 decision: Gemini is alive — its ids must NOT be redirected
    (the redirect capped synthesis output at the OpenAI mini model's 4096)."""
    from cyrenza.llm.registry import live_equivalent_model

    assert live_equivalent_model(get_model("gemini-2.5-pro")).provider == "google"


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


# ---------------------------------------------------------------------------
# DNA coverage + integrity gates (DE Phase 3).
#
# These lock in the document-DNA programme: every artifact_type the 160
# specialist agents actually emit must carry a document_dna blueprint, no two
# specs may claim the same alias (silent mis-resolution), and any spec with a
# blueprint must carry a real required_inputs list. A new agent that adds a
# `produces:` entry without a matching blueprint, or a copy-paste alias clash,
# fails CI here instead of silently shipping a generic deliverable.
# ---------------------------------------------------------------------------

import glob as _glob  # noqa: E402 — env setup must precede import
import os as _os  # noqa: E402 — env setup must precede import

import yaml as _yaml  # noqa: E402 — env setup must precede import

import cyrenza as _cyrenza  # noqa: E402 — env setup must precede import

_ROOT = _os.path.dirname(_cyrenza.__file__)
_SPEC_DIR = _os.path.join(_ROOT, "tools", "artifact_synthesis", "template_specs")
_AGENT_DIR = _os.path.join(_ROOT, "agents", "definitions")


def _load_spec(spec_id):
    path = _os.path.join(_SPEC_DIR, f"{spec_id}.yaml")
    if not _os.path.exists(path):
        return None
    with open(path) as fh:
        return _yaml.safe_load(fh) or {}


def _produced_artifact_types():
    """Every artifact_type listed in a live (non-archived) agent's produces."""
    produced = set()
    for path in _glob.glob(_os.path.join(_AGENT_DIR, "**", "*.yaml"), recursive=True):
        if any(skip in path for skip in ("_archived", "_archetype_references", "_defaults")):
            continue
        try:
            spec = _yaml.safe_load(open(path))
        except Exception:  # rationale: a malformed agent YAML is covered by its own loader test, not this gate
            continue
        if isinstance(spec, dict):
            produced.update(spec.get("produces") or [])
    return produced


def test_every_produced_artifact_type_has_dna():
    """100% of produced types carry document_dna — no silent generic fallback."""
    missing = sorted(
        t for t in _produced_artifact_types()
        if not (_load_spec(t) or {}).get("document_dna")
    )
    assert not missing, f"produced artifact_types missing document_dna: {missing}"


def test_no_alias_collisions_across_specs():
    """No normalised alias (id / name / aliases) may map to more than one spec."""
    owners: dict[str, set[str]] = {}
    for path in _glob.glob(_os.path.join(_SPEC_DIR, "*.yaml")):
        spec = _yaml.safe_load(open(path)) or {}
        tid = spec.get("id")
        if not tid:
            continue
        candidates = [tid, spec.get("name", "")] + list(spec.get("aliases") or [])
        for alias in candidates:
            if alias and isinstance(alias, str):
                owners.setdefault(tmpl._normalize(alias), set()).add(tid)
    collisions = {a: sorted(ts) for a, ts in owners.items() if len(ts) > 1}
    assert not collisions, f"alias collisions (one alias -> many specs): {collisions}"


def test_dna_specs_carry_required_inputs():
    """A blueprint without required_inputs can't enforce 'flag [MISSING INPUT]'."""
    weak = []
    for path in _glob.glob(_os.path.join(_SPEC_DIR, "*.yaml")):
        spec = _yaml.safe_load(open(path)) or {}
        if spec.get("document_dna"):
            if len(spec.get("required_inputs") or []) < 3:
                weak.append(spec.get("id"))
    assert not weak, f"DNA specs with fewer than 3 required_inputs: {sorted(weak)}"


# ---------------------------------------------------------------------------
# Local / OpenAI-compatible inference routing (Ollama path).
#
# With no paid provider, setting local_model routes EVERY call to the local
# model via the OpenAI provider (which targets openai_base_url). These tests
# lock both branches so the dead-provider redirect and the local override
# can't silently swap.
# ---------------------------------------------------------------------------

def test_local_model_routes_everything_to_openai_provider(monkeypatch):
    from types import SimpleNamespace

    from cyrenza.llm import registry

    monkeypatch.setattr(
        "cyrenza.config.get_settings",
        lambda: SimpleNamespace(
            local_model="qwen2.5",
            openai_base_url="http://localhost:11434/v1",
        ),
    )
    for mid in ("claude-opus-4-6", "gpt-5.4", "gemini-2.5-flash"):
        m = registry.live_equivalent_model(registry.get_model(mid))
        assert m.model_id == "qwen2.5", mid
        assert m.provider == "openai", mid
        assert m.input_price_per_m == 0.0
        assert m.output_price_per_m == 0.0


def test_no_local_model_preserves_dead_provider_redirect(monkeypatch):
    from types import SimpleNamespace

    from cyrenza.llm import registry

    monkeypatch.setattr(
        "cyrenza.config.get_settings",
        lambda: SimpleNamespace(local_model="", openai_base_url=""),
    )
    m = registry.live_equivalent_model(registry.get_model("claude-opus-4-6"))
    # Falls through to the dead-provider redirect (gpt-5.4) — unchanged.
    assert m.provider == "openai"
    assert m.model_id == "gpt-5.4"


def test_chat_provider_gemini_routes_everything_to_gemini(monkeypatch):
    from types import SimpleNamespace

    from cyrenza.llm import registry

    monkeypatch.setattr(
        "cyrenza.config.get_settings",
        lambda: SimpleNamespace(
            chat_provider="gemini",
            chat_model_gemini="gemini-2.0-flash",
            local_model="",
        ),
    )
    for mid in ("claude-opus-4-6", "gpt-5.4", "gemini-2.5-flash"):
        m = registry.live_equivalent_model(registry.get_model(mid))
        assert m.model_id == "gemini-2.0-flash", mid
        # routes via OpenAIProvider, which targets the Gemini compat endpoint
        assert m.provider == "openai", mid
        assert m.input_price_per_m == 0.0


@pytest.mark.parametrize(
    "settings_kwargs,expected",
    [
        # gemini chat -> needs GOOGLE_API_KEY specifically
        (dict(chat_provider="gemini", google_api_key="g"), True),
        (dict(chat_provider="gemini", google_api_key="", openai_api_key="o"), False),
        # local endpoint -> no key needed
        (dict(local_model="qwen2.5"), True),
        # default -> any provider key suffices
        (dict(anthropic_api_key="a"), True),
        (dict(openai_api_key="o"), True),
        # nothing configured -> the brain is unreachable
        (dict(), False),
    ],
)
def test_chat_provider_configured_single_source_of_truth(settings_kwargs, expected):
    """Boot preflight + /health + /readyz all answer "is chat reachable?" via
    this one helper — lock its truth table."""
    from types import SimpleNamespace

    from cyrenza.llm.registry import chat_provider_configured

    base = dict(
        chat_provider="",
        google_api_key="",
        local_model="",
        anthropic_api_key="",
        openai_api_key="",
    )
    base.update(settings_kwargs)
    assert chat_provider_configured(SimpleNamespace(**base)) is expected
