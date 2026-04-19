"""T12.P4b scope #1 — post-render orphan-sentinel scanner.

Extracted from ``create_artifact._execute_impl`` so the detection
logic has its own home and unit-test surface. The scanner walks
the rendered bytes looking for :data:`ORPHAN_SENTINEL` — a known
string ``replace_markers`` substitutes when it sees a citation
marker whose target isn't in the ProvenanceMap (hallucinated,
mutated, or bug).

A sentinel hit promotes to a ``major`` review issue with the
``prov_marker_orphan_rendered`` code so the FE banner fires and
``review_status`` flips from ``passed`` to ``failed``.

Binary formats (DOCX / PDF / PPTX / XLSX) also carry the sentinel
in their content stream because ``apply_provenance_text_pass``
runs before the binary serialisation. The byte-count method is
therefore safe across all formats the registry supports.
"""

from __future__ import annotations

from typing import Any

import structlog

logger = structlog.get_logger(__name__)


def scan_orphan_sentinels(
    file_bytes: bytes | None,
    *,
    render_format: str,
    artifact_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return a list of review-issue dicts (may be empty) describing
    each orphan sentinel found in the rendered bytes.

    The returned issues follow the
    :class:`ArtifactRow.review_issues` JSONB shape:
    ``{severity, code, location, description, suggested_fix}``.
    An empty list means the render is clean.

    Swallows all exceptions — a failing scan must NEVER block the
    artifact from being delivered. A scan error is logged but the
    caller gets an empty issue list back (fail-open on a
    secondary signal).
    """
    issues: list[dict[str, Any]] = []
    try:
        from cyrenza.tools.artifact_synthesis.provenance import (
            ORPHAN_SENTINEL,
        )
        if not file_bytes:
            return issues
        _sentinel_bytes = ORPHAN_SENTINEL.encode("utf-8")
        if _sentinel_bytes not in file_bytes:
            return issues
        orphan_count = file_bytes.count(_sentinel_bytes)
        issues.append({
            "severity": "major",
            "code": "prov_marker_orphan_rendered",
            "location": f"rendered {render_format} body",
            "description": (
                f"{orphan_count} citation marker(s) rendered as an "
                "unresolved-source sentinel. The marker could not "
                "be mapped to a ProvenanceRecord at render time — "
                "likely hallucinated by the synthesiser or mutated "
                "between parse and render."
            ),
            "suggested_fix": (
                "Remove the offending citation or replace it with "
                "a marker that points at a chunk / web source that "
                "actually exists."
            ),
        })
        logger.warning(
            "artifact_orphan_sentinel_rendered",
            artifact_id=artifact_id,
            format=render_format,
            orphan_count=orphan_count,
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as exc:
        logger.debug(
            "orphan_sentinel_scan_failed",
            error=str(exc)[:200],
        )
    return issues


__all__ = ["scan_orphan_sentinels"]
