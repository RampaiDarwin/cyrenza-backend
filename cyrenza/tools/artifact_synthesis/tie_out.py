"""Numeric tie-out gate — every figure the agent computed must survive into
the delivered document unchanged.

The connected-spine differentiator (``docs/CYRENZA_NORTH_STAR.md`` §4): a
generation-first tool restates the agent's numbers from memory and can
silently drift or invent a figure mid-synthesis — a confident wrong number is
"the product working." This gate is the inverse. It walks the agent's
structured ``findings.key_metrics`` (each an agent-computed, cited figure) and
verifies every numeric value actually appears, unchanged, in the rendered
narrative. A value the synthesis dropped or altered becomes a
``tie_out_mismatch`` review issue — the same ``ArtifactRow.review_issues``
JSONB shape (``{severity, code, location, description, suggested_fix}``) the
orphan-sentinel and PROV-resolution gates use — so the FE banner fires and
``review_status`` flips ``passed`` -> ``failed``. The memo cannot quietly ship
a number that doesn't tie to the agent's source figure.

Conservative by design — it fails toward NOT flagging:
  * only clearly-numeric metric values are checked (``"strong"`` / ``"BBB-"``
    are skipped);
  * matching is format-tolerant — ``R11.6m`` ties to ``11,600,000``,
    ``11600000``, or ``"11.6 million"``; ``5.25%`` ties to ``5.25%``;
  * any parse/scan error fails open to an empty issue list — a secondary
    verification signal must NEVER block delivery.

Cross-deliverable tie-out (memo NOI == the upstream rent-roll NOI, matched by
``entity_id``) builds on the same canonical-figure extraction; this module is
the within-deliverable foundation.
"""

from __future__ import annotations

import re
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

TIE_OUT_CODE = "tie_out_mismatch"

# Leading currency symbol / code, stripped before parsing the magnitude.
_CCY = re.compile(r"^\s*(?:R|ZAR|US\$|\$|USD|€|EUR|£|GBP)\s*", re.I)
# First number in the value: optional sign, digits with thousands separators,
# optional decimal part.
_NUM = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
# Magnitude suffixes -> multiplier (longest keys checked first).
_MAG = {
    "billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6, "k": 1e3,
}


def _parse_metric_number(value: Any) -> tuple[float, str, str] | None:
    """Parse a key_metric value into ``(canonical_number, as_written, kind)``.

    ``kind`` is ``percent`` | ``multiple`` | ``magnitude`` | ``plain``.
    ``as_written`` is the digit token exactly as the agent wrote it (so the
    check honours the agent's stated precision — ``11.6`` must tie to
    ``11.6``, not ``12``). Returns ``None`` for non-numeric values.
    """
    if not isinstance(value, (str, int, float)):
        return None
    s = str(value).strip()
    if not s:
        return None
    body = _CCY.sub("", s).strip()
    m = _NUM.search(body)
    if not m:
        return None
    as_written = m.group(0).lstrip("+")
    try:
        base = float(as_written.replace(",", ""))
    except ValueError:
        return None
    tail = body[m.end():].strip().lower()
    if "%" in s or tail.startswith("percent"):
        return (base, as_written, "percent")
    if tail.startswith("x"):
        return (base, as_written, "multiple")
    for suf, mult in _MAG.items():
        if tail.startswith(suf):
            return (base * mult, as_written, "magnitude")
    return (base, as_written, "plain")


def _token_re(token: str) -> re.Pattern[str]:
    """Match ``token`` as a standalone number — not embedded inside a longer
    number (so ``11.6`` does not spuriously match inside ``111.62``), while
    still allowing a trailing sentence period (``11,600,000.``). The trailing
    guard blocks a following digit or a decimal-point-then-digit (a real
    decimal continuation), but not a bare ``.`` used as punctuation."""
    return re.compile(r"(?<![\d.])" + re.escape(token) + r"(?!\d)(?!\.\d)")


def _appears(canon: float, as_written: str, kind: str, text: str, text_nc: str) -> bool:
    """Format-tolerant presence test: does this figure appear, unchanged, in
    the delivered text (``text`` lowercased, ``text_nc`` also comma-stripped)?"""
    if _token_re(as_written).search(text):
        return True
    as_written_nc = as_written.replace(",", "")
    if as_written_nc != as_written and _token_re(as_written_nc).search(text_nc):
        return True
    # The agent wrote a magnitude (11.6m); the narrative may spell it out.
    if kind == "magnitude":
        whole = f"{canon:,.0f}"  # 11,600,000
        if _token_re(whole).search(text) or _token_re(whole.replace(",", "")).search(text_nc):
            return True
    return False


def scan_tie_out(
    key_metrics: list[dict[str, Any]] | None,
    content: str | None,
    *,
    artifact_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return review-issue dicts for every agent-computed figure that does NOT
    tie out to the delivered narrative. Empty list = every figure ties (or
    there is nothing numeric to check). Fail-open: any error returns ``[]``.
    """
    issues: list[dict[str, Any]] = []
    try:
        if not key_metrics or not content:
            return issues
        text = content.lower()
        text_nc = text.replace(",", "")
        missing: list[tuple[str, str]] = []
        for km in key_metrics:
            if not isinstance(km, dict):
                continue
            value = km.get("value")
            parsed = _parse_metric_number(value)
            if parsed is None:
                continue  # non-numeric metric — nothing to tie out
            canon, as_written, kind = parsed
            if not _appears(canon, as_written, kind, text, text_nc):
                name = str(
                    km.get("name") or km.get("label") or km.get("metric") or "metric"
                )
                missing.append((name, str(value)))
        if missing:
            detail = "; ".join(f"{n} = {v}" for n, v in missing[:12])
            issues.append({
                "severity": "major",
                "code": TIE_OUT_CODE,
                "location": "delivered narrative vs agent findings",
                "description": (
                    f"{len(missing)} agent-computed figure(s) do not tie out to the "
                    f"delivered document — the synthesis dropped or altered a value "
                    f"from the structured findings: {detail}. Every figure in a cited "
                    f"deliverable must trace, unchanged, to its source."
                ),
                "suggested_fix": (
                    "Re-synthesize so each key_metrics value appears verbatim (or "
                    "correct the finding); never let the narrative restate a figure "
                    "that differs from the agent's computed value."
                ),
            })
            logger.warning(
                "artifact_tie_out_mismatch",
                artifact_id=artifact_id,
                missing_count=len(missing),
                missing=[n for n, _ in missing][:12],
            )
    # rationale: secondary verification signal; a scan failure must never block delivery
    except Exception as exc:
        logger.debug("tie_out_scan_failed", error=str(exc)[:200])
    return issues


__all__ = ["scan_tie_out", "TIE_OUT_CODE"]
