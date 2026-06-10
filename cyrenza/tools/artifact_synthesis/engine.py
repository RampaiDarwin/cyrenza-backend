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

from dataclasses import dataclass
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


def _count_prov_markers_in(result: SynthesisResult) -> int:
    """R3 — crude count of provenance markers in a synthesis result.

    Used by the shadow-diff classifier to detect whether the primary
    and the expert-tier shadow cite the source material at similar
    densities. Counts the three citation families
    (``[PROV:``, ``[WEB:``, ``[FACT:``) across all section bodies.
    """
    import re as _re
    pattern = _re.compile(r"\[(?:PROV|WEB|FACT):")
    total = 0
    for sec in result.sections:
        body = getattr(sec, "body", "") or ""
        total += len(pattern.findall(body))
    return total


def _classify_synthesis_shadow_diff(
    *, primary: SynthesisResult, shadow: SynthesisResult,
) -> str:
    """R3 — compare primary (cheap) vs shadow (expert) synthesis
    results and return the diff outcome label.

    Priority order (most severe first):
      1. ``quality_score_diff_gt_0_1`` — primary scored meaningfully
         lower than shadow. The direct quality signal.
      2. ``heading_set_differ`` — the two outputs don't share the
         same section headings. Structural divergence.
      3. ``section_count_differ`` — section counts differ but the
         heading sets overlap.
      4. ``prov_marker_count_diverges_gt_10pct`` — citation density
         diverges. Weaker signal; information only.
      5. ``agree`` — no dimension diverged meaningfully.
    """
    primary_score = float(getattr(primary, "quality_score", 0.0) or 0.0)
    shadow_score = float(getattr(shadow, "quality_score", 0.0) or 0.0)
    if shadow_score - primary_score > 0.1:
        return "quality_score_diff_gt_0_1"

    primary_headings = {
        (sec.heading or "").strip().lower() for sec in primary.sections
    }
    shadow_headings = {
        (sec.heading or "").strip().lower() for sec in shadow.sections
    }
    if primary_headings != shadow_headings:
        return "heading_set_differ"

    if len(primary.sections) != len(shadow.sections):
        return "section_count_differ"

    primary_markers = _count_prov_markers_in(primary)
    shadow_markers = _count_prov_markers_in(shadow)
    # Guard divide-by-zero and 0-vs-0 which is trivially "agree".
    if shadow_markers > 0:
        diff_ratio = abs(primary_markers - shadow_markers) / shadow_markers
        if diff_ratio > 0.1:
            return "prov_marker_count_diverges_gt_10pct"
    elif primary_markers > 0:
        # Shadow had zero markers, primary found some — >10% of 0 is
        # trivially true, but also directional (primary cited more).
        return "prov_marker_count_diverges_gt_10pct"

    return "agree"


def _should_run_synthesis_shadow(artifact_type: str) -> tuple[bool, str]:
    """R3 — roll the dice on shadow sampling and return
    ``(do_shadow, primary_tier)``. Pulls the settings + tier map
    through the same module the synthesizer uses so kill-switch +
    per-type pin + sample rate share one source of truth."""
    from cyrenza.config import get_settings
    from cyrenza.tools.artifact_synthesis.synthesis_tier_map import (
        resolve_synthesis_tier,
    )
    primary_tier = resolve_synthesis_tier(artifact_type)
    # Shadow only makes sense when the primary is NOT already expert.
    if primary_tier == "expert":
        return False, primary_tier
    try:
        sample_rate = float(
            getattr(get_settings(), "synthesis_shadow_sample_rate", 0.0)
        )
    # rationale: synthesis shadow-sample is best-effort; settings read failure falls back to no-sample
    except Exception:
        return False, primary_tier
    if sample_rate <= 0.0:
        return False, primary_tier
    import random as _random
    return (_random.random() < sample_rate), primary_tier


async def _run_shadow_synthesis(
    spec: ArtifactSpec,
    system_prompt: str,
    messages: list,
) -> SynthesisResult | None:
    """R3 — run one synthesis pass at the ``expert`` tier for
    shadow-diff comparison. Returns None on any failure — the shadow
    is optional instrumentation and must never block the primary
    path."""
    try:
        from cyrenza.llm.registry import resolve_model
        shadow = await synthesize(
            spec, system_prompt, messages,
            model_override=resolve_model("expert").model_id,
        )
    # rationale: synthesis shadow-sample is best-effort; any failure degrades silently
    except Exception as exc:
        logger.info(
            "artifact_synthesis_shadow_failed",
            error=str(exc)[:200],
            artifact_type=spec.artifact_type,
        )
        return None
    # Evaluate so the diff classifier has a quality score on the
    # shadow side. Best-effort — if evaluate raises, the score stays
    # 0.0 and we fall back on structural diffs only.
    try:
        report = evaluate(shadow, spec)
        shadow.quality_score = report.score
    # rationale: shadow quality evaluation is best-effort; structural diffs still run if this fails
    except Exception:
        pass
    return shadow


def _emit_synthesis_shadow_diff(
    *, primary: SynthesisResult, shadow: SynthesisResult | None,
    spec: ArtifactSpec,
) -> None:
    """R3 — compute shadow-diff outcome + tick metric. Null shadow
    means the shadow pass failed; treat as ``parse_differ``-adjacent
    but we don't have that bucket for synthesis — skip the tick so
    the metric stays clean."""
    if shadow is None:
        return
    try:
        outcome = _classify_synthesis_shadow_diff(
            primary=primary, shadow=shadow,
        )
        from cyrenza.observability.metrics import (
            record_synthesis_shadow_diff,
            record_synthesis_shadow_sample_cost,
        )
        record_synthesis_shadow_diff(
            artifact_type=spec.artifact_type or "unknown",
            outcome=outcome,
        )
        try:
            from cyrenza.billing.preflight import estimate_request_cost
            est = estimate_request_cost(
                tier="expert",
                input_tokens=int(getattr(shadow, "input_tokens", 0) or 0),
                output_tokens=int(getattr(shadow, "output_tokens", 0) or 0),
            )
            record_synthesis_shadow_sample_cost(
                artifact_type=spec.artifact_type or "unknown",
                cost_usd=est,
            )
        # rationale: synthesis shadow-sample cost is optional; any failure degrades silently
        except Exception:
            pass
        logger.info(
            "artifact_synthesis_shadow_diff",
            artifact_type=spec.artifact_type,
            outcome=outcome,
            primary_model=primary.model_used,
            shadow_model=shadow.model_used,
            primary_quality=round(primary.quality_score or 0.0, 3),
            shadow_quality=round(shadow.quality_score or 0.0, 3),
        )
    # rationale: synthesis shadow-sample is best-effort; any failure degrades silently
    except Exception as exc:
        logger.info(
            "artifact_synthesis_shadow_diff_emit_failed",
            error=str(exc)[:200],
        )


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

    Never-fail-artifact (2026-06-06): a quality-gate miss does NOT raise.
    After the escalated retry, the best-scoring draft is returned with
    ``quality_gate_failed=True`` and its caveats in ``quality_notes`` — a
    deliverable with quality flags beats no deliverable. SynthesisEngineError
    is still raised for HARD failures (model produced nothing, setup error),
    where there is no draft to ship; the integrity gate downstream rejects
    genuinely empty/tiny output.
    """
    # --- First attempt ------------------------------------------------------
    system_prompt, messages = build_synthesis_messages(spec)

    # R3 — roll the dice on shadow sampling. When sampled, run the
    # primary (tier-map driven) AND an expert-tier shadow in parallel
    # via asyncio.gather. The primary result drives the actual return
    # path (including quality-gate retry); the shadow only drives the
    # diff counter.
    do_shadow, primary_tier = _should_run_synthesis_shadow(spec.artifact_type)

    # Tick the tier-used counter so dashboards show which tier ran.
    try:
        from cyrenza.observability.metrics import record_synthesis_tier_used
        record_synthesis_tier_used(
            artifact_type=spec.artifact_type or "unknown",
            tier=primary_tier,
        )
    # rationale: tier-used metric is best-effort; tick failures don't affect synthesis
    except Exception:
        pass

    shadow_result: SynthesisResult | None = None
    if do_shadow:
        import asyncio as _asyncio
        try:
            primary_out, shadow_out = await _asyncio.gather(
                synthesize(spec, system_prompt, messages),
                _run_shadow_synthesis(spec, system_prompt, messages),
                return_exceptions=True,
            )
        # rationale: synthesis asyncio dispatch guard; fall back to the non-shadow path if gather blows up
        except Exception as e:
            raise SynthesisEngineError(
                f"First synthesis attempt failed: {e}"
            ) from e
        if isinstance(primary_out, SynthesizerError):
            raise SynthesisEngineError(
                f"First synthesis attempt failed: {primary_out}"
            ) from primary_out
        if isinstance(primary_out, BaseException):
            raise SynthesisEngineError(
                f"First synthesis attempt failed: {primary_out}"
            ) from primary_out
        result = primary_out
        if isinstance(shadow_out, SynthesisResult):
            shadow_result = shadow_out
    else:
        try:
            result = await synthesize(spec, system_prompt, messages)
        except SynthesizerError as e:
            raise SynthesisEngineError(
                f"First synthesis attempt failed: {e}"
            ) from e

    report = evaluate(result, spec)
    result.quality_score = report.score
    result.quality_notes = [i.message for i in report.issues]

    # Emit shadow-diff AFTER the primary's quality score is set, so
    # the diff has a proper quality_score on the primary side.
    if shadow_result is not None:
        _emit_synthesis_shadow_diff(
            primary=result, shadow=shadow_result, spec=spec,
        )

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
        TIER_DEFAULTS,
        escalate_tier,
        model_to_tier,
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
        # NEVER-FAIL also covers a CRASHED retry (2026-06-10, found live in
        # the 6b walk): the first draft scored 0.65 — nine words short in ONE
        # section — then the escalated retry got empty provider responses
        # twice and this path RAISED, discarding the marker-rich draft. The
        # tool's last-ditch prose wrap then shipped a memo with ZERO
        # provenance rows and review_status=not_reviewed. A scored draft in
        # hand always beats a crash: ship it with its caveats, exactly like
        # the both-attempts-failed branch below.
        logger.warning(
            "artifact_synthesis_retry_crashed_shipping_first_draft",
            artifact_type=spec.artifact_type,
            first_score=round(report.score, 3),
            retry_error=str(e)[:200],
        )
        result.quality_score = report.score
        result.quality_notes = report.error_messages()
        result.quality_gate_failed = True
        _apply_house_style_labels(result, spec.house_style)
        return result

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

    # --- Both attempts failed the quality gate -----------------------------
    # NEVER-FAIL-ARTIFACT (2026-06-06). The old behaviour raised here, so a
    # quality-gate miss produced NO deliverable at all — the founder's
    # "sometimes there isn't even a deliverable". That is the worst outcome.
    # A common, structurally-unavoidable miss: a credit memo built from the
    # USER'S figures ($5M, 1.35x DSCR) has no citable source, so provenance
    # coverage is 0% and the gate rejects a perfectly usable memo twice.
    # Ship the better-scoring draft with its quality caveats recorded; the
    # integrity gate still rejects genuinely empty/tiny output downstream,
    # and the reviewer + the quality banner surface the issues to the user.
    best = result if report.score >= retry_report.score else retry_result
    best_report = report if report.score >= retry_report.score else retry_report
    best.quality_score = best_report.score
    best.quality_notes = best_report.error_messages()
    best.quality_gate_failed = True
    logger.warning(
        "artifact_synthesis_quality_failed_shipped_anyway",
        artifact_type=spec.artifact_type,
        first_score=round(report.score, 3),
        retry_score=round(retry_report.score, 3),
        shipped_score=round(best_report.score, 3),
        shipped_model=best.model_used,
        reasons=best_report.error_messages(),
    )
    try:
        from cyrenza.observability.metrics import record_artifact_synthesis_result
        record_artifact_synthesis_result(
            artifact_type=spec.artifact_type,
            audience=spec.audience,
            latency_seconds=(result.latency_ms + retry_result.latency_ms) / 1000.0,
            quality_score=best_report.score,
            word_count=best.total_words(),
            retried=True,
        )
    # rationale: synthesis metric best-effort; never block shipping the artifact
    except Exception:
        pass
    _apply_house_style_labels(best, spec.house_style)
    return best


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


async def _prior_firm_artifacts_summary(
    *,
    spec: ArtifactSpec,
    tenant_id: str | None,
    synthesis_text: str,
) -> str:
    """Best-effort retrieval of prior firm-generated artifacts on the
    same matter / client / topic (``source_type='firm_generated'``).

    Returns a compact summary string the reviewer uses for the
    ``prior_firm_work_contradiction`` self-contradiction check.

    Fail-open: any retrieval error returns an empty string, which the
    reviewer template renders as "(no prior firm-generated artifacts
    retrieved … self-contradiction check is N/A)" — exactly the
    pre-guardrail behaviour. The reviewer never raises a contradiction
    issue when no prior context is available.
    """
    if not tenant_id:
        return ""
    try:
        from cyrenza.db import get_session_factory
        from cyrenza.knowledge.retrieval import firm_knowledge_search
        from cyrenza.rag.embeddings import embed_text

        # Use the artifact's title + audience + a snippet of its content
        # as the topic vector. Keeps the retrieval narrow to "same
        # matter / client / topic" rather than firm-wide noise.
        topic = " | ".join(
            x for x in (
                getattr(spec, "title", "") or "",
                getattr(spec, "artifact_type", "") or "",
                synthesis_text[:1500],
            ) if x
        )
        if not topic.strip():
            return ""
        query_vector = embed_text(topic)  # embed_text is synchronous

        _session_factory = get_session_factory()
        async with _session_factory() as db:
            hits = await firm_knowledge_search(
                query_vector=query_vector,
                query_text=topic,
                tenant_id=tenant_id,
                user_id=getattr(spec, "user_id", "") or "",
                workspace_id=getattr(spec, "workspace_id", "") or "",
                top_k=5,
                firm_only=True,
                db=db,
            )
        if not hits:
            return ""
        # Compact format the reviewer can scan: per-hit one line with
        # title + 220-char snippet. Bounded so the reviewer prompt stays
        # within the 8K-char slice the template already enforces.
        lines: list[str] = []
        for h in hits:
            title = (h.get("title") or h.get("filename") or "(untitled)")[:80]
            snippet = (h.get("content") or h.get("text") or "")[:220]
            artifact_id = h.get("artifact_id") or h.get("source_file_id") or ""
            lines.append(f"- [{artifact_id}] {title}: {snippet}")
        return "\n".join(lines)
    # rationale: prior-firm-artifacts retrieval is best-effort guardrail
    # context; absence falls back to N/A reviewer behaviour, never blocks
    except Exception as e:  # noqa: BLE001
        logger.info(
            "prior_firm_artifacts_summary_failed",
            error=str(e)[:200],
            error_type=e.__class__.__name__,
        )
        return ""


# Capability 2 — conviction penalty thresholds.
#
# An artifact that CONTAINS a recommendation/decision section and
# scores below this conviction floor is promoted to a failed verdict
# so the engine retries once. Tuned so ``6`` lets "defended stance"
# through but "just a summary" gets pushed back.
_CONVICTION_FLOOR_FOR_RECOMMENDATIONS = 5

# Common headings that signal the artifact IS making a call, so the
# conviction dimension is actually applicable. Artifacts that don't
# carry one of these sections (pure descriptive memos, market scans)
# are not subjected to the conviction penalty.
_RECOMMENDATION_HEADING_MARKERS: tuple[str, ...] = (
    "recommendation",
    "decision",
    "verdict",
    "conclusion",  # finance / legal standard closing section
    "call to action",
    "proposed action",
)


def _maybe_promote_on_low_conviction(
    content: str, verdict: Any,
) -> Any | None:
    """Return a patched verdict when the artifact has a
    recommendation/decision section AND the reviewer scored conviction
    below the floor. Otherwise return ``None`` so the caller leaves
    the original verdict untouched.

    The patched verdict carries an explicit ``major`` issue naming
    the conviction gap; this routes into the existing reviewer-retry
    flow with ``build_retry_addendum`` so the retry instruction is
    auto-generated from the issue's ``suggested_fix`` string.
    """
    if verdict is None:
        return None
    score = getattr(verdict, "conviction_score", None)
    if score is None or score >= _CONVICTION_FLOOR_FOR_RECOMMENDATIONS:
        return None
    lowered = (content or "").lower()
    if not any(marker in lowered for marker in _RECOMMENDATION_HEADING_MARKERS):
        return None

    from cyrenza.tools.artifact_synthesis.reviewer import (
        ReviewerVerdict,
        ReviewIssue,
    )
    try:
        from cyrenza.observability.metrics import (
            record_artifact_conviction_penalty,
        )
        record_artifact_conviction_penalty(score=int(score))
    # rationale: metric tick best-effort; never fail the turn on telemetry
    except Exception:
        pass

    rationale = (
        getattr(verdict, "conviction_rationale", "")
        or "Reviewer scored conviction below the ship threshold."
    )
    patched_issue = ReviewIssue(
        severity="major",
        location="Recommendation / Decision section",
        description=(
            f"Reviewer conviction_score={score}/10 (floor {_CONVICTION_FLOOR_FOR_RECOMMENDATIONS}). "
            f"{rationale}"
        ),
        suggested_fix=(
            "Rewrite the recommendation as an unambiguous call: "
            "state the decision, the key driver(s), and the one "
            "condition that would reverse it. No 'on the one hand / "
            "on the other hand' framing."
        ),
        code="conviction_below_floor",
    )
    patched_issues = list(verdict.issues) + [patched_issue]
    return ReviewerVerdict(
        passed=False,
        issues=patched_issues,
        reviewer_model=getattr(verdict, "reviewer_model", ""),
        parse_failed=getattr(verdict, "parse_failed", False),
        raw_text=getattr(verdict, "raw_text", ""),
        conviction_score=getattr(verdict, "conviction_score", None),
        conviction_rationale=getattr(verdict, "conviction_rationale", ""),
        specificity_score=getattr(verdict, "specificity_score", None),
        specificity_rationale=getattr(verdict, "specificity_rationale", ""),
    )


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
        build_retry_addendum,
        review_artifact,
    )
    # Step 1 — synthesis with its own retry loop.
    synthesis_result = await synthesize_artifact(spec)
    content = synthesis_result.to_markdown()
    sources_summary = _sources_summary(synthesis_result)

    # Shadow rehearsal — reviewer demotion (Product Rethink: construction over
    # correction). Compute what the exception-trigger gate WOULD decide; the
    # reviewer still runs on every artifact below. Fail-open — this never
    # affects delivery. The metric is emitted after the verdict so we can watch
    # the false-skip rate (would_skip & reviewer_flagged) that would justify
    # flipping the always-on default.
    try:
        from cyrenza.tools.artifact_synthesis.reviewer_gating import (
            reviewer_decision as _reviewer_decision,
        )

        _gate_decision = _reviewer_decision(
            spec.artifact_type or "report",
            gate_failed=bool(getattr(synthesis_result, "quality_gate_failed", False)),
        )
    # rationale: shadow rehearsal is best-effort instrumentation; never affects synthesis delivery
    except Exception:
        _gate_decision = None

    # Step 1b — pull prior firm-generated artifacts on the same matter /
    # client / topic so the reviewer can perform the SELF-CONTRADICTION
    # check (issue code ``prior_firm_work_contradiction``). Fail-open:
    # absence renders N/A in the reviewer template.
    prior_firm_summary = await _prior_firm_artifacts_summary(
        spec=spec, tenant_id=tenant_id, synthesis_text=content,
    )

    # Step 2 — first reviewer pass.
    verdict = await review_artifact(
        artifact_text=content,
        artifact_type=spec.artifact_type or "report",
        audience=spec.audience or "internal_peer",
        sources_summary=sources_summary,
        tenant_id=tenant_id,
        industry=industry,
        prior_firm_artifacts_summary=prior_firm_summary,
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

    # Shadow emit — reviewer demotion rehearsal (see Step 1b). Records what the
    # gate would have decided next to the reviewer's actual verdict. The
    # would_skip=true & reviewer_flagged=true cell is the false-skip rate.
    if _gate_decision is not None:
        try:
            from cyrenza.observability.metrics import (
                record_reviewer_gating_shadow,
            )

            record_reviewer_gating_shadow(
                would_skip=not _gate_decision.invoke,
                reviewer_flagged=bool(getattr(verdict, "has_blocking_or_major", False)),
                reason=_gate_decision.reason,
            )
        # rationale: shadow metric emit is best-effort; never affects synthesis delivery
        except Exception:
            pass

    # Capability 2 — conviction ceiling. When the artifact has a
    # recommendation/decision section AND the reviewer scored its
    # conviction below the floor, treat the verdict as if the
    # reviewer had flagged a major issue. This raises the quality
    # ceiling beyond the pass/fail floor — hedge-heavy outputs with
    # no blocking issues now retry instead of shipping.
    _conviction_promotion = _maybe_promote_on_low_conviction(
        content, verdict,
    )
    if _conviction_promotion is not None:
        verdict = _conviction_promotion
        review_issues_payload = verdict.to_storage_payload()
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
        TIER_DEFAULTS,
        escalate_tier,
        model_to_tier,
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
    # Second reviewer pass on the retry output. Reuse the prior-firm
    # artifacts summary computed in step 1b — the matter / client / topic
    # hasn't changed; only the synthesis text was retried.
    retry_verdict = await review_artifact(
        artifact_text=retry_content,
        artifact_type=spec.artifact_type or "report",
        audience=spec.audience or "internal_peer",
        sources_summary=_sources_summary(retry_result),
        tenant_id=tenant_id,
        industry=industry,
        prior_firm_artifacts_summary=prior_firm_summary,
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
