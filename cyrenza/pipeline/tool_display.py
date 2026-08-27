"""Short user-facing labels for Cyrenza's authoritative domain actions."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

_MAX_SUBJECT_LEN = 80


def _trim(value: Any, limit: int = _MAX_SUBJECT_LEN) -> str:
    text = str(value or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _humanise(name: str) -> str:
    return name.replace("_", " ").strip().capitalize() or "Working"


def _domain(noun: str, args: dict[str, Any]) -> str:
    action = _trim(args.get("action") or "working").replace("_", " ")
    subject = _trim(args.get("title") or args.get("query"), 60)
    return (
        f"{action.capitalize()} {noun}: {subject}"
        if subject else f"{action.capitalize()} {noun}"
    )


def _vault(args: dict[str, Any]) -> str:
    action = str(args.get("action") or "")
    if action == "search":
        query = _trim(args.get("query"))
        return f"Searching Vault for ‘{query}’" if query else "Searching Vault"
    if action == "read_file":
        return "Reading CRE evidence"
    if action == "list_folder":
        return "Opening Vault folder"
    if action in {"link", "classify"}:
        return f"{action.capitalize()}ing Deal evidence"
    return "Working with Deal evidence"


def _market(args: dict[str, Any]) -> str:
    query = _trim(args.get("query"))
    action = str(args.get("action") or "search")
    if action == "costar":
        return f"Searching CoStar for ‘{query}’" if query else "Searching CoStar"
    if action == "read_source":
        return "Reading market source"
    return f"Researching ‘{query}’" if query else "Researching the market"


_LABELS: dict[str, Callable[[dict[str, Any]], str]] = {
    "deal_intake": lambda a: _domain("Deal intake", a),
    "deal_state": lambda _a: "Reading active Deal state",
    "vault_evidence": _vault,
    "document_intelligence": lambda a: _domain("document evidence", a),
    "evidence_review": lambda a: _domain("evidence review", a),
    "tabular_review": lambda a: _domain("tabular review", a),
    "deal_analysis": lambda a: _domain("Deal Analysis", a),
    "deal_valuation": lambda a: _domain("valuation", a),
    "deal_decision": lambda a: _domain("Deal Decision", a),
    "professional_work": lambda a: _domain("professional work", a),
    "professional_production": lambda a: _domain("professional deliverable", a),
    "property_surveillance": lambda a: _domain("Property surveillance", a),
    "firm_intelligence": lambda a: _domain("Firm Intelligence", a),
    "market_data": _market,
    "request_user_action": lambda _a: "Waiting for required user action",
}


def make_tool_display_label(
    tool_name: str,
    args: dict[str, Any] | None,
) -> str:
    """Return a concise label and never expose tool arguments or identifiers."""
    values = args if isinstance(args, dict) else {}
    renderer = _LABELS.get(tool_name)
    if renderer is None:
        return _humanise(tool_name)
    try:
        return renderer(values) or _humanise(tool_name)
    # rationale: a presentation-only label must never fail an otherwise valid
    # Assistant action because one optional display value has an unexpected type.
    except Exception:
        return _humanise(tool_name)


__all__ = ["make_tool_display_label"]
