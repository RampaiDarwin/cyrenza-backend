"""Read-only comparison of attempt receipts with a supplied provider statement.

No fuzzy matching, invoice allocation, repricing of history or customer billing
mutation. The operator must verify the statement independently; matching does
not establish its authenticity.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import UsageEventRow


def _amount(value: Any) -> Decimal:
    try:
        amount = Decimal(value) if isinstance(value, str) and len(value) <= 40 else Decimal("NaN")
    except InvalidOperation as exc:
        raise ValueError("Amounts must be decimal strings") from exc
    exponent = amount.as_tuple().exponent
    if not amount.is_finite() or amount < 0 or amount > Decimal("1000000000") or not isinstance(exponent, int) or exponent < -18:
        raise ValueError("Amounts must be finite non-negative USD decimals")
    return amount


async def reconcile_provider_statement(
    db: AsyncSession, *, tenant_id: str, statement: dict[str, Any],
    start: datetime, end: datetime,
) -> dict[str, Any]:
    """Match exact (provider, request ID) within an explicit firm and period."""
    if start.tzinfo is None or end.tzinfo is None or end <= start:
        raise ValueError("An explicit timezone-aware, non-empty period is required")
    if statement.get("schema_version") != "provider-statement-v1" or statement.get("tenant_id") != tenant_id:
        raise ValueError("Statement schema or firm does not match")
    if statement.get("currency") != "USD" or not isinstance(statement.get("source_reference"), str) or not statement["source_reference"].strip():
        raise ValueError("Statement needs USD currency and an external source reference")
    lines = statement.get("lines")
    if not isinstance(lines, list) or len(lines) > 100_000:
        raise ValueError("Statement lines must be a bounded list")
    charges: dict[tuple[str, str], Decimal] = {}
    for line in lines:
        if not isinstance(line, dict):
            raise ValueError("Statement line must be an object")
        key = (line.get("provider"), line.get("provider_request_id"))
        if any(not isinstance(value, str) or not value.strip() for value in key):
            raise ValueError("Statement lines need provider and request ID")
        if key in charges:
            raise ValueError("Duplicate provider request in statement; explicit correction is required")
        charges[cast(tuple[str, str], key)] = _amount(line.get("amount_usd"))
    rows = list((await db.execute(select(UsageEventRow).where(
        UsageEventRow.tenant_id == tenant_id,
        UsageEventRow.event_type == "provider_attempt",
        UsageEventRow.created_at >= start, UsageEventRow.created_at < end,
    ))).scalars())
    key_counts = Counter((row.metadata_.get("provider"), row.metadata_.get("provider_request_id")) for row in rows)
    consumed = set()
    entries = []
    for row in rows:
        receipt = row.metadata_ or {}
        key = (receipt.get("provider"), receipt.get("provider_request_id"))
        cost = receipt.get("cost") or {}
        estimate = _amount(cost["amount_usd"]) if cost.get("status") == "estimated" else None
        charge = None
        if not key[1]:
            status = "missing_request_id"
        elif key_counts[key] > 1:
            status = "ambiguous_receipts"
        elif key not in charges:
            status = "missing_statement_line"
        else:
            charge = charges[key]
            consumed.add(key)
            status = "matched_without_estimate" if estimate is None else ("matched" if charge == estimate else "variance")
        entries.append({
            "attempt_id": row.id, "provider": key[0], "provider_request_id": key[1],
            "state": receipt.get("state"), "status": status,
            "estimated_usd": format(estimate, "f") if estimate is not None else None,
            "statement_usd": format(charge, "f") if charge is not None else None,
            "variance_usd": format(charge - estimate, "f") if charge is not None and estimate is not None else None,
        })
    unmatched = [{"provider": provider, "provider_request_id": request_id, "amount_usd": format(amount, "f")}
                 for (provider, request_id), amount in charges.items() if (provider, request_id) not in consumed]
    return {
        "tenant_id": tenant_id, "source_reference": statement["source_reference"],
        "period_start": start.isoformat(), "period_end": end.isoformat(),
        "entries": entries, "unmatched_statement_lines": unmatched,
        "status_counts": dict(Counter(entry["status"] for entry in entries)),
        "fully_matched": bool(entries) and not unmatched and all(entry["status"] == "matched" for entry in entries),
        "statement_authenticity_verified": False,
    }
