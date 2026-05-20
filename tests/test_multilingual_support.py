"""Plan-3 override Item B + Phase 8 Extension Wave 6.4 — multilingual
support + per-locale quality-gate enforcement.

Three coupled changes ship multilingual capability to Cyrenza:

1. ``GLOBAL_PREAMBLE`` in ``cyrenza/pipeline/prompt.py`` carries a
   meta-instruction telling every agent to respond in the user's
   language. Anthropic's own products use this strategy — let the
   model handle locale detection natively rather than maintain N
   copies of every system prompt.

2. ``cyrenza/tools/artifact_synthesis/quality_gate.py`` originally
   shipped a "skip checks if non-English" path (``passed=True`` +
   advisory issue) so French / German content didn't false-fail the
   English-only hedge / filler / coverage checks.

3. **Phase 8 Extension Wave 6.4** replaces #2 with per-locale
   dictionaries (``cyrenza/tools/artifact_synthesis/locale_dictionaries/
   {de,fr,es,ja,pt,zh}.py``). Non-English content now goes through
   the SAME quality enforcement as English, against the right
   vocabulary. The legacy "advisory" issue code
   ``quality_gate_locale_unsupported`` is replaced by the
   informational ``quality_gate_locale_resolved`` (severity="info"
   so it doesn't poison ``passed``). A French law firm now gets the
   same quality enforcement an English firm does.

These tests pin the contract.
"""

from __future__ import annotations

from cyrenza.pipeline.prompt import GLOBAL_PREAMBLE


# ---------------------------------------------------------------------------
# Section A — language meta-instruction in GLOBAL_PREAMBLE
# ---------------------------------------------------------------------------


def test_global_preamble_carries_language_meta_instruction():
    """The preamble must instruct the model to match the user's language.
    Wording can evolve; the contract is: there's a LANGUAGE section that
    names language-matching behaviour."""
    assert "LANGUAGE:" in GLOBAL_PREAMBLE, (
        "GLOBAL_PREAMBLE must contain a LANGUAGE section so every "
        "agent sees the language-matching contract."
    )
    # Must reference matching the user's language explicitly.
    lower = GLOBAL_PREAMBLE.lower()
    assert "user's most recent message" in lower or "user's language" in lower, (
        "Language meta-instruction must reference the user's most "
        "recent message as the locale signal."
    )


def test_language_meta_instruction_preserves_citation_marker_protocol():
    """Citation markers ([PROV:...], [WEB:...], [FACT:...]) are
    protocol tokens, not prose. The language meta-instruction must
    explicitly carve them out so the model doesn't translate them
    when responding in non-English."""
    text = GLOBAL_PREAMBLE
    assert "[PROV:" in text or "[WEB:" in text or "[FACT:" in text, (
        "LANGUAGE section must reference the citation marker grammar "
        "explicitly — agents must not translate marker tokens when "
        "responding in non-English."
    )


def test_language_section_appears_before_operating_principles():
    """LANGUAGE: must be early in the preamble — the model reads
    top-to-bottom and the language signal is foundational. Putting it
    after OPERATING PRINCIPLES would let the model commit to English
    before seeing the override."""
    text = GLOBAL_PREAMBLE
    lang_pos = text.find("LANGUAGE:")
    op_pos = text.find("OPERATING PRINCIPLES:")
    assert lang_pos != -1 and op_pos != -1
    assert lang_pos < op_pos, (
        "LANGUAGE: section must precede OPERATING PRINCIPLES: so the "
        "language signal binds before the model commits to a default."
    )


# ---------------------------------------------------------------------------
# Section B — quality gate becomes advisory for non-English
# ---------------------------------------------------------------------------


def _spec_minimal():
    """Tiny ArtifactSpec for gate tests — single-section template.
    Mirrors the ``_make_spec`` helper in ``test_artifact_quality_gate.py``."""
    from cyrenza.tools.artifact_synthesis.spec import (
        ArtifactSpec,
        Audience,
        Domain,
        Findings,
    )
    from cyrenza.tools.artifact_synthesis.templates import (
        SectionSpec as TemplateSection,
    )
    spec = ArtifactSpec(
        title="Test",
        artifact_type="report",
        audience=Audience.INTERNAL_PEER,
        domain=Domain.GENERAL,
        narrative="Test narrative " * 50,
        findings=Findings(),
        format="docx",
    )
    spec.resolved_template = [
        TemplateSection(heading="Summary", min_words=20, required=True),
    ]
    return spec


def _result_with(sections):
    """Build a minimal SynthesisResult for the gate."""
    from cyrenza.tools.artifact_synthesis.spec import (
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
        input_tokens=0,
        output_tokens=0,
        latency_ms=0.0,
        quality_score=0.0,
    )


def test_french_clean_content_passes_with_locale_resolved_advisory():
    """Phase 8 Extension Wave 6.4 — French content WITHOUT hedge-verb
    or filler violations passes the gate AND the locale-resolved
    advisory shows the gate ran the FR dictionary checks.

    The legacy ``quality_gate_locale_unsupported`` code is gone.
    The new informational ``quality_gate_locale_resolved`` code names
    the resolved locale so the dashboard can surface it.
    """
    from cyrenza.tools.artifact_synthesis.quality_gate import evaluate

    # French content without hedge verbs (no "augmenté", "atteint",
    # etc.) and without filler phrases — should pass the FR
    # dictionary checks cleanly.
    french_body = (
        "Cette note présente une vue synthétique des opérations "
        "menées au cours de la période. La structure du document "
        "respecte les conventions de la maison. Les chapitres "
        "suivants détaillent chacun un aspect distinct du sujet "
        "considéré. Le lecteur trouvera dans chaque chapitre une "
        "synthèse propre à son objet, sans répétition. "
    ) * 50

    spec = _spec_minimal()
    result = _result_with([("Summary", french_body)])
    report = evaluate(result, spec)

    assert report.passed is True, (
        f"Wave 6.4: clean French content must pass the gate. "
        f"score={report.score} issues={[i.code for i in report.issues]}"
    )
    codes = {i.code for i in report.issues}
    assert "quality_gate_locale_resolved" in codes
    # The legacy blocking code must NOT appear.
    assert "quality_gate_locale_unsupported" not in codes


def test_spanish_clean_content_passes_with_locale_resolved_advisory():
    """Phase 8 Extension Wave 6.4 — Spanish dictionary path.
    Uses descriptive (non-action) verbs only so the hedge-verb check
    has nothing to flag."""
    from cyrenza.tools.artifact_synthesis.quality_gate import evaluate

    # Using stative / descriptive verbs only — "es", "consta", "trata",
    # "abarca", "comprende" — none of which are in ES HEDGE_VERBS.
    spanish_body = (
        "Este memorándum es un panorama general del trabajo. "
        "El documento consta de varios capítulos sucesivos. "
        "Cada capítulo trata un aspecto distinto del tema. "
        "El primer capítulo abarca el marco general. "
        "El segundo comprende los detalles operativos. "
    ) * 50

    spec = _spec_minimal()
    result = _result_with([("Summary", spanish_body)])
    report = evaluate(result, spec)

    assert report.passed is True, (
        f"Wave 6.4: clean Spanish content must pass the gate. "
        f"score={report.score} issues={[i.code for i in report.issues]}"
    )
    codes = {i.code for i in report.issues}
    assert "quality_gate_locale_resolved" in codes


def test_french_hedge_violation_now_blocks():
    """Phase 8 Extension Wave 6.4 — the upgrade. French content with
    hedge-verb claims and no citation markers MUST now fail the
    gate the same way English content would. Pre-Wave-6.4 this
    would have passed via the skip-checks path."""
    from cyrenza.tools.artifact_synthesis.quality_gate import evaluate

    # French sentences full of hedge verbs (augmenté, atteint, lancé)
    # without any citation markers. This is exactly what Wave 6.4
    # is designed to catch — non-English fabrication must fail too.
    french_body = (
        "Le chiffre d'affaires a augmenté de douze pour cent. "
        "La marge opérationnelle a atteint vingt-huit pour cent. "
        "L'entreprise a lancé une nouvelle gamme de produits. "
        "Les coûts ont baissé de huit points de pourcentage. "
        "Le bénéfice net a progressé fortement. "
    ) * 50

    spec = _spec_minimal()
    result = _result_with([("Summary", french_body)])
    report = evaluate(result, spec)

    codes = {i.code for i in report.issues}
    # The locale resolved correctly to French...
    assert "quality_gate_locale_resolved" in codes
    # ...AND the hedge-verb check fired (this is the upgrade).
    assert "claim_uncited" in codes, (
        "Wave 6.4 upgrade: French hedge-verb claims must trigger the "
        "claim_uncited issue, same as English. Pre-Wave-6.4 the gate "
        "would have skipped this check."
    )


def test_english_with_real_failures_still_blocks():
    """Regression test — English failures still flunk the gate.
    A blank required section in English content still fails."""
    from cyrenza.tools.artifact_synthesis.quality_gate import evaluate

    spec = _spec_minimal()
    # Empty body — empty-section check should still fire.
    result = _result_with([("Summary", "")])
    report = evaluate(result, spec)

    assert report.passed is False, (
        "Empty English content must still fail the gate; the locale "
        "path only changes which dictionary the content checks use, "
        "not whether structural checks fire."
    )


def test_locale_metric_still_ticks_on_advisory_path(monkeypatch):
    """The whole point of the advisory path is *visibility* — ops
    must see organic non-English adoption via the existing
    ``cyrenza_quality_gate_locale_unsupported_total`` counter."""
    from cyrenza.tools.artifact_synthesis import quality_gate
    from cyrenza.tools.artifact_synthesis.quality_gate import evaluate

    ticks = {"count": 0}

    def _fake_record():
        ticks["count"] += 1

    # Patch the metric helper at the module the gate imports from.
    import cyrenza.observability.metrics as _metrics
    monkeypatch.setattr(
        _metrics,
        "record_quality_gate_locale_unsupported",
        _fake_record,
    )

    french_body = (
        "Le rapport présente les conclusions du comité d'audit. "
        "Les recommandations couvrent trois domaines clés: "
        "gouvernance, conformité, et gestion des risques. "
        "Les actions correctives proposées seront mises en œuvre "
        "au cours du prochain trimestre. "
    ) * 50

    spec = _spec_minimal()
    result = _result_with([("Summary", french_body)])
    report = evaluate(result, spec)

    assert report.passed is True
    assert ticks["count"] == 1, (
        "The locale metric must tick exactly once per non-English "
        "evaluate call — that's the visibility signal ops watches."
    )


def test_advisory_issue_carries_descriptive_message():
    """Phase 8 Extension Wave 6.4 — the locale-resolved info issue
    must name which locale the gate ran against, so reviewers
    reading the artifact's review_notes know which dictionary
    enforced quality."""
    from cyrenza.tools.artifact_synthesis.quality_gate import evaluate

    french_body = (
        "Le mémorandum analyse les performances trimestrielles. "
        "Les indicateurs clés montrent une croissance soutenue. "
        "L'équipe recommande une expansion mesurée vers les marchés "
        "adjacents identifiés lors de l'examen stratégique annuel. "
    ) * 4

    spec = _spec_minimal()
    result = _result_with([("Summary", french_body)])
    report = evaluate(result, spec)

    advisory = next(
        (i for i in report.issues if i.code == "quality_gate_locale_resolved"),
        None,
    )
    assert advisory is not None, (
        "Wave 6.4: a non-English artifact must surface a "
        "quality_gate_locale_resolved info issue so the dashboard "
        "can show which dictionary the gate used."
    )
    # Message must reference the detected locale by name + tell the
    # reader which checks used the per-locale dictionary.
    assert "fr" in advisory.message.lower() or "locale" in advisory.message.lower()
    # severity must stay "info" so it doesn't poison the gate verdict.
    assert advisory.severity == "info"
