"""Cross-document reconciliation for normalized CRE deal records."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select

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
    terminal_keys = set((await session.scalars(
        select(DealVarianceRow.canonical_key).where(
            DealVarianceRow.tenant_id == document.tenant_id,
            DealVarianceRow.deal_id == document.deal_id,
            DealVarianceRow.source_document_id == document.id,
            DealVarianceRow.category == "lease_vs_rent_roll",
            DealVarianceRow.status.in_({"resolved", "dismissed"}),
        )
    )).all())
    await session.execute(
        delete(DealVarianceRow).where(
            DealVarianceRow.tenant_id == document.tenant_id,
            DealVarianceRow.deal_id == document.deal_id,
            DealVarianceRow.source_document_id == document.id,
            DealVarianceRow.category == "lease_vs_rent_roll",
            DealVarianceRow.status == "open",
        )
    )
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

    by_suite = _index_unique(rent_rows, lambda row: _identity(row.suite))
    by_tenant = _index_unique(rent_rows, lambda row: _identity(row.tenant_name))
    matched_rent_ids: set[str] = set()
    variances: list[DealVarianceRow] = []

    for lease in lease_rows:
        suite_match = by_suite.get(_identity(lease.suite))
        rent = suite_match or by_tenant.get(_identity(lease.tenant_name))
        if rent is None or rent.id in matched_rent_ids:
            variances.append(_missing_rent_roll(document, lease, currency))
            continue
        matched_rent_ids.add(rent.id)
        variances.extend(_compare_records(document, lease, rent, currency))

    for rent in rent_rows:
        if rent.id not in matched_rent_ids:
            variances.append(_missing_lease(document, rent, currency))
    variances = [
        row for row in variances if row.canonical_key not in terminal_keys
    ]
    session.add_all(variances)
    await session.flush()
    return variances


def _compare_records(document, lease, rent, currency) -> list[DealVarianceRow]:
    variances = []
    if _identity(lease.tenant_name) != _identity(rent.tenant_name):
        variances.append(_variance(
            document, lease, rent, "tenant_name",
            lease.tenant_name, rent.tenant_name,
            materiality="material", currency=currency,
        ))
    if lease.rentable_area is not None and rent.rentable_area is not None:
        difference = Decimal(rent.rentable_area) - Decimal(lease.rentable_area)
        pct = _percent(difference, Decimal(lease.rentable_area))
        if abs(difference) > Decimal("1") and pct > Decimal("0.5"):
            variances.append(_variance(
                document, lease, rent, "rentable_area",
                lease.rentable_area, rent.rentable_area,
                difference=difference, difference_percent=pct,
                materiality="material" if pct >= Decimal("2") else "review",
                currency=None,
            ))
    if lease.expiration_date and rent.lease_expiration_date:
        days = (rent.lease_expiration_date - lease.expiration_date).days
        if days:
            variances.append(_variance(
                document, lease, rent, "expiration_date",
                lease.expiration_date, rent.lease_expiration_date,
                difference=Decimal(days),
                materiality="material" if abs(days) >= 30 else "review",
                currency=None,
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
    identity = lease.suite or lease.tenant_name
    return DealVarianceRow(
        tenant_id=document.tenant_id,
        deal_id=document.deal_id,
        source_document_id=document.id,
        category="lease_vs_rent_roll",
        canonical_key=f"{_identity(identity)}:{field}",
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
    return DealVarianceRow(
        tenant_id=document.tenant_id,
        deal_id=document.deal_id,
        source_document_id=document.id,
        category="lease_vs_rent_roll",
        canonical_key=f"{_identity(lease.suite or lease.tenant_name)}:missing_rent_roll",
        left_label="Lease abstract record",
        right_label="Rent roll record",
        left_value={
            "lease_record_id": lease.id,
            "tenant_name": lease.tenant_name,
            "suite": lease.suite,
        },
        right_value={"missing": True},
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
        canonical_key=f"{_identity(rent.suite or rent.tenant_name)}:missing_lease",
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


def _index_unique(rows, key_fn):
    grouped = {}
    duplicates = set()
    for row in rows:
        key = key_fn(row)
        if not key:
            continue
        if key in grouped:
            duplicates.add(key)
        else:
            grouped[key] = row
    return {key: row for key, row in grouped.items() if key not in duplicates}


def _identity(value) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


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
