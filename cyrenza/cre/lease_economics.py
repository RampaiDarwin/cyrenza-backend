"""Deterministic current-effective economics from long-form lease summaries.

This parser is deliberately narrow.  It reads canonical evidence nodes rather
than raw files and only accepts explicit lease-summary grammar.  Ordinary legal
prose containing words such as ``Tenant``, ``Term`` or ``Base Rent`` must never
be mistaken for a current-effective commercial term.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

_DATE = (
    r"(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December)\s+\d{1,2},\s+\d{4}"
)
_TERM = re.compile(
    rf"^Term:\s*(?P<start>{_DATE})\s*"
    r"\([^)]*Commencement Date[^)]*\)\s*through\s*"
    rf"(?P<end>{_DATE})\s*\([^)]*Expiration Date[^)]*\)\s*$",
    re.IGNORECASE,
)
_INITIAL_RENT = re.compile(
    r"^Base Rent(?:\s*\([^)]*\))?:\s+.+?\(\s*"
    r"(?P<currency>\$|USD\s+)(?P<amount>\d[\d,]*(?:\.\d{1,2})?)\s*\)"
    r"\s+per\s+month\s*$",
    re.IGNORECASE,
)
_SCHEDULE_HEADER = re.compile(
    r"^Adjustments\s+to\s+Base\s+Rent:\s+Period\s+Monthly\s+Rent(?:/NNN)?\s*$",
    re.IGNORECASE,
)
_SCHEDULE_ROW = re.compile(
    rf"^(?P<start>{_DATE})\s*[\-\u2013\u2014]\s*(?P<end>{_DATE})\s+"
    r"(?P<currency>\$|USD\s+)(?P<amount>\d[\d,]*(?:\.\d{1,2})?)\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class LeaseSourceReference:
    node_id: str
    quoted_text: str


@dataclass(frozen=True)
class LeaseEvidenceObservation:
    canonical_key: str
    value: Any
    display_value: str | None
    data_type: str
    source: LeaseSourceReference
    extraction_method: str
    confidence: float = 0.99
    currency: str | None = None
    effective_date: date | None = None
    period: dict[str, Any] = field(default_factory=dict)
    additional_sources: tuple[LeaseSourceReference, ...] = ()
    validation_findings: tuple[dict[str, Any], ...] = ()


def extract_lease_economics(
    canonical,
) -> tuple[LeaseEvidenceObservation, ...]:
    """Return only source-exact, deterministic lease summary observations."""

    paragraphs = [
        node for node in canonical.nodes
        if node.get("kind") == "paragraph" and str(node.get("text") or "").strip()
    ]
    term = _first_match(paragraphs, _TERM)
    initial = _first_match(paragraphs, _INITIAL_RENT)
    observations: list[LeaseEvidenceObservation] = []

    commencement: date | None = None
    expiration: date | None = None
    if term is not None:
        term_node, term_match = term
        commencement = _date(term_match.group("start"))
        expiration = _date(term_match.group("end"))
        if commencement is not None and expiration is not None and commencement <= expiration:
            source = _source(term_node)
            observations.extend((
                LeaseEvidenceObservation(
                    canonical_key="lease.commencement_date",
                    value=commencement.isoformat(),
                    display_value=term_match.group("start"),
                    data_type="date",
                    source=source,
                    extraction_method="deterministic_lease_summary",
                    effective_date=commencement,
                ),
                LeaseEvidenceObservation(
                    canonical_key="lease.expiration_date",
                    value=expiration.isoformat(),
                    display_value=term_match.group("end"),
                    data_type="date",
                    source=source,
                    extraction_method="deterministic_lease_summary",
                    effective_date=commencement,
                ),
            ))

    header_index = next(
        (
            index for index, node in enumerate(paragraphs)
            if _SCHEDULE_HEADER.fullmatch(str(node.get("text") or "").strip())
        ),
        None,
    )
    if header_index is None:
        return tuple(observations)

    header = paragraphs[header_index]
    rows: list[tuple[dict[str, Any], re.Match[str], date, date, Decimal, str]] = []
    for node in paragraphs[header_index + 1:]:
        text = str(node.get("text") or "").strip()
        match = _SCHEDULE_ROW.fullmatch(text)
        if match is None:
            break
        start = _date(match.group("start"))
        end = _date(match.group("end"))
        amount = _amount(match.group("amount"))
        currency = _currency(match.group("currency"))
        if start is None or end is None or amount is None or start > end:
            return (*observations, _schedule_failure(header, "lease_schedule_row_invalid"))
        rows.append((node, match, start, end, amount, currency))

    if not rows:
        return (*observations, _schedule_failure(header, "lease_schedule_rows_missing"))
    currencies = {row[5] for row in rows}
    if len(currencies) != 1:
        return (*observations, _schedule_failure(header, "lease_schedule_currency_inconsistent"))
    for previous, current in zip(rows, rows[1:], strict=False):
        if current[2] != previous[3] + timedelta(days=1):
            return (*observations, _schedule_failure(header, "lease_schedule_period_gap_or_overlap"))

    if initial is not None and commencement is not None:
        initial_node, initial_match = initial
        initial_amount = _amount(initial_match.group("amount"))
        initial_currency = _currency(initial_match.group("currency"))
        first_start = rows[0][2]
        initial_end = first_start - timedelta(days=1)
        if (
            initial_amount is None
            or initial_currency not in currencies
            or commencement > initial_end
        ):
            return (*observations, _schedule_failure(header, "lease_initial_rent_period_invalid"))
        observations.append(LeaseEvidenceObservation(
            canonical_key="lease.base_rent",
            value=float(initial_amount),
            display_value=f"{initial_currency} {initial_amount:,.2f}",
            data_type="money",
            source=_source(initial_node),
            extraction_method="deterministic_lease_schedule",
            currency=initial_currency,
            effective_date=commencement,
            period={
                "start_date": commencement.isoformat(),
                "end_date": initial_end.isoformat(),
                "basis": "monthly",
                "end_date_derivation": "day_before_next_period",
                "next_period_start": first_start.isoformat(),
            },
            additional_sources=(
                _source(term[0]),
                _source(rows[0][0]),
            ) if term is not None else (_source(rows[0][0]),),
        ))

    for node, _match, start, end, amount, currency in rows:
        observations.append(LeaseEvidenceObservation(
            canonical_key="lease.base_rent",
            value=float(amount),
            display_value=f"{currency} {amount:,.2f}",
            data_type="money",
            source=_source(node),
            extraction_method="deterministic_lease_schedule",
            currency=currency,
            effective_date=start,
            period={
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "basis": "monthly",
            },
        ))
    return tuple(observations)


def validate_lease_observation(
    *,
    canonical_key: str,
    value: Any,
    quoted_text: str,
) -> tuple[Any | None, str | None]:
    """Re-derive one observation from its exact primary quotation."""

    text = str(quoted_text or "").strip()
    term = _TERM.fullmatch(text)
    if term is not None and canonical_key in {
        "lease.commencement_date",
        "lease.expiration_date",
    }:
        selected = term.group(
            "start" if canonical_key == "lease.commencement_date" else "end"
        )
        parsed = _date(selected)
        return (parsed.isoformat(), None) if parsed is not None else (None, None)
    if canonical_key != "lease.base_rent":
        return None, None
    initial = _INITIAL_RENT.fullmatch(text)
    row = _SCHEDULE_ROW.fullmatch(text)
    match = initial or row
    if match is None:
        return None, None
    amount = _amount(match.group("amount"))
    currency = _currency(match.group("currency"))
    return (float(amount), currency) if amount is not None else (None, currency)


def _schedule_failure(node: dict[str, Any], code: str) -> LeaseEvidenceObservation:
    return LeaseEvidenceObservation(
        canonical_key="lease.base_rent",
        value=None,
        display_value=None,
        data_type="money",
        source=_source(node),
        extraction_method="deterministic_lease_schedule",
        validation_findings=({
            "code": code,
            "severity": "blocking",
            "detail": (
                "The lease rent schedule could not be admitted as complete, "
                "ordered, non-overlapping monthly periods."
            ),
        },),
    )


def _first_match(nodes, pattern):
    for node in nodes:
        match = pattern.fullmatch(str(node.get("text") or "").strip())
        if match is not None:
            return node, match
    return None


def _source(node: dict[str, Any]) -> LeaseSourceReference:
    return LeaseSourceReference(
        node_id=str(node["id"]),
        quoted_text=str(node.get("text") or "").strip(),
    )


def _date(value: str) -> date | None:
    try:
        return datetime.strptime(value.strip(), "%B %d, %Y").date()
    except ValueError:
        return None


def _amount(value: str) -> Decimal | None:
    try:
        amount = Decimal(value.replace(",", ""))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount > 0 else None


def _currency(value: str) -> str:
    return "USD" if "$" in value or "USD" in value.upper() else ""


__all__ = [
    "LeaseEvidenceObservation",
    "LeaseSourceReference",
    "extract_lease_economics",
    "validate_lease_observation",
]
