"""Deterministic documents assembled from verified Tabular work.

No synthesis step rewrites accepted numbers or invents a recommendation. Claim
records retain the exact schedule, cell revision, meaning, and supporting
evidence. Rendering uses the existing artifact/deliverable system.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from cyrenza.cre.tabular_terms import format_tabular_value


def rendered_document_basis(manifest: dict) -> dict:
    """What this exact generated version contains, not new external facts."""
    text = manifest.get('rendered_text')
    if text is not None and (not isinstance(text, str) or len(text) > 128_000
            or hashlib.sha256(text.encode()).hexdigest() != manifest.get('content_sha256')):
        raise ValueError('The produced document text does not match its retained rendering receipt')
    return {'kind': manifest.get('kind'), 'content': text, 'contents_read': text is not None,
        'content_sha256': manifest.get('content_sha256'),
        'selected_field_coverage': manifest.get('selected_field_coverage') or [],
        'source_coverage': 'selected_verified_table_claims_not_exhaustive_source_documents',
        'free_form_findings_rendered': False}


def verified_field_coverage(table: dict) -> dict:
    """Count selected-field availability, not completeness of source documents."""
    rows = list(table.get('rows') or [])
    groups: dict[str, list[str]] = {key: [] for key in
        ('established_in_all', 'established_in_some', 'unestablished_in_all', 'unresolved')}
    for column in table.get('columns') or []:
        key = column['key']
        available = []
        for row in rows:
            cell = (row.get('cells') or {}).get(key) or {}
            value = (row.get('values') or {}).get(key)
            current = (cell.get('execution_status') == 'completed' and not cell.get('is_stale')
                       and not cell.get('flag') and cell.get('review_status') != 'rejected')
            supported = (value is None or column.get('mode') != 'extraction'
                         or bool((row.get('sources') or {}).get(key)))
            available.append(value is not None if current and supported else None)
        if not rows or None in available:
            group = 'unresolved'
        elif all(available):
            group = 'established_in_all'
        elif any(available):
            group = 'established_in_some'
        else:
            group = 'unestablished_in_all'
        groups[group].append(column.get('label') or key)
    return {'subject_count': len(rows), 'field_count': sum(map(len, groups.values())),
        **{key: {'count': len(fields), 'fields': fields} for key, fields in groups.items()}}


def completed_numeric_cells(table: dict) -> dict[str, list[tuple[str, Decimal]]]:
    """Current recorded values only; no model arithmetic or stale previews."""
    numbers: dict[str, list[tuple[str, Decimal]]] = {}
    for row in table.get("rows", []):
        for key, cell in row.get("cells", {}).items():
            if (cell.get("execution_status") != "completed" or cell.get("is_stale")
                    or cell.get("flag") or cell.get("review_status") == "rejected"):
                continue
            value = row.get("values", {}).get(key)
            if value is None or isinstance(value, bool):
                continue
            try:
                decimal = Decimal(str(value))
            except (InvalidOperation, ValueError):
                continue
            if decimal.is_finite():
                numbers.setdefault(key, []).append((row.get("label", ""), decimal))
    return numbers


def verified_column_sums(table: dict) -> list[dict]:
    """Exact bounded arithmetic, not permission to consolidate commercial items.

    Only a complete set of current, supported money cells in one currency is
    eligible. The receipt names its inputs: adding proposals, overlapping periods
    or subtotal rows does not establish an economic portfolio/NOI total.
    """
    rows = list(table.get("rows") or [])
    if (not 2 <= len(rows) <= 50 or table.get("omitted_rows") or table.get("exceptions")
            or table.get("total_rows", len(rows)) != len(rows)):
        return []
    sums = []
    for column in table.get("columns") or []:
        config, key = column.get("format") or {}, column.get("key")
        currency = config.get("currency")
        if column.get("data_type") != "money" or not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
            continue
        inputs, identifiers = [], set()
        for row in rows:
            cell, value = (row.get("cells") or {}).get(key) or {}, (row.get("values") or {}).get(key)
            identifier = row.get("row_id")
            if (not identifier or identifier in identifiers or row.get("flag") or row.get("review_status") == "rejected"
                    or cell.get("execution_status") != "completed" or cell.get("error")
                    or cell.get("is_stale") or cell.get("flag") or cell.get("review_status") == "rejected"
                    or value is None or isinstance(value, bool)
                    or (column.get("mode") == "extraction" and not ((row.get("sources") or {}).get(key)
                        or cell.get("provenance_sources")))):
                break
            try:
                number = Decimal(str(value))
            except (InvalidOperation, ValueError):
                break
            if not number.is_finite():
                break
            identifiers.add(identifier)
            inputs.append({"row_id": identifier, "subject": row.get("label"), "cell_id": cell.get("cell_id", cell.get("id")),
                "revision": cell.get("revision_number"), "value": str(number)})
        if len(inputs) == len(rows):
            sums.append({"column_key": key, "column": column.get("label"), "operation": "sum",
                "value": str(sum((Decimal(item["value"]) for item in inputs), Decimal(0))),
                "currency": currency, "unit": config.get("unit"), "inputs": inputs,
                "meaning": "arithmetic_sum_of_listed_cells_not_verified_economic_consolidation"})
    return sums[:20]


def verified_relative_changes(table: dict) -> list[dict]:
    """Relative movements from an existing subtraction and its exact inputs.

    This is read-only arithmetic on the same row, not a new sensitivity,
    materiality test, economic cause or independently invented question.
    """
    columns = {column.get('column_id'): column for column in table.get('columns') or []}
    results = []
    for column in columns.values():
        calculation = column.get('calculation') or {}
        operands = calculation.get('operands') or []
        if column.get('mode') != 'deterministic_calculation' or calculation.get('operation') != 'subtract' or len(operands) != 2:
            continue
        inputs = [columns.get(operand.get('column_id')) for operand in operands]
        if not all(inputs):
            continue
        involved = [item for item in inputs if item is not None] + [column]
        currency = (column.get('format') or {}).get('currency')
        if (not isinstance(currency, str) or not re.fullmatch(r'[A-Z]{3}', currency)
                or any(item.get('data_type') != 'money' or (item.get('format') or {}).get('currency') != currency
                       for item in involved)):
            continue
        for row in table.get('rows') or []:
            if row.get('flag') or row.get('review_status') == 'rejected':
                continue
            completed = _completed_row_money(row, involved)
            if completed is None:
                continue
            after, before, difference = completed
            if before == 0 or after - before != difference:
                continue
            percent = difference / before * 100
            results.append({'row_id': row.get('row_id'), 'subject': row.get('label'),
                'column_key': column.get('key'), 'operation': 'relative_change', 'currency': currency,
                'after': str(after), 'before': str(before), 'difference': str(difference),
                'percent': str(percent), 'rounded_percent': [str(percent.quantize(Decimal(place), rounding=ROUND_HALF_UP))
                    for place in ('1', '0.1', '0.01')],
                'input_cell_ids': [(row.get('cells', {}).get(item['key']) or {}).get('cell_id') for item in involved],
                'meaning': 'arithmetic_relative_movement_not_cause_materiality_or_forecast'})
    return results[:50]


def _completed_row_money(row: dict, columns: list) -> list[Decimal] | None:
    values = []
    for column in columns:
        key = column['key']
        cell, value = (row.get('cells') or {}).get(key) or {}, (row.get('values') or {}).get(key)
        if (cell.get('execution_status') != 'completed' or cell.get('is_stale') or cell.get('flag')
                or cell.get('error') or cell.get('review_status') == 'rejected' or value is None or isinstance(value, bool)
                or (column.get('mode') == 'extraction' and not ((row.get('sources') or {}).get(key)
                    or cell.get('provenance_sources')))):
            return None
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            return None
        if not number.is_finite():
            return None
        values.append(number)
    return values


def verified_numeric_comparisons(table: dict) -> list[dict]:
    """Two subjects at the same question/basis, not another per-row formula.

    The Assistant and prose check share this deterministic comparison. It is
    not a new table column, ranking criterion or professional approval.
    """
    if len(table.get("rows", [])) != 2:
        return []
    complete = completed_numeric_cells(table)
    comparisons = []
    for column in table.get("columns", []):
        if column.get('data_type') == 'date':
            date_values = []
            for row in table['rows']:
                cell = row.get('cells', {}).get(column.get('key'), {})
                value = row.get('values', {}).get(column.get('key'))
                if (cell.get('execution_status') != 'completed' or cell.get('is_stale')
                        or cell.get('flag') or cell.get('review_status') == 'rejected'
                        or not isinstance(value, str)):
                    break
                try:
                    parsed = date.fromisoformat(value)
                except ValueError:
                    break
                if parsed.isoformat() != value:
                    break
                date_values.append((row.get('label', ''), parsed))
            if len(date_values) == 2:
                comparisons.append({'column': column.get('label'), 'column_key': column.get('key'),
                    'subjects': [label for label, _ in date_values],
                    'values': [value.isoformat() for _, value in date_values],
                    'difference': str(abs((date_values[0][1] - date_values[1][1]).days)), 'unit': 'calendar days',
                    'method': 'calendar_day_difference'})
            continue
        if column.get("data_type") not in {
            "integer", "number", "money", "percent", "area", "rent_per_area",
            "cap_rate", "ltv", "dscr", "debt_yield", "duration",
        }:
            continue  # a numeric-looking loan reference is not a comparable quantity
        values = complete.get(column.get("key"), [])
        if len(values) != 2:
            continue
        difference = abs(values[0][1] - values[1][1])
        result = {"column": column.get("label"), "column_key": column.get("key"),
            "subjects": [label for label, _ in values], "values": [str(value) for _, value in values],
            "difference": str(difference), "currency": (column.get("format") or {}).get("currency"),
            "unit": (column.get("format") or {}).get("unit"),
            "lower_subject": min(values, key=lambda item: item[1])[0] if difference else None,
            "higher_subject": max(values, key=lambda item: item[1])[0] if difference else None}
        if column.get("data_type") in {"percent", "cap_rate", "ltv", "debt_yield"}:
            result["percentage_points"] = str(difference * 100)
            result["basis_points"] = str(difference * 10000)
        comparisons.append(result)
    return comparisons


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
    working_draft: bool = False,
) -> dict[str, Any]:
    """Return a renderable document and claim manifest, not a product/UI model."""
    if not contexts or any(
        not context.get("production_ready") and not (working_draft and context.get("exceptions") == [])
        for context in contexts
    ):
        raise ValueError("A working draft requires current, exception-free table results" if working_draft
                         else "Document production requires current accepted schedules")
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
        "This comparison reports selected source-backed values, calculations and unestablished terms. "
        "It is not an exhaustive transcription of the source documents. "
        "Unestablished terms are not inferred."
    )}]
    evidence_lines: list[str] = []
    standard_checks: list[dict[str, Any]] = []
    field_coverage: list[dict[str, Any]] = []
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
        field_coverage.append({'tabular_id': context['tabular_id'], 'tabular_version': context['tabular_version'],
                               **verified_field_coverage({'columns': columns, 'rows': rows})})
        if len(contexts) > 1 or pick:
            sections.append({'title': context['title'], 'content':
                'Selected extract; other subjects and fields are outside this document.' if pick else ''})
        row_ids = {row["row_id"] for row in rows}
        column_ids = {column["column_id"] for column in columns}
        standard_checks.extend({"tabular_id": context["tabular_id"], **evaluation}
            for evaluation in context.get("firm_standard_evaluations") or []
            if evaluation.get("row_id") in row_ids and evaluation.get("column_id") in column_ids)
        for row in rows:
            lines: list[str] = []
            for column in columns:
                key = column["key"]
                value = row["values"].get(key)
                sources = list(row.get("sources", {}).get(key) or [])
                claim_type = 'unestablished' if value is None else _kind(column, sources)
                # Do not upgrade a literal match or an analyst's interpretation
                # to a proven contract fact in the produced document.
                support = "admitted_field" if any(
                    (source.get("source_locator") or {}).get("semantic_field") for source in sources
                ) else "reviewed_schedule" if context.get("production_ready") else "unreviewed_schedule"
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
                dimensions = dict(column.get("format") or {})
                display = (row.get("cells", {}).get(key) or {}).get("display_value")
                formatted = format_tabular_value(value, str(column.get("data_type") or "text"), dimensions)
                if column.get("data_type") == "duration" and isinstance(display, str) and not display.strip().replace(".", "").isdigit():
                    formatted = display
                lines.append(f"{column['label']}: {formatted} ({claim_type.replace('_', ' ')}; {reference}).")
                if claim_type == "calculation" and claim["cell"].get("basis"):
                    evidence_lines.append(f"{reference} - Method and inputs: " + "; ".join(
                        _text(claim["cell"]["basis"]).splitlines()))
                if value is None:
                    evidence_lines.append(f"{reference} - {row['label']}, {column['label']}: "
                                          "Not established in this selected source; no fact is asserted.")
                elif not sources:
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
        if kind == 'comparison':
            differences = []
            for comparison in verified_numeric_comparisons({'columns': columns, 'rows': rows}):
                key = comparison['column_key']
                column = next(column for column in columns if column['key'] == key)
                inputs = [claim_by_position[(context['tabular_id'], row['row_id'], key)] for row in rows]
                # A complete number without retained inputs is not a sourced comparison.
                if any(not claim['sources'] and claim['kind'] not in {'calculation', 'professional_input'}
                       for claim in inputs):
                    continue
                reference = f'E{len(claims) + 1}'
                method = comparison.get('method') or 'absolute_difference'
                dimensions = {'unit': 'calendar days'} if method == 'calendar_day_difference' else dict(column.get('format') or {})
                difference = format_tabular_value(Decimal(comparison['difference']),
                    'integer' if method == 'calendar_day_difference' else column.get('data_type', 'number'), dimensions)
                if 'percentage_points' in comparison:
                    difference = format_tabular_value(Decimal(comparison['percentage_points']), 'number', {}) + ' percentage points'
                terms = '; '.join(f"{row['label']}: {format_tabular_value(claim['value'], column.get('data_type', 'text'), column.get('format'))} ({claim['reference']})"
                                  for row, claim in zip(rows, inputs, strict=True))
                differences.append(f"{column['label']} - {terms}. Absolute difference: {difference} ({reference}).")
                claims.append({'claim_id': hashlib.sha256(json.dumps([method, *[claim['claim_id'] for claim in inputs]]).encode()).hexdigest(),
                    'reference': reference, 'kind': 'calculation', 'support': 'deterministic_comparison',
                    'tabular_id': context['tabular_id'], 'tabular_version': context['tabular_version'],
                    'column_key': key, 'column_id': column['column_id'], 'value': comparison['difference'],
                    'display_value': difference,
                    'data_type': 'integer' if method == 'calendar_day_difference' else column.get('data_type'),
                    'format': dimensions, 'input_claim_ids': [claim['claim_id'] for claim in inputs],
                    'sources': [source for claim in inputs for source in claim['sources']],
                    'calculation': {'operation': method}, 'cell': {}})
                evidence_lines.append(f"{reference} - Method: {method.replace('_', ' ')} of "
                    f"{', '.join(claim['reference'] for claim in inputs)}; same question and selected source basis.")
            if differences:
                sections.append({'title': 'Verified differences', 'content': '\n'.join(differences) +
                    '\nThese differences describe the selected evidence; their cause is not established by a numeric match.'})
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
        ranking_dimensions = set()
        for claim in included:
            semantic = [source.get("source_locator", {}).get("semantic_field") for source in claim["sources"]]
            for receipt in [receipt for receipt in semantic if receipt] or [claim["format"]]:
                ranking_dimensions.add((receipt.get("unit"), receipt.get("currency")))
        if len(ranking_dimensions) > 1:
            raise ValueError("The recommendation criterion mixes units or currencies; normalize explicitly first")
        if ranking_column.get("data_type") == "money" and any(not currency for _, currency in ranking_dimensions):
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
            f"{'tie for the leading position' if len(winners) > 1 else 'has the leading position'} at {format_tabular_value(best, str(ranking_column.get('data_type') or 'number'), ranking_column.get('format'))}. "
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
            "No non-passing Firm Standard checks are recorded in the selected current tables. "
            "This does not assert that the Deal has no diligence issues or unexamined risks."
        )})
    if standard_checks:
        sections.append({"title": "Firm Standards applied", "content": "\n".join(
            f"{item.get('row_label') or 'Selected subject'} — {item.get('title') or 'Firm Standard'}"
            + (f" (version {item['policy_version']})" if item.get("policy_version") is not None else "")
            + f": {str(item.get('status') or 'not_evaluated').replace('_', ' ')}. {item.get('message') or ''}"
            for item in standard_checks
        )})
    sections.append({"title": "Evidence and method register", "content": "\n\n".join(evidence_lines)})
    content = "\n\n".join(f"## {section['title']}\n{section['content']}" for section in sections)
    return {
        "artifact": {"title": title, "format": output_format, "artifact_type": "analysis",
                     "domain": "commercial_real_estate", "audience": "internal_peer",
                     "sections": sections, "content": content},
        "manifest": {"version": "tabular-document-v1", "kind": kind, "claims": claims,
                     "selected_field_coverage": field_coverage,
                     "firm_standard_evaluations": standard_checks,
                     "working_draft": working_draft,
                     "selection": selection, "ranking": options.get("ranking"),
                     "content_sha256": hashlib.sha256(content.encode()).hexdigest(),
                     "rendered_text": content if len(content) <= 128_000 else None,
                     "human_decision": False},
    }
