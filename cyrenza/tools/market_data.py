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
                "action": {"type": "string", "enum": ["costar", "search", "read_source"]},
                "query": {"type": "string"},
                "url": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
                "source_type": {"type": "string", "enum": ["general", "regulatory"]},
                "max_chars": {"type": "integer", "minimum": 1000, "maximum": 100000},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        return ToolAuthorizationRequirement("viewer", "read")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        if action == "costar":
            return await CoStarQueryTool().safe_execute({
                "query": args.get("query"), "limit": min(int(args.get("limit") or 10), 25),
            }, ctx)
        if action == "search":
            return await WebSearchTool().safe_execute({
                "query": args.get("query"),
                "num_results": min(int(args.get("limit") or 10), 20),
                "search_backend": args.get("source_type") or "general",
            }, ctx)
        if action == "read_source":
            if not args.get("url"):
                return ToolResult.error("url is required.", code=ErrorCode.VALIDATION)
            return await WebFetchTool().safe_execute({
                "url": args["url"], "max_chars": int(args.get("max_chars") or 10_000),
            }, ctx)
        return ToolResult.error("Unsupported market-data action.", code=ErrorCode.VALIDATION)


__all__ = ["MarketDataTool"]
