"""Post-synthesis citation-resolution validation — every [PROV:...]
marker in the rendered content is verified against Weaviate (chunk
exists, source_id matches) and every [FIRM:...] marker against the
tenant's artifacts table (cited artifact exists). Fabricated
citations are the worst trust failure in the pipeline.

Extracted from ``create_artifact._execute_impl``. Returns the
validation report PLUS any review-issue dicts that should merge
into the reviewer payload; a ``major`` issue fires per failed
marker and the artifact's review_status flips to ``failed``.

Fail-open on infrastructure outage — a Weaviate blip should never
block artifact delivery. The caller receives
``ProvValidationOutcome(report=None, issues=[], review_status_override=None)``
when validation couldn't run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class ProvValidationOutcome:
    report: Any  # Provenance validation report | None
    issues: list[dict[str, Any]] = field(default_factory=list)
    review_status_override: str | None = None


async def validate_and_issue(
    *,
    ctx,
    artifact_id: str,
    content: str,
    synthesis_used: bool,
) -> ProvValidationOutcome:
    """Run PROV validation against the tenant's Weaviate store and
    convert any marker failures into merge-ready review issues.

    When ``synthesis_used`` is False or ``content`` is empty we
    short-circuit — the legacy path doesn't emit PROV markers.
    """
    if not (synthesis_used and content):
        return ProvValidationOutcome(report=None)

    try:
        from cyrenza.rag.vector_store import get_vector_store
        from cyrenza.tools.artifact_synthesis.provenance import (
            ProvenanceResolutionReport,
            parse_provenance,
            validate_firm_markers,
            validate_prov_markers,
        )

        pmap = parse_provenance(content)
        if not pmap.records and not pmap.firm_records:
            return ProvValidationOutcome(report=None)

        # Two resolution gates merge into one report: PROV against
        # Weaviate, FIRM against the tenant's artifacts table. Each
        # fails open independently; a skip on one doesn't suppress
        # failures found by the other.
        report = ProvenanceResolutionReport()
        skip_reasons: list[str] = []

        if pmap.records:
            vs = await get_vector_store()
            prov_report = await validate_prov_markers(
                pmap, tenant_id=ctx.tenant_id, vector_store=vs,
            )
            if prov_report.skipped and prov_report.skip_reason:
                skip_reasons.append(f"prov: {prov_report.skip_reason}")
            report.resolved_count += prov_report.resolved_count
            report.failures.extend(prov_report.failures)

        if pmap.firm_records:
            firm_report = await validate_firm_markers(
                pmap, tenant_id=ctx.tenant_id, db=getattr(ctx, "db", None),
            )
            if firm_report.skipped and firm_report.skip_reason:
                skip_reasons.append(f"firm: {firm_report.skip_reason}")
            report.resolved_count += firm_report.resolved_count
            report.failures.extend(firm_report.failures)

        if skip_reasons:
            logger.info(
                "prov_resolution_skipped",
                artifact_id=artifact_id,
                reason="; ".join(skip_reasons),
            )

        if not report.has_failures:
            if skip_reasons and not report.resolved_count:
                report.skipped = True
                report.skip_reason = "; ".join(skip_reasons)
            return ProvValidationOutcome(report=report)

        # Failures: metrics + review-issue promotion.
        try:
            from cyrenza.observability.metrics import (
                record_artifact_prov_resolution_failure,
            )
            for f in report.failures:
                record_artifact_prov_resolution_failure(
                    tenant_id=ctx.tenant_id, reason=f.reason,
                )
        # rationale: defensive guard; failure is logged at this site, user path unaffected
        except Exception:
            pass

        logger.warning(
            "prov_resolution_failed",
            artifact_id=artifact_id,
            failure_count=len(report.failures),
            reasons=sorted({f.reason for f in report.failures}),
        )

        from cyrenza.tools.artifact_synthesis.provenance import (
            PROV_REASON_FIRM_ARTIFACT_NOT_FOUND,
        )

        _FIRM_FIX = (
            "Remove the firm-prior citation or cite an artifact id "
            "actually returned by firm_knowledge_check — never a "
            "constructed one."
        )
        _CHUNK_FIX = (
            "Remove the citation or replace it with a "
            "marker pointing at a chunk that actually "
            "exists in the tenant's corpus."
        )
        issues = [
            {
                "severity": "major",
                "code": f"prov_{f.reason}",
                "location": f"marker {f.marker_id}",
                "description": f.detail,
                "suggested_fix": (
                    _FIRM_FIX
                    if f.reason == PROV_REASON_FIRM_ARTIFACT_NOT_FOUND
                    else _CHUNK_FIX
                ),
            }
            for f in report.failures
        ]
        return ProvValidationOutcome(
            report=report,
            issues=issues,
            review_status_override="failed",
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as exc:
        logger.warning(
            "prov_resolution_exception",
            error=str(exc)[:200],
        )
        return ProvValidationOutcome(report=None)


__all__ = ["ProvValidationOutcome", "validate_and_issue"]
