"""Composite ``regulatory_uk`` backend (Wave 7.1).

Fans out in parallel to:

  * **legislation.gov.uk** — official UK government legislation
    (Acts of Parliament + Statutory Instruments + devolved-nation
    legislation). Real Atom-feed integration.
  * **UK regulators** — FCA Handbook, Bank of England, PRA, HMRC,
    Companies House, ICO via domain-restricted general search
    (the regulators don't ship public APIs).

Merges the unified result rows. Both sources are free (no API
keys), so the backend has no ``requires_config`` gate — it is
always available.

Sister to :mod:`cyrenza.tools._backends.regulatory` (US: SEC EDGAR
+ Federal Register). Same merge policy:

  * Run both sources concurrently with :func:`asyncio.gather`.
  * If both succeed: interleave round-robin.
  * If one source errors: return surviving-source results + an
    ``errors`` field.
  * If both error: surface the first error verbatim.

Phase 8 Extension Wave 7. Subsequent regulators-with-real-APIs
(when they ship one) get a sister ``regulatory_uk_<name>.py``
module joined to this composite.
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from cyrenza.tools._backends import BACKEND_REGISTRY, Backend
from cyrenza.tools._backends.regulatory_uk_legislation import (
    _search_legislation_gov_uk,
)
from cyrenza.tools._backends.regulatory_uk_regulators import (
    _search_uk_regulators,
)
from cyrenza.tools.base import ErrorCode, ToolResult

logger = structlog.get_logger(__name__)


def _interleave(
    left: list[dict[str, Any]],
    right: list[dict[str, Any]],
    cap: int,
) -> list[dict[str, Any]]:
    """Round-robin merge, capped at ``cap``. Mirrors the helper in
    :mod:`cyrenza.tools._backends.regulatory` so the merge behaviour
    stays consistent across regulatory composites."""
    out: list[dict[str, Any]] = []
    i = j = 0
    while len(out) < cap and (i < len(left) or j < len(right)):
        if i < len(left):
            out.append(left[i])
            i += 1
            if len(out) == cap:
                break
        if j < len(right):
            out.append(right[j])
            j += 1
    return out


async def _search_regulatory_uk(
    query: str,
    num_results: int = 10,
    **_: object,
) -> ToolResult:
    """Run legislation.gov.uk + UK-regulator search in parallel,
    merge results."""
    per_source = max(3, (num_results // 2) + 1)

    leg_task = asyncio.create_task(  # noqa: supervised — awaited via asyncio.gather below
        _search_legislation_gov_uk(query, per_source)
    )
    reg_task = asyncio.create_task(  # noqa: supervised — awaited via asyncio.gather below
        _search_uk_regulators(query, per_source)
    )

    leg_result, reg_result = await asyncio.gather(
        leg_task,
        reg_task,
        return_exceptions=True,
    )

    leg_rows: list[dict[str, Any]] = []
    reg_rows: list[dict[str, Any]] = []
    errors: list[str] = []

    if isinstance(leg_result, BaseException):
        errors.append(f"legislation_gov_uk: {type(leg_result).__name__}")
        logger.warning(
            "regulatory_uk_leg_exception",
            error=str(leg_result)[:300],
        )
    elif leg_result.is_error:
        errors.append(f"legislation_gov_uk: {leg_result.error_message}")
    else:
        leg_rows = (leg_result.data or {}).get("results") or []

    if isinstance(reg_result, BaseException):
        errors.append(f"uk_regulators: {type(reg_result).__name__}")
        logger.warning(
            "regulatory_uk_reg_exception",
            error=str(reg_result)[:300],
        )
    elif reg_result.is_error:
        errors.append(f"uk_regulators: {reg_result.error_message}")
    else:
        reg_rows = (reg_result.data or {}).get("results") or []

    if not leg_rows and not reg_rows:
        if errors:
            return ToolResult.error(
                "UK regulatory search failed: " + "; ".join(errors[:2]),
                code=ErrorCode.PROVIDER,
            )
        return ToolResult.success(
            {
                "query": query,
                "results": [],
                "total_results": 0,
                "summary": (
                    "No UK regulatory matches in legislation.gov.uk or "
                    "the FCA / Bank of England / HMRC / Companies House "
                    "/ ICO domains."
                ),
                "provider": "regulatory_uk_composite",
                "retry_count": 0,
            }
        )

    merged = _interleave(leg_rows, reg_rows, num_results)
    summary_parts: list[str] = []
    for idx, row in enumerate(merged, 1):
        title = row.get("title") or ""
        url = row.get("url") or ""
        summary_parts.append(f"[{idx}] {title} — {url}")

    return ToolResult.success(
        {
            "query": query,
            "results": merged,
            "total_results": len(merged),
            "summary": ("\n".join(summary_parts) if summary_parts else "No UK regulatory matches."),
            "provider": "regulatory_uk_composite",
            "sources_attempted": ["legislation_gov_uk", "uk_regulators"],
            "errors": errors,
            "retry_count": 0,
        }
    )


BACKEND_REGISTRY.register(
    Backend(
        intent="regulatory_uk",
        description=(
            "UK regulatory sources — composite of legislation.gov.uk "
            "(Acts of Parliament + Statutory Instruments) and the "
            "FCA Handbook + Bank of England + PRA + HMRC + Companies "
            "House + ICO (via domain-restricted general search). "
            "Runs both sources in parallel and merges the top results. "
            "Free, no API keys required. Use this intent for any UK "
            "regulatory research instead of the US-anchored "
            "``regulatory`` intent."
        ),
        search_fn=_search_regulatory_uk,
        requires_config=(),
    )
)
