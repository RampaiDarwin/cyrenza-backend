"""Durable, source-linked Tabular Review execution for CRE Deals.

This module owns domain behaviour only.  The router owns HTTP concerns and the
existing native CRE tables remain the authoritative inputs to Analysis unless a
verified Tabular cell is explicitly promoted.
"""
from __future__ import annotations

import asyncio
import calendar
import io
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from openpyxl import Workbook
from openpyxl.comments import Comment
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    DealDocumentRow,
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
    ExtractedFieldRow,
    ExtractedFieldSourceRow,
    VaultFileRow,
)

TABULAR_COLUMN_MODES = frozenset({
    "extraction", "analysis", "classification", "manual",
    "deterministic_calculation", "conditional", "native",
})
TABULAR_DATA_TYPES = frozenset({
    "text", "long_text", "boolean", "integer", "number", "money",
    "percent", "date", "datetime", "area", "rent_per_area", "cap_rate",
    "ltv", "dscr", "debt_yield", "duration", "currency", "enum", "json",
})
TABULAR_ROW_SUBJECT_TYPES = frozenset({
    "document", "document_group", "lease", "tenant", "unit",
    "financial_line", "period", "lender", "bid", "draw", "report", "custom",
})
TABULAR_REVIEW_STATUSES = frozenset({
    "draft", "configured", "running", "needs_review", "ready", "failed",
    "cancelled", "archived",
})
TABULAR_CELL_REVIEW_STATUSES = frozenset({
    "unreviewed", "reviewed", "verified", "rejected",
})
TABULAR_RUN_TERMINAL = frozenset({"completed", "partial", "failed", "cancelled"})


class TabularDomainError(ValueError):
    """A stable domain validation or state-transition error."""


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
        "equals", "not_equals", "is_empty", "is_not_empty", "gt", "gte", "lt", "lte",
    }
    for condition in conditions:
        if not isinstance(condition, dict) or not (
            condition.get("column_id") or condition.get("column_key")
        ):
            raise TabularDomainError("Every condition must reference a dependency column")
        operation = str(condition.get("operator") or "equals")
        if operation not in allowed_condition_operations:
            raise TabularDomainError(f"Unsupported conditional operator: {operation}")


def referenced_columns(
    calculation: dict[str, Any], conditions: list[dict[str, Any]], *, key_name: str,
) -> set[str]:
    """Return column references from a deterministic/conditional definition."""
    references = {
        str(operand[key_name])
        for operand in calculation.get("operands") or []
        if isinstance(operand, dict) and operand.get(key_name)
    }
    references.update(
        str(condition[key_name])
        for condition in conditions
        if isinstance(condition, dict) and condition.get(key_name)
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
                column.id, column.dependency_column_ids or [],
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


_CALCULATION_OPERATIONS = frozenset({
    "add", "subtract", "multiply", "divide", "percent_change", "cap_rate",
    "dscr", "ltv", "debt_yield", "date_add_days", "date_add_months",
})


def validate_calculation(definition: dict[str, Any]) -> None:
    operation = str(definition.get("operation") or "")
    operands = definition.get("operands")
    if operation not in _CALCULATION_OPERATIONS:
        raise TabularDomainError(f"Unsupported deterministic operation: {operation}")
    if not isinstance(operands, list) or not operands:
        raise TabularDomainError("A deterministic calculation requires operands")
    for operand in operands:
        if not isinstance(operand, dict) or not (
            {"column_id", "column_key", "constant"} & set(operand)
        ):
            raise TabularDomainError(
                "Each operand must reference a column_id, column_key, or constant"
            )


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

    numbers = [_decimal(item) for item in operands]
    if operation == "add":
        result = sum(numbers, Decimal(0))
    elif operation == "subtract":
        result = numbers[0] - sum(numbers[1:], Decimal(0))
    elif operation == "multiply":
        result = Decimal(1)
        for number in numbers:
            result *= number
    elif operation == "divide":
        if numbers[1] == 0:
            raise TabularDomainError("Division by zero")
        result = numbers[0] / numbers[1]
    elif operation == "percent_change":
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
    sequence = int((await session.scalar(
        select(func.coalesce(func.max(DealTabularRunEventRow.sequence), 0)).where(
            DealTabularRunEventRow.run_id == run.id,
        )
    )) or 0) + 1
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


async def default_cell_executor(
    column: DealTabularColumnRow,
    row: DealTabularSubjectRow,
    sources: list[dict[str, Any]],
    dependency_values: dict[str, Any],
) -> dict[str, Any]:
    """Execute one non-deterministic cell using the configured live LLM."""
    from cyrenza.llm.providers import BlockDelta, stream_with_fallback
    from cyrenza.llm.registry import resolve_model

    source_text = "\n\n".join(
        f"SOURCE {index + 1} | deal_document_id={source['deal_document_id']} | "
        f"filename={source['filename']}\n{source['content']}"
        for index, source in enumerate(sources)
    )
    prompt = (
        f"CRE review: {column.instruction}\n"
        f"Row subject: {row.label} ({row.subject_type})\n"
        f"Expected data type: {column.data_type}\n"
        f"Dependency values: {json.dumps(dependency_values, default=str)}\n\n"
        f"{source_text[:120000]}\n\n"
        "Return JSON only with keys value, display_value, confidence, basis, sources. "
        "sources must be a list of {deal_document_id,page_number,sheet_name,table_name,"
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
    allowed_documents = {str(source["deal_document_id"]) for source in sources}
    evidence = []
    for source in parsed.get("sources") or []:
        if isinstance(source, dict) and str(source.get("deal_document_id") or "") in allowed_documents:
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


async def load_cell_evidence_rows(
    session: AsyncSession, cell_ids: list[str],
) -> list[tuple[DealTabularCellSourceRow, DealDocumentRow, VaultFileRow]]:
    """Load the typed evidence projection used by the Tabular grid."""
    if not cell_ids:
        return []
    records = (await session.execute(
        select(DealTabularCellSourceRow, DealDocumentRow, VaultFileRow)
        .join(DealDocumentRow, DealDocumentRow.id == DealTabularCellSourceRow.deal_document_id)
        .join(VaultFileRow, VaultFileRow.id == DealDocumentRow.vault_file_id)
        .where(DealTabularCellSourceRow.cell_id.in_(cell_ids))
    )).all()
    return [(source, document, vault_file) for source, document, vault_file in records]


async def load_row_source_rows(
    session: AsyncSession, row_ids: list[str],
) -> list[tuple[DealTabularRowSourceRow, DealDocumentRow, VaultFileRow]]:
    """Load ordered Deal-document sources for the visible Tabular rows."""
    if not row_ids:
        return []
    records = (await session.execute(
        select(DealTabularRowSourceRow, DealDocumentRow, VaultFileRow)
        .join(DealDocumentRow, DealDocumentRow.id == DealTabularRowSourceRow.deal_document_id)
        .join(VaultFileRow, VaultFileRow.id == DealDocumentRow.vault_file_id)
        .where(DealTabularRowSourceRow.row_id.in_(row_ids))
        .order_by(DealTabularRowSourceRow.position)
    )).all()
    return [(source, document, vault_file) for source, document, vault_file in records]


async def _source_payloads(
    session: AsyncSession, row_id: str,
) -> list[dict[str, Any]]:
    from cyrenza.vault.reader import read_file_content

    records = (await session.execute(
        select(DealTabularRowSourceRow, DealDocumentRow, VaultFileRow)
        .join(DealDocumentRow, DealDocumentRow.id == DealTabularRowSourceRow.deal_document_id)
        .join(VaultFileRow, VaultFileRow.id == DealDocumentRow.vault_file_id)
        .where(
            DealTabularRowSourceRow.row_id == row_id,
            VaultFileRow.deleted_at.is_(None),
            VaultFileRow.status == "ready",
        )
        .order_by(DealTabularRowSourceRow.position)
    )).all()
    payloads = []
    for source, document, vault_file in records:
        if (
            source.source_hash
            and vault_file.content_hash
            and source.source_hash != vault_file.content_hash
        ):
            raise TabularDomainError(
                f"Source version changed for {vault_file.filename}; relink or confirm the current version"
            )
        content = await read_file_content(
            vault_file.storage_path,
            vault_file.document_type,
            storage_backend=vault_file.storage_backend,
        )
        payloads.append({
            "deal_document_id": document.id,
            "filename": vault_file.filename,
            "content": content[:50000],
        })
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
    session.add(DealTabularCellRevisionRow(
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
    ))
    cell.revision_number = next_revision


async def mark_dependents_stale(
    session: AsyncSession, *, review_id: str, source_column_id: str, row_id: str,
) -> int:
    dependent_columns = list((await session.scalars(
        select(DealTabularColumnRow).where(DealTabularColumnRow.review_id == review_id)
    )).all())
    dependent_ids = [
        column.id for column in dependent_columns
        if source_column_id in (column.dependency_column_ids or [])
    ]
    if not dependent_ids:
        return 0
    result = await session.execute(
        update(DealTabularCellRow)
        .where(
            DealTabularCellRow.row_id == row_id,
            DealTabularCellRow.column_id.in_(dependent_ids),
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
) -> DealTabularRunRow:
    """Execute a queued run, preserving locked cells and replayable progress."""
    run = await session.scalar(
        select(DealTabularRunRow)
        .where(DealTabularRunRow.id == run_id)
        .with_for_update()
    )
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
    await append_run_event(session, run, "run_started", {"total_cells": run.total_cells})
    await session.commit()

    columns = list((await session.scalars(
        select(DealTabularColumnRow)
        .where(DealTabularColumnRow.review_id == run.review_id)
        .order_by(DealTabularColumnRow.position)
    )).all())
    columns = order_columns_by_dependencies(columns)
    rows = list((await session.scalars(
        select(DealTabularSubjectRow)
        .where(DealTabularSubjectRow.review_id == run.review_id)
        .order_by(DealTabularSubjectRow.position)
    )).all())
    if run.target_column_ids:
        wanted = set(run.target_column_ids)
        columns = [column for column in columns if column.id in wanted]
    if run.target_row_ids:
        wanted_rows = set(run.target_row_ids)
        rows = [row for row in rows if row.id in wanted_rows]

    semaphore = asyncio.Semaphore(max(1, min(concurrency, 16)))
    work: list[tuple[DealTabularSubjectRow, DealTabularColumnRow, DealTabularCellRow]] = []
    for row in rows:
        for column in columns:
            cell = await session.scalar(select(DealTabularCellRow).where(
                DealTabularCellRow.row_id == row.id,
                DealTabularCellRow.column_id == column.id,
            ))
            if cell is None:
                cell = DealTabularCellRow(
                    tenant_id=run.tenant_id, workspace_id=run.workspace_id,
                    deal_id=run.deal_id, review_id=run.review_id,
                    row_id=row.id, column_id=column.id,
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
        preparation_error: Exception | None,
    ) -> tuple[str, dict[str, Any] | Exception]:
        async with semaphore:
            try:
                if preparation_error is not None:
                    raise preparation_error
                if column.mode == "deterministic_calculation":
                    value = execute_calculation(column.calculation or {}, dependency_values)
                    return cell.id, {
                        "value": value, "display_value": str(value), "confidence": 1.0,
                        "basis": "Deterministic CRE calculation", "sources": [],
                    }
                if column.mode == "conditional" and not conditions_match(
                    list(column.conditions or []), dependency_values,
                ):
                    return cell.id, {
                        "value": None, "display_value": None, "confidence": 1.0,
                        "basis": "Condition did not apply", "sources": [], "not_applicable": True,
                    }
                if not sources:
                    raise TabularDomainError("This row has no readable Deal sources")
                return cell.id, await executor(column, row, sources, dependency_values)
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
            dependency_cells = list((await session.scalars(
                select(DealTabularCellRow).where(
                    DealTabularCellRow.row_id == row.id,
                    DealTabularCellRow.column_id.in_(
                        batch_column.dependency_column_ids or ["-"],
                    ),
                )
            )).all())
            dependency_values = {item.column_id: item.value for item in dependency_cells}
            sources = []
            preparation_error = None
            if batch_column.mode not in {"deterministic_calculation"}:
                try:
                    sources = await _source_payloads(session, row.id)
                # rationale: source readers span PDF, Office and object-storage adapters;
                # the durable cell error is the contract when any adapter fails.
                except Exception as exc:
                    preparation_error = exc
            prepared.append((
                row, batch_column, cell, sources, dependency_values, preparation_error,
            ))
        results = await asyncio.gather(*(perform(*item) for item in prepared))
        for cell_id, result in results:
            await session.refresh(run)
            if run.status == "cancelled":
                await append_run_event(session, run, "run_cancelled", {})
                await session.commit()
                return run
            cell = await session.get(DealTabularCellRow, cell_id)
            if cell is None or cell.is_locked:
                run.skipped_cells += 1
                continue
            if isinstance(result, Exception):
                cell.execution_status = "failed"
                cell.error = str(result)[:4000]
                run.failed_cells += 1
                await append_run_event(session, run, "cell_failed", {
                    "cell_id": cell.id, "row_id": cell.row_id,
                    "column_id": cell.column_id, "error": cell.error,
                })
                continue
            await _record_revision(
                session, cell, value=result.get("value"),
                reason="Tabular run", user_id=run.created_by_user_id,
            )
            cell.value = result.get("value")
            cell.display_value = result.get("display_value")
            cell.confidence = result.get("confidence")
            cell.basis = result.get("basis")
            cell.error = None
            cell.is_stale = False
            cell.promoted_field_id = None
            cell.execution_status = (
                "not_applicable" if result.get("not_applicable") else "completed"
            )
            cell.review_status = "unreviewed"
            await session.execute(delete(DealTabularCellSourceRow).where(
                DealTabularCellSourceRow.cell_id == cell.id,
            ))
            for evidence in result.get("sources") or []:
                session.add(DealTabularCellSourceRow(
                    tenant_id=cell.tenant_id, workspace_id=cell.workspace_id,
                    deal_id=cell.deal_id, review_id=cell.review_id, cell_id=cell.id,
                    deal_document_id=str(evidence["deal_document_id"]),
                    page_number=evidence.get("page_number"),
                    sheet_name=evidence.get("sheet_name"),
                    table_name=evidence.get("table_name"),
                    row_label=evidence.get("row_label"),
                    column_label=evidence.get("column_label"),
                    cell_range=evidence.get("cell_range"),
                    quoted_text=str(evidence.get("quoted_text") or "")[:4000] or None,
                    source_hash=evidence.get("source_hash"),
                ))
            await mark_dependents_stale(
                session, review_id=run.review_id,
                source_column_id=cell.column_id, row_id=cell.row_id,
            )
            run.completed_cells += 1
            await append_run_event(session, run, "cell_completed", {
                "cell_id": cell.id, "row_id": cell.row_id,
                "column_id": cell.column_id,
                "completed_cells": run.completed_cells,
                "total_cells": run.total_cells,
            })
        await session.commit()

    run.status = "partial" if run.failed_cells else "completed"
    run.completed_at = utcnow()
    if run.completed_cells:
        review.status = "needs_review"
    elif run.failed_cells:
        review.status = "failed"
    else:
        review.status = previous_review_status
    await append_run_event(session, run, "run_completed", {
        "status": run.status, "completed_cells": run.completed_cells,
        "failed_cells": run.failed_cells, "skipped_cells": run.skipped_cells,
    })
    await session.commit()
    return run


async def fail_run(
    session: AsyncSession, run_id: str, error: BaseException,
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
    if cell.promoted_field_id:
        promoted = await session.get(ExtractedFieldRow, cell.promoted_field_id)
        if (
            promoted is not None
            and promoted.canonical_key == canonical_key
            and promoted.scope_type == scope_type
            and promoted.scope_id == scope_id
        ):
            return promoted
        raise TabularDomainError(
            "This cell is already promoted; create and verify a new revision before remapping it"
        )
    current = list((await session.scalars(select(ExtractedFieldRow).where(
        ExtractedFieldRow.deal_id == cell.deal_id,
        ExtractedFieldRow.canonical_key == canonical_key,
        ExtractedFieldRow.scope_type == scope_type,
        ExtractedFieldRow.scope_id == scope_id,
        ExtractedFieldRow.is_current.is_(True),
    ))).all())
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
    sources = list((await session.scalars(select(DealTabularCellSourceRow).where(
        DealTabularCellSourceRow.cell_id == cell.id,
    ))).all())
    for source in sources:
        session.add(ExtractedFieldSourceRow(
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
            quoted_text=source.quoted_text,
            source_hash=source.source_hash,
        ))
    cell.promoted_field_id = field.id
    await session.flush()
    return field


async def export_review_xlsx(session: AsyncSession, review: DealTabularReviewRow) -> bytes:
    """Export the visible grid with professional state, comments, and evidence."""
    columns = list((await session.scalars(
        select(DealTabularColumnRow).where(DealTabularColumnRow.review_id == review.id)
        .order_by(DealTabularColumnRow.position)
    )).all())
    rows = list((await session.scalars(
        select(DealTabularSubjectRow).where(DealTabularSubjectRow.review_id == review.id)
        .order_by(DealTabularSubjectRow.position)
    )).all())
    cells = list((await session.scalars(
        select(DealTabularCellRow).where(DealTabularCellRow.review_id == review.id)
    )).all())
    by_pair = {(cell.row_id, cell.column_id): cell for cell in cells}
    sources = list((await session.scalars(
        select(DealTabularCellSourceRow).where(DealTabularCellSourceRow.review_id == review.id)
    )).all())
    by_cell: dict[str, list[DealTabularCellSourceRow]] = {}
    for source in sources:
        by_cell.setdefault(source.cell_id, []).append(source)
    comments = list((await session.scalars(
        select(DealTabularCommentRow).where(DealTabularCommentRow.review_id == review.id)
    )).all())
    revisions = list((await session.scalars(
        select(DealTabularCellRevisionRow).where(
            DealTabularCellRevisionRow.review_id == review.id,
        ).order_by(
            DealTabularCellRevisionRow.cell_id,
            DealTabularCellRevisionRow.revision_number,
        )
    )).all())
    activities = list((await session.scalars(
        select(DealTabularActivityRow).where(
            DealTabularActivityRow.review_id == review.id,
        ).order_by(DealTabularActivityRow.created_at)
    )).all())
    comments_by_cell: dict[str, list[str]] = {}
    for comment in comments:
        if comment.cell_id:
            comments_by_cell.setdefault(comment.cell_id, []).append(
                f"[{comment.status}] {comment.body}"
            )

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
    evidence_sheet.append([
        "Cell ID", "Deal document ID", "Page", "Sheet", "Table", "Row",
        "Column", "Cell", "Quoted evidence", "Source hash",
    ])
    for cell_id, evidence_rows in by_cell.items():
        for source in evidence_rows:
            evidence_sheet.append([
                cell_id, source.deal_document_id, source.page_number, source.sheet_name,
                source.table_name, source.row_label, source.column_label,
                source.cell_range, source.quoted_text, source.source_hash,
            ])
    comments_sheet = workbook.create_sheet("Comments")
    comments_sheet.append([
        "Comment ID", "Row ID", "Column ID", "Cell ID", "Status", "Comment",
        "Created by", "Resolved by", "Created at", "Resolved at",
    ])
    for comment in comments:
        comments_sheet.append([
            comment.id, comment.row_id, comment.column_id, comment.cell_id,
            comment.status, comment.body, comment.created_by_user_id,
            comment.resolved_by_user_id, comment.created_at.isoformat(),
            comment.resolved_at.isoformat() if comment.resolved_at else None,
        ])
    revisions_sheet = workbook.create_sheet("Revisions")
    revisions_sheet.append([
        "Revision ID", "Cell ID", "Revision", "Previous value", "Value",
        "Reason", "Changed by", "Changed at",
    ])
    for revision in revisions:
        revisions_sheet.append([
            revision.id, revision.cell_id, revision.revision_number,
            json.dumps(revision.previous_value, default=str),
            json.dumps(revision.value, default=str), revision.reason,
            revision.changed_by_user_id, revision.created_at.isoformat(),
        ])
    activity_sheet = workbook.create_sheet("Activity")
    activity_sheet.append([
        "Activity ID", "Type", "Target type", "Target ID", "Summary",
        "Actor", "Metadata", "Created at",
    ])
    for activity in activities:
        activity_sheet.append([
            activity.id, activity.activity_type, activity.target_type,
            activity.target_id, activity.summary, activity.actor_user_id,
            json.dumps(activity.metadata_, default=str), activity.created_at.isoformat(),
        ])
    metadata = workbook.create_sheet("Review metadata")
    for key, value in (
        ("Review ID", review.id), ("Deal ID", review.deal_id),
        ("Title", review.title), ("Purpose", review.purpose),
        ("Instructions", review.instructions), ("Status", review.status),
        ("Owner user ID", review.owner_user_id), ("Version", review.version),
        ("Exported at", utcnow().isoformat()),
    ):
        metadata.append([key, value])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
