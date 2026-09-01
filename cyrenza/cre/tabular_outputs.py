"""Deterministic professional documents assembled from accepted Tabular work.

No synthesis step rewrites accepted numbers or invents a recommendation. Claim
records retain the exact schedule, cell revision, meaning, and supporting
evidence. Rendering uses the existing artifact/deliverable system.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any


def _text(value: Any) -> str:
    if value is None:
        return "Not established"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def _kind(column: dict[str, Any], sources: list[dict[str, Any]]) -> str:
    mode = column.get("mode")
    if mode == "manual" or any(source.get("source_type") == "professional_correction" for source in sources):
        return "professional_input"
    if mode == "deterministic_calculation":
        return "calculation"
    if mode in {"analysis", "classification", "conditional"}:
        return "interpretation"
    if any(source.get("source_type") in {"firm_intelligence", "precedent", "performance"} for source in sources):
        return "firm_record"
    if any(source.get("source_type") in {"web", "costar"} for source in sources):
        return "external_evidence"
    return "source_fact"


def build_tabular_document(
    contexts: list[dict[str, Any]], *, title: str, options: dict[str, Any],
) -> dict[str, Any]:
    """Return a renderable document and claim manifest, not a product/UI model."""
    if not contexts or any(not context.get("production_ready") for context in contexts):
        raise ValueError("Document production requires current accepted schedules")
    if set(options) - {"kind", "format", "selection", "ranking"}:
        raise ValueError("Unknown Tabular output options")
    kind = str(options.get("kind") or "comparison")
    if kind not in {"schedule", "comparison", "issue_register", "recommendation"}:
        raise ValueError("Unsupported Tabular document kind")
    output_format = str(options.get("format") or "docx")
    if output_format not in {"docx", "pdf"}:
        raise ValueError("Tabular document format must be docx or pdf")
    selection = dict(options.get("selection") or {})
    by_review = {context["tabular_id"]: context for context in contexts}
    if set(selection) - set(by_review):
        raise ValueError("Output selection references an unselected Review")
    claims: list[dict[str, Any]] = []
    sections: list[dict[str, Any]] = [{"title": "Scope", "content": (
        "This document reports the selected accepted schedules and their retained evidence. "
        "An accepted schedule is not a transaction approval. Professional inputs, interpretations, "
        "calculations and source facts remain distinct. Unestablished terms are not inferred."
    )}]
    evidence_lines: list[str] = []
    claim_by_position: dict[tuple[str, str, str], dict[str, Any]] = {}
    for context in contexts:
        pick = dict(selection.get(context["tabular_id"]) or {})
        if set(pick) - {"row_ids", "column_keys"}:
            raise ValueError("Selections may specify row_ids and column_keys only")
        columns = list(context["columns"])
        rows = list(context["rows"])
        for supplied, all_values in ((pick.get("row_ids"), {row["row_id"] for row in rows}),
                                     (pick.get("column_keys"), {column["key"] for column in columns})):
            if supplied is not None and (not isinstance(supplied, list) or not supplied or set(supplied) - all_values):
                raise ValueError("Output selection contains unknown or empty rows/columns")
        rows = [row for row in rows if row["row_id"] in pick.get("row_ids", [item["row_id"] for item in rows])]
        columns = [column for column in columns if column["key"] in pick.get("column_keys", [item["key"] for item in columns])]
        if not rows or not columns:
            raise ValueError("A selected schedule has no printable subjects or fields")
        summary = [str(context.get("purpose") or ""), f"Schedule version: {context['tabular_version']}."]
        if pick:
            summary.append("Selected extract; the full accepted schedule remains the governing workpaper.")
        sections.append({"title": context["title"], "content": " ".join(part for part in summary if part)})
        for row in rows:
            lines: list[str] = []
            for column in columns:
                key = column["key"]
                value = row["values"].get(key)
                sources = list(row.get("sources", {}).get(key) or [])
                claim_type = _kind(column, sources)
                # Do not upgrade a literal match or an analyst's interpretation
                # to a proven contract fact in the produced document.
                support = "admitted_field" if any(
                    (source.get("source_locator") or {}).get("semantic_field") for source in sources
                ) else "reviewed_schedule"
                identifier = hashlib.sha256(json.dumps([
                    context["tabular_id"], context["tabular_version"], row["row_id"], key, value,
                ], default=str, sort_keys=True).encode()).hexdigest()
                reference = f"E{len(claims) + 1}"
                claim = {
                    "claim_id": identifier, "reference": reference, "kind": claim_type,
                    "support": support, "tabular_id": context["tabular_id"], "tabular_version": context["tabular_version"],
                    "row_id": row["row_id"], "column_id": column["column_id"], "column_key": key,
                    "value": value, "data_type": column.get("data_type"),
                    "format": dict(column.get("format") or {}), "sources": sources,
                    "cell": dict(row.get("cells", {}).get(key) or {}),
                    "calculation": dict(column.get("calculation") or {}),
                    "dependency_column_ids": list(column.get("dependency_column_ids") or []),
                }
                claims.append(claim)
                claim_by_position[(context["tabular_id"], row["row_id"], key)] = claim
                dimensions = column.get("format") or {}
                dimension_label = " ".join(str(dimensions[key]) for key in ("currency", "unit") if dimensions.get(key))
                lines.append(f"{column['label']}: {_text(value)} {dimension_label} ({claim_type.replace('_', ' ')}; {reference}).")
                if not sources:
                    evidence_lines.append(f"{reference} — {row['label']}, {column['label']}: {claim_type.replace('_', ' ')}. "
                                          "No direct source quotation; inspect the retained method or professional input.")
                for source in sources:
                    locator = dict(source.get("source_locator") or {})
                    location = ", ".join(f"{key} {location_value}" for key, location_value in (
                        ("page", source.get("page_number", locator.get("page"))),
                        ("sheet", source.get("sheet_name") or locator.get("sheet")),
                        ("cell", source.get("cell_range") or locator.get("cell_range")),
                    ) if location_value is not None)
                    label = source.get("filename") or source.get("source_id") or source.get("deal_document_id") or "Retained evidence"
                    evidence_lines.append(f"{reference} — {label}{', ' + location if location else ''}: {_text(source.get('quoted_text'))}")
            sections.append({"title": row["label"], "content": "\n".join(lines)})
    if kind == "recommendation":
        ranking = dict(options.get("ranking") or {})
        if set(ranking) != {"tabular_id", "column_key"}:
            raise ValueError("A recommendation requires one explicit accepted ranking criterion")
        ranking_context = by_review.get(ranking["tabular_id"])
        if ranking_context is None:
            raise ValueError("Recommendation criterion is outside the selected work")
        key = ranking["column_key"]
        ranking_column = next((column for column in ranking_context["columns"] if column["key"] == key), None)
        direction = (ranking_column.get("format") or {}).get("ranking") if ranking_column else None
        if ranking_column is None or direction not in {"higher", "lower"}:
            raise ValueError("The criterion has no accepted ranking direction")
        included = [claim for position, claim in claim_by_position.items() if position[0] == ranking_context["tabular_id"] and position[2] == key]
        if not included or any(claim["value"] is None or isinstance(claim["value"], bool) for claim in included):
            raise ValueError("Every selected subject must have an established ranking value")
        dimensions = set()
        for claim in included:
            semantic = [source.get("source_locator", {}).get("semantic_field") for source in claim["sources"]]
            for receipt in [receipt for receipt in semantic if receipt] or [claim["format"]]:
                dimensions.add((receipt.get("unit"), receipt.get("currency")))
        if len(dimensions) > 1:
            raise ValueError("The recommendation criterion mixes units or currencies; normalize explicitly first")
        if ranking_column.get("data_type") == "money" and any(not currency for _, currency in dimensions):
            raise ValueError("Money rankings require an established currency")
        try:
            numbers = [Decimal(str(claim["value"])) for claim in included]
            if any(not number.is_finite() for number in numbers):
                raise ValueError("Nonfinite ranking value")
        except ArithmeticError as exc:
            raise ValueError("The recommendation criterion must be numeric") from exc
        best = (max if direction == "higher" else min)(numbers)
        winners = [claim for claim, number in zip(included, numbers, strict=True) if number == best]
        labels = {row["row_id"]: row["label"] for row in ranking_context["rows"]}
        names = ", ".join(f"{labels[claim['row_id']]} ({claim['reference']})" for claim in winners)
        sections.append({"title": "Criterion-based recommendation for review", "content": (
            f"On {ranking_column['label']} alone, with {direction} preferred, {names} "
            f"{'tie for the leading position' if len(winners) > 1 else 'has the leading position'} at {_text(best)}. "
            "This is a comparison of the selected subjects on this criterion, not an overall investment or credit "
            "recommendation. Other terms, risks, and required authority remain for the client's professional judgment."
        )})
    elif options.get("ranking"):
        raise ValueError("Ranking options require a recommendation output")
    if kind == "issue_register":
        issues = []
        for context in contexts:
            for evaluation in context.get("firm_standard_evaluations") or []:
                if evaluation.get("status") == "passed":
                    continue
                issue_claim = next((claim for claim in claims if claim["tabular_id"] == context["tabular_id"]
                              and claim["row_id"] == evaluation.get("row_id")
                              and claim["column_id"] == evaluation.get("column_id")), None)
                if issue_claim:
                    issues.append(f"{evaluation.get('message')} — {evaluation.get('status')}; "
                                  f"rule {evaluation.get('rule_id')}, {issue_claim['reference']}.")
        sections.append({"title": "Recorded schedule matters", "content": "\n".join(issues) or (
            "No non-passing Firm Standard checks are recorded in the selected accepted schedules. "
            "This does not assert that the Deal has no diligence issues or unexamined risks."
        )})
    sections.append({"title": "Evidence and method register", "content": "\n\n".join(evidence_lines)})
    content = "\n\n".join(f"## {section['title']}\n{section['content']}" for section in sections)
    return {
        "artifact": {"title": title, "format": output_format, "artifact_type": "analysis",
                     "domain": "commercial_real_estate", "audience": "internal_peer",
                     "sections": sections, "content": content},
        "manifest": {"version": "tabular-document-v1", "kind": kind, "claims": claims,
                     "selection": selection, "ranking": options.get("ranking"),
                     "content_sha256": hashlib.sha256(content.encode()).hexdigest(),
                     "human_decision": False},
    }
