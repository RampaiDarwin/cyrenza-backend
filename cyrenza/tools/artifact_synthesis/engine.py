"""Artifact synthesis engine.

Top-level entry point: synthesize_artifact(spec) → SynthesisResult

Pipeline:
    1. Build synthesis messages from spec (prompts.py)
    2. Call the LLM — expert tier, with fallback chain (synthesizer.py)
    3. Evaluate the output against the quality gate
    4. On failure: retry ONCE with escalation prompt naming the failures
    5. On second failure: raise SynthesisEngineError
    6. On success: return SynthesisResult (with quality_score stamped)

The engine is deliberately simple — no caching, no partial outputs, no
streaming. Synthesis is a one-shot operation: either we produce a document
worth shipping, or we refuse and let the caller decide what to do.
"""

from __future__ import annotations

import structlog

from cyrenza.tools.artifact_synthesis.prompts import (
    build_retry_messages,
    build_synthesis_messages,
)
from cyrenza.tools.artifact_synthesis.quality_gate import evaluate
from cyrenza.tools.artifact_synthesis.spec import (
    ArtifactSpec,
    SynthesisResult,
)
from cyrenza.tools.artifact_synthesis.synthesizer import (
    SynthesizerError,
    synthesize,
)

logger = structlog.get_logger(__name__)


class SynthesisEngineError(RuntimeError):
    """Synthesis could not produce a quality-gate-passing artifact."""


def _apply_house_style_labels(
    result: SynthesisResult, house_style: dict | None,
) -> None:
    """In-place rename each section's heading per the tenant's
    ``section_label_aliases`` map (Phase 7 Stage 4). Called AFTER the
    quality gate — the gate matches base headings; the rendered output
    should carry the firm's label.

    No-op when house_style is None, missing the aliases key, or the
    aliases dict is empty.
    """
    if not house_style:
        return
    aliases = dict(house_style.get("section_label_aliases") or {})
    if not aliases:
        return
    for sec in result.sections:
        if sec.heading in aliases:
            sec.heading = aliases[sec.heading]


async def synthesize_artifact(spec: ArtifactSpec) -> SynthesisResult:
    """Produce a synthesized, quality-gated SynthesisResult from a spec.

    Raises SynthesisEngineError on unrecoverable failure (both the initial
    call and the retry failed). The caller (create_artifact.execute) must
    decide whether to fall back to the legacy renderer path or surface an
    error to the user.
    """
    # --- First attempt ------------------------------------------------------
    system_prompt, messages = build_synthesis_messages(spec)
    try:
        result = await synthesize(spec, system_prompt, messages)
    except SynthesizerError as e:
        raise SynthesisEngineError(f"First synthesis attempt failed: {e}") from e

    report = evaluate(result, spec)
    result.quality_score = report.score
    result.quality_notes = [i.message for i in report.issues]

    if report.passed:
        logger.info(
            "artifact_synthesis_passed",
            artifact_type=spec.artifact_type,
            audience=spec.audience,
            domain=spec.domain,
            model=result.model_used,
            total_words=result.total_words(),
            quality_score=round(report.score, 3),
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            latency_ms=round(result.latency_ms, 1),
        )
        # Master-plan metrics — Item 3 finishing work.
        from cyrenza.observability.metrics import record_artifact_synthesis_result
        record_artifact_synthesis_result(
            artifact_type=spec.artifact_type,
            audience=spec.audience,
            latency_seconds=result.latency_ms / 1000.0,
            quality_score=report.score,
            word_count=result.total_words(),
            retried=False,
        )
        # Phase 7 Stage 4: rename section headings per the tenant's
        # FirmHouseStyleRow aliases AFTER the quality gate (the gate
        # matches base headings; rendered output carries the firm label).
        _apply_house_style_labels(result, spec.house_style)
        return result

    # --- Retry with escalation ---------------------------------------------
    # Tranche 7: when model-tier escalation is enabled, the retry
    # runs against the next-higher tier (e.g. Sonnet→Opus). When the
    # primary was already at the top tier (Opus), the tier stays but
    # the retry prompt still tightens the critique.
    from cyrenza.config import get_settings as _get_settings_for_retry
    from cyrenza.llm.registry import (
        TIER_DEFAULTS, escalate_tier, model_to_tier,
    )
    _settings = _get_settings_for_retry()
    escalated_model_id: str | None = None
    if _settings.artifact_synthesis_escalation_enabled:
        current_tier = model_to_tier(result.model_used) or "expert"
        escalated_tier = escalate_tier(current_tier)
        escalated_model_id = TIER_DEFAULTS.get(escalated_tier)

    logger.warning(
        "artifact_synthesis_quality_retry",
        artifact_type=spec.artifact_type,
        reasons=report.error_messages(),
        first_score=round(report.score, 3),
        first_model=result.model_used,
        escalation_enabled=_settings.artifact_synthesis_escalation_enabled,
        escalated_model=escalated_model_id,
    )

    retry_system, retry_messages = build_retry_messages(
        spec,
        failure_reasons=report.error_messages(),
        previous_output=result.to_markdown(),
    )
    try:
        retry_result = await synthesize(
            spec, retry_system, retry_messages,
            model_override=escalated_model_id,
        )
    except SynthesizerError as e:
        raise SynthesisEngineError(
            f"Quality gate failed on first attempt; retry also failed: {e}"
        ) from e

    retry_result.retried = True
    retry_report = evaluate(retry_result, spec)
    retry_result.quality_score = retry_report.score
    retry_result.quality_notes = [i.message for i in retry_report.issues]

    if retry_report.passed:
        logger.info(
            "artifact_synthesis_passed_on_retry",
            artifact_type=spec.artifact_type,
            audience=spec.audience,
            domain=spec.domain,
            model=retry_result.model_used,
            total_words=retry_result.total_words(),
            quality_score=round(retry_report.score, 3),
        )
        # Master-plan metrics — Item 3 finishing work. retried=True so the
        # retry counter ticks.
        from cyrenza.observability.metrics import record_artifact_synthesis_result
        record_artifact_synthesis_result(
            artifact_type=spec.artifact_type,
            audience=spec.audience,
            latency_seconds=(result.latency_ms + retry_result.latency_ms) / 1000.0,
            quality_score=retry_report.score,
            word_count=retry_result.total_words(),
            retried=True,
        )
        _apply_house_style_labels(retry_result, spec.house_style)
        return retry_result

    # --- Both attempts failed ----------------------------------------------
    logger.error(
        "artifact_synthesis_quality_failed",
        artifact_type=spec.artifact_type,
        first_score=round(report.score, 3),
        retry_score=round(retry_report.score, 3),
        first_errors=report.error_messages(),
        retry_errors=retry_report.error_messages(),
    )
    raise SynthesisEngineError(
        f"Synthesis failed quality gate twice. First: {report.error_messages()}; "
        f"Retry: {retry_report.error_messages()}"
    )
