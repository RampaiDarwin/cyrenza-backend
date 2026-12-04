"""Resolve a Tabular question against admitted, field-scoped CRE evidence.

This is a read of the existing evidence system, not a second fact store. A
document relationship alone cannot replace a term: the admitted field must
identify the same subject and explicitly supersede its predecessor. Unknown
meaning remains an interpretation exception, never a guessed fact.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, DecimalException
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.cre.evidence_contracts import SYSTEM_EVIDENCE_CONTRACT_VERSION, SYSTEM_EVIDENCE_CONTRACTS
from cyrenza.models import (
    DealDocumentRelationshipRow,
    ExtractedFieldRow,
    ExtractedFieldSourceRow,
    TabularColumnRow,
    TabularSubjectRow,
)

_ADMITTED = {"approved", "system_validated"}
_REPLACES = {"amends", "supersedes", "restates"}


def requests_option_ranking(instruction: str) -> bool:
    """A comparison alone does not entrust a preference or winning option."""
    for clause in re.split(r'[;\n]|[.!?](?:\s+|$)', instruction):
        for match in re.finditer(r'\b(?:recommend(?:ation)?s?|rank(?:ing)?|prefer(?:red|ence)?|cheapest|'
                                 r'lowest|highest|minimi[sz]e|maximi[sz]e)\b', clause, re.I):
            if not re.search(r"\b(?:no|not|never|without|don't)\b(?:\s+[\w'-]+){0,5}\s*$", clause[:match.start()], re.I):
                return True
    return False


def question_value_types(label: str) -> frozenset[str]:
    """Evidence-contract aliases constrain scalar type, never fact identity.

    Display period/unit qualifiers do not change a scalar's type. They remain
    intact in the actual question and cannot authorize a different period,
    currency, source, entity or value. Ambiguous/free-form labels stay unbound.
    """
    def normalized(value):
        return ' '.join(re.sub(r'[^\w\s]', ' ', value.casefold().replace('_', ' ')).split())

    base = re.split(r'\s+[—–]\s+', label, maxsplit=1)[0]
    base = re.sub(r'\s*\((?:[A-Z]{3}|R?SF|SQ\s*FT|SQFT|SQM|M2|as of [^)]*)\)\s*$', '', base, flags=re.I)
    name = re.sub(r'^(?:stated\s+)?(?:(?:monthly|annual)\s+)?', '', normalized(base))
    matches = [field for contract in SYSTEM_EVIDENCE_CONTRACTS.values() for field in contract.fields
               if name in {normalized(alias) for alias in field.aliases}]
    types = {field.data_type for field in matches}
    if len(types) != 1:
        return frozenset()
    kind = next(iter(types))
    return frozenset({'decimal': {'number', 'integer', 'area', 'rent_per_area', 'dscr', 'duration'},
        'percentage': {'percent', 'cap_rate', 'ltv', 'debt_yield'},
        'text': {'text', 'long_text', 'enum', 'currency'}, 'list': {'json'}}.get(kind, {kind}))


def format_tabular_value(value: Any, data_type: str, config: dict[str, Any] | None = None) -> str:
    """Presentation only: preserve the stored value and explicit units/currency.

    Percent cells use their canonical fractional value. A ratio is not a
    percentage, and neither currency nor a reporting period is inferred.
    """
    if value is None:
        return "Not established"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    config = config or {}
    kind = str(data_type or "text").lower()
    if kind == "date":
        try:
            return date.fromisoformat(str(value)).strftime("%d %b %Y")
        except ValueError:
            return str(value)
    if kind not in {"number", "integer", "decimal", "money", "currency", "percent", "percentage", "ratio", "dscr", "area", "rent_per_area", "duration", "cap_rate", "ltv", "debt_yield"}:
        return str(value)
    try:
        numeric = Decimal(str(value))
        if not numeric.is_finite():
            return "Not established"
        precision = config.get("decimal_places", config.get("maximum_fraction_digits", 2))
        precision = min(8, max(0, precision)) if isinstance(precision, int) and not isinstance(precision, bool) else 2
        if kind == "integer":
            precision = 0
        percent = kind in {"percent", "percentage", "cap_rate", "ltv", "debt_yield"} or config.get("unit") == "%"
        if percent:
            numeric *= 100
        currency = str(config.get("currency") or "").upper()
        currency = currency if len(currency) == 3 and currency.isalpha() else ""
        formatted = f"{numeric.quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP):,.{precision}f}"
        if not currency and not percent and kind not in {"ratio", "dscr"} and precision:
            formatted = formatted.rstrip("0").rstrip(".")
        if currency:
            return f"{currency} {formatted}"
        if percent:
            return f"{formatted}%"
        if kind in {"ratio", "dscr"}:
            return f"{formatted}x"
        unit = str(config.get("unit") or "").strip()
        return f"{formatted} {unit}" if unit else formatted
    except (DecimalException, ValueError, TypeError):
        return str(value)


def evidence_binding(column: TabularColumnRow) -> dict[str, Any] | None:
    """Explicit binding or an exact canonical key; never fuzzy field identity."""
    config = dict(column.format_config or {})
    raw = config.get("evidence_contract")
    if raw is not None and not isinstance(raw, dict):
        raise ValueError("evidence_contract must be an object")
    if raw is not None and column.mode != "extraction":
        raise ValueError("Evidence contracts bind extraction columns, not interpretations or calculations")
    binding = dict(raw or {})
    key = str(binding.get("canonical_key") or column.key)
    specs = [spec for contract in SYSTEM_EVIDENCE_CONTRACTS.values() if (spec := contract.field(key)) is not None]
    if not specs:
        if raw is not None:
            raise ValueError("The Tabular evidence key is not in a versioned CRE evidence contract")
        return None
    permitted = {"canonical_key", "scope_type", "scope_id", "unit", "currency", "as_of"}
    if set(binding) - permitted:
        raise ValueError("Unknown Tabular evidence contract fields")
    type_map = {
        "decimal": {"number", "area", "rent_per_area", "dscr", "duration"},
        "percentage": {"percent", "cap_rate", "ltv", "debt_yield"},
        "text": {"text", "long_text", "enum", "currency"},
        "list": {"json"},
    }
    types = {allowed for spec in specs for allowed in type_map.get(spec.data_type, {spec.data_type})}
    if column.data_type not in types:
        raise ValueError("Tabular data type disagrees with the CRE evidence contract")
    for name, value in binding.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"evidence_contract.{name} must be a nonempty string")
    if binding.get("scope_id") and not binding.get("scope_type"):
        raise ValueError("A field subject identifier requires its scope type")
    if binding.get("as_of"):
        date.fromisoformat(binding["as_of"])
    return {**binding, "canonical_key": key, "contract_version": SYSTEM_EVIDENCE_CONTRACT_VERSION}


def _signature(value: Any) -> str:
    def canonical(item: Any) -> Any:
        # PostgreSQL JSON and SQLite can round-trip 5500.0 as 5500. Numeric
        # representation is not a value revision; bool and text stay distinct.
        if isinstance(item, float) and math.isfinite(item) and item.is_integer():
            return int(item)
        if isinstance(item, dict):
            return {key: canonical(value) for key, value in item.items()}
        if isinstance(item, list):
            return [canonical(value) for value in item]
        return item

    return hashlib.sha256(
        json.dumps(canonical(value), default=str, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def result_fingerprint(value: Any, sources: list[dict[str, Any]]) -> str:
    """Stable across persisted cell evidence and executor payloads."""
    evidence = [
        {
            "document_id": source.get("deal_document_id"),
            "context_id": None if source.get("deal_document_id") else source.get("source_id"),
            "quote": source.get("quoted_text"),
            "hash": source.get("source_hash"),
            "locator": dict(source.get("source_locator") or {}),
        }
        for source in sources
    ]
    evidence.sort(key=lambda source: json.dumps(source, sort_keys=True, default=str))
    return _signature({"value": value, "sources": evidence})


def field_signature(field: ExtractedFieldRow) -> str:
    return _signature(
        {
            name: getattr(field, name)
            for name in (
                "id",
                "canonical_key",
                "scope_type",
                "scope_id",
                "value",
                "data_type",
                "unit",
                "currency",
                "review_status",
                "effective_date",
                "valid_to",
                "supersedes_field_id",
                "is_current",
            )
        }
    )


def _relationship_receipt(relationship: DealDocumentRelationshipRow) -> dict[str, Any]:
    return {
        name: str(getattr(relationship, name))
        for name in (
            "id",
            "from_document_id",
            "to_document_id",
            "relationship_type",
            "status",
            "effective_date",
            "confirmed_by_user_id",
            "confirmed_at",
        )
    }


def resolve_effective_field(
    fields: list[ExtractedFieldRow],
    source_documents: dict[str, set[str]],
    relationships: list[DealDocumentRelationshipRow],
    *,
    as_of: date,
) -> tuple[ExtractedFieldRow | None, list[dict[str, Any]]]:
    """Resolve one exact (key, subject), retaining field-level authority proof."""
    if not fields:
        return None, []
    if len({(field.canonical_key, field.scope_type, field.scope_id) for field in fields}) != 1:
        raise ValueError("The requested CRE field matches several subjects; resolve the subject first")
    by_id = {field.id: field for field in fields}
    eligible: dict[str, ExtractedFieldRow] = {}
    proofs: dict[str, list[dict[str, Any]]] = {}
    for field in fields:
        if field.effective_date and field.effective_date > as_of:
            continue
        if field.supersedes_field_id:
            predecessor = by_id.get(field.supersedes_field_id)
            if predecessor is None:
                raise ValueError("The effective-term chain is incomplete in the selected evidence")
            if field.effective_date is None:
                raise ValueError("A replacement field needs an explicit effective date")
            if predecessor.effective_date and field.effective_date < predecessor.effective_date:
                raise ValueError("Effective-term dates run backwards")
            prior_docs = source_documents.get(predecessor.id, set())
            new_docs = source_documents.get(field.id, set())
            matches = [
                relation
                for relation in relationships
                if (
                    relation.status == "confirmed"
                    and relation.confirmed_by_user_id
                    and relation.confirmed_at
                    and relation.relationship_type in _REPLACES
                    and relation.effective_date is not None
                    and relation.effective_date <= as_of
                    and relation.effective_date <= field.effective_date
                    and relation.from_document_id in new_docs
                    and relation.to_document_id in prior_docs
                )
            ]
            if not prior_docs or not new_docs or not matches:
                raise ValueError("The field replacement has no confirmed, effective document authority")
            proofs[field.id] = [_relationship_receipt(relation) for relation in matches]
        if field.valid_to is None or field.valid_to >= as_of:
            eligible[field.id] = field
    displaced: set[str] = set()
    for field in eligible.values():
        seen = {field.id}
        predecessor_id = field.supersedes_field_id
        while predecessor_id:
            if predecessor_id in seen:
                raise ValueError("Effective-term authority contains a cycle")
            seen.add(predecessor_id)
            if predecessor_id not in eligible:
                # An expired predecessor is still needed to establish lineage.
                predecessor = by_id.get(predecessor_id)
                if predecessor is None:
                    raise ValueError("The effective-term chain is incomplete")
            else:
                predecessor = eligible[predecessor_id]
            displaced.add(predecessor_id)
            predecessor_id = predecessor.supersedes_field_id
    current = [field for field in eligible.values() if field.id not in displaced]
    if not current:
        return None, []
    if len(current) != 1:
        raise ValueError("Competing effective terms require explicit field-level reconciliation")
    field = current[0]
    if field.review_status not in _ADMITTED:
        raise ValueError("The effective field has not passed evidence admission")
    receipt: list[dict[str, Any]] = []
    predecessor = field
    seen_ids: set[str] = set()
    while predecessor.id not in seen_ids:
        seen_ids.add(predecessor.id)
        if predecessor.review_status not in _ADMITTED:
            raise ValueError("The field authority chain includes revoked or unadmitted evidence")
        receipt.append(
            {
                "field_id": predecessor.id,
                "fingerprint": field_signature(predecessor),
                "relationships": proofs.get(predecessor.id, []),
            }
        )
        if not predecessor.supersedes_field_id:
            break
        predecessor = by_id[predecessor.supersedes_field_id]
    return field, receipt


async def bind_admitted_field_sources(
    session: AsyncSession,
    *,
    column: TabularColumnRow,
    row: TabularSubjectRow,
    sources: list[dict[str, Any]],
    relationships: list[DealDocumentRelationshipRow],
    as_of: date,
) -> list[dict[str, Any]]:
    """Project admitted terms onto current canonical source nodes, never model text."""
    binding = evidence_binding(column)
    if binding is None or column.mode != "extraction":
        return sources
    scope_type = binding.get("scope_type")
    scope_id = binding.get("scope_id")
    if not scope_type and row.subject_id and row.subject_type in {"lease", "property", "deal"}:
        scope_type, scope_id = row.subject_type, row.subject_id if row.subject_type != "deal" else None
    documents = {str(source["deal_document_id"]) for source in sources if source.get("deal_document_id")}
    raw_records = (
        await session.execute(
            select(ExtractedFieldRow, ExtractedFieldSourceRow)
            .join(ExtractedFieldSourceRow, ExtractedFieldSourceRow.extracted_field_id == ExtractedFieldRow.id)
            .where(
                ExtractedFieldRow.tenant_id == column.tenant_id,
                ExtractedFieldRow.deal_id == column.deal_id,
                ExtractedFieldRow.canonical_key == binding["canonical_key"],
                ExtractedFieldSourceRow.tenant_id == column.tenant_id,
                ExtractedFieldSourceRow.deal_id == column.deal_id,
                ExtractedFieldSourceRow.deal_document_id.in_(documents),
            )
        )
    ).all()
    records = [(field, evidence) for field, evidence in raw_records]
    if scope_type:
        records = [
            (field, evidence)
            for field, evidence in records
            if field.scope_type == scope_type and field.scope_id == scope_id
        ]
    subjects = {(field.scope_type, field.scope_id) for field, _ in records}
    if len(subjects) > 1:
        raise ValueError("The requested CRE field matches several subjects; resolve the subject first")
    if subjects:
        resolved_type, resolved_id = next(iter(subjects))
        # Resolve the entire authoritative field chain, not just whichever
        # files someone attached to a row. Omitting a later amendment must not
        # make an obsolete value current again.
        all_records = (
            await session.execute(
                select(ExtractedFieldRow, ExtractedFieldSourceRow)
                .join(ExtractedFieldSourceRow, ExtractedFieldSourceRow.extracted_field_id == ExtractedFieldRow.id)
                .where(
                    ExtractedFieldRow.tenant_id == column.tenant_id,
                    ExtractedFieldRow.deal_id == column.deal_id,
                    ExtractedFieldRow.canonical_key == binding["canonical_key"],
                    ExtractedFieldRow.scope_type == resolved_type,
                    ExtractedFieldRow.scope_id == resolved_id,
                    ExtractedFieldSourceRow.tenant_id == column.tenant_id,
                    ExtractedFieldSourceRow.deal_id == column.deal_id,
                )
            )
        ).all()
        records = [(field, evidence) for field, evidence in all_records]
    fields = {field.id: field for field, _ in records}
    field_documents: dict[str, set[str]] = {}
    for field, evidence in records:
        field_documents.setdefault(field.id, set()).add(evidence.deal_document_id)
    effective, chain = resolve_effective_field(list(fields.values()), field_documents, relationships, as_of=as_of)
    if effective is None:
        raise ValueError(
            "The requested field is not established for this subject and date; interpret its evidence first"
        )
    for relation in relationships:
        if (
            relation.relationship_type in {"supersedes", "restates"}
            and relation.status == "confirmed"
            and relation.confirmed_by_user_id
            and relation.confirmed_at
            and relation.effective_date is not None
            and relation.effective_date <= as_of
            and relation.to_document_id in field_documents.get(effective.id, set())
            and relation.from_document_id not in field_documents.get(effective.id, set())
        ):
            raise ValueError("The field's document was replaced in full; establish the term in its replacement")
    for dimension in ("unit", "currency"):
        expected = binding.get(dimension)
        if expected is not None and getattr(effective, dimension) != expected:
            raise ValueError(
                f"The admitted field does not match the requested {dimension}; no implicit conversion is permitted"
            )
    bound = []
    for field, evidence in records:
        if field.id != effective.id:
            continue
        quote = str(evidence.quoted_text or "").strip()
        for source in sources:
            if source.get("deal_document_id") != evidence.deal_document_id:
                continue
            if not evidence.source_hash or evidence.source_hash not in {
                source.get("source_hash"),
                (source.get("source_locator") or {}).get("node_hash"),
            }:
                continue
            locator = dict(evidence.source_locator or {})
            actual_locator = dict(source.get("source_locator") or {})
            if locator.get("node_id") and locator["node_id"] != actual_locator.get("node_id"):
                continue
            if evidence.page_number is not None and evidence.page_number != actual_locator.get("page"):
                continue
            if any(
                expected is not None and expected != actual_locator.get(key)
                for key, expected in (
                    ("sheet", evidence.sheet_name),
                    ("cell_range", evidence.cell_range),
                )
            ):
                continue
            if not quote or " ".join(quote.split()) not in " ".join(str(source.get("content") or "").split()):
                continue
            receipt = {
                **binding,
                "field_id": field.id,
                "scope_type": field.scope_type,
                "scope_id": field.scope_id,
                "unit": field.unit,
                "currency": field.currency,
                "as_of": as_of.isoformat(),
                "chain": chain,
            }
            bound.append(
                {
                    **source,
                    "semantic_field": {"value": field.value, "quoted_text": quote, "receipt": receipt},
                    "source_locator": {**actual_locator, "semantic_field": receipt},
                }
            )
    if not bound:
        raise ValueError("The effective CRE field has no exact, current source evidence")
    return bound
