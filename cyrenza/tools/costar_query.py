"""Capability 4 — ``costar_query`` agent-facing tool."""

from __future__ import annotations

from cyrenza.connectors.commercial_real_estate.costar import CoStarConnector
from cyrenza.tools._runtime_connector_tool import RuntimeConnectorTool


class CoStarQueryTool(RuntimeConnectorTool):
    connector = CoStarConnector()
    _name = "costar_query"
    _description = (
        "Query CoStar for commercial-real-estate property profiles, "
        "comparable sales, market stats, tenant credit, and lease "
        "comparables. Prefer this over web_search for any CRE "
        "underwriting or investment question — CoStar returns "
        "transaction-grade data with [COSTAR:property_id:as_of_date] "
        "citations. When the tenant has no CoStar subscription the "
        "tool returns an empty result; fall back to web_search "
        "manually with a CRE-specific query prefix ('commercial real "
        "estate comparable sales...')."
    )
    _connector_id = "costar"
    _input_description = (
        "Property, market, or deal query. Examples: '250k sqft Class "
        "B office Austin CBD recent sales', '180-unit multifamily "
        "Phoenix cap rates 2026 Q1', 'industrial Chicago vacancy rate'."
    )
