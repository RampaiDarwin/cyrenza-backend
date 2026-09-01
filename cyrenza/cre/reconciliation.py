"""Cross-document reconciliation for normalized CRE deal records."""
from __future__ import annotations

import hashlib
import re
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

from sqlalchemy import select

from cyrenza.models import (
    DealDocumentRow,
    DealVarianceRow,
    LeaseRecordRow,
    RentRollEntryRow,
)


async def reconcile_deal_leases(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    currency: str,
) -> int:
    """Reconcile every extracted lease source after a rent-roll change."""
    documents = list((await session.scalars(
        select(DealDocumentRow).where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id == deal_id,
            DealDocumentRow.document_kind.in_({"lease", "lease_amendment"}),
            DealDocumentRow.extraction_status == "extracted",
        )
    )).all())
    variance_count = 0
    for document in documents:
        variance_count += len(await reconcile_lease_to_rent_roll(
            session, document=document, currency=currency,
        ))
    return variance_count


async def reconcile_lease_to_rent_roll(
    session,
    *,
    document: DealDocumentRow,
    currency: str,
) -> list[DealVarianceRow]:
    """Replace lease-versus-rent-roll variances for one lease source."""
    lease_rows = list((await session.scalars(
        select(LeaseRecordRow).where(
            LeaseRecordRow.tenant_id == document.tenant_id,
            LeaseRecordRow.deal_id == document.deal_id,
            LeaseRecordRow.deal_document_id == document.id,
            LeaseRecordRow.is_current.is_(True),
        )
    )).all())
    rent_document = await session.scalar(
        select(DealDocumentRow)
        .where(
            DealDocumentRow.tenant_id == document.tenant_id,
            DealDocumentRow.deal_id == document.deal_id,
            DealDocumentRow.document_kind == "rent_roll",
            DealDocumentRow.extraction_status == "extracted",
        )
        .order_by(DealDocumentRow.is_primary.desc(), DealDocumentRow.created_at.desc())
        .limit(1)
    )
    if rent_document is None:
        return []
    rent_rows = list((await session.scalars(
        select(RentRollEntryRow).where(
            RentRollEntryRow.tenant_id == document.tenant_id,
            RentRollEntryRow.deal_id == document.deal_id,
            RentRollEntryRow.deal_document_id == rent_document.id,
            RentRollEntryRow.occupancy_status.in_({
                "occupied", "signed_not_commenced", "holdover",
            }),
        )
    )).all())

    matched_rent_ids: set[str] = set()
    variances: list[DealVarianceRow] = []

    for lease in lease_rows:
        rent = _match_rent_row(lease, rent_rows, matched_rent_ids)
        if rent is None:
            variances.append(_missing_rent_roll(document, lease, currency))
            continue
        matched_rent_ids.add(rent.id)
        variances.extend(_compare_records(document, lease, rent, currency))

    for rent in rent_rows:
        if rent.id not in matched_rent_ids:
            variances.append(_missing_lease(document, rent, currency))
    variances = await refresh_open_variances(
        session,
        tenant_id=document.tenant_id,
        deal_id=document.deal_id,
        source_document_id=document.id,
        categories={"lease_vs_rent_roll"},
        generated=variances,
    )
    await session.flush()
    return variances


def _compare_records(document, lease, rent, currency) -> list[DealVarianceRow]:
    variances = []
    if _tenant_identity(lease.tenant_name) != _tenant_identity(rent.tenant_name):
        variances.append(_variance(
            document, lease, rent, "tenant_name",
            lease.tenant_name, rent.tenant_name,
            materiality="material", currency=currency,
        ))
    if lease.rentable_area is not None and rent.rentable_area is not None:
        difference = Decimal(rent.rentable_area) - Decimal(lease.rentable_area)
        pct = _percent(difference, Decimal(lease.rentable_area))
        if abs(difference) > Decimal("1") and pct > Decimal("0.5"):
            area_impact = _area_rent_impact(rent, difference)
            variances.append(_variance(
                document, lease, rent, "rentable_area",
                lease.rentable_area, rent.rentable_area,
                difference=difference, difference_percent=pct,
                financial_impact=area_impact,
                materiality="material" if pct >= Decimal("2") else "review",
                currency=currency if area_impact is not None else None,
            ))
    if lease.expiration_date and rent.lease_expiration_date:
        days = (rent.lease_expiration_date - lease.expiration_date).days
        if days:
            term_impact = _term_rent_impact(lease, rent, days)
            variances.append(_variance(
                document, lease, rent, "expiration_date",
                lease.expiration_date, rent.lease_expiration_date,
                difference=Decimal(days),
                financial_impact=term_impact,
                materiality="material" if abs(days) >= 30 else "review",
                currency=currency if term_impact is not None else None,
            ))
    lease_rent = _current_monthly_rent(lease.base_rent_schedule, document.as_of_date)
    rent_roll_rent = (
        Decimal(rent.base_rent_monthly) if rent.base_rent_monthly is not None else None
    )
    if lease_rent is not None and rent_roll_rent is not None:
        difference = rent_roll_rent - lease_rent
        pct = _percent(difference, lease_rent)
        if abs(difference) > Decimal("0.01"):
            variances.append(_variance(
                document, lease, rent, "base_rent_monthly",
                lease_rent, rent_roll_rent,
                difference=difference, difference_percent=pct,
                financial_impact=abs(difference) * Decimal("12"),
                materiality="material" if pct >= Decimal("5") else "review",
                currency=currency,
            ))
    if (
        lease.recovery_structure
        and rent.recovery_structure
        and lease.recovery_structure != rent.recovery_structure
    ):
        variances.append(_variance(
            document, lease, rent, "recovery_structure",
            lease.recovery_structure, rent.recovery_structure,
            materiality="review", currency=currency,
        ))
    return variances


def _variance(
    document,
    lease,
    rent,
    field,
    lease_value,
    rent_value,
    *,
    difference=None,
    difference_percent=None,
    financial_impact=None,
    materiality,
    currency,
):
    identity = _record_identity(lease.suite, lease.tenant_name)
    return DealVarianceRow(
        tenant_id=document.tenant_id,
        deal_id=document.deal_id,
        source_document_id=document.id,
        category="lease_vs_rent_roll",
        canonical_key=f"{identity}:{field}",
        left_label=f"Lease abstract: {field}",
        right_label=f"Rent roll: {field}",
        left_value={"value": _json_value(lease_value), "lease_record_id": lease.id},
        right_value={"value": _json_value(rent_value), "rent_roll_entry_id": rent.id},
        difference_amount=difference,
        difference_percent=difference_percent,
        financial_impact=financial_impact,
        currency=currency,
        materiality=materiality,
        status="open",
    )


def _missing_rent_roll(document, lease, currency):
    monthly_rent = _current_monthly_rent(lease.base_rent_schedule, document.as_of_date)
    return DealVarianceRow(
        tenant_id=document.tenant_id,
        deal_id=document.deal_id,
        source_document_id=document.id,
        category="lease_vs_rent_roll",
        canonical_key=(
            f"{_record_identity(lease.suite, lease.tenant_name)}:missing_rent_roll"
        ),
        left_label="Lease abstract record",
        right_label="Rent roll record",
        left_value={
            "lease_record_id": lease.id,
            "tenant_name": lease.tenant_name,
            "suite": lease.suite,
        },
        right_value={"missing": True},
        financial_impact=abs(monthly_rent) * Decimal("12") if monthly_rent else None,
        currency=currency,
        materiality="material",
        status="open",
    )


def _missing_lease(document, rent, currency):
    return DealVarianceRow(
        tenant_id=document.tenant_id,
        deal_id=document.deal_id,
        source_document_id=document.id,
        category="lease_vs_rent_roll",
        canonical_key=(
            f"{_record_identity(rent.suite, rent.tenant_name)}:missing_lease"
        ),
        left_label="Lease abstract record",
        right_label="Rent roll record",
        left_value={"missing": True},
        right_value={
            "rent_roll_entry_id": rent.id,
            "tenant_name": rent.tenant_name,
            "suite": rent.suite,
        },
        financial_impact=(
            abs(Decimal(rent.base_rent_annual))
            if rent.base_rent_annual is not None else None
        ),
        currency=currency,
        materiality="material",
        status="open",
    )


def _current_monthly_rent(schedule: list, as_of_date: date | None) -> Decimal | None:
    candidate = None
    for item in schedule or []:
        amount = item.get("monthly_amount")
        if amount in {None, ""}:
            continue
        if as_of_date and item.get("start_date"):
            start = _iso_date(item.get("start_date"))
            end = _iso_date(item.get("end_date"))
            if start and start <= as_of_date and (end is None or as_of_date <= end):
                return Decimal(str(amount))
        candidate = Decimal(str(amount))
    return candidate


async def refresh_open_variances(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    source_document_id: str,
    categories: set[str],
    generated: list[DealVarianceRow],
) -> list[DealVarianceRow]:
    """Refresh computed variances without changing stable open issue links."""
    existing = list((await session.scalars(
        select(DealVarianceRow).where(
            DealVarianceRow.tenant_id == tenant_id,
            DealVarianceRow.deal_id == deal_id,
            DealVarianceRow.source_document_id == source_document_id,
            DealVarianceRow.category.in_(categories),
            DealVarianceRow.status == "open",
        )
    )).all())
    terminal_keys = set((await session.execute(
        select(DealVarianceRow.category, DealVarianceRow.canonical_key).where(
            DealVarianceRow.tenant_id == tenant_id,
            DealVarianceRow.deal_id == deal_id,
            DealVarianceRow.source_document_id == source_document_id,
            DealVarianceRow.category.in_(categories),
            DealVarianceRow.status.in_({"resolved", "dismissed"}),
        )
    )).all())
    generated = [
        row for row in generated
        if (row.category, row.canonical_key) not in terminal_keys
    ]
    return await _preserve_open_variances(
        session, existing=existing, generated=generated,
    )


async def _preserve_open_variances(session, *, existing, generated):
    existing_by_key: dict[tuple[str, str], DealVarianceRow] = {}
    duplicate_existing: list[DealVarianceRow] = []
    for row in existing:
        key = (row.category, row.canonical_key or "")
        if key in existing_by_key:
            duplicate_existing.append(row)
        else:
            existing_by_key[key] = row

    result: list[DealVarianceRow] = []
    fields = (
        "source_document_id", "category", "canonical_key", "left_field_id",
        "right_field_id", "left_label", "right_label", "left_value",
        "right_value", "difference_amount", "difference_percent",
        "financial_impact", "currency", "materiality",
    )
    for candidate in generated:
        key = (candidate.category, candidate.canonical_key or "")
        current = existing_by_key.pop(key, None)
        if current is None:
            session.add(candidate)
            result.append(candidate)
            continue
        for field in fields:
            setattr(current, field, getattr(candidate, field))
        result.append(current)

    for stale in [*existing_by_key.values(), *duplicate_existing]:
        await session.delete(stale)
    return result


def _match_rent_row(lease, rent_rows, matched_ids: set[str]):
    available = [row for row in rent_rows if row.id not in matched_ids]
    suite = _suite_identity(lease.suite)
    if suite:
        matches = [row for row in available if _suite_identity(row.suite) == suite]
        if len(matches) == 1:
            return matches[0]

    tenant = _tenant_identity(lease.tenant_name)
    if not tenant:
        return None
    exact = [row for row in available if _tenant_identity(row.tenant_name) == tenant]
    if len(exact) == 1:
        return exact[0]

    scored = sorted(
        [
            (
                SequenceMatcher(
                    None, tenant, _tenant_identity(row.tenant_name),
                ).ratio(),
                row,
            )
            for row in available
            if _tenant_identity(row.tenant_name)
        ],
        key=lambda item: item[0],
    )
    if not scored:
        return None
    best_score, best = scored[-1]
    next_score = scored[-2][0] if len(scored) > 1 else 0.0
    if best_score >= 0.92 and best_score - next_score >= 0.08:
        return best
    return None


def _identity(value) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _suite_identity(value) -> str:
    normalized = re.sub(
        r"\b(suite|unit|shop|office|premises|space|no|number)\b",
        " ",
        str(value or "").lower(),
    )
    parts = re.findall(r"[a-z]+|\d+", normalized)
    return "".join(str(int(part)) if part.isdigit() else part for part in parts)


def _tenant_identity(value) -> str:
    normalized = str(value or "").lower().replace("&", " and ")
    normalized = re.sub(r"\bt\s*/?\s*a\b.*$", "", normalized)
    normalized = re.sub(
        r"\b(proprietary limited|pty ltd|pty|limited|ltd|llc|incorporated|inc|"
        r"close corporation|cc|plc|corporation|corp)\b",
        " ",
        normalized,
    )
    return _identity(normalized)


def normalized_tenant_identity(value) -> str:
    """Return the shared conservative tenant key used by reconciliation."""
    return _tenant_identity(value)


def normalized_premises_identity(value) -> str:
    """Return the shared conservative suite/premises reconciliation key."""
    return _suite_identity(value)


def tenancy_record_key(
    subject_type: str,
    *,
    tenant_name,
    premises,
    unresolved_basis: str,
) -> str:
    """Create the same professional subject identity in every context."""
    tenant = normalized_tenant_identity(tenant_name)
    premises_key = normalized_premises_identity(premises)
    identity = "|".join((tenant, premises_key)).strip("|")
    if not identity:
        identity = "unresolved:" + hashlib.sha256(unresolved_basis.encode()).hexdigest()[:24]
    record_key = f"{subject_type}:{identity}"
    if len(record_key) > 160:
        record_key = f"{subject_type}:" + hashlib.sha256(identity.encode()).hexdigest()
    return record_key


def _record_identity(suite, tenant_name) -> str:
    return _suite_identity(suite) or _tenant_identity(tenant_name) or "unknown"


def _area_rent_impact(rent, difference: Decimal) -> Decimal | None:
    area = Decimal(rent.rentable_area or 0)
    annual_rent = Decimal(rent.base_rent_annual or 0)
    if not area or not annual_rent:
        return None
    return abs(annual_rent / area * difference)


def _term_rent_impact(lease, rent, days: int) -> Decimal | None:
    monthly = _current_monthly_rent(lease.base_rent_schedule, None)
    annual = monthly * Decimal("12") if monthly is not None else Decimal(
        rent.base_rent_annual or 0
    )
    if not annual:
        return None
    return abs(annual * Decimal(days) / Decimal("365"))


def _percent(difference: Decimal, baseline: Decimal) -> Decimal:
    return abs(difference) / (abs(baseline) or Decimal("1")) * Decimal("100")


def _json_value(value):
    if isinstance(value, (Decimal, date)):
        return str(value)
    return value


def _iso_date(value) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None
