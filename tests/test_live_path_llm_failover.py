"""CI gate: every LLM call on a user's LIVE turn must have provider
failover, so a single provider's outage can't silently degrade the work
product.

Background: the pre-turn intent classifier once made one provider
call — ``get_provider(BACKGROUND_MODEL.provider).stream(...)`` — with no
fallback chain. When that provider was unavailable (e.g. an Anthropic
billing block), the classifier fail-opened to ``intent="chat"`` /
``required_tools=[]`` / ``artifact_expected=False`` — silently switching
off the Verification-Before-Denial tool reflex AND the create_artifact
safety-net, even though other providers were healthy. Structured extraction,
retrieval and production calls shared the same single-provider pattern.

The fix routes those calls through
``cyrenza.llm.providers.stream_with_fallback`` (Anthropic→OpenAI→Google),
keeping the heuristic / fail-open path ONLY for the all-providers-down
case.

This gate freezes that contract. A live-path module may obtain a raw
provider via ``get_provider`` ONLY if it ALSO carries a failover
mechanism in the same module — either ``stream_with_fallback`` (the
shared helper) or a hand-rolled ``[primary] + get_fallback_models(...)``
loop. A bare ``get_provider(...).stream(...)`` with neither fails CI.

Structurally-resilient call sites (e.g. ``agents/router.py`` — embedding
similarity first, with keyword/workspace-default rungs below the LLM)
are intentionally NOT in this list; their resilience does not come from
the provider-failover helpers, so the heuristic below would mis-flag them.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_CYRENZA = _REPO_ROOT / "cyrenza"


# Modules that make a text-generation LLM call on a user's live turn and
# MUST therefore carry provider failover. Paths are relative to cyrenza/.
_LIVE_PATH_LLM_MODULES: tuple[str, ...] = (
    "pipeline/intent_classifier.py",            # tool-gating (required_tools + artifact_expected)
    "pipeline/context_builder.py",              # conversation title generation
    "pipeline/_finalization.py",                # final-message assembly
    "pipeline/stream.py",                       # the agentic loop's main generation
    "tools/_artifact_advisor.py",               # optional-section picker
    "tools/artifact_synthesis/synthesizer.py",  # artifact synthesis
    "tools/artifact_synthesis/reviewer.py",     # editorial reviewer (runs on every artifact)
    "cre/tabular.py",                           # saved Tabular Review cell execution
    "memory/correction_detector.py",            # explicit correction capture
    "rag/hyde.py",                              # evidence-query expansion
    "vault/reader.py",                          # high-fidelity OCR recovery
    "knowledge/auto_classifier.py",             # Firm Intelligence classification
    "knowledge/document_graph.py",              # CRE entity extraction
)

# High-value structured and document-production sites use the
# shared stream_with_fallback helper AND no longer carry a bare
# get_provider() call. Stronger than the generic invariant; locks the
# regression fix in place.
_MUST_USE_STREAM_WITH_FALLBACK: tuple[str, ...] = (
    "pipeline/intent_classifier.py",
    "tools/artifact_synthesis/reviewer.py",
    "cre/tabular.py",
    "memory/correction_detector.py",
    "rag/hyde.py",
    "vault/reader.py",
    "knowledge/auto_classifier.py",
    "knowledge/document_graph.py",
)


def _src(rel: str) -> str:
    p = _CYRENZA / rel
    assert p.exists(), f"live-path LLM module missing: {rel}"
    return p.read_text(encoding="utf-8")


@pytest.mark.parametrize("rel", _LIVE_PATH_LLM_MODULES)
def test_live_path_llm_call_has_provider_failover(rel: str) -> None:
    """A live-turn LLM call must not be pinned to a single provider."""
    src = _src(rel)
    uses_raw_provider = "get_provider(" in src
    has_failover = ("stream_with_fallback" in src) or ("get_fallback_models" in src)
    if uses_raw_provider and not has_failover:
        pytest.fail(
            f"{rel} obtains a raw provider via get_provider() but has no "
            f"provider-failover mechanism (stream_with_fallback or "
            f"get_fallback_models) in the module. A single provider's "
            f"outage would silently degrade this live-turn call. Route it "
            f"through cyrenza.llm.providers.stream_with_fallback."
        )


@pytest.mark.parametrize("rel", _MUST_USE_STREAM_WITH_FALLBACK)
def test_hardened_modules_use_stream_with_fallback(rel: str) -> None:
    """Structured production calls must not regress to one provider."""
    src = _src(rel)
    assert "stream_with_fallback" in src, (
        f"{rel} must use stream_with_fallback; that "
        f"call must not regress to a single-provider get_provider() path."
    )
    assert "get_provider(" not in src, (
        f"{rel} should no longer call get_provider() directly — "
        f"stream_with_fallback owns provider selection + failover."
    )
