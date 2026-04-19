"""Reviewer orchestration — post-synthesis reviewer verdict +
one-shot retry at escalated tier on blocking/major feedback.

Extracted from ``create_artifact._execute_impl``. Owns:
  * initial reviewer call
  * reviewer retry (REVIEWER_FEEDBACK prompt + tier escalation)
  * re-render on retry success
  * final reviewer verdict roll-up

Returns a :class:`ReviewerOutcome` that tells the caller what to
stamp on :class:`ArtifactRow`: ``review_status``, ``reviewed_by``,
``issues_payload``, ``retry_count``, and the (possibly replaced)
``synthesis_result`` / ``content`` / ``file_bytes``.

Non-synthesis paths (legacy hand-authored) short-circuit to
``review_status='not_reviewed'`` — the reviewer agent only runs
when the synthesis engine produced the content.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class ReviewerOutcome:
    review_status: str
    reviewer_model_used: str | None
    issues_payload: list[dict[str, Any]] | None
    retry_count: int
    # When the retry ran and produced new output, these reflect the
    # post-retry state. When no retry ran they echo the inputs so
    # the caller can use them unconditionally.
    synthesis_result: Any
    content: str
    file_bytes: bytes


async def run_reviewer_with_retry(
    *,
    ctx,
    args: dict[str, Any],
    spec: Any,
    synthesis_result: Any,
    synthesis_used: bool,
    content: str,
    file_bytes: bytes,
    title: str,
    sections: list,
    branding: dict,
    chart_images: list,
    table_data: Any,
    web_metadata: dict,
    fmt: str,
    renderer,
) -> ReviewerOutcome:
    """Run the reviewer, retry once on blocking/major feedback, and
    return the merged outcome for persistence.
    """
    from cyrenza.tools.artifact_renderers import RenderSpec
    from cyrenza.tools.artifact_synthesis.reviewer import (
        build_retry_addendum, review_artifact,
    )

    if not (synthesis_used and synthesis_result is not None):
        return ReviewerOutcome(
            review_status="not_reviewed",
            reviewer_model_used=None,
            issues_payload=None,
            retry_count=0,
            synthesis_result=synthesis_result,
            content=content,
            file_bytes=file_bytes,
        )

    sources_summary = "\n".join(
        f"- {s.heading}: {s.body[:200]}"
        for s in (synthesis_result.sections[:5] or [])
    )

    verdict = await review_artifact(
        artifact_text=content or "",
        artifact_type=str(args.get("artifact_type") or "report"),
        audience=str(args.get("audience") or "internal_peer"),
        sources_summary=sources_summary,
        tenant_id=ctx.tenant_id,
        industry=(ctx.agent_industry or None),
    )
    reviewer_model_used = verdict.reviewer_model or None
    issues_payload = verdict.to_storage_payload()
    review_status = _status_from_verdict(verdict)
    retry_count = 0

    # Retry once at escalated tier when there's blocking/major feedback.
    if not verdict.passed and verdict.has_blocking_or_major:
        addendum = build_retry_addendum(verdict)
        if addendum:
            try:
                from cyrenza.observability.metrics import (
                    record_artifact_reviewer_retry,
                )
                record_artifact_reviewer_retry()
            # rationale: defensive guard; failure is logged at this site, user path unaffected
            except Exception:
                pass
            retry_count = 1

            try:
                retry_result, retry_content, retry_bytes = (
                    await _run_retry(
                        spec=spec,
                        previous_synthesis=synthesis_result,
                        content=content,
                        title=title,
                        sections=sections,
                        branding=branding,
                        chart_images=chart_images,
                        table_data=table_data,
                        web_metadata=web_metadata,
                        addendum=addendum,
                        ctx=ctx,
                        renderer=renderer,
                    )
                )
            # rationale: defensive guard; failure is logged at this site, user path unaffected
            except Exception as exc:
                logger.warning(
                    "reviewer_retry_synthesis_failed",
                    error=str(exc)[:200],
                )
                retry_result = None

            if retry_result is not None:
                synthesis_result = retry_result
                content = retry_content
                file_bytes = retry_bytes

                # Re-review the post-retry content.
                post_verdict = await review_artifact(
                    artifact_text=content or "",
                    artifact_type=str(args.get("artifact_type") or "report"),
                    audience=str(args.get("audience") or "internal_peer"),
                    sources_summary=sources_summary,
                    tenant_id=ctx.tenant_id,
                    industry=(ctx.agent_industry or None),
                )
                reviewer_model_used = (
                    post_verdict.reviewer_model or reviewer_model_used
                )
                issues_payload = post_verdict.to_storage_payload()
                review_status = _status_from_verdict(post_verdict)

    return ReviewerOutcome(
        review_status=review_status,
        reviewer_model_used=reviewer_model_used,
        issues_payload=issues_payload,
        retry_count=retry_count,
        synthesis_result=synthesis_result,
        content=content,
        file_bytes=file_bytes,
    )


def _status_from_verdict(verdict) -> str:
    if verdict.parse_failed:
        return "not_reviewed"
    return "passed" if verdict.passed else "failed"


async def _run_retry(
    *,
    spec, previous_synthesis, content, title, sections, branding,
    chart_images, table_data, web_metadata, addendum, ctx, renderer,
) -> tuple[Any, str, bytes] | tuple[None, str, bytes]:
    """Build the retry prompt, synthesise at escalated tier,
    re-evaluate the quality gate, and re-render. Returns the new
    (synthesis_result, content, file_bytes) tuple or None on failure."""
    from cyrenza.tools.artifact_renderers import RenderSpec
    from cyrenza.tools.artifact_synthesis.prompts import (
        build_reviewer_retry_messages,
    )
    from cyrenza.tools.artifact_synthesis.synthesizer import (
        synthesize as synth_fn,
    )
    from cyrenza.tools.artifact_synthesis.quality_gate import (
        evaluate as gate_evaluate,
    )
    from cyrenza.llm.registry import (
        TIER_DEFAULTS, escalate_tier, model_to_tier,
    )

    # Escalate from whatever tier the previous synthesis ran at.
    current_tier = model_to_tier(
        getattr(previous_synthesis, "model_used", None) or "",
    ) or "expert"
    escalated_tier = escalate_tier(current_tier)
    escalated_model_id = TIER_DEFAULTS.get(escalated_tier)

    retry_sys, retry_msgs = build_reviewer_retry_messages(
        spec,
        reviewer_feedback=addendum,
        previous_output=content,
    )
    retry_result = await synth_fn(
        spec, retry_sys, retry_msgs,
        model_override=escalated_model_id,
    )
    if retry_result is None:
        return None, content, b""

    retry_result.retried = True
    gate_evaluate(retry_result, spec)
    new_content = retry_result.to_markdown()
    new_sections = retry_result.to_renderer_sections()

    new_bytes = renderer.render(RenderSpec(
        title=title,
        content=new_content,
        sections=new_sections,
        branding=branding,
        charts=chart_images,
        table_data=table_data,
        agent_name=ctx.agent_name,
        professional_format=not new_sections,
        web_source_metadata=web_metadata,
    ))
    return retry_result, new_content, new_bytes


__all__ = ["ReviewerOutcome", "run_reviewer_with_retry"]
