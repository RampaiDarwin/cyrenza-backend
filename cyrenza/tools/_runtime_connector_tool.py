"""Shared tool base for runtime-connector tools.

CRE runtime connector tools take a query string, look up the tenant's
credentials, run ``query_paid`` with cost guardrails OR ``query_free``
as fallback, and return results in the unified web-search shape.

This base class centralises that logic so provider-specific tool files
stay small.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.billing.runtime_connector_spend import (
    BudgetExceededError,
    BudgetUnavailableError,
    check_and_reserve,
)
from cyrenza.connectors.runtime import BaseRuntimeConnector, RuntimeQueryResult
from cyrenza.connectors.runtime_credentials import load_credentials_for_tenant
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

logger = structlog.get_logger(__name__)


class RuntimeConnectorTool(BaseTool):
    """Internal base for the entitled CRE market-data connector.

    Subclasses set:
      * :attr:`connector` — a :class:`BaseRuntimeConnector` instance.
      * :attr:`_name`, :attr:`_description`, :attr:`_connector_id`.
      * :attr:`_input_description` — what the ``query`` field means
        to this provider.
    """

    connector: BaseRuntimeConnector
    _name: str = ""
    _description: str = ""
    _connector_id: str = ""
    _input_description: str = "Free-form search query."

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return self._description

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "query": {
                "type": "string",
                "description": self._input_description,
            },
            "limit": {
                "type": "integer",
                "description": "Max results to return (1-25).",
                "default": 10,
            },
        }

    def to_anthropic_tool(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": self.parameters,
                "required": ["query"],
            },
        }

    async def execute(
        self,
        args: dict[str, Any],
        ctx: ToolContext,
    ) -> ToolResult:
        query = str(args.get("query") or "").strip()
        if not query:
            return ToolResult.error(
                "query is required",
                code=ErrorCode.VALIDATION,
            )
        limit = min(max(int(args.get("limit") or 10), 1), 25)

        # 1. Credentials lookup. None → free path.
        try:
            credentials = await load_credentials_for_tenant(
                tenant_id=ctx.tenant_id,
                connector_id=self._connector_id,
                db=ctx.db,
                workspace_id=ctx.workspace_id,
            )
        # rationale: runtime connector credential lookup best-effort; missing creds go free-path
        except Exception as e:
            logger.warning(
                "runtime_connector_credentials_error",
                connector=self._connector_id,
                error=str(e)[:200],
            )
            credentials = None

        # 2. Paid path (with cost guardrail) OR free path.
        if credentials is not None:
            try:
                await check_and_reserve(
                    tenant_id=ctx.tenant_id,
                    provider=self._connector_id,
                    estimated_cost_usd=self.connector.estimated_cost_per_query_usd,
                    redis=ctx.redis,
                    db=ctx.db,
                )
            except BudgetUnavailableError:
                return ToolResult.error(
                    "The paid source could not be queried because its spending authorization is temporarily unavailable.",
                    code=ErrorCode.PROVIDER_TRANSIENT,
                )
            except BudgetExceededError as e:
                logger.info(
                    "runtime_connector_cap_breached_falling_back_to_free",
                    connector=self._connector_id,
                    tenant_id=ctx.tenant_id,
                    reason=str(e)[:200],
                )
                result = await self.connector.query_free(
                    query=query,
                    limit=limit,
                )
                return _result_to_tool_output(
                    result,
                    fallback_reason="daily_cap_exceeded",
                )

            result = await self.connector.query_paid(
                query=query,
                credentials=credentials,
                limit=limit,
            )
            # If the paid provider returned nothing (service outage,
            # authentication 401 that didn't raise, etc.), degrade to
            # the free fallback rather than ship an empty answer.
            if not result.items:
                logger.info(
                    "runtime_connector_paid_empty_falling_back_to_free",
                    connector=self._connector_id,
                )
                result = await self.connector.query_free(
                    query=query,
                    limit=limit,
                )
                return _result_to_tool_output(
                    result,
                    fallback_reason="paid_empty",
                )
            return _result_to_tool_output(result)

        # No credentials — free path.
        result = await self.connector.query_free(
            query=query,
            limit=limit,
        )
        return _result_to_tool_output(result, fallback_reason="no_credentials")


def _result_to_tool_output(
    result: RuntimeQueryResult,
    *,
    fallback_reason: str | None = None,
) -> ToolResult:
    """Project a :class:`RuntimeQueryResult` into the unified tool
    output shape the agent loop already knows how to interpret.
    ``source`` and optional ``fallback_reason`` let the agent reason
    about the quality tier of its own tool call.

    Phase D (2026-05-15) — surfaces a chip-level ``preview_text``
    when the call fell back to a free provider so the user sees
    "using EDGAR fallback" / "using CourtListener fallback" instead
    of silently believing they got paid-provider data.
    """
    payload = {
        "source": result.source,
        "item_count": len(result.items),
        "estimated_cost_usd": result.estimated_cost_usd,
        "items": [
            {
                "title": item.title,
                "url": item.url,
                "domain": item.domain,
                "snippet": item.snippet,
                "citation_marker": item.citation_marker,
                "trust_tier": item.trust_tier,
                "published_at": (item.published_at.isoformat() if item.published_at else None),
            }
            for item in result.items
        ],
    }
    if fallback_reason is not None:
        payload["fallback_reason"] = fallback_reason
    return ToolResult.success(
        payload,
        preview_text=_build_domain_preview_text(
            result=result, fallback_reason=fallback_reason,
        ),
    )


# Free-provider labels rendered in the chip preview when the paid
# provider couldn't service the call. Maps the runtime source string
# to the human-readable fallback name the FE shows in the badge.
_FREE_PROVIDER_LABELS: dict[str, str] = {
    "sec_edgar": "EDGAR",
    "edgar": "EDGAR",
    "courtlistener": "CourtListener",
    "court_listener": "CourtListener",
}


def _build_domain_preview_text(
    *,
    result: RuntimeQueryResult,
    fallback_reason: str | None,
) -> str | None:
    """Phase D — preview-text generator for domain-native query tools.

    Surfaces the result count + an explicit "using X fallback" badge
    when ``fallback_reason`` is set. Returns ``None`` for paid-provider
    hits with results — those don't need a preview chip line.
    """
    item_count = len(result.items)
    source = (result.source or "").strip().lower()
    if fallback_reason is not None:
        fallback_label = _FREE_PROVIDER_LABELS.get(source, source or "free provider")
        reason_label = {
            "no_credentials": "no subscription",
            "daily_cap_exceeded": "daily cap reached",
            "paid_empty": "paid result empty",
        }.get(fallback_reason, fallback_reason)
        if item_count == 0:
            return f"using {fallback_label} fallback ({reason_label}) · 0 results"
        return (
            f"using {fallback_label} fallback ({reason_label}) · "
            f"{item_count} result" + ("s" if item_count != 1 else "")
        )
    if item_count == 0:
        return "0 results"
    return None
