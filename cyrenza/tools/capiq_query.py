"""Capability 4 — ``capiq_query`` agent-facing tool.

Thin wrapper around :class:`cyrenza.connectors.finance.capiq.CapIQConnector`.
All cost-guardrail + credential-fallback logic lives in the shared
:class:`RuntimeConnectorTool` base so this file stays tiny.
"""

from __future__ import annotations

from cyrenza.connectors.finance.capiq import CapIQConnector
from cyrenza.tools._runtime_connector_tool import RuntimeConnectorTool


class CapIQQueryTool(RuntimeConnectorTool):
    connector = CapIQConnector()
    _name = "capiq_query"
    _description = (
        "Query S&P Capital IQ for company profiles, comparable-company "
        "multiples, financial statements, and ownership data. Prefer "
        "this over web_search for any finance question about a public "
        "or private company — CapIQ returns authoritative, structured "
        "data with stable [CAPIQ:company_id:as_of_date] citations. "
        "When this tenant has no CapIQ subscription the tool "
        "automatically falls back to SEC EDGAR filings for public "
        "companies; use web_search for privately-held names the free "
        "path can't cover."
    )
    _connector_id = "capiq"
    _input_description = (
        "Company name, ticker, or structured query. Examples: "
        "'Apple Inc', 'MSFT last 4 quarters revenue', "
        "'software SaaS comps 5x-10x EV/EBITDA'."
    )
