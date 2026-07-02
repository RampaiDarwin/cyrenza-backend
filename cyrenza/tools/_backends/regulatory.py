"""Composite ``regulatory`` backend (T11.P3).

Fans out in parallel to SEC EDGAR (corporate disclosures) + Federal
Register (agency rules / notices / proposed rules) and merges the
unified result rows. Both sources are free (no API keys), so the
backend has no ``requires_config`` gate — it is always available.

Merge policy
------------
* Run both sources concurrently with :func:`asyncio.gather`.
* If both succeed: interleave results round-robin so the top-N
  results the agent sees contain a balanced sample from each source
  rather than all SEC first, then all FR.
* If one source errors: return the surviving source's results with
  an ``errors`` field in the payload listing the failed source. This
  matches the ``web_search`` "Parallel AI primary + Serper fallback"
  pattern's fail-forward semantics.
* If both error: return the first error verbatim.
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from cyrenza.tools._backends import BACKEND_REGISTRY, Backend
from cyrenza.tools._backends.regulatory_federal_register import (
    _search_federal_register,
)
from cyrenza.tools._backends.regulatory_sec_edgar import _search_sec_edgar
from cyrenza.tools.base import ErrorCode, ToolResult

logger = structlog.get_logger(__name__)


def _interleave(
    left: list[dict[str, Any]], right: list[dict[str, Any]],
    cap: int,
) -> list[dict[str, Any]]:
    """Round-robin merge, capped at ``cap``. Preserves the first-N
    ordering from each source — if SEC returned its best filing first
    and Federal Register returned its best rule first, the merged
    output has both in the top two."""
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


async def _search_regulatory(
    query: str, num_results: int = 10, **_: object,
) -> ToolResult:
    """Run SEC EDGAR + Federal Register in parallel, merge results."""
    # Split the budget: roughly half-and-half. With num_results=10
    # each source asks for 6 so the merger has slack to drop empties.
    per_source = max(3, (num_results // 2) + 1)

    # noqa: supervised — sec_task + fr_task are awaited via asyncio.gather below
    sec_task = asyncio.create_task(
        _search_sec_edgar(query, per_source)
    )
    # noqa: supervised — fr_task is awaited via asyncio.gather below
    fr_task = asyncio.create_task(
        _search_federal_register(query, per_source)
    )

    sec_result, fr_result = await asyncio.gather(
        sec_task, fr_task, return_exceptions=True,
    )

    sec_rows: list[dict[str, Any]] = []
    fr_rows: list[dict[str, Any]] = []
    errors: list[str] = []

    if isinstance(sec_result, BaseException):
        errors.append(f"sec_edgar: {type(sec_result).__name__}")
        logger.warning("regulatory_sec_exception", error=str(sec_result)[:300])
    elif sec_result.is_error:
        errors.append(f"sec_edgar: {sec_result.error_message}")
    else:
        sec_rows = (sec_result.data or {}).get("results") or []

    if isinstance(fr_result, BaseException):
        errors.append(f"federal_register: {type(fr_result).__name__}")
        logger.warning("regulatory_fr_exception", error=str(fr_result)[:300])
    elif fr_result.is_error:
        errors.append(f"federal_register: {fr_result.error_message}")
    else:
        fr_rows = (fr_result.data or {}).get("results") or []

    if not sec_rows and not fr_rows:
        # Both sources empty or errored. Prefer surfacing the first
        # real error message over an empty-success.
        if errors:
            return ToolResult.error(
                "Regulatory search failed: " + "; ".join(errors[:2]),
                code=ErrorCode.PROVIDER,
            )
        # Both succeeded but returned zero rows — not an error.
        return ToolResult.success({
            "query": query,
            "results": [],
            "total_results": 0,
            "summary": "No regulatory matches in SEC EDGAR or Federal Register.",
            "provider": "regulatory_composite",
            "retry_count": 0,
        })

    merged = _interleave(sec_rows, fr_rows, num_results)
    summary_parts: list[str] = []
    for idx, row in enumerate(merged, 1):
        title = row.get("title") or ""
        url = row.get("url") or ""
        summary_parts.append(f"[{idx}] {title} — {url}")

    return ToolResult.success({
        "query": query,
        "results": merged,
        "total_results": len(merged),
        "summary": (
            "\n".join(summary_parts) if summary_parts
            else "No regulatory matches."
        ),
        "provider": "regulatory_composite",
        "sources_attempted": ["sec_edgar", "federal_register"],
        "errors": errors,
        "retry_count": 0,
    })


BACKEND_REGISTRY.register(
    Backend(
        intent="regulatory",
        description=(
            "US federal regulatory sources — composite of SEC EDGAR "
            "(10-K / 10-Q / 8-K / proxy / M&A filings) and the "
            "Federal Register (agency rules, notices, proposed "
            "rules). Runs both sources in parallel and merges the "
            "top results. Free, no API keys required."
        ),
        search_fn=_search_regulatory,
        requires_config=(),
    )
)
