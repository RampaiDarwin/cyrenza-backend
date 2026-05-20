"""Capability 4 — ``westlaw_query`` agent-facing tool."""

from __future__ import annotations

from cyrenza.connectors.legal.westlaw import WestlawConnector
from cyrenza.tools._runtime_connector_tool import RuntimeConnectorTool


class WestlawQueryTool(RuntimeConnectorTool):
    connector = WestlawConnector()
    _name = "westlaw_query"
    _description = (
        "Query Westlaw Edge for case law, statutes, regulations, and "
        "KeyCite status. Prefer this over web_search for any legal "
        "research — Westlaw returns authoritative primary sources "
        "with a KeyCite flag (good / yellow / red / treated) that tells "
        "you whether a case is still good law. Citations use the "
        "[WESTLAW:citation:keycite_status] marker format. When the "
        "tenant has no Westlaw subscription the tool falls back to "
        "CourtListener's free opinion corpus — citable but without "
        "KeyCite (qualifier becomes 'none'), so flag that limitation "
        "in the output."
    )
    _connector_id = "westlaw"
    _input_description = (
        "Legal research query. Examples: 'Delaware non-compete "
        "reasonableness test', 'Smith v. Jones 123 F.3d 456', "
        "'GDPR Article 28 processor requirements case law'."
    )
