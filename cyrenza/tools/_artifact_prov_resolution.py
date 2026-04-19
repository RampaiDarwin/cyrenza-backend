"""Post-synthesis PROV validation — every [PROV:...] marker in
the rendered content is verified against Weaviate (chunk exists,
source_id matches). Fabricated citations are the worst trust
failure in the pipeline.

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
        from cyrenza.tools.artifact_synthesis.provenance import (
            parse_provenance,
            validate_prov_markers,
        )
        from cyrenza.rag.vector_store import get_vector_store

        pmap = parse_provenance(content)
        if not pmap.records:
            return ProvValidationOutcome(report=None)

        vs = await get_vector_store()
        report = await validate_prov_markers(
            pmap, tenant_id=ctx.tenant_id, vector_store=vs,
        )

        if report.skipped and report.skip_reason:
            logger.info(
                "prov_resolution_skipped",
                artifact_id=artifact_id,
                reason=report.skip_reason,
            )
            return ProvValidationOutcome(report=report)

        if not report.has_failures:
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

        issues = [
            {
                "severity": "major",
                "code": f"prov_{f.reason}",
                "location": f"marker {f.marker_id}",
                "description": f.detail,
                "suggested_fix": (
                    "Remove the citation or replace it with a "
                    "marker pointing at a chunk that actually "
                    "exists in the tenant's corpus."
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
