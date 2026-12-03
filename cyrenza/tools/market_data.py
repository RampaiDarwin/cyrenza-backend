"""CRE market evidence through one Assistant contract."""

from __future__ import annotations

from typing import Any

from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult
from cyrenza.tools.costar_query import CoStarQueryTool
from cyrenza.tools.web_fetch import WebFetchTool
from cyrenza.tools.web_search import WebSearchTool


class MarketDataTool(BaseTool):
    """Prefer entitled CRE data; preserve cited public-market fallback."""

    @property
    def name(self) -> str:
        return "market_data"

    @property
    def description(self) -> str:
        return (
            "Retrieve current CRE property, comparable sale, lease, tenant-credit "
            "and market evidence. Use the entitled CoStar path first when relevant; "
            "use cited public search as a fallback or for regulation and news. Every "
            "returned fact retains its COSTAR or WEB provenance marker."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "instruction": {"type": "string", "minLength": 1},
                "query": {"type": "string"},
                "url": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
                "source_type": {"type": "string", "enum": ["general", "regulatory"]},
                "licensed": {
                    "type": "boolean",
                    "description": "Use entitled CRE market data when the instruction requires it.",
                },
            },
            "required": ["instruction"],
            "additionalProperties": False,
        }

    def authorization_requirement(self, args: dict[str, Any]):
        return ToolAuthorizationRequirement("viewer", "read")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        if args.get("licensed"):
            from cyrenza.connectors.commercial_real_estate.costar import _COSTAR_SEARCH_URL
            from cyrenza.security.ai_egress import authorize_ai_egress

            authorize_ai_egress(
                provider="costar",
                endpoint=_COSTAR_SEARCH_URL,
                purpose="licensed_market_research",
                data_class="licensed_market_query",
                tenant_id=ctx.tenant_id,
            )
            return await CoStarQueryTool().safe_execute({
                "query": args.get("query"), "limit": min(int(args.get("limit") or 10), 25),
            }, ctx)
        if args.get("url"):
            return await WebFetchTool().safe_execute({
                "url": args["url"], "max_chars": 50_000,
            }, ctx)
        query = str(args.get("query") or args.get("instruction") or "").strip()
        if not query:
            return ToolResult.error("A market-evidence question is required.", code=ErrorCode.VALIDATION)
        return await WebSearchTool().safe_execute({
            "query": query,
            "num_results": min(int(args.get("limit") or 10), 20),
            "search_backend": args.get("source_type") or "general",
        }, ctx)


__all__ = ["MarketDataTool"]
