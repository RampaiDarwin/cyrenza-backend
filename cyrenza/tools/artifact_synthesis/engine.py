"""Artifact synthesis engine.

Two entry points live here:

    synthesize_artifact(spec)     → SynthesisResult
    synthesize_and_review(spec)   → EngineResult   (Remediation Phase 2b)

``synthesize_artifact`` runs synthesis + quality gate only (retry once
with tier escalation, raise :class:`SynthesisEngineError` on two
failures). It is the primitive building block.

``synthesize_and_review`` wraps that primitive with the editorial
reviewer pass and the reviewer-triggered retry. It is the entry point
create_artifact uses — the whole contract from Phase 2a's failure
classification matrix lives here so there is only ONE place the
synthesis + reviewer handshake is defined.

The engine is deliberately simple — no caching, no partial outputs, no
streaming. Synthesis is a one-shot operation: either we produce a
document worth shipping, or we refuse and let the caller decide what
to do.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import structlog

from cyrenza.tools.artifact_synthesis.prompts import (
    build_retry_messages,
    build_reviewer_retry_messages,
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
    # Phase 2a contract: tier escalation on retry is UNCONDITIONAL.
    # The previous ``artifact_synthesis_escalation_enabled`` flag has
    # been removed; leaving that toggle available meant a single
    # config change silently made every quality-gate retry use the
    # same model that just failed. Escalation is the whole point of
    # the retry — if the primary was already at the top tier (Opus),
    # escalate_tier returns the same tier but the tighter retry
    # prompt still carries the model forward.
    from cyrenza.llm.registry import (
        TIER_DEFAULTS, escalate_tier, model_to_tier,
    )
    current_tier = model_to_tier(result.model_used) or "expert"
    escalated_tier = escalate_tier(current_tier)
    escalated_model_id: str | None = TIER_DEFAULTS.get(escalated_tier)

    logger.warning(
        "artifact_synthesis_quality_retry",
        artifact_type=spec.artifact_type,
        reasons=report.error_messages(),
        first_score=round(report.score, 3),
        first_model=result.model_used,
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


# ---------------------------------------------------------------------------
# Remediation Phase 2b — unified synthesis + reviewer entry point.
#
# Implements the failure-classification contract documented in
# docs/architecture/artifact_failure_classes.md. One call site on the
# create_artifact tool, one observable set of counter attributions,
# one retry-escalation path shared by quality-gate and reviewer
# retries.
# ---------------------------------------------------------------------------


@dataclass
class EngineResult:
    """Return shape for :func:`synthesize_and_review`.

    Carries the final ``SynthesisResult`` (post any retries) plus
    everything create_artifact needs to stamp on ``ArtifactRow``:

    * ``review_status`` — ``"passed" | "failed" | "not_reviewed"``
      per the Phase 2a contract.
    * ``review_issues_payload`` — JSON-serialisable list of reviewer
      issues; persisted verbatim to ``ArtifactRow.review_issues``.
    * ``reviewer_model`` — the model that produced the final verdict
      (may be ``"error"`` / ``"setup_error"`` when fail-open fired).
    * ``review_retry_count`` — 0 when the reviewer passed on the
      first verdict, 1 when a reviewer-triggered synthesis retry ran.
    """

    synthesis_result: SynthesisResult
    review_status: str  # "passed" | "failed" | "not_reviewed"
    review_issues_payload: list[dict[str, Any]] | None = None
    reviewer_model: str | None = None
    review_retry_count: int = 0


def _sources_summary(result: SynthesisResult) -> str:
    """Compact source summary for the reviewer (first 5 sections, 200
    chars each). The reviewer uses this to reconcile claims against
    source material. Broken out so :func:`synthesize_and_review` and
    any future callers stay dry."""
    try:
        return "\n".join(
            f"- {s.heading}: {s.body[:200]}"
            for s in result.sections[:5]
        )
    # rationale: synthesis orchestrator guard; retry/escalation drives recovery
    except Exception:
        return ""


async def synthesize_and_review(
    spec: ArtifactSpec,
    *,
    tenant_id: str | None = None,
    industry: str | None = None,
) -> EngineResult:
    """Unified synthesis + reviewer pipeline (Phase 2b).

    Flow per the Phase 2a contract:
      1. ``synthesize_artifact(spec)`` — quality-gate-passing
         ``SynthesisResult`` or raise ``SynthesisEngineError``.
      2. Editorial reviewer pass against the synthesised markdown.
      3. If the verdict is ``passed=True``: return immediately.
      4. Else if the verdict has blocking / major issues AND we have
         retry budget: build a ``REVIEWER_FEEDBACK`` retry prompt,
         re-synthesize with tier escalation, re-review, ship whichever
         content the retry produced with the second verdict.
      5. Else: ship the first-pass content with the verdict's
         issues payload attached (review_status='failed' or
         'not_reviewed' per the failure class).

    Reviewer outage never blocks delivery (fail-open is enforced by
    :func:`review_artifact` itself). This function stays lean — it
    coordinates but does not add defensive logic on top of the
    reviewer primitive.
    """
    from cyrenza.tools.artifact_synthesis.reviewer import (
        build_retry_addendum, review_artifact,
    )
    # Step 1 — synthesis with its own retry loop.
    synthesis_result = await synthesize_artifact(spec)
    content = synthesis_result.to_markdown()
    sources_summary = _sources_summary(synthesis_result)

    # Step 2 — first reviewer pass.
    verdict = await review_artifact(
        artifact_text=content,
        artifact_type=spec.artifact_type or "report",
        audience=spec.audience or "internal_peer",
        sources_summary=sources_summary,
        tenant_id=tenant_id,
        industry=industry,
    )
    reviewer_model = verdict.reviewer_model or None
    review_issues_payload = verdict.to_storage_payload()
    # parse_failed / setup_error / outage all surface as
    # ``passed=True`` with ``parse_failed=True`` — treat as
    # 'not_reviewed' rather than 'passed' so the FE banner fires.
    if verdict.parse_failed:
        review_status = "not_reviewed"
    elif verdict.passed:
        review_status = "passed"
    else:
        review_status = "failed"

    # Step 3 — if the reviewer passed or produced no actionable
    # feedback, ship immediately.
    if verdict.passed or not verdict.has_blocking_or_major:
        return EngineResult(
            synthesis_result=synthesis_result,
            review_status=review_status,
            review_issues_payload=review_issues_payload,
            reviewer_model=reviewer_model,
            review_retry_count=0,
        )

    # Step 4 — reviewer-triggered synthesis retry.
    # Phase 2a contract: escalate the tier, put the reviewer's patch
    # instructions in a dedicated REVIEWER_FEEDBACK user turn (NOT
    # appended to spec.narrative), re-run synthesis + quality gate.
    addendum = build_retry_addendum(verdict)
    if not addendum:
        # Reviewer flagged blocking/major but produced no actionable
        # fixes — nothing to retry against. Ship with failed status.
        return EngineResult(
            synthesis_result=synthesis_result,
            review_status=review_status,
            review_issues_payload=review_issues_payload,
            reviewer_model=reviewer_model,
            review_retry_count=0,
        )

    try:
        from cyrenza.observability.metrics import (
            record_artifact_reviewer_retry,
        )
        record_artifact_reviewer_retry()
    # rationale: synthesis orchestrator guard; retry/escalation drives recovery
    except Exception:
        pass

    # Tier escalation for the reviewer-triggered retry — uniform with
    # the quality-gate retry path inside synthesize_artifact.
    from cyrenza.llm.registry import (
        TIER_DEFAULTS, escalate_tier, model_to_tier,
    )
    current_tier = model_to_tier(synthesis_result.model_used) or "expert"
    escalated_tier = escalate_tier(current_tier)
    escalated_model_id: str | None = TIER_DEFAULTS.get(escalated_tier)

    retry_system, retry_messages = build_reviewer_retry_messages(
        spec,
        reviewer_feedback=addendum,
        previous_output=content,
    )
    try:
        retry_result = await synthesize(
            spec, retry_system, retry_messages,
            model_override=escalated_model_id,
        )
    except SynthesizerError as e:
        # Synthesis failed during reviewer retry — not a
        # reviewer-retry-blocking event, just a second LLM outage.
        # Ship the first-pass content with the original verdict.
        logger.warning(
            "reviewer_retry_synthesis_failed",
            error=str(e)[:300],
        )
        return EngineResult(
            synthesis_result=synthesis_result,
            review_status=review_status,
            review_issues_payload=review_issues_payload,
            reviewer_model=reviewer_model,
            review_retry_count=1,
        )

    # Quality-gate the retry. If it fails, ship the retry content
    # anyway with ``review_status='failed'`` — we've already consumed
    # the retry budget and the retry output is still better than the
    # original for the reader.
    retry_result.retried = True
    retry_report = evaluate(retry_result, spec)
    retry_result.quality_score = retry_report.score
    retry_result.quality_notes = [i.message for i in retry_report.issues]
    _apply_house_style_labels(retry_result, spec.house_style)

    retry_content = retry_result.to_markdown()
    # Second reviewer pass on the retry output.
    retry_verdict = await review_artifact(
        artifact_text=retry_content,
        artifact_type=spec.artifact_type or "report",
        audience=spec.audience or "internal_peer",
        sources_summary=_sources_summary(retry_result),
        tenant_id=tenant_id,
        industry=industry,
    )
    if retry_verdict.parse_failed:
        retry_status = "not_reviewed"
    elif retry_verdict.passed:
        retry_status = "passed" if retry_report.passed else "failed"
    else:
        retry_status = "failed"

    return EngineResult(
        synthesis_result=retry_result,
        review_status=retry_status,
        review_issues_payload=retry_verdict.to_storage_payload(),
        reviewer_model=retry_verdict.reviewer_model or reviewer_model,
        review_retry_count=1,
    )
