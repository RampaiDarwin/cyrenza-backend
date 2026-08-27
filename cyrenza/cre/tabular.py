"""Durable, source-linked Tabular Review execution for CRE Deals.

This module owns domain behaviour only.  The router owns HTTP concerns and the
existing native CRE tables remain the authoritative inputs to Analysis unless a
verified Tabular cell is explicitly promoted.
"""

from __future__ import annotations

import asyncio
import calendar
import hashlib
import io
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from openpyxl import Workbook
from openpyxl.comments import Comment
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    DealDocumentRelationshipRow,
    DealDocumentRow,
    DealReviewTableRow,
    DealRow,
    DealTabularActivityRow,
    DealTabularCellRevisionRow,
    DealTabularCellRow,
    DealTabularCellSourceRow,
    DealTabularColumnRow,
    DealTabularCommentRow,
    DealTabularReviewRow,
    DealTabularRowSourceRow,
    DealTabularRunEventRow,
    DealTabularRunRow,
    DealTabularSubjectRow,
    DealVarianceRow,
    ExtractedFieldRow,
    ExtractedFieldSourceRow,
    FirmPolicyRuleRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    RentRollEntryRow,
    VaultDocumentStructureRow,
    VaultFileRow,
)

TABULAR_COLUMN_MODES = frozenset(
    {
        "extraction",
        "analysis",
        "classification",
        "manual",
        "deterministic_calculation",
        "conditional",
        "native",
    }
)
TABULAR_DATA_TYPES = frozenset(
    {
        "text",
        "long_text",
        "boolean",
        "integer",
        "number",
        "money",
        "percent",
        "date",
        "datetime",
        "area",
        "rent_per_area",
        "cap_rate",
        "ltv",
        "dscr",
        "debt_yield",
        "duration",
        "currency",
        "enum",
        "json",
    }
)
TABULAR_ROW_SUBJECT_TYPES = frozenset(
    {
        "document",
        "document_group",
        "lease",
        "tenant",
        "unit",
        "financial_line",
        "period",
        "lender",
        "bid",
        "draw",
        "report",
        "custom",
        "deal",
        "property",
        "firm_intelligence",
        "precedent",
        "performance_period",
        "research_result",
        "market_record",
    }
)
TABULAR_REVIEW_STATUSES = frozenset(
    {
        "draft",
        "configured",
        "running",
        "needs_review",
        "ready",
        "failed",
        "cancelled",
        "archived",
    }
)
TABULAR_CELL_REVIEW_STATUSES = frozenset(
    {
        "unreviewed",
        "reviewed",
        "verified",
        "rejected",
    }
)
TABULAR_RUN_TERMINAL = frozenset({"completed", "partial", "failed", "cancelled"})


@dataclass(frozen=True)
class TabularCompositionResult:
    created_rows: int
    linked_sources: int
    created_cells: int
    unresolved_documents: int = 0


class TabularDomainError(ValueError):
    """A stable domain validation or state-transition error."""


class TabularConflictError(TabularDomainError):
    """Two admitted source sets established incompatible cell values."""

    def __init__(self, left: dict[str, Any], right: dict[str, Any]):
        super().__init__("Complete-source execution established conflicting values; professional review is required")
        self.left = left
        self.right = right


def utcnow() -> datetime:
    return datetime.now(UTC)


def validate_column_definition(
    *,
    mode: str,
    data_type: str,
    instruction: str | None,
    dependencies: list[str],
    calculation: dict[str, Any],
    conditions: list[dict[str, Any]],
) -> None:
    if mode not in TABULAR_COLUMN_MODES:
        raise TabularDomainError(f"Unsupported Tabular column mode: {mode}")
    if data_type not in TABULAR_DATA_TYPES:
        raise TabularDomainError(f"Unsupported Tabular data type: {data_type}")
    if mode in {"extraction", "analysis", "classification", "conditional"} and not instruction:
        raise TabularDomainError(f"{mode} columns require an instruction")
    if mode == "deterministic_calculation":
        if not calculation:
            raise TabularDomainError("Deterministic columns require a calculation definition")
        validate_calculation(calculation)
    if mode == "conditional" and not conditions:
        raise TabularDomainError("Conditional columns require at least one condition")
    if mode in {"deterministic_calculation", "conditional"} and not dependencies:
        raise TabularDomainError(f"{mode} columns require dependency columns")
    allowed_condition_operations = {
        "equals",
        "not_equals",
        "is_empty",
        "is_not_empty",
        "gt",
        "gte",
        "lt",
        "lte",
    }
    for condition in conditions:
        if not isinstance(condition, dict) or not (condition.get("column_id") or condition.get("column_key")):
            raise TabularDomainError("Every condition must reference a dependency column")
        operation = str(condition.get("operator") or "equals")
        if operation not in allowed_condition_operations:
            raise TabularDomainError(f"Unsupported conditional operator: {operation}")


def referenced_columns(
    calculation: dict[str, Any],
    conditions: list[dict[str, Any]],
    *,
    key_name: str,
) -> set[str]:
    """Return column references from a deterministic/conditional definition."""
    references = {
        str(operand[key_name])
        for operand in calculation.get("operands") or []
        if isinstance(operand, dict) and operand.get(key_name)
    }
    references.update(
        str(condition[key_name]) for condition in conditions if isinstance(condition, dict) and condition.get(key_name)
    )
    return references


def record_activity(
    session: AsyncSession,
    review: DealTabularReviewRow,
    *,
    activity_type: str,
    actor_user_id: str | None,
    summary: str,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> DealTabularActivityRow:
    """Append one immutable, tenant-scoped Review activity record."""
    activity = DealTabularActivityRow(
        tenant_id=review.tenant_id,
        workspace_id=review.workspace_id,
        deal_id=review.deal_id,
        review_id=review.id,
        actor_user_id=actor_user_id,
        activity_type=activity_type,
        target_type=target_type,
        target_id=target_id,
        summary=summary,
        metadata_=metadata or {},
    )
    session.add(activity)
    return activity


def order_columns_by_dependencies(
    columns: list[DealTabularColumnRow],
    *,
    dependency_overrides: dict[str, list[str]] | None = None,
) -> list[DealTabularColumnRow]:
    """Stable topological order for deterministic and conditional columns."""
    by_id = {column.id: column for column in columns}
    dependencies = {
        column.id: list(
            (dependency_overrides or {}).get(
                column.id,
                column.dependency_column_ids or [],
            )
        )
        for column in columns
    }
    for column_id, dependency_ids in dependencies.items():
        if column_id in dependency_ids or not set(dependency_ids).issubset(by_id):
            raise TabularDomainError("Tabular column dependencies are invalid")
    ordered: list[DealTabularColumnRow] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(column_id: str) -> None:
        if column_id in visited:
            return
        if column_id in visiting:
            raise TabularDomainError("Tabular column dependencies contain a cycle")
        visiting.add(column_id)
        for dependency_id in dependencies[column_id]:
            visit(dependency_id)
        visiting.remove(column_id)
        visited.add(column_id)
        ordered.append(by_id[column_id])

    for column in sorted(columns, key=lambda item: item.position):
        visit(column.id)
    return ordered


_CALCULATION_OPERATIONS = frozenset(
    {
        "add",
        "subtract",
        "multiply",
        "divide",
        "percent_change",
        "cap_rate",
        "dscr",
        "ltv",
        "debt_yield",
        "sum",
        "average",
        "minimum",
        "maximum",
        "annualize",
        "cagr",
        "npv",
        "irr",
        "loan_payment",
        "remaining_loan_balance",
        "cost_to_complete",
        "net_sale_proceeds",
        "weighted_average",
        "xnpv",
        "xirr",
        "equity_multiple",
        "net_effective_rent",
        "lease_escalated_rent",
        "development_draw_interest",
        "return_on_cost",
        "debt_constant",
        "unit_convert",
        "currency_convert",
        "date_add_days",
        "date_add_months",
        "date_diff_months",
    }
)


def validate_calculation(definition: dict[str, Any]) -> None:
    operation = str(definition.get("operation") or "")
    operands = definition.get("operands")
    if operation not in _CALCULATION_OPERATIONS:
        raise TabularDomainError(f"Unsupported deterministic operation: {operation}")
    if not isinstance(operands, list) or not operands:
        raise TabularDomainError("A deterministic calculation requires operands")
    for operand in operands:
        if not isinstance(operand, dict) or not ({"column_id", "column_key", "constant"} & set(operand)):
            raise TabularDomainError("Each operand must reference a column_id, column_key, or constant")


def _decimal(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise TabularDomainError("Calculation operand is not numeric")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise TabularDomainError("Calculation operand is not numeric") from exc


def _operand_value(operand: dict[str, Any], values: dict[str, Any]) -> Any:
    if "constant" in operand:
        return operand["constant"]
    column_id = str(operand.get("column_id") or "")
    if column_id not in values:
        raise TabularDomainError(f"Dependency {column_id} has no completed value")
    return values[column_id]


def execute_calculation(definition: dict[str, Any], values: dict[str, Any]) -> Any:
    """Execute a closed, deterministic calculation definition; never eval text."""
    validate_calculation(definition)
    operation = str(definition["operation"])
    operands = [_operand_value(item, values) for item in definition["operands"]]
    if operation in {"date_add_days", "date_add_months"}:
        base = date.fromisoformat(str(operands[0]))
        amount = int(operands[1])
        if operation == "date_add_days":
            return (base + timedelta(days=amount)).isoformat()
        month_index = base.year * 12 + (base.month - 1) + amount
        year, month_zero_based = divmod(month_index, 12)
        month = month_zero_based + 1
        day = min(base.day, calendar.monthrange(year, month)[1])
        return date(year, month, day).isoformat()
    if operation == "date_diff_months":
        start = date.fromisoformat(str(operands[0]))
        end = date.fromisoformat(str(operands[1]))
        months = (end.year - start.year) * 12 + end.month - start.month
        if end.day < start.day:
            months -= 1
        return months

    def cash_flows(items: list[Any]) -> list[Decimal]:
        raw = items[0] if len(items) == 1 and isinstance(items[0], list) else items
        if not isinstance(raw, list) or not raw:
            raise TabularDomainError("Cash-flow calculation requires a non-empty series")
        return [_decimal(item) for item in raw]

    if operation == "npv":
        if len(operands) < 2:
            raise TabularDomainError("NPV requires a periodic rate and cash flows")
        rate = _decimal(operands[0])
        flows = cash_flows(operands[1:])
        if rate <= Decimal("-1"):
            raise TabularDomainError("NPV rate must be greater than -100%")
        return float(sum((cash_flow / ((Decimal(1) + rate) ** period)) for period, cash_flow in enumerate(flows)))
    if operation == "irr":
        flows = cash_flows(operands)
        if not any(item < 0 for item in flows) or not any(item > 0 for item in flows):
            raise TabularDomainError("IRR requires at least one negative and one positive cash flow")

        def npv_at(rate: Decimal) -> Decimal:
            return sum(
                (cash_flow / ((Decimal(1) + rate) ** period) for period, cash_flow in enumerate(flows)),
                start=Decimal(0),
            )

        low, high = Decimal("-0.999999"), Decimal("10")
        low_value, high_value = npv_at(low), npv_at(high)
        if low_value * high_value > 0:
            raise TabularDomainError("IRR could not be bounded for this cash-flow series")
        for _ in range(160):
            midpoint = (low + high) / 2
            value = npv_at(midpoint)
            if abs(value) <= Decimal("0.00000001"):
                return float(midpoint)
            if low_value * value <= 0:
                high, high_value = midpoint, value
            else:
                low, low_value = midpoint, value
        return float((low + high) / 2)
    if operation == "weighted_average":
        if len(operands) != 2 or not isinstance(operands[0], list) or not isinstance(operands[1], list):
            raise TabularDomainError("Weighted average requires value and weight series")
        weighted_values = [_decimal(item) for item in operands[0]]
        weights = [_decimal(item) for item in operands[1]]
        if not weighted_values or len(weighted_values) != len(weights) or sum(weights, Decimal(0)) == 0:
            raise TabularDomainError("Weighted average series must align with non-zero total weight")
        return float(
            sum(
                (
                    value * weight
                    for value, weight in zip(
                        weighted_values,
                        weights,
                        strict=True,
                    )
                ),
                start=Decimal(0),
            )
            / sum(weights, Decimal(0))
        )
    if operation in {"xnpv", "xirr"}:
        offset = 1 if operation == "xnpv" else 0
        if len(operands) != offset + 2:
            raise TabularDomainError(f"{operation.upper()} requires cash-flow and date series")
        xnpv_rate = _decimal(operands[0]) if operation == "xnpv" else None
        flows_raw, dates_raw = operands[offset], operands[offset + 1]
        if not isinstance(flows_raw, list) or not isinstance(dates_raw, list):
            raise TabularDomainError(f"{operation.upper()} requires list operands")
        flows = [_decimal(item) for item in flows_raw]
        dates = [date.fromisoformat(str(item)) for item in dates_raw]
        if not flows or len(flows) != len(dates):
            raise TabularDomainError(f"{operation.upper()} cash flows and dates must align")
        day_offsets = [Decimal((item - dates[0]).days) / Decimal(365) for item in dates]

        def xnpv_at(candidate_rate: Decimal) -> Decimal:
            if candidate_rate <= Decimal("-1"):
                raise TabularDomainError("Discount rate must be greater than -100%")
            return sum(
                (
                    flow / Decimal(str((1 + float(candidate_rate)) ** float(years)))
                    for flow, years in zip(flows, day_offsets, strict=True)
                ),
                start=Decimal(0),
            )

        if operation == "xnpv":
            if xnpv_rate is None:
                raise TabularDomainError("XNPV requires a discount rate")
            return float(xnpv_at(xnpv_rate))
        if not any(item < 0 for item in flows) or not any(item > 0 for item in flows):
            raise TabularDomainError("XIRR requires negative and positive cash flows")
        low, high = Decimal("-0.999999"), Decimal("10")
        low_value, high_value = xnpv_at(low), xnpv_at(high)
        if low_value * high_value > 0:
            raise TabularDomainError("XIRR could not be bounded for this cash-flow series")
        for _ in range(160):
            midpoint = (low + high) / 2
            value = xnpv_at(midpoint)
            if abs(value) <= Decimal("0.00000001"):
                return float(midpoint)
            if low_value * value <= 0:
                high, high_value = midpoint, value
            else:
                low, low_value = midpoint, value
        return float((low + high) / 2)
    if operation == "development_draw_interest":
        if len(operands) != 3 or not isinstance(operands[0], list):
            raise TabularDomainError(
                "Development draw interest requires periodic balances, annual rate, and periods per year"
            )
        balances = [_decimal(item) for item in operands[0]]
        annual_rate, periods_per_year = _decimal(operands[1]), _decimal(operands[2])
        if periods_per_year <= 0:
            raise TabularDomainError("Periods per year must be positive")
        return float(sum(balances, Decimal(0)) * annual_rate / periods_per_year)

    numbers = [_decimal(item) for item in operands]
    if operation in {"add", "sum"}:
        result = sum(numbers, Decimal(0))
    elif operation == "subtract":
        result = numbers[0] - sum(numbers[1:], Decimal(0))
    elif operation == "multiply":
        result = Decimal(1)
        for number in numbers:
            result *= number
    elif operation == "divide":
        if len(numbers) != 2:
            raise TabularDomainError("Division requires exactly two operands")
        if numbers[1] == 0:
            raise TabularDomainError("Division by zero")
        result = numbers[0] / numbers[1]
    elif operation == "average":
        result = sum(numbers, Decimal(0)) / Decimal(len(numbers))
    elif operation == "minimum":
        result = min(numbers)
    elif operation == "maximum":
        result = max(numbers)
    elif operation == "percent_change":
        if len(numbers) != 2:
            raise TabularDomainError("Percent change requires exactly two operands")
        if numbers[0] == 0:
            raise TabularDomainError("Percent change base is zero")
        result = (numbers[1] - numbers[0]) / abs(numbers[0])
    elif operation in {"cap_rate", "debt_yield"}:
        if numbers[1] == 0:
            raise TabularDomainError(f"{operation} denominator is zero")
        result = numbers[0] / numbers[1]
    elif operation == "dscr":
        if numbers[1] == 0:
            raise TabularDomainError("Debt service is zero")
        result = numbers[0] / numbers[1]
    elif operation == "ltv":
        if numbers[1] == 0:
            raise TabularDomainError("Property value is zero")
        result = numbers[0] / numbers[1]
    elif operation == "annualize":
        if len(numbers) != 2 or numbers[1] == 0:
            raise TabularDomainError("Annualize requires a value and a non-zero period count")
        result = numbers[0] * (Decimal(12) / numbers[1])
    elif operation == "cagr":
        if len(numbers) != 3 or numbers[0] <= 0 or numbers[1] <= 0 or numbers[2] <= 0:
            raise TabularDomainError("CAGR requires positive beginning value, ending value, and years")
        result = Decimal(str((float(numbers[1] / numbers[0]) ** (1 / float(numbers[2]))) - 1))
    elif operation == "loan_payment":
        if len(numbers) != 3 or numbers[0] < 0 or numbers[2] <= 0:
            raise TabularDomainError("Loan payment requires principal, annual rate, and positive amortization months")
        monthly_rate = numbers[1] / Decimal(12)
        periods = int(numbers[2])
        if monthly_rate == 0:
            result = numbers[0] / Decimal(periods)
        else:
            factor = (Decimal(1) + monthly_rate) ** periods
            result = numbers[0] * monthly_rate * factor / (factor - Decimal(1))
    elif operation == "remaining_loan_balance":
        if len(numbers) != 4 or numbers[0] < 0 or numbers[2] <= 0:
            raise TabularDomainError(
                "Remaining balance requires principal, annual rate, amortization months, and elapsed months"
            )
        principal, annual_rate = numbers[0], numbers[1]
        periods, elapsed = int(numbers[2]), int(numbers[3])
        if elapsed < 0 or elapsed > periods:
            raise TabularDomainError("Elapsed months must fall within the amortization term")
        monthly_rate = annual_rate / Decimal(12)
        if monthly_rate == 0:
            result = principal * Decimal(periods - elapsed) / Decimal(periods)
        else:
            factor = (Decimal(1) + monthly_rate) ** periods
            payment = principal * monthly_rate * factor / (factor - Decimal(1))
            elapsed_factor = (Decimal(1) + monthly_rate) ** elapsed
            result = principal * elapsed_factor - payment * ((elapsed_factor - Decimal(1)) / monthly_rate)
    elif operation == "cost_to_complete":
        if len(numbers) != 2:
            raise TabularDomainError("Cost to complete requires revised budget and cost incurred")
        result = max(Decimal(0), numbers[0] - numbers[1])
    elif operation == "net_sale_proceeds":
        if len(numbers) < 2:
            raise TabularDomainError("Net sale proceeds requires gross proceeds and deductions")
        result = numbers[0] - sum(numbers[1:], Decimal(0))
    elif operation == "equity_multiple":
        if len(numbers) < 2 or numbers[0] == 0:
            raise TabularDomainError("Equity multiple requires initial equity and distributions")
        result = sum(numbers[1:], Decimal(0)) / abs(numbers[0])
    elif operation == "net_effective_rent":
        if len(numbers) != 6:
            raise TabularDomainError(
                "Net effective rent requires contract rent, concessions, TI, commissions, area, and term months"
            )
        contract_rent, concessions, improvements, commissions, area, term_months = numbers
        if area <= 0 or term_months <= 0:
            raise TabularDomainError("Net effective rent requires positive area and term")
        result = (contract_rent - concessions - improvements - commissions) / area / (term_months / Decimal(12))
    elif operation == "lease_escalated_rent":
        if len(numbers) != 3 or numbers[2] < 0:
            raise TabularDomainError("Escalated rent requires base rent, escalation rate, and periods")
        result = numbers[0] * ((Decimal(1) + numbers[1]) ** int(numbers[2]))
    elif operation in {"return_on_cost", "debt_constant"}:
        if len(numbers) != 2 or numbers[1] == 0:
            raise TabularDomainError(f"{operation} requires a non-zero cost or principal")
        result = numbers[0] / numbers[1]
    elif operation in {"unit_convert", "currency_convert"}:
        if len(numbers) != 2:
            raise TabularDomainError(f"{operation} requires a value and an approved conversion rate")
        result = numbers[0] * numbers[1]
    else:  # protected by validate_calculation
        raise TabularDomainError("Unsupported deterministic operation")
    return float(result)


def conditions_match(conditions: list[dict[str, Any]], values: dict[str, Any]) -> bool:
    """Evaluate a small declarative predicate set over dependency cells."""
    for condition in conditions:
        column_id = str(condition.get("column_id") or "")
        operation = str(condition.get("operator") or "equals")
        actual = values.get(column_id)
        expected = condition.get("value")
        if operation == "equals" and actual != expected:
            return False
        if operation == "not_equals" and actual == expected:
            return False
        is_empty = actual is None or actual == "" or actual is False
        if operation == "is_empty" and not is_empty:
            return False
        if operation == "is_not_empty" and is_empty:
            return False
        if operation in {"gt", "gte", "lt", "lte"}:
            left, right = _decimal(actual), _decimal(expected)
            if operation == "gt" and not left > right:
                return False
            if operation == "gte" and not left >= right:
                return False
            if operation == "lt" and not left < right:
                return False
            if operation == "lte" and not left <= right:
                return False
    return True


async def append_run_event(
    session: AsyncSession,
    run: DealTabularRunRow,
    event_type: str,
    payload: dict[str, Any],
) -> DealTabularRunEventRow:
    sequence = (
        int(
            (
                await session.scalar(
                    select(func.coalesce(func.max(DealTabularRunEventRow.sequence), 0)).where(
                        DealTabularRunEventRow.run_id == run.id,
                    )
                )
            )
            or 0
        )
        + 1
    )
    event = DealTabularRunEventRow(
        tenant_id=run.tenant_id,
        workspace_id=run.workspace_id,
        deal_id=run.deal_id,
        review_id=run.review_id,
        run_id=run.id,
        sequence=sequence,
        event_type=event_type,
        payload=payload,
    )
    session.add(event)
    await session.flush()
    return event


def _strip_json_fence(value: str) -> str:
    text = value.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        if text.endswith("```"):
            text = text[:-3]
    return text.strip()


def _normalise_evidence_text(value: str) -> str:
    return " ".join(value.casefold().split())


def _normalise_cell_value(column: DealTabularColumnRow, value: Any) -> Any:
    """Coerce one candidate into the column's declared, JSON-safe type."""
    if value is None:
        return None
    data_type = column.data_type
    if data_type in {"text", "long_text", "currency", "enum"}:
        result = str(value).strip()
        if data_type == "currency":
            result = result.upper()
            if len(result) != 3 or not result.isalpha():
                raise TabularDomainError("Currency values must use a three-letter code")
        if data_type == "enum":
            options = list((column.format_config or {}).get("options") or [])
            allowed = {str(item.get("value")) if isinstance(item, dict) else str(item) for item in options}
            if allowed and result not in allowed:
                raise TabularDomainError("Cell value is not an allowed enum option")
        return result
    if data_type == "boolean":
        if isinstance(value, bool):
            return value
        lowered = str(value).strip().casefold()
        if lowered in {"true", "yes", "1"}:
            return True
        if lowered in {"false", "no", "0"}:
            return False
        raise TabularDomainError("Cell value is not boolean")
    if data_type == "integer":
        number = _decimal(value)
        if number != number.to_integral_value():
            raise TabularDomainError("Cell value is not an integer")
        return int(number)
    if data_type in {
        "number",
        "money",
        "percent",
        "area",
        "rent_per_area",
        "cap_rate",
        "ltv",
        "dscr",
        "debt_yield",
        "duration",
    }:
        return float(_decimal(value))
    if data_type == "date":
        return date.fromisoformat(str(value)).isoformat()
    if data_type == "datetime":
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).isoformat()
    if data_type == "json":
        try:
            json.dumps(value)
        except (TypeError, ValueError) as exc:
            raise TabularDomainError("Cell value is not JSON serializable") from exc
        return value
    raise TabularDomainError(f"Unsupported Tabular data type: {data_type}")


def validate_cell_result(
    column: DealTabularColumnRow,
    result: dict[str, Any],
    sources: list[dict[str, Any]],
) -> dict[str, Any]:
    """Apply typed and source-localization admission gates to one result."""
    if not isinstance(result, dict):
        raise TabularDomainError("Tabular executor returned a non-object result")
    value = _normalise_cell_value(column, result.get("value"))
    if result.get("not_applicable"):
        return {
            "value": None,
            "display_value": None,
            "confidence": 1.0,
            "basis": str(result.get("basis") or "Condition did not apply")[:4000],
            "sources": [],
            "not_applicable": True,
        }

    allowed = {
        str(source.get("source_key") or f"deal_document:{source.get('deal_document_id')}"): source for source in sources
    }
    verified_sources: list[dict[str, Any]] = []
    for candidate in result.get("sources") or []:
        if not isinstance(candidate, dict):
            continue
        document_id = str(candidate.get("deal_document_id") or "")
        source_key = str(candidate.get("source_key") or (f"deal_document:{document_id}" if document_id else ""))
        source = allowed.get(source_key)
        if source is None:
            continue
        quote = str(candidate.get("quoted_text") or "").strip()
        if not quote:
            continue
        if _normalise_evidence_text(quote) not in _normalise_evidence_text(str(source.get("content") or "")):
            continue
        locator = dict(source.get("source_locator") or {})
        page_number = locator.get("page", candidate.get("page_number"))
        if page_number is not None:
            try:
                page_number = int(page_number)
            except (TypeError, ValueError):
                continue
            if page_number < 0:
                continue
            candidate_page = candidate.get("page_number")
            if candidate_page is not None and locator.get("page") is not None:
                try:
                    if int(candidate_page) != page_number:
                        continue
                except (TypeError, ValueError):
                    continue
        canonical_sheet = locator.get("sheet")
        if (
            candidate.get("sheet_name") is not None
            and canonical_sheet is not None
            and str(candidate["sheet_name"]) != str(canonical_sheet)
        ):
            continue
        bounding_box = locator.get("bounding_box")
        verified_sources.append(
            {
                **candidate,
                "source_key": source_key,
                "source_type": source.get("source_type") or "deal_document",
                "source_id": source.get("source_id") or document_id,
                "citation_marker": source.get("citation_marker"),
                "deal_document_id": (str(source.get("deal_document_id")) if source.get("deal_document_id") else None),
                "page_number": page_number,
                "sheet_name": canonical_sheet or candidate.get("sheet_name"),
                "table_name": (
                    str(locator.get("table")) if locator.get("table") is not None else candidate.get("table_name")
                ),
                "row_label": (
                    str(locator.get("row")) if locator.get("row") is not None else candidate.get("row_label")
                ),
                "column_label": locator.get("column_label") or candidate.get("column_label"),
                "cell_range": locator.get("cell_range") or candidate.get("cell_range"),
                "bounding_box": (
                    {"coordinates": bounding_box}
                    if isinstance(bounding_box, list)
                    else bounding_box or candidate.get("bounding_box")
                ),
                "source_locator": locator,
                "quoted_text": quote[:4000],
                "source_hash": source.get("source_hash"),
            }
        )

    if (
        value is not None
        and column.mode not in {"deterministic_calculation", "manual", "native"}
        and not verified_sources
    ):
        raise TabularDomainError("No returned source quotation could be verified against the admitted row evidence")
    confidence = result.get("confidence")
    if confidence is not None:
        try:
            confidence = max(0.0, min(1.0, float(confidence)))
        except (TypeError, ValueError) as exc:
            raise TabularDomainError("Tabular confidence must be numeric") from exc
    display_value = result.get("display_value")
    return {
        "value": value,
        "display_value": str(display_value)
        if display_value is not None
        else (str(value) if value is not None else None),
        "confidence": confidence,
        "basis": str(result.get("basis") or "")[:4000] or None,
        "sources": verified_sources,
    }


async def default_cell_executor(
    column: DealTabularColumnRow,
    row: DealTabularSubjectRow,
    sources: list[dict[str, Any]],
    dependency_values: dict[str, Any],
) -> dict[str, Any]:
    """Execute one cell across the complete admitted source set without truncation."""
    batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_size = 0
    for source in sources:
        encoded_size = len(json.dumps(source, default=str, ensure_ascii=False))
        if current and (len(current) >= 200 or current_size + encoded_size > 80_000):
            batches.append(current)
            current = []
            current_size = 0
        current.append(source)
        current_size += encoded_size
    if current:
        batches.append(current)
    candidates = [
        await _execute_default_cell_batch(
            column,
            row,
            batch,
            dependency_values,
            batch_number=index,
            batch_count=len(batches),
        )
        for index, batch in enumerate(batches, start=1)
    ]
    established = [candidate for candidate in candidates if candidate.get("value") is not None]
    if not established:
        return {
            "value": None,
            "display_value": None,
            "confidence": None,
            "basis": "The requested value was not established across the complete admitted source set.",
            "sources": [],
        }
    canonical_values: dict[str, list[dict[str, Any]]] = {}
    for candidate in established:
        normalized = _normalise_cell_value(column, candidate.get("value"))
        key = json.dumps(normalized, sort_keys=True, default=str, ensure_ascii=False)
        canonical_values.setdefault(key, []).append(candidate)
    if len(canonical_values) > 1:
        conflicting = list(canonical_values.values())
        raise TabularConflictError(conflicting[0][0], conflicting[1][0])
    agreeing = next(iter(canonical_values.values()))
    first = agreeing[0]
    evidence: list[dict[str, Any]] = []
    seen_evidence: set[tuple[str, str]] = set()
    for candidate in agreeing:
        for source in candidate.get("sources") or []:
            signature = (
                str(source.get("source_key") or ""),
                _normalise_evidence_text(str(source.get("quoted_text") or "")),
            )
            if not all(signature) or signature in seen_evidence:
                continue
            seen_evidence.add(signature)
            evidence.append(source)
    confidences = [float(candidate["confidence"]) for candidate in agreeing if candidate.get("confidence") is not None]
    bases = list(
        dict.fromkeys(
            str(candidate.get("basis") or "").strip()
            for candidate in agreeing
            if str(candidate.get("basis") or "").strip()
        )
    )
    return {
        "value": first.get("value"),
        "display_value": first.get("display_value"),
        "confidence": min(confidences) if confidences else None,
        "basis": " ".join(bases)[:4000] or None,
        "sources": evidence,
    }


async def _execute_default_cell_batch(
    column: DealTabularColumnRow,
    row: DealTabularSubjectRow,
    sources: list[dict[str, Any]],
    dependency_values: dict[str, Any],
    *,
    batch_number: int,
    batch_count: int,
) -> dict[str, Any]:
    """Evaluate one bounded, complete source batch and return cited candidates."""
    from cyrenza.llm.providers import BlockDelta, stream_with_fallback
    from cyrenza.llm.registry import resolve_model

    source_text = "\n\n".join(
        f"SOURCE {index + 1} | source_key={source['source_key']} | "
        f"source_type={source['source_type']} | label={source['filename']} | "
        f"citation={source.get('citation_marker') or 'internal'} | "
        f"authority={source.get('source_role') or 'context'} | "
        f"locator={json.dumps(source.get('source_locator') or {}, default=str)}"
        f"\n{source['content']}"
        for index, source in enumerate(sources)
    )
    prompt = (
        f"CRE review: {column.instruction}\n"
        f"Row subject: {row.label} ({row.subject_type})\n"
        f"Expected data type: {column.data_type}\n"
        f"Dependency values: {json.dumps(dependency_values, default=str)}\n\n"
        f"Source batch: {batch_number} of {batch_count}\n\n"
        f"{source_text}\n\n"
        "Return JSON only with keys value, display_value, confidence, basis, sources. "
        "sources must be a list of {source_key,page_number,sheet_name,table_name,"
        "row_label,column_label,cell_range,quoted_text}. basis must be a concise professional "
        "explanation, never hidden reasoning. If evidence is absent, return null value and an empty sources list."
    )
    events, _, _ = await stream_with_fallback(
        resolve_model("standard"),
        "You perform evidence-bound commercial real estate Tabular Review. Do not guess.",
        [{"role": "user", "content": prompt}],
        None,
        0,
        1600,
    )
    parts: list[str] = []
    async for event in events:
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    parsed = json.loads(_strip_json_fence("".join(parts)))
    if not isinstance(parsed, dict):
        raise TabularDomainError("Tabular executor returned a non-object response")
    allowed_keys = {str(source["source_key"]) for source in sources}
    evidence = []
    for source in parsed.get("sources") or []:
        if isinstance(source, dict) and str(source.get("source_key") or "") in allowed_keys:
            evidence.append(source)
    confidence = parsed.get("confidence")
    if confidence is not None:
        confidence = max(0.0, min(1.0, float(confidence)))
    return {
        "value": parsed.get("value"),
        "display_value": parsed.get("display_value"),
        "confidence": confidence,
        "basis": str(parsed.get("basis") or "")[:4000] or None,
        "sources": evidence,
    }


CellExecutor = Callable[
    [DealTabularColumnRow, DealTabularSubjectRow, list[dict[str, Any]], dict[str, Any]],
    Awaitable[dict[str, Any]],
]
RunEventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]


async def _notify_run_event(
    callback: RunEventCallback | None,
    event_type: str,
    payload: dict[str, Any],
) -> None:
    """Forward durable run progress without making delivery a run dependency."""
    if callback is None:
        return
    try:
        await callback(event_type, payload)
    # rationale: progress callbacks are advisory adapters; durable run events
    # remain the replayable source of truth when an adapter fails.
    except Exception:
        return


async def load_cell_evidence_rows(
    session: AsyncSession,
    cell_ids: list[str],
) -> list[tuple[DealTabularCellSourceRow, DealDocumentRow, VaultFileRow]]:
    """Load the typed evidence projection used by the Tabular grid."""
    if not cell_ids:
        return []
    records = (
        await session.execute(
            select(DealTabularCellSourceRow, DealDocumentRow, VaultFileRow)
            .join(DealDocumentRow, DealDocumentRow.id == DealTabularCellSourceRow.deal_document_id)
            .join(VaultFileRow, VaultFileRow.id == DealDocumentRow.vault_file_id)
            .where(DealTabularCellSourceRow.cell_id.in_(cell_ids))
        )
    ).all()
    return [(source, document, vault_file) for source, document, vault_file in records]


async def load_row_source_rows(
    session: AsyncSession,
    row_ids: list[str],
) -> list[tuple[DealTabularRowSourceRow, DealDocumentRow, VaultFileRow]]:
    """Load ordered Deal-document sources for the visible Tabular rows."""
    if not row_ids:
        return []
    records = (
        await session.execute(
            select(DealTabularRowSourceRow, DealDocumentRow, VaultFileRow)
            .join(DealDocumentRow, DealDocumentRow.id == DealTabularRowSourceRow.deal_document_id)
            .join(VaultFileRow, VaultFileRow.id == DealDocumentRow.vault_file_id)
            .where(DealTabularRowSourceRow.row_id.in_(row_ids))
            .order_by(DealTabularRowSourceRow.position)
        )
    ).all()
    return [(source, document, vault_file) for source, document, vault_file in records]


async def compose_review_rows(
    session: AsyncSession,
    review: DealTabularReviewRow,
    *,
    user_id: str,
    source_document_ids: list[str] | None = None,
) -> TabularCompositionResult:
    """Construct a governed working set from existing authoritative Deal state.

    This function never asks a model to invent subjects. It composes rows only
    from Deal documents, confirmed authority relationships, admitted native CRE
    records, or validated transaction-specific Review rows already owned by the
    Deal.
    """
    document_query = (
        select(DealDocumentRow, VaultFileRow)
        .join(VaultFileRow, VaultFileRow.id == DealDocumentRow.vault_file_id)
        .where(
            DealDocumentRow.deal_id == review.deal_id,
            DealDocumentRow.tenant_id == review.tenant_id,
            VaultFileRow.deleted_at.is_(None),
        )
        .order_by(DealDocumentRow.created_at, DealDocumentRow.id)
    )
    if source_document_ids:
        document_query = document_query.where(DealDocumentRow.id.in_(source_document_ids))
    document_records = list((await session.execute(document_query)).all())
    documents = {document.id: document for document, _ in document_records}
    files = {document.id: vault_file for document, vault_file in document_records}
    if source_document_ids and set(source_document_ids) != set(documents):
        raise TabularDomainError("Every composition source must belong to the Review's Deal")

    specifications: list[dict[str, Any]] = []
    unresolved_documents = 0

    def add_specification(
        *,
        record_key: str,
        label: str,
        subject_id: str | None,
        document_ids: list[str],
        context_id: str | None = None,
    ) -> None:
        admitted = [document_id for document_id in document_ids if document_id in documents]
        specifications.append(
            {
                "record_key": record_key[:160],
                "label": label[:255],
                "subject_id": subject_id,
                "document_ids": list(dict.fromkeys(admitted)),
                "context_id": context_id,
            }
        )

    context_subject_types = {
        "deal": "deal",
        "property": "property",
        "firm_intelligence": "firm_intelligence",
        "precedent": "precedent",
        "performance_learning": "performance_period",
        "web": "research_result",
        "costar": "market_record",
    }
    if review.row_subject_type in set(context_subject_types.values()):
        for source in list(review.context_sources or []):
            if source.get("row_id"):
                continue
            if context_subject_types.get(str(source.get("source_type") or "")) != review.row_subject_type:
                continue
            add_specification(
                record_key=f"context:{source.get('context_id')}",
                label=str(source.get("label") or source.get("source_id") or "Context source"),
                subject_id=str(source.get("source_id") or "") or None,
                document_ids=[],
                context_id=str(source.get("context_id") or "") or None,
            )

    if review.row_subject_type in {"document", "report"}:
        for document_id, _document in documents.items():
            vault_file = files[document_id]
            add_specification(
                record_key=f"document:{document_id}",
                label=vault_file.filename,
                subject_id=document_id,
                document_ids=[document_id],
            )
    elif review.row_subject_type == "document_group":
        relationships = list(
            (
                await session.scalars(
                    select(DealDocumentRelationshipRow).where(
                        DealDocumentRelationshipRow.deal_id == review.deal_id,
                        DealDocumentRelationshipRow.status == "confirmed",
                        DealDocumentRelationshipRow.relationship_type.in_(
                            {
                                "amends",
                                "supersedes",
                                "restates",
                            }
                        ),
                    )
                )
            ).all()
        )
        adjacent: dict[str, set[str]] = {document_id: set() for document_id in documents}
        for relationship in relationships:
            if relationship.from_document_id in adjacent and relationship.to_document_id in adjacent:
                adjacent[relationship.from_document_id].add(relationship.to_document_id)
                adjacent[relationship.to_document_id].add(relationship.from_document_id)
        remaining = set(documents)
        while remaining:
            anchor = min(remaining)
            component: set[str] = set()
            pending = [anchor]
            while pending:
                document_id = pending.pop()
                if document_id in component:
                    continue
                component.add(document_id)
                pending.extend(adjacent.get(document_id, set()))
            remaining.difference_update(component)
            ordered_ids = sorted(
                component,
                key=lambda item: (
                    documents[item].effective_date or documents[item].as_of_date or date.min,
                    documents[item].created_at,
                    item,
                ),
            )
            if len(ordered_ids) == 1:
                unresolved_documents += 1
                label = files[ordered_ids[0]].filename
            else:
                label = f"{files[ordered_ids[0]].filename} + {len(ordered_ids) - 1} controlling document(s)"
            add_specification(
                record_key=("document_group:" + hashlib.sha256(":".join(sorted(component)).encode()).hexdigest()),
                label=label,
                subject_id=ordered_ids[-1],
                document_ids=ordered_ids,
            )
    elif review.row_subject_type == "lease":
        lease_records = list(
            (
                await session.scalars(
                    select(LeaseRecordRow).where(
                        LeaseRecordRow.deal_id == review.deal_id,
                        LeaseRecordRow.tenant_id == review.tenant_id,
                    )
                )
            ).all()
        )
        leases_by_id = {item.id: item for item in lease_records}
        for current in sorted(
            (item for item in lease_records if item.is_current),
            key=lambda item: (item.tenant_name.casefold(), item.suite or "", item.id),
        ):
            chain: list[LeaseRecordRow] = []
            cursor: LeaseRecordRow | None = current
            seen: set[str] = set()
            while cursor is not None and cursor.id not in seen:
                seen.add(cursor.id)
                chain.append(cursor)
                cursor = leases_by_id.get(cursor.supersedes_record_id or "")
            label = current.tenant_name + (f" · {current.suite}" if current.suite else "")
            add_specification(
                record_key=f"lease:{current.id}",
                label=label,
                subject_id=current.id,
                document_ids=[item.deal_document_id for item in reversed(chain)],
            )
    elif review.row_subject_type in {"tenant", "unit"}:
        rent_rows = list(
            (
                await session.scalars(
                    select(RentRollEntryRow)
                    .where(
                        RentRollEntryRow.deal_id == review.deal_id,
                        RentRollEntryRow.tenant_id == review.tenant_id,
                    )
                    .order_by(RentRollEntryRow.created_at, RentRollEntryRow.id)
                )
            ).all()
        )
        grouped: dict[str, list[RentRollEntryRow]] = {}
        for rent_item in rent_rows:
            identity = "|".join(
                (
                    (rent_item.tenant_name or "vacant").strip().casefold(),
                    (rent_item.suite or rent_item.record_key).strip().casefold(),
                )
            )
            grouped.setdefault(identity, []).append(rent_item)
        for identity, rent_entries in sorted(grouped.items()):
            current_rent = rent_entries[-1]
            label = (
                current_rent.tenant_name or "Vacant"
                if review.row_subject_type == "tenant"
                else (current_rent.suite or current_rent.tenant_name or current_rent.record_key)
            )
            add_specification(
                record_key=f"{review.row_subject_type}:{identity}",
                label=label,
                subject_id=current_rent.id,
                document_ids=[rent_item.deal_document_id for rent_item in rent_entries],
            )
    elif review.row_subject_type in {"financial_line", "period"}:
        statement_rows = list(
            (
                await session.scalars(
                    select(OperatingStatementLineRow)
                    .where(
                        OperatingStatementLineRow.deal_id == review.deal_id,
                        OperatingStatementLineRow.tenant_id == review.tenant_id,
                    )
                    .order_by(OperatingStatementLineRow.created_at, OperatingStatementLineRow.id)
                )
            ).all()
        )
        grouped_statements: dict[str, list[OperatingStatementLineRow]] = {}
        for statement_item in statement_rows:
            if review.row_subject_type == "financial_line":
                identity = "|".join(
                    (
                        statement_item.normalized_category.casefold(),
                        statement_item.line_item.casefold(),
                    )
                )
            else:
                identity = "|".join(
                    (
                        statement_item.statement_basis,
                        statement_item.period_start.isoformat() if statement_item.period_start else "unknown",
                        statement_item.period_end.isoformat() if statement_item.period_end else "unknown",
                    )
                )
            grouped_statements.setdefault(identity, []).append(statement_item)
        for identity, statement_entries in sorted(grouped_statements.items()):
            current_statement = statement_entries[-1]
            label = (
                current_statement.line_item
                if review.row_subject_type == "financial_line"
                else " · ".join(
                    filter(
                        None,
                        (
                            current_statement.statement_basis.title(),
                            current_statement.period_end.isoformat()
                            if current_statement.period_end
                            else "Period not established",
                        ),
                    )
                )
            )
            add_specification(
                record_key=f"{review.row_subject_type}:{identity}",
                label=label,
                subject_id=current_statement.id,
                document_ids=[statement_item.deal_document_id for statement_item in statement_entries],
            )
    elif review.row_subject_type in {"lender", "bid", "draw"}:
        table_name = {
            "lender": "debt-terms",
            "bid": "disposition-bids",
            "draw": "draw-schedule",
        }[review.row_subject_type]
        native_rows = list(
            (
                await session.scalars(
                    select(DealReviewTableRow)
                    .where(
                        DealReviewTableRow.deal_id == review.deal_id,
                        DealReviewTableRow.tenant_id == review.tenant_id,
                        DealReviewTableRow.table_name == table_name,
                    )
                    .order_by(DealReviewTableRow.created_at, DealReviewTableRow.id)
                )
            ).all()
        )
        label_keys = {
            "lender": ("lender", "facility"),
            "bid": ("bidder", "round"),
            "draw": ("draw_number", "period_end"),
        }[review.row_subject_type]
        for native_item in native_rows:
            native_values = native_item.values or {}
            label = (
                " · ".join(str(native_values[key]) for key in label_keys if native_values.get(key) not in {None, ""})
                or native_item.record_key
            )
            add_specification(
                record_key=f"{review.row_subject_type}:{native_item.id}",
                label=label,
                subject_id=native_item.id,
                document_ids=([native_item.deal_document_id] if native_item.deal_document_id else []),
            )

    existing_keys = set(
        (
            await session.scalars(
                select(DealTabularSubjectRow.record_key).where(
                    DealTabularSubjectRow.review_id == review.id,
                )
            )
        ).all()
    )
    columns = list(
        (
            await session.scalars(
                select(DealTabularColumnRow).where(
                    DealTabularColumnRow.review_id == review.id,
                )
            )
        ).all()
    )
    created_rows = linked_sources = created_cells = 0
    next_position = (
        int(
            (
                await session.scalar(
                    select(
                        func.coalesce(
                            func.max(DealTabularSubjectRow.position),
                            -1,
                        )
                    ).where(DealTabularSubjectRow.review_id == review.id)
                )
            )
            or -1
        )
        + 1
    )
    for specification in specifications:
        if specification["record_key"] in existing_keys:
            continue
        row = DealTabularSubjectRow(
            tenant_id=review.tenant_id,
            workspace_id=review.workspace_id,
            deal_id=review.deal_id,
            review_id=review.id,
            record_key=specification["record_key"],
            label=specification["label"],
            subject_type=review.row_subject_type,
            subject_id=specification["subject_id"],
            position=next_position,
            created_by_user_id=user_id,
        )
        session.add(row)
        await session.flush()
        next_position += 1
        created_rows += 1
        for position, document_id in enumerate(specification["document_ids"]):
            session.add(
                DealTabularRowSourceRow(
                    tenant_id=review.tenant_id,
                    workspace_id=review.workspace_id,
                    deal_id=review.deal_id,
                    review_id=review.id,
                    row_id=row.id,
                    deal_document_id=document_id,
                    source_role="primary" if position == 0 else "amendment",
                    source_hash=files[document_id].content_hash,
                    position=position,
                )
            )
            linked_sources += 1
        for column in columns:
            session.add(
                DealTabularCellRow(
                    tenant_id=review.tenant_id,
                    workspace_id=review.workspace_id,
                    deal_id=review.deal_id,
                    review_id=review.id,
                    row_id=row.id,
                    column_id=column.id,
                )
            )
            created_cells += 1
        if specification.get("context_id"):
            review.context_sources = [
                {
                    **source,
                    "row_id": row.id,
                }
                if source.get("context_id") == specification["context_id"]
                else source
                for source in list(review.context_sources or [])
            ]
        existing_keys.add(specification["record_key"])

    if created_rows:
        review.version += 1
        if columns:
            review.status = "configured"
        record_activity(
            session,
            review,
            activity_type="working_set_composed",
            actor_user_id=user_id,
            target_type="review",
            target_id=review.id,
            summary=f"Composed {created_rows} Tabular subject(s) from admitted Deal state",
            metadata={
                "source_strategy": review.source_strategy,
                "linked_sources": linked_sources,
                "unresolved_documents": unresolved_documents,
            },
        )
    return TabularCompositionResult(
        created_rows=created_rows,
        linked_sources=linked_sources,
        created_cells=created_cells,
        unresolved_documents=unresolved_documents,
    )


async def build_tabular_output_context(
    session: AsyncSession,
    review: DealTabularReviewRow,
) -> dict[str, Any]:
    """Create the governed schedule snapshot consumed by professional production."""
    columns = list(
        (
            await session.scalars(
                select(DealTabularColumnRow)
                .where(
                    DealTabularColumnRow.review_id == review.id,
                )
                .order_by(DealTabularColumnRow.position)
            )
        ).all()
    )
    rows = list(
        (
            await session.scalars(
                select(DealTabularSubjectRow)
                .where(
                    DealTabularSubjectRow.review_id == review.id,
                )
                .order_by(DealTabularSubjectRow.position)
            )
        ).all()
    )
    cells = list(
        (
            await session.scalars(
                select(DealTabularCellRow).where(
                    DealTabularCellRow.review_id == review.id,
                )
            )
        ).all()
    )
    evidence_records = await load_cell_evidence_rows(
        session,
        [cell.id for cell in cells],
    )
    evidence_by_cell: dict[str, list[dict[str, Any]]] = {}
    for source, document, vault_file in evidence_records:
        evidence_by_cell.setdefault(source.cell_id, []).append(
            {
                "deal_document_id": document.id,
                "vault_file_id": vault_file.id,
                "filename": vault_file.filename,
                "document_kind": document.document_kind,
                "page_number": source.page_number,
                "sheet_name": source.sheet_name,
                "table_name": source.table_name,
                "row_label": source.row_label,
                "column_label": source.column_label,
                "cell_range": source.cell_range,
                "bounding_box": source.bounding_box,
                "source_locator": dict(source.source_locator or {}),
                "quoted_text": source.quoted_text,
                "source_hash": source.source_hash,
            }
        )
    cells_by_position = {(cell.row_id, cell.column_id): cell for cell in cells}
    standard_evaluations = await evaluate_tabular_standards(
        session,
        review=review,
        rows=rows,
        columns=columns,
        cells=cells,
    )
    exceptions: list[dict[str, Any]] = [
        {
            "type": "firm_standard",
            "row_id": evaluation["row_id"],
            "column_id": evaluation["column_id"],
            "cell_id": evaluation["cell_id"],
            "policy_version_id": evaluation["policy_version_id"],
            "rule_id": evaluation["rule_id"],
            "message": evaluation["message"],
        }
        for evaluation in standard_evaluations
        if evaluation["severity"] == "blocking"
        and evaluation["status"] in {"failed", "requires_exception_approval", "not_evaluated"}
    ]
    schedule_rows = []
    for row in rows:
        values: dict[str, Any] = {}
        row_sources: dict[str, list[dict[str, Any]]] = {}
        for column in columns:
            cell = cells_by_position.get((row.id, column.id))
            if cell is None:
                if column.is_required:
                    exceptions.append(
                        {
                            "type": "missing_required_cell",
                            "row_id": row.id,
                            "column_id": column.id,
                            "message": f"{column.label} is required for {row.label}",
                        }
                    )
                values[column.key] = None
                continue
            values[column.key] = cell.value
            cell_sources = [
                *evidence_by_cell.get(cell.id, []),
                *list(cell.provenance_sources or []),
            ]
            if cell_sources:
                row_sources[column.key] = cell_sources
            if cell.execution_status in {"failed", "stale"} or cell.is_stale:
                exceptions.append(
                    {
                        "type": cell.execution_status,
                        "row_id": row.id,
                        "column_id": column.id,
                        "cell_id": cell.id,
                        "message": cell.error or f"{column.label} is {cell.execution_status}",
                    }
                )
            if cell.flag:
                exceptions.append(
                    {
                        "type": "flagged",
                        "flag": cell.flag,
                        "row_id": row.id,
                        "column_id": column.id,
                        "cell_id": cell.id,
                        "message": f"{column.label} is flagged {cell.flag}",
                    }
                )
            if cell.review_status == "rejected":
                exceptions.append(
                    {
                        "type": "rejected",
                        "row_id": row.id,
                        "column_id": column.id,
                        "cell_id": cell.id,
                        "message": f"{column.label} was rejected",
                    }
                )
            if column.is_required and cell.value is None:
                exceptions.append(
                    {
                        "type": "missing_required_value",
                        "row_id": row.id,
                        "column_id": column.id,
                        "cell_id": cell.id,
                        "message": f"{column.label} is required for {row.label}",
                    }
                )
        if row.flag or row.review_status == "rejected":
            exceptions.append(
                {
                    "type": "row_attention",
                    "row_id": row.id,
                    "flag": row.flag,
                    "message": f"{row.label} requires attention",
                }
            )
        schedule_rows.append(
            {
                "row_id": row.id,
                "record_key": row.record_key,
                "label": row.label,
                "subject_type": row.subject_type,
                "subject_id": row.subject_id,
                "values": values,
                "sources": row_sources,
            }
        )
    open_comments = list(
        (
            await session.scalars(
                select(DealTabularCommentRow)
                .where(
                    DealTabularCommentRow.review_id == review.id,
                    DealTabularCommentRow.status == "open",
                )
                .order_by(DealTabularCommentRow.created_at)
            )
        ).all()
    )
    exceptions.extend(
        {
            "type": "open_comment",
            "comment_id": comment.id,
            "row_id": comment.row_id,
            "column_id": comment.column_id,
            "cell_id": comment.cell_id,
            "message": comment.body,
        }
        for comment in open_comments
    )

    rankings: dict[str, list[dict[str, Any]]] = {}
    for column in columns:
        direction = str((column.format_config or {}).get("ranking") or "")
        if direction not in {"higher", "lower"}:
            continue
        ranked: list[dict[str, Any]] = []
        for row in rows:
            cell = cells_by_position.get((row.id, column.id))
            if cell is None or cell.value is None:
                continue
            try:
                numeric_value = float(_decimal(cell.value))
            except TabularDomainError:
                continue
            ranked.append(
                {
                    "row_id": row.id,
                    "label": row.label,
                    "value": numeric_value,
                    "display_value": cell.display_value,
                }
            )
        ranked.sort(
            key=lambda ranked_item: float(ranked_item["value"]),
            reverse=direction == "higher",
        )
        rankings[column.key] = [{**item, "rank": position} for position, item in enumerate(ranked, start=1)]

    accepted_snapshot_current = bool(
        review.status == "accepted"
        and review.accepted_at is not None
        and int((review.acceptance_snapshot or {}).get("review_version") or -1) == review.version
    )
    return {
        "type": "tabular_schedule",
        "review_id": review.id,
        "deal_id": review.deal_id,
        "title": review.title,
        "purpose": review.purpose,
        "instructions": review.instructions,
        "review_version": review.version,
        "row_subject_type": review.row_subject_type,
        "columns": [
            {
                "column_id": column.id,
                "key": column.key,
                "label": column.label,
                "data_type": column.data_type,
                "mode": column.mode,
                "is_required": column.is_required,
                "format": column.format_config or {},
            }
            for column in columns
        ],
        "rows": schedule_rows,
        "rankings": rankings,
        "firm_standard_evaluations": standard_evaluations,
        "exceptions": exceptions,
        "production_ready": accepted_snapshot_current and not exceptions,
        "acceptance": {
            "status": review.status,
            "accepted_by_user_id": review.accepted_by_user_id,
            "accepted_at": review.accepted_at.isoformat() if review.accepted_at else None,
            "note": review.acceptance_note,
            "snapshot": review.acceptance_snapshot or {},
            "is_current": accepted_snapshot_current,
        },
    }


async def evaluate_tabular_standards(
    session: AsyncSession,
    *,
    review: DealTabularReviewRow,
    rows: list[DealTabularSubjectRow] | None = None,
    columns: list[DealTabularColumnRow] | None = None,
    cells: list[DealTabularCellRow] | None = None,
) -> list[dict[str, Any]]:
    """Apply active versioned Firm Standards to explicitly mapped columns."""
    from cyrenza.cre.firm_policy import (
        active_policy_versions_for_deal,
        evaluate_policy_value,
    )

    deal = await session.get(DealRow, review.deal_id)
    if deal is None:
        return []
    versions = await active_policy_versions_for_deal(session, deal=deal)
    if not versions:
        return []
    version_ids = [version.id for version in versions]
    rules = list(
        (
            await session.scalars(
                select(FirmPolicyRuleRow)
                .where(
                    FirmPolicyRuleRow.policy_version_id.in_(version_ids),
                    FirmPolicyRuleRow.rule_type.in_(
                        {
                            "threshold",
                            "prohibited_condition",
                            "escalation_trigger",
                        }
                    ),
                )
                .order_by(FirmPolicyRuleRow.position)
            )
        ).all()
    )
    if not rules:
        return []
    rows = (
        rows
        if rows is not None
        else list(
            (
                await session.scalars(select(DealTabularSubjectRow).where(DealTabularSubjectRow.review_id == review.id))
            ).all()
        )
    )
    columns = (
        columns
        if columns is not None
        else list(
            (
                await session.scalars(select(DealTabularColumnRow).where(DealTabularColumnRow.review_id == review.id))
            ).all()
        )
    )
    cells = (
        cells
        if cells is not None
        else list(
            (await session.scalars(select(DealTabularCellRow).where(DealTabularCellRow.review_id == review.id))).all()
        )
    )
    row_by_id = {row.id: row for row in rows}
    mapped_columns: dict[str, tuple[DealTabularColumnRow, set[str]]] = {}
    for column in columns:
        config = column.format_config or {}
        paths = set(str(item) for item in config.get("firm_policy_paths") or [])
        if config.get("firm_policy_path"):
            paths.add(str(config["firm_policy_path"]))
        if paths:
            mapped_columns[column.id] = (column, paths)
    evaluations: list[dict[str, Any]] = []
    version_by_id = {version.id: version for version in versions}
    for cell in cells:
        mapped = mapped_columns.get(cell.column_id)
        row = row_by_id.get(cell.row_id)
        if mapped is None or row is None:
            continue
        column, paths = mapped
        for rule in rules:
            definition = rule.definition or {}
            if str(definition.get("path") or "") not in paths:
                continue
            if cell.execution_status not in {"completed", "not_applicable"} or cell.is_stale:
                status = "not_evaluated"
                matched = False
            else:
                matched = evaluate_policy_value(
                    cell.value,
                    str(definition["operator"]),
                    definition.get("value"),
                )
                if rule.rule_type == "prohibited_condition":
                    status = "failed" if matched else "passed"
                elif rule.rule_type == "escalation_trigger":
                    status = "requires_exception_approval" if matched else "passed"
                else:
                    status = "passed" if matched else "failed"
            message = (
                rule.failure_message
                if status in {"failed", "requires_exception_approval"}
                else (
                    "The mapped Tabular value is not ready for Firm Standard evaluation."
                    if status == "not_evaluated"
                    else "Firm Standard requirement passed."
                )
            )
            evaluations.append(
                {
                    "policy_version_id": rule.policy_version_id,
                    "policy_version": version_by_id[rule.policy_version_id].version,
                    "rule_id": rule.id,
                    "rule_code": rule.rule_code,
                    "rule_type": rule.rule_type,
                    "severity": rule.severity,
                    "title": rule.title,
                    "status": status,
                    "message": message,
                    "actual": cell.value,
                    "expected": definition.get("value"),
                    "operator": definition.get("operator"),
                    "path": definition.get("path"),
                    "row_id": row.id,
                    "row_label": row.label,
                    "column_id": column.id,
                    "column_key": column.key,
                    "cell_id": cell.id,
                    "exception_permitted": rule.exception_permitted,
                    "required_approval_role": rule.required_approval_role,
                }
            )
    return evaluations


async def attach_review_context_source(
    session: AsyncSession,
    review: DealTabularReviewRow,
    *,
    user_id: str,
    source_type: str,
    source_id: str,
    label: str,
    excerpt: str,
    citation_marker: str | None,
    detail: dict[str, Any] | None = None,
    row_id: str | None = None,
) -> dict[str, Any]:
    """Attach a verified enrichment result without admitting it as Deal evidence."""
    if source_type not in {
        "vault",
        "firm_intelligence",
        "deal",
        "property",
        "precedent",
        "performance_learning",
        "web",
        "costar",
    }:
        raise TabularDomainError("Unsupported Tabular context source type")
    if row_id is not None:
        target_row = await session.scalar(
            select(DealTabularSubjectRow).where(
                DealTabularSubjectRow.id == row_id,
                DealTabularSubjectRow.review_id == review.id,
            )
        )
        if target_row is None:
            raise TabularDomainError("Context row does not belong to this Review")
    sources = list(review.context_sources or [])
    existing = next(
        (
            item
            for item in sources
            if item.get("source_type") == source_type
            and item.get("source_id") == source_id
            and item.get("row_id") == row_id
        ),
        None,
    )
    if existing is not None:
        return existing
    if len(sources) >= 500:
        raise TabularDomainError("A Tabular Review cannot exceed 500 context sources")
    if len(excerpt) > 50_000:
        raise TabularDomainError(
            "Tabular context exceeds the governed source limit; attach exact "
            "passages or split the source instead of silently truncating it"
        )
    source = {
        "context_id": str(uuid.uuid4()),
        "source_type": source_type,
        "source_id": source_id[:500],
        "row_id": row_id,
        "label": label[:255],
        "excerpt": excerpt,
        "citation_marker": citation_marker,
        "detail": detail or {},
        "attached_by_user_id": user_id,
        "attached_at": utcnow().isoformat(),
    }
    sources.append(source)
    review.context_sources = sources
    review.version += 1
    review.status = "needs_review" if review.status == "accepted" else review.status
    review.accepted_by_user_id = None
    review.accepted_at = None
    review.acceptance_snapshot = {}

    columns = list(
        (
            await session.scalars(
                select(DealTabularColumnRow).where(
                    DealTabularColumnRow.review_id == review.id,
                )
            )
        ).all()
    )
    affected_columns = [
        column.id
        for column in columns
        if source_type in set((column.format_config or {}).get("context_source_types") or [])
    ]
    if affected_columns:
        statement = update(DealTabularCellRow).where(
            DealTabularCellRow.review_id == review.id,
            DealTabularCellRow.column_id.in_(affected_columns),
            DealTabularCellRow.is_locked.is_(False),
        )
        if row_id:
            statement = statement.where(DealTabularCellRow.row_id == row_id)
        await session.execute(statement.values(is_stale=True, execution_status="stale"))
    record_activity(
        session,
        review,
        activity_type="context_source_attached",
        actor_user_id=user_id,
        target_type="review",
        target_id=review.id,
        summary=f"Attached {source_type.replace('_', ' ')} context: {label}",
        metadata={
            "context_id": source["context_id"],
            "source_type": source_type,
            "source_id": source_id,
            "row_id": row_id,
        },
    )
    return source


async def _source_payloads(
    session: AsyncSession,
    row_id: str,
    column: DealTabularColumnRow,
) -> list[dict[str, Any]]:
    from cyrenza.cre.document_structure import (
        REPRESENTATION_VERSION,
        canonical_from_row,
        citable_nodes,
        create_or_replace_structure,
    )

    records = (
        await session.execute(
            select(DealTabularRowSourceRow, DealDocumentRow, VaultFileRow)
            .join(DealDocumentRow, DealDocumentRow.id == DealTabularRowSourceRow.deal_document_id)
            .join(VaultFileRow, VaultFileRow.id == DealDocumentRow.vault_file_id)
            .where(
                DealTabularRowSourceRow.row_id == row_id,
                VaultFileRow.deleted_at.is_(None),
                VaultFileRow.status == "ready",
            )
            .order_by(DealTabularRowSourceRow.position)
        )
    ).all()
    payloads = []
    for source, document, vault_file in records:
        if source.source_hash and vault_file.content_hash and source.source_hash != vault_file.content_hash:
            raise TabularDomainError(
                f"Source version changed for {vault_file.filename}; relink or confirm the current version"
            )
        structure_row = (
            await session.scalar(
                select(VaultDocumentStructureRow).where(
                    VaultDocumentStructureRow.vault_file_id == vault_file.id,
                    VaultDocumentStructureRow.representation_version == REPRESENTATION_VERSION,
                    VaultDocumentStructureRow.source_hash == vault_file.content_hash,
                )
            )
            if vault_file.content_hash
            else None
        )
        if structure_row is None:
            structure_row, canonical = await create_or_replace_structure(
                session,
                file_row=vault_file,
            )
        else:
            canonical = canonical_from_row(structure_row)
        if canonical.status != "complete":
            raise TabularDomainError(
                f"{vault_file.filename} has {canonical.status} structural coverage; "
                "Tabular will not silently execute against incomplete evidence"
            )
        nodes = citable_nodes(canonical)
        if not nodes:
            raise TabularDomainError(f"{vault_file.filename} contains no citeable document structure")
        for node in nodes:
            payloads.append(
                {
                    "source_key": f"deal_document:{document.id}:node:{node['node_id']}",
                    "source_type": "deal_document",
                    "source_id": document.id,
                    "deal_document_id": document.id,
                    "filename": vault_file.filename,
                    "content": node["content"],
                    "source_hash": canonical.source_hash,
                    "citation_marker": None,
                    "source_locator": {
                        **dict(node.get("locator") or {}),
                        "node_id": node["node_id"],
                        "node_kind": node["kind"],
                        "node_hash": node.get("source_hash"),
                    },
                    "source_role": source.source_role,
                }
            )
    requested_context_types = set((column.format_config or {}).get("context_source_types") or [])
    if requested_context_types:
        row = await session.get(DealTabularSubjectRow, row_id)
        review = await session.get(DealTabularReviewRow, row.review_id) if row is not None else None
        for source in list(review.context_sources or []) if review is not None else []:
            if source.get("source_type") not in requested_context_types:
                continue
            if source.get("row_id") not in {None, row_id}:
                continue
            excerpt = str(source.get("excerpt") or "")
            if not excerpt:
                continue
            chunks = [excerpt[position : position + 10_000] for position in range(0, len(excerpt), 10_000)]
            for index, chunk in enumerate(chunks, start=1):
                payloads.append(
                    {
                        "source_key": (f"{source['source_type']}:{source['source_id']}:part:{index}"),
                        "source_type": source["source_type"],
                        "source_id": source["source_id"],
                        "deal_document_id": None,
                        "filename": source.get("label") or source["source_id"],
                        "content": chunk,
                        "source_hash": (source.get("detail") or {}).get("content_hash"),
                        "citation_marker": source.get("citation_marker"),
                        "source_locator": {
                            **dict(source.get("detail") or {}),
                            "context_id": source.get("context_id"),
                            "part": index,
                            "part_count": len(chunks),
                        },
                        "detail": source.get("detail") or {},
                    }
                )
    return payloads


async def _dependency_source_payloads(
    session: AsyncSession,
    dependency_cells: list[DealTabularCellRow],
) -> list[dict[str, Any]]:
    evidence_rows = await load_cell_evidence_rows(
        session,
        [cell.id for cell in dependency_cells],
    )
    payloads: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for source, document, vault_file in evidence_rows:
        quote = str(source.quoted_text or "")
        key = ("deal_document", document.id, quote)
        if key in seen:
            continue
        seen.add(key)
        payloads.append(
            {
                "source_key": f"deal_document:{document.id}",
                "source_type": "deal_document",
                "source_id": document.id,
                "deal_document_id": document.id,
                "filename": vault_file.filename,
                "content": quote,
                "source_hash": source.source_hash or vault_file.content_hash,
                "source_locator": dict(source.source_locator or {}),
                "citation_marker": None,
                "page_number": source.page_number,
                "sheet_name": source.sheet_name,
                "table_name": source.table_name,
                "row_label": source.row_label,
                "column_label": source.column_label,
                "cell_range": source.cell_range,
                "quoted_text": quote,
            }
        )
    for cell in dependency_cells:
        for source in list(cell.provenance_sources or []):
            source_type = str(source.get("source_type") or "")
            source_id = str(source.get("source_id") or "")
            quote = str(source.get("quoted_text") or "")
            key = (source_type, source_id, quote)
            if not source_type or not source_id or key in seen:
                continue
            seen.add(key)
            payloads.append(
                {
                    **source,
                    "source_key": source.get("source_key") or f"{source_type}:{source_id}",
                    "filename": source.get("label") or source_id,
                    "content": quote,
                }
            )
    return payloads


async def _record_revision(
    session: AsyncSession,
    cell: DealTabularCellRow,
    *,
    value: Any,
    reason: str,
    user_id: str | None,
) -> None:
    next_revision = cell.revision_number + 1
    session.add(
        DealTabularCellRevisionRow(
            tenant_id=cell.tenant_id,
            workspace_id=cell.workspace_id,
            deal_id=cell.deal_id,
            review_id=cell.review_id,
            cell_id=cell.id,
            revision_number=next_revision,
            previous_value=cell.value,
            value=value,
            reason=reason,
            changed_by_user_id=user_id,
        )
    )
    cell.revision_number = next_revision


async def mark_dependents_stale(
    session: AsyncSession,
    *,
    review_id: str,
    source_column_id: str,
    row_id: str,
) -> int:
    columns = list(
        (await session.scalars(select(DealTabularColumnRow).where(DealTabularColumnRow.review_id == review_id))).all()
    )
    children: dict[str, set[str]] = {}
    for column in columns:
        for dependency_id in column.dependency_column_ids or []:
            children.setdefault(dependency_id, set()).add(column.id)

    dependent_ids: set[str] = set()
    pending = list(children.get(source_column_id, set()))
    while pending:
        column_id = pending.pop()
        if column_id in dependent_ids:
            continue
        dependent_ids.add(column_id)
        pending.extend(children.get(column_id, set()))
    if not dependent_ids:
        return 0
    result = await session.execute(
        update(DealTabularCellRow)
        .where(
            DealTabularCellRow.row_id == row_id,
            DealTabularCellRow.column_id.in_(sorted(dependent_ids)),
            DealTabularCellRow.is_locked.is_(False),
        )
        .values(is_stale=True, execution_status="stale")
    )
    return int(getattr(result, "rowcount", 0) or 0)


async def execute_run(
    session: AsyncSession,
    run_id: str,
    *,
    executor: CellExecutor = default_cell_executor,
    concurrency: int = 4,
    event_callback: RunEventCallback | None = None,
) -> DealTabularRunRow:
    """Execute a queued run, preserving locked cells and replayable progress."""
    run = await session.scalar(select(DealTabularRunRow).where(DealTabularRunRow.id == run_id).with_for_update())
    if run is None:
        raise TabularDomainError("Tabular run not found")
    if run.status in TABULAR_RUN_TERMINAL:
        return run
    if run.status == "running":
        return run
    review = await session.get(DealTabularReviewRow, run.review_id)
    if review is None:
        raise TabularDomainError("Tabular Review not found")
    previous_review_status = review.status
    run.status = "running"
    run.started_at = utcnow()
    review.status = "running"
    started_payload = {"total_cells": run.total_cells}
    await append_run_event(session, run, "run_started", started_payload)
    await session.commit()
    await _notify_run_event(event_callback, "run_started", started_payload)

    columns = list(
        (
            await session.scalars(
                select(DealTabularColumnRow)
                .where(DealTabularColumnRow.review_id == run.review_id)
                .order_by(DealTabularColumnRow.position)
            )
        ).all()
    )
    columns = order_columns_by_dependencies(columns)
    rows = list(
        (
            await session.scalars(
                select(DealTabularSubjectRow)
                .where(DealTabularSubjectRow.review_id == run.review_id)
                .order_by(DealTabularSubjectRow.position)
            )
        ).all()
    )
    if run.target_column_ids:
        wanted = set(run.target_column_ids)
        columns = [column for column in columns if column.id in wanted]
    if run.target_row_ids:
        wanted_rows = set(run.target_row_ids)
        rows = [row for row in rows if row.id in wanted_rows]
    rows_by_id = {row.id: row for row in rows}

    semaphore = asyncio.Semaphore(max(1, min(concurrency, 16)))
    work: list[tuple[DealTabularSubjectRow, DealTabularColumnRow, DealTabularCellRow]] = []
    for row in rows:
        for column in columns:
            cell = await session.scalar(
                select(DealTabularCellRow).where(
                    DealTabularCellRow.row_id == row.id,
                    DealTabularCellRow.column_id == column.id,
                )
            )
            if cell is None:
                cell = DealTabularCellRow(
                    tenant_id=run.tenant_id,
                    workspace_id=run.workspace_id,
                    deal_id=run.deal_id,
                    review_id=run.review_id,
                    row_id=row.id,
                    column_id=column.id,
                )
                session.add(cell)
                await session.flush()
            if cell.is_locked or column.mode == "manual":
                run.skipped_cells += 1
                continue
            cell.execution_status = "queued"
            cell.error = None
            work.append((row, column, cell))
    run.total_cells = len(work) + run.skipped_cells
    await session.commit()

    async def perform(
        row: DealTabularSubjectRow,
        column: DealTabularColumnRow,
        cell: DealTabularCellRow,
        sources: list[dict[str, Any]],
        dependency_values: dict[str, Any],
        dependency_sources: list[dict[str, Any]],
        preparation_error: Exception | None,
    ) -> tuple[str, dict[str, Any] | Exception]:
        async with semaphore:
            try:
                if preparation_error is not None:
                    raise preparation_error
                if column.mode == "deterministic_calculation":
                    value = execute_calculation(column.calculation or {}, dependency_values)
                    result = {
                        "value": value,
                        "display_value": str(value),
                        "confidence": 1.0,
                        "basis": "Deterministic CRE calculation",
                        "sources": [
                            {
                                key: source.get(key)
                                for key in (
                                    "source_key",
                                    "deal_document_id",
                                    "page_number",
                                    "sheet_name",
                                    "table_name",
                                    "row_label",
                                    "column_label",
                                    "cell_range",
                                    "quoted_text",
                                )
                                if source.get(key) is not None
                            }
                            for source in dependency_sources
                        ],
                    }
                    return cell.id, validate_cell_result(
                        column,
                        result,
                        dependency_sources,
                    )
                if column.mode == "conditional" and not conditions_match(
                    list(column.conditions or []),
                    dependency_values,
                ):
                    return cell.id, {
                        "value": None,
                        "display_value": None,
                        "confidence": 1.0,
                        "basis": "Condition did not apply",
                        "sources": [],
                        "not_applicable": True,
                    }
                if not sources:
                    raise TabularDomainError("This row has no readable Deal sources")
                result = await executor(column, row, sources, dependency_values)
                return cell.id, validate_cell_result(column, result, sources)
            # rationale: provider and storage adapters can raise heterogeneous errors;
            # every cell failure is persisted without aborting the remaining Review.
            except Exception as exc:
                return cell.id, exc

    # Load dependencies and sources sequentially because AsyncSession is not concurrency
    # safe, then parallelise only the expensive provider calls. Columns remain ordered so
    # chained calculations always observe the preceding column's committed result.
    for column in columns:
        batch = [item for item in work if item[1].id == column.id]
        if not batch:
            continue
        for _, _, cell in batch:
            cell.execution_status = "running"
        await session.commit()
        prepared = []
        for row, batch_column, cell in batch:
            dependency_cells = list(
                (
                    await session.scalars(
                        select(DealTabularCellRow).where(
                            DealTabularCellRow.row_id == row.id,
                            DealTabularCellRow.column_id.in_(
                                batch_column.dependency_column_ids or ["-"],
                            ),
                        )
                    )
                ).all()
            )
            dependency_values = {item.column_id: item.value for item in dependency_cells}
            dependency_sources = await _dependency_source_payloads(
                session,
                dependency_cells,
            )
            sources = []
            preparation_error = None
            if batch_column.mode not in {"deterministic_calculation"}:
                try:
                    sources = await _source_payloads(session, row.id, batch_column)
                # rationale: source readers span PDF, Office and object-storage adapters;
                # the durable cell error is the contract when any adapter fails.
                except Exception as exc:
                    preparation_error = exc
            prepared.append(
                (
                    row,
                    batch_column,
                    cell,
                    sources,
                    dependency_values,
                    dependency_sources,
                    preparation_error,
                )
            )
        results = await asyncio.gather(*(perform(*item) for item in prepared))
        batch_notifications: list[tuple[str, dict[str, Any]]] = []
        for cell_id, result in results:
            await session.refresh(run)
            if run.status == "cancelled":
                await append_run_event(session, run, "run_cancelled", {})
                await session.commit()
                await _notify_run_event(event_callback, "run_cancelled", {})
                return run
            cell = await session.get(DealTabularCellRow, cell_id)
            if cell is None or cell.is_locked:
                run.skipped_cells += 1
                continue
            if isinstance(result, Exception):
                if isinstance(result, TabularConflictError):
                    await _upsert_tabular_conflict(
                        session,
                        run=run,
                        row=rows_by_id[cell.row_id],
                        column=column,
                        conflict=result,
                    )
                cell.execution_status = "failed"
                cell.error = str(result)[:4000]
                run.failed_cells += 1
                failure_payload = {
                    "cell_id": cell.id,
                    "row_id": cell.row_id,
                    "column_id": cell.column_id,
                    "error": cell.error,
                    "failed_cells": run.failed_cells,
                    "completed_cells": run.completed_cells,
                    "total_cells": run.total_cells,
                }
                await append_run_event(session, run, "cell_failed", failure_payload)
                batch_notifications.append(("cell_failed", failure_payload))
                continue
            await _resolve_tabular_conflict(
                session,
                deal_id=run.deal_id,
                row=rows_by_id[cell.row_id],
                column=column,
            )
            await _record_revision(
                session,
                cell,
                value=result.get("value"),
                reason="Tabular run",
                user_id=run.created_by_user_id,
            )
            cell.value = result.get("value")
            cell.display_value = result.get("display_value")
            cell.confidence = result.get("confidence")
            cell.basis = result.get("basis")
            cell.provenance_sources = [
                evidence for evidence in result.get("sources") or [] if not evidence.get("deal_document_id")
            ]
            cell.error = None
            cell.is_stale = False
            cell.promoted_field_id = None
            cell.execution_status = "not_applicable" if result.get("not_applicable") else "completed"
            cell.review_status = "unreviewed"
            await session.execute(
                delete(DealTabularCellSourceRow).where(
                    DealTabularCellSourceRow.cell_id == cell.id,
                )
            )
            for evidence in result.get("sources") or []:
                if not evidence.get("deal_document_id"):
                    continue
                session.add(
                    DealTabularCellSourceRow(
                        tenant_id=cell.tenant_id,
                        workspace_id=cell.workspace_id,
                        deal_id=cell.deal_id,
                        review_id=cell.review_id,
                        cell_id=cell.id,
                        deal_document_id=str(evidence["deal_document_id"]),
                        page_number=evidence.get("page_number"),
                        sheet_name=evidence.get("sheet_name"),
                        table_name=evidence.get("table_name"),
                        row_label=evidence.get("row_label"),
                        column_label=evidence.get("column_label"),
                        cell_range=evidence.get("cell_range"),
                        bounding_box=evidence.get("bounding_box"),
                        source_locator=dict(evidence.get("source_locator") or {}),
                        quoted_text=str(evidence.get("quoted_text") or "")[:4000] or None,
                        source_hash=evidence.get("source_hash"),
                    )
                )
            await mark_dependents_stale(
                session,
                review_id=run.review_id,
                source_column_id=cell.column_id,
                row_id=cell.row_id,
            )
            run.completed_cells += 1
            completed_payload = {
                "cell_id": cell.id,
                "row_id": cell.row_id,
                "column_id": cell.column_id,
                "completed_cells": run.completed_cells,
                "failed_cells": run.failed_cells,
                "total_cells": run.total_cells,
            }
            await append_run_event(session, run, "cell_completed", completed_payload)
            batch_notifications.append(("cell_completed", completed_payload))
        await session.commit()
        for event_type, payload in batch_notifications:
            await _notify_run_event(event_callback, event_type, payload)

    run.status = "partial" if run.failed_cells else "completed"
    run.completed_at = utcnow()
    if run.completed_cells:
        review.status = "needs_review"
    elif run.failed_cells:
        review.status = "failed"
    else:
        review.status = previous_review_status
    completed_run_payload = {
        "status": run.status,
        "completed_cells": run.completed_cells,
        "failed_cells": run.failed_cells,
        "skipped_cells": run.skipped_cells,
        "total_cells": run.total_cells,
    }
    deal = await session.get(DealRow, run.deal_id)
    if deal is not None:
        from cyrenza.cre.diligence import sync_material_variance_issues

        await sync_material_variance_issues(
            session,
            deal=deal,
            created_by_user_id=run.created_by_user_id,
        )
    await append_run_event(session, run, "run_completed", completed_run_payload)
    await session.commit()
    await _notify_run_event(event_callback, "run_completed", completed_run_payload)
    return run


async def fail_run(
    session: AsyncSession,
    run_id: str,
    error: BaseException,
) -> DealTabularRunRow | None:
    """Move an unexpected background failure into a durable terminal state."""
    run = await session.get(DealTabularRunRow, run_id)
    if run is None or run.status in TABULAR_RUN_TERMINAL:
        return run
    run.status = "failed"
    run.error = str(error)[:4000]
    run.completed_at = utcnow()
    review = await session.get(DealTabularReviewRow, run.review_id)
    if review is not None:
        review.status = "failed"
    await append_run_event(session, run, "run_failed", {"error": run.error})
    await session.commit()
    return run


def _candidate_source_label(candidate: dict[str, Any]) -> str:
    sources = list(candidate.get("sources") or [])
    if not sources:
        return "Admitted source set"
    return ", ".join(
        dict.fromkeys(str(source.get("source_key") or source.get("source_id") or "source") for source in sources)
    )[:160]


async def _upsert_tabular_conflict(
    session: AsyncSession,
    *,
    run: DealTabularRunRow,
    row: DealTabularSubjectRow,
    column: DealTabularColumnRow,
    conflict: TabularConflictError,
) -> DealVarianceRow:
    canonical_key = f"tabular:{row.id}:{column.key}"[:160]
    variance = await session.scalar(
        select(DealVarianceRow).where(
            DealVarianceRow.deal_id == run.deal_id,
            DealVarianceRow.category == "tabular_reconciliation",
            DealVarianceRow.canonical_key == canonical_key,
        )
    )
    left_value = conflict.left.get("value")
    right_value = conflict.right.get("value")
    difference = difference_percent = None
    try:
        left_number, right_number = _decimal(left_value), _decimal(right_value)
        difference = right_number - left_number
        if left_number:
            difference_percent = abs(difference / left_number) * Decimal(100)
    except TabularDomainError:
        pass
    rules = dict((column.format_config or {}).get("reconciliation") or {})
    materiality = str(rules.get("materiality") or "review")
    if materiality not in {"review", "material"}:
        materiality = "review"
    if difference is not None:
        absolute_threshold = rules.get("material_absolute")
        percent_threshold = rules.get("material_percent")
        if (absolute_threshold is not None and abs(difference) >= _decimal(absolute_threshold)) or (
            percent_threshold is not None
            and difference_percent is not None
            and difference_percent >= _decimal(percent_threshold)
        ):
            materiality = "material"
    values = {
        "left_label": _candidate_source_label(conflict.left),
        "right_label": _candidate_source_label(conflict.right),
        "left_value": {"value": left_value, "tabular_cell_id": None},
        "right_value": {"value": right_value, "tabular_cell_id": None},
        "difference_amount": difference,
        "difference_percent": difference_percent,
        "currency": (column.format_config or {}).get("currency"),
        "materiality": materiality,
        "status": "open",
        "resolution": None,
        "resolved_by_user_id": None,
        "resolved_at": None,
    }
    if variance is None:
        variance = DealVarianceRow(
            tenant_id=run.tenant_id,
            deal_id=run.deal_id,
            category="tabular_reconciliation",
            canonical_key=canonical_key,
            **values,
        )
        session.add(variance)
    else:
        for field_name, value in values.items():
            setattr(variance, field_name, value)
    return variance


async def _resolve_tabular_conflict(
    session: AsyncSession,
    *,
    deal_id: str,
    row: DealTabularSubjectRow,
    column: DealTabularColumnRow,
) -> None:
    variance = await session.scalar(
        select(DealVarianceRow).where(
            DealVarianceRow.deal_id == deal_id,
            DealVarianceRow.category == "tabular_reconciliation",
            DealVarianceRow.canonical_key == f"tabular:{row.id}:{column.key}"[:160],
            DealVarianceRow.status == "open",
        )
    )
    if variance is not None:
        variance.status = "resolved"
        variance.resolution = "The latest complete-source Tabular execution reconciled the value."
        variance.resolved_at = utcnow()


async def promote_cell(
    session: AsyncSession,
    cell: DealTabularCellRow,
    *,
    canonical_key: str,
    scope_type: str,
    scope_id: str | None,
    data_type: str,
    unit: str | None,
    currency: str | None,
    user_id: str,
) -> ExtractedFieldRow:
    """Promote only a verified, locked cell into authoritative Deal data."""
    if cell.review_status != "verified" or not cell.is_locked:
        raise TabularDomainError("Only a verified and locked cell can be promoted")
    non_admissible_provenance = [
        source
        for source in list(cell.provenance_sources or [])
        if source.get("source_type") != "professional_correction"
    ]
    if non_admissible_provenance:
        raise TabularDomainError(
            "A context-enriched cell cannot become authoritative Deal evidence until "
            "its non-document provenance is admitted through a supported Deal evidence contract"
        )
    if cell.promoted_field_id:
        promoted = await session.get(ExtractedFieldRow, cell.promoted_field_id)
        if (
            promoted is not None
            and promoted.canonical_key == canonical_key
            and promoted.scope_type == scope_type
            and promoted.scope_id == scope_id
        ):
            return promoted
        raise TabularDomainError("This cell is already promoted; create and verify a new revision before remapping it")
    current = list(
        (
            await session.scalars(
                select(ExtractedFieldRow).where(
                    ExtractedFieldRow.deal_id == cell.deal_id,
                    ExtractedFieldRow.canonical_key == canonical_key,
                    ExtractedFieldRow.scope_type == scope_type,
                    ExtractedFieldRow.scope_id == scope_id,
                    ExtractedFieldRow.is_current.is_(True),
                )
            )
        ).all()
    )
    for existing in current:
        existing.is_current = False
    field = ExtractedFieldRow(
        tenant_id=cell.tenant_id,
        deal_id=cell.deal_id,
        canonical_key=canonical_key,
        scope_type=scope_type,
        scope_id=scope_id,
        value=cell.value,
        display_value=cell.display_value,
        data_type=data_type,
        unit=unit,
        currency=currency,
        confidence=cell.confidence,
        extraction_method="tabular_review",
        review_status="approved",
        supersedes_field_id=current[0].id if current else None,
        is_current=True,
        reviewed_by_user_id=user_id,
        reviewed_at=utcnow(),
    )
    session.add(field)
    await session.flush()
    sources = list(
        (
            await session.scalars(
                select(DealTabularCellSourceRow).where(
                    DealTabularCellSourceRow.cell_id == cell.id,
                )
            )
        ).all()
    )
    for source in sources:
        session.add(
            ExtractedFieldSourceRow(
                tenant_id=cell.tenant_id,
                deal_id=cell.deal_id,
                extracted_field_id=field.id,
                deal_document_id=source.deal_document_id,
                page_number=source.page_number,
                sheet_name=source.sheet_name,
                table_name=source.table_name,
                row_label=source.row_label,
                column_label=source.column_label,
                cell_range=source.cell_range,
                bounding_box=source.bounding_box,
                source_locator=dict(source.source_locator or {}),
                quoted_text=source.quoted_text,
                source_hash=source.source_hash,
            )
        )
    cell.promoted_field_id = field.id
    await session.flush()
    return field


async def export_review_xlsx(session: AsyncSession, review: DealTabularReviewRow) -> bytes:
    """Export the visible grid with professional state, comments, and evidence."""
    columns = list(
        (
            await session.scalars(
                select(DealTabularColumnRow)
                .where(DealTabularColumnRow.review_id == review.id)
                .order_by(DealTabularColumnRow.position)
            )
        ).all()
    )
    rows = list(
        (
            await session.scalars(
                select(DealTabularSubjectRow)
                .where(DealTabularSubjectRow.review_id == review.id)
                .order_by(DealTabularSubjectRow.position)
            )
        ).all()
    )
    cells = list(
        (await session.scalars(select(DealTabularCellRow).where(DealTabularCellRow.review_id == review.id))).all()
    )
    by_pair = {(cell.row_id, cell.column_id): cell for cell in cells}
    sources = list(
        (
            await session.scalars(
                select(DealTabularCellSourceRow).where(DealTabularCellSourceRow.review_id == review.id)
            )
        ).all()
    )
    by_cell: dict[str, list[DealTabularCellSourceRow]] = {}
    for source in sources:
        by_cell.setdefault(source.cell_id, []).append(source)
    comments = list(
        (await session.scalars(select(DealTabularCommentRow).where(DealTabularCommentRow.review_id == review.id))).all()
    )
    revisions = list(
        (
            await session.scalars(
                select(DealTabularCellRevisionRow)
                .where(
                    DealTabularCellRevisionRow.review_id == review.id,
                )
                .order_by(
                    DealTabularCellRevisionRow.cell_id,
                    DealTabularCellRevisionRow.revision_number,
                )
            )
        ).all()
    )
    activities = list(
        (
            await session.scalars(
                select(DealTabularActivityRow)
                .where(
                    DealTabularActivityRow.review_id == review.id,
                )
                .order_by(DealTabularActivityRow.created_at)
            )
        ).all()
    )
    comments_by_cell: dict[str, list[str]] = {}
    for comment in comments:
        if comment.cell_id:
            comments_by_cell.setdefault(comment.cell_id, []).append(f"[{comment.status}] {comment.body}")

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Review"
    sheet.append(["Subject", *[column.label for column in columns]])
    for row in rows:
        displayed_values = []
        for column in columns:
            result_cell = by_pair.get((row.id, column.id))
            displayed_values.append(result_cell.display_value if result_cell else None)
        sheet.append([row.label, *displayed_values])
        excel_row = sheet.max_row
        for index, column in enumerate(columns, start=2):
            cell = by_pair.get((row.id, column.id))
            if cell is None:
                continue
            notes = [
                f"Execution: {cell.execution_status}",
                f"Review: {cell.review_status}",
                f"Confidence: {cell.confidence if cell.confidence is not None else 'n/a'}",
                f"Locked: {'yes' if cell.is_locked else 'no'}",
            ]
            if cell.flag:
                notes.append(f"Flag: {cell.flag}")
            if cell.basis:
                notes.append(f"Basis: {cell.basis}")
            notes.extend(comments_by_cell.get(cell.id, []))
            sheet.cell(excel_row, index).comment = Comment("\n".join(notes), "Cyrenza")

    evidence_sheet = workbook.create_sheet("Evidence")
    evidence_sheet.append(
        [
            "Cell ID",
            "Source type",
            "Source ID",
            "Page",
            "Sheet",
            "Table",
            "Row",
            "Column",
            "Cell",
            "Source locator",
            "Quoted evidence",
            "Source hash",
        ]
    )
    for cell_id, evidence_rows in by_cell.items():
        for source in evidence_rows:
            evidence_sheet.append(
                [
                    cell_id,
                    "deal_document",
                    source.deal_document_id,
                    source.page_number,
                    source.sheet_name,
                    source.table_name,
                    source.row_label,
                    source.column_label,
                    source.cell_range,
                    json.dumps(source.source_locator or {}, default=str),
                    source.quoted_text,
                    source.source_hash,
                ]
            )
    for cell in cells:
        for source in list(cell.provenance_sources or []):
            evidence_sheet.append(
                [
                    cell.id,
                    source.get("source_type"),
                    source.get("source_id"),
                    source.get("page_number"),
                    source.get("sheet_name"),
                    source.get("table_name"),
                    source.get("row_label"),
                    source.get("column_label"),
                    source.get("cell_range"),
                    json.dumps(source.get("source_locator") or {}, default=str),
                    source.get("quoted_text"),
                    source.get("source_hash"),
                ]
            )
    comments_sheet = workbook.create_sheet("Comments")
    comments_sheet.append(
        [
            "Comment ID",
            "Row ID",
            "Column ID",
            "Cell ID",
            "Status",
            "Comment",
            "Created by",
            "Resolved by",
            "Created at",
            "Resolved at",
        ]
    )
    for comment in comments:
        comments_sheet.append(
            [
                comment.id,
                comment.row_id,
                comment.column_id,
                comment.cell_id,
                comment.status,
                comment.body,
                comment.created_by_user_id,
                comment.resolved_by_user_id,
                comment.created_at.isoformat(),
                comment.resolved_at.isoformat() if comment.resolved_at else None,
            ]
        )
    revisions_sheet = workbook.create_sheet("Revisions")
    revisions_sheet.append(
        [
            "Revision ID",
            "Cell ID",
            "Revision",
            "Previous value",
            "Value",
            "Reason",
            "Changed by",
            "Changed at",
        ]
    )
    for revision in revisions:
        revisions_sheet.append(
            [
                revision.id,
                revision.cell_id,
                revision.revision_number,
                json.dumps(revision.previous_value, default=str),
                json.dumps(revision.value, default=str),
                revision.reason,
                revision.changed_by_user_id,
                revision.created_at.isoformat(),
            ]
        )
    activity_sheet = workbook.create_sheet("Activity")
    activity_sheet.append(
        [
            "Activity ID",
            "Type",
            "Target type",
            "Target ID",
            "Summary",
            "Actor",
            "Metadata",
            "Created at",
        ]
    )
    for activity in activities:
        activity_sheet.append(
            [
                activity.id,
                activity.activity_type,
                activity.target_type,
                activity.target_id,
                activity.summary,
                activity.actor_user_id,
                json.dumps(activity.metadata_, default=str),
                activity.created_at.isoformat(),
            ]
        )
    metadata = workbook.create_sheet("Review metadata")
    for key, value in (
        ("Review ID", review.id),
        ("Deal ID", review.deal_id),
        ("Title", review.title),
        ("Purpose", review.purpose),
        ("Instructions", review.instructions),
        ("Status", review.status),
        ("Owner user ID", review.owner_user_id),
        ("Version", review.version),
        ("Exported at", utcnow().isoformat()),
    ):
        metadata.append([key, value])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
