"""Native Tabular production from workspace-owned Work evidence.

The existing Tabular engine owns execution, validation, sources and revisions.
This adapter establishes subjects without manufacturing transaction records.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update

from cyrenza.cre.document_structure import (
    REPRESENTATION_VERSION,
    canonical_from_row,
    citable_nodes,
    create_or_replace_structure,
)
from cyrenza.cre.work_authority import list_evidence, update_work
from cyrenza.db_typing import affected_rows
from cyrenza.models import (
    DealDocumentRelationshipRow,
    DealDocumentRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkDocumentInterpretationRunRow,
    ProfessionalWorkEvidenceRow,
    ProfessionalWorkFactRow,
    ProfessionalWorkFactSourceRow,
    ProfessionalWorkRow,
    TabularCellRevisionRow,
    TabularCellRow,
    TabularColumnRow,
    TabularSubjectRow,
    TabularSubjectSourceRow,
    TabularTableRow,
    VaultDocumentStructureRow,
    VaultFileRow,
)


async def add_deal_schedule_row(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    user_id: str,
    caller_role: str,
    definition: dict[str, Any],
    documents: list[DealDocumentRow],
) -> TabularSubjectRow:
    """Add one row through Work while preserving Deal source compatibility."""
    from cyrenza.cre.work_authority import admit_evidence

    evidence_ids = []
    for position, document in enumerate(documents):
        evidence = await admit_evidence(
            session,
            work=work,
            user_id=user_id,
            caller_role=caller_role,
            vault_file_id=document.vault_file_id,
            role="primary" if position == 0 else "supporting",
            reason="Evidence attached to Tabular work",
            declared_document_kind=document.document_kind,
        )
        evidence_ids.append(evidence.id)
    row = await add_work_schedule_row(
        session,
        work=work,
        review=review,
        user_id=user_id,
        definition={
            **definition,
            "subject_type": review.row_subject_type,
            "work_evidence_ids": evidence_ids,
        },
    )
    for position, document in enumerate(documents):
        vault_file = await session.get(VaultFileRow, document.vault_file_id)
        session.add(
            TabularSubjectSourceRow(
                tenant_id=work.tenant_id,
                workspace_id=work.workspace_id,
                deal_id=review.deal_id,
                tabular_id=review.id,
                row_id=row.id,
                deal_document_id=document.id,
                source_role="primary" if position == 0 else "amendment",
                source_hash=vault_file.content_hash if vault_file else None,
                position=position,
            )
        )
    await session.flush()
    return row


async def bind_deal_schedule_source(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    row: TabularSubjectRow,
    document: DealDocumentRow,
    user_id: str,
    caller_role: str,
    source_role: str = "reference",
    source_locator: dict[str, Any] | None = None,
    source_hash: str | None = None,
    position: int | None = None,
) -> tuple[TabularSubjectSourceRow, ProfessionalWorkEvidenceRow]:
    """Admit a Deal source once and retain its existing Deal API projection."""
    from cyrenza.cre.work_authority import admit_evidence

    await _require_editable_review(session, work=work, review=review)
    evidence = await admit_evidence(
        session,
        work=work,
        user_id=user_id,
        caller_role=caller_role,
        vault_file_id=document.vault_file_id,
        role="primary" if source_role == "primary" else "supporting",
        reason="Evidence attached to Tabular work",
        declared_document_kind=document.document_kind,
    )
    await bind_work_evidence(
        session,
        work=work,
        review=review,
        row=row,
        evidence_ids=[evidence.id],
        user_id=user_id,
    )
    if position is None:
        maximum = await session.scalar(
            select(
                func.coalesce(
                    func.max(TabularSubjectSourceRow.position),
                    -1,
                )
            ).where(TabularSubjectSourceRow.row_id == row.id)
        )
        position = int(maximum if maximum is not None else -1) + 1
    vault_file = await session.get(VaultFileRow, document.vault_file_id)
    source = TabularSubjectSourceRow(
        id=str(uuid.uuid4()),
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        deal_id=review.deal_id,
        tabular_id=review.id,
        row_id=row.id,
        deal_document_id=document.id,
        source_role=source_role,
        source_locator=dict(source_locator or {}),
        source_hash=source_hash or (vault_file.content_hash if vault_file else None),
        position=position,
    )
    session.add(source)
    await session.flush()
    return source, evidence


async def unbind_deal_schedule_source(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    row: TabularSubjectRow,
    source: TabularSubjectSourceRow,
    user_id: str,
) -> None:
    """Remove one row binding without silently deleting assignment-level evidence."""
    from cyrenza.cre.tabular import TabularDomainError, record_activity

    await _require_editable_review(session, work=work, review=review)
    if source.row_id != row.id or source.tabular_id != review.id:
        raise TabularDomainError("Tabular source is outside this row")
    document = await session.get(DealDocumentRow, source.deal_document_id)
    if document is None:
        raise TabularDomainError("The Deal source is no longer available")
    evidence_ids = {
        evidence.id
        for evidence in await list_evidence(session, work=work)
        if evidence.vault_file_id == document.vault_file_id
    }
    review.context_sources = [
        item
        for item in review.context_sources or []
        if not (item.get("row_id") == row.id and (item.get("detail") or {}).get("work_evidence_id") in evidence_ids)
    ]
    cells = list(
        (
            await session.scalars(
                select(TabularCellRow).where(
                    TabularCellRow.row_id == row.id,
                    TabularCellRow.is_locked.is_(False),
                )
            )
        ).all()
    )
    for cell in cells:
        cell.is_stale = True
        cell.execution_status = "stale"
    record_activity(
        session,
        review,
        activity_type="source_removed",
        actor_user_id=user_id,
        target_type="row_source",
        target_id=source.id,
        summary="Unlinked Deal evidence from Tabular row",
        metadata={"deal_document_id": source.deal_document_id, "row_id": row.id},
    )
    await session.delete(source)
    review.version += 1
    await session.flush()


async def admit_deal_review_sources(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    user_id: str,
    caller_role: str,
) -> int:
    """Project legacy Deal-document row links into authoritative Work evidence."""
    from cyrenza.cre.tabular import TabularDomainError
    from cyrenza.cre.work_authority import admit_evidence

    await _require_editable_review(session, work=work, review=review)
    if review.deal_id is None or work.deal_context_id != review.deal_id:
        raise TabularDomainError("Deal source admission requires matching Deal context")
    links = list(
        (
            await session.scalars(
                select(TabularSubjectSourceRow)
                .where(
                    TabularSubjectSourceRow.tabular_id == review.id,
                )
                .order_by(TabularSubjectSourceRow.row_id, TabularSubjectSourceRow.position)
            )
        ).all()
    )
    admitted = 0
    for link in links:
        row = await session.get(TabularSubjectRow, link.row_id)
        document = await session.get(DealDocumentRow, link.deal_document_id)
        if row is None or document is None or document.deal_id != review.deal_id:
            raise TabularDomainError("A composed Deal row contains an unavailable source")
        evidence = await admit_evidence(
            session,
            work=work,
            user_id=user_id,
            caller_role=caller_role,
            vault_file_id=document.vault_file_id,
            role="primary" if link.source_role == "primary" else "supporting",
            reason="Deal evidence admitted to Tabular work",
            declared_document_kind=document.document_kind,
        )
        admitted += await bind_work_evidence(
            session,
            work=work,
            review=review,
            row=row,
            evidence_ids=[evidence.id],
            user_id=user_id,
            touch_review=False,
        )
    await session.flush()
    return admitted


async def create_work_schedule(
    session,
    *,
    work: ProfessionalWorkRow,
    user_id: str,
    title: str,
    columns: list[dict[str, Any]],
    purpose: str | None = None,
    instructions: str | None = None,
    row_subject_type: str = "document",
    source_strategy: str = "work_evidence",
    rows: list[dict[str, Any]] | None = None,
) -> TabularTableRow:
    from cyrenza.cre.tabular import (
        TabularDomainError,
        record_activity,
        referenced_columns,
        validate_column_definition,
    )

    await session.refresh(work, with_for_update=True)
    if work.status in {"in_review", "accepted", "cancelled"}:
        raise TabularDomainError("Return or correct the Work before changing its production")
    evidence = await list_evidence(session, work=work)
    if len({column["key"] for column in columns}) != len(columns):
        raise TabularDomainError("Schedule column keys must be unique")
    definition_keys = {str(column.get("key") or "") for column in columns}
    if not all(definition_keys):
        raise TabularDomainError("Every schedule column requires a stable key")
    for column_definition in columns:
        dependency_keys = list(column_definition.get("dependency_column_keys") or [])
        if not set(dependency_keys).issubset(definition_keys):
            raise TabularDomainError("Every column dependency must belong to this Tabular work")
        key_references = referenced_columns(
            dict(column_definition.get("calculation") or {}),
            list(column_definition.get("conditions") or []),
            key_name="column_key",
        )
        if not key_references.issubset(set(dependency_keys)):
            raise TabularDomainError("Every calculated reference must be a declared dependency")
        validate_column_definition(
            mode=str(column_definition.get("mode") or ""),
            data_type=str(column_definition.get("data_type") or "text"),
            instruction=column_definition.get("instruction"),
            dependencies=dependency_keys,
            calculation=dict(column_definition.get("calculation") or {}),
            conditions=list(column_definition.get("conditions") or []),
        )
    evidence_by_id = {item.id: item for item in evidence}
    explicit_rows = list(rows or [])
    evidence_by_file = {item.vault_file_id: item.id for item in evidence}
    for definition in explicit_rows:
        source_ids = set(definition.get("source_file_ids") or [])
        if not source_ids.issubset(evidence_by_file):
            raise TabularDomainError("Every subject source file must be admitted to this work")
        definition["work_evidence_ids"] = list(dict.fromkeys([
            *definition.get("work_evidence_ids", []), *(evidence_by_file[file] for file in sorted(source_ids)),
        ]))
    if explicit_rows and any(
        str(row_definition.get("subject_type") or "") != row_subject_type for row_definition in explicit_rows
    ):
        raise TabularDomainError("Every row subject_type must match the Tabular row_subject_type")
    common = {"tenant_id": work.tenant_id, "workspace_id": work.workspace_id, "deal_id": work.deal_context_id}
    review = TabularTableRow(
        id=str(uuid.uuid4()),
        **common,
        professional_work_id=work.id,
        title=title,
        purpose=purpose or work.purpose,
        instructions=instructions or work.instructions,
        table_kind="flexible",
        row_subject_type=row_subject_type,
        source_strategy=source_strategy,
        owner_user_id=work.owner_user_id or user_id,
        created_by_user_id=user_id,
    )
    session.add(review)
    await session.flush()
    definitions: list[TabularColumnRow] = []
    definitions_by_key: dict[str, TabularColumnRow] = {}
    for position, definition in enumerate(columns):
        configured_position = definition.get("position")
        column_row = TabularColumnRow(
            id=str(uuid.uuid4()),
            **common,
            tabular_id=review.id,
            key=str(definition["key"]),
            label=str(definition["label"]),
            instruction=definition.get("instruction"),
            data_type=str(definition.get("data_type") or "text"),
            mode=str(definition.get("mode") or "extraction"),
            position=int(configured_position) if configured_position is not None else position,
            is_required=bool(definition.get("is_required")),
            format_config=dict(definition.get("format_config") or {}),
            dependency_column_ids=[],
            calculation={},
            conditions=[],
            created_by_user_id=user_id,
        )
        session.add(column_row)
        definitions.append(column_row)
        definitions_by_key[column_row.key] = column_row
    await session.flush()
    for definition in columns:
        column_row = definitions_by_key[str(definition["key"])]
        column_row.dependency_column_ids = [
            definitions_by_key[str(key)].id for key in definition.get("dependency_column_keys") or []
        ]
        calculation = dict(definition.get("calculation") or {})
        if calculation:
            calculation["operands"] = [
                {
                    "column_id": definitions_by_key[str(operand["column_key"])].id,
                }
                if "column_key" in operand
                else dict(operand)
                for operand in calculation.get("operands") or []
            ]
        column_row.calculation = calculation
        column_row.conditions = [
            {
                **condition,
                "column_id": definitions_by_key[str(condition["column_key"])].id,
            }
            if "column_key" in condition
            else dict(condition)
            for condition in definition.get("conditions") or []
        ]
    created_rows: list[tuple[TabularSubjectRow, list[str]]] = []
    row_definitions: list[dict[str, Any]] = []
    if explicit_rows:
        row_definitions = explicit_rows
    elif row_subject_type == "document" and source_strategy == "work_evidence":
        for source in evidence:
            file = await session.get(VaultFileRow, source.vault_file_id)
            _validate_source(work, source, file)
            row_definitions.append(
                {
                    "record_key": f"work_evidence:{source.id}",
                    "label": file.filename,
                    "subject_type": "document",
                    "subject_id": file.id,
                    "work_evidence_ids": [source.id],
                }
            )
    elif evidence and source_strategy in {"work_evidence", "assistant_composed"}:
        # Several CRE comparisons naturally begin with one supplied package per
        # subject. Establish those rows immediately; columns can then identify
        # the professional label (lender, bidder, lease proposal, report, etc.).
        one_source_subjects = {
            "lender",
            "loan_proposal",
            "bid",
            "report",
            "comparable_transaction",
            "finding",
            "research_result",
            "market_record",
            "firm_intelligence",
            "precedent",
            "performance_period",
        }
        if row_subject_type in one_source_subjects:
            for source in evidence:
                file = await session.get(VaultFileRow, source.vault_file_id)
                _validate_source(work, source, file)
                row_definitions.append(
                    {
                        "record_key": f"work_evidence:{row_subject_type}:{source.id}",
                        "label": file.filename,
                        "subject_type": row_subject_type,
                        "subject_id": file.id,
                        "work_evidence_ids": [source.id],
                    }
                )
        elif row_subject_type in {"property", "custom"}:
            files = []
            for source in evidence:
                file = await session.get(VaultFileRow, source.vault_file_id)
                _validate_source(work, source, file)
                files.append(file)
            row_definitions.append(
                {
                    "record_key": f"work:{row_subject_type}:{work.id}",
                    "label": work.title,
                    "subject_type": row_subject_type,
                    "subject_id": work.id,
                    "work_evidence_ids": [source.id for source in evidence],
                }
            )
    for position, definition in enumerate(row_definitions):
        evidence_ids = [str(value) for value in dict.fromkeys(definition.get("work_evidence_ids") or [])]
        if not set(evidence_ids).issubset(evidence_by_id):
            raise TabularDomainError("Every row source must be admitted to this Work")
        configured_position = definition.get("position")
        subject_row = TabularSubjectRow(
            id=str(uuid.uuid4()),
            **common,
            tabular_id=review.id,
            record_key=str(definition["record_key"]),
            label=str(definition["label"]),
            subject_type=str(definition["subject_type"]),
            subject_id=definition.get("subject_id"),
            position=int(configured_position) if configured_position is not None else position,
            assigned_user_id=definition.get("assigned_user_id"),
            created_by_user_id=user_id,
        )
        session.add(subject_row)
        created_rows.append((subject_row, evidence_ids))
    # Persist the complete working set before cells reference it. Relying on an
    # autoflush here is unsafe because the Work status update below issues a
    # locking query and PostgreSQL can otherwise observe cells before rows.
    await session.flush()
    for subject_row, _ in created_rows:
        for column_row in definitions:
            session.add(
                TabularCellRow(
                    **common,
                    tabular_id=review.id,
                    row_id=subject_row.id,
                    column_id=column_row.id,
                    execution_status="pending",
                    review_status="unreviewed",
                )
            )
    await session.flush()
    for subject_row, evidence_ids in created_rows:
        if evidence_ids:
            await bind_work_evidence(
                session,
                work=work,
                review=review,
                row=subject_row,
                evidence_ids=evidence_ids,
                user_id=user_id,
                touch_review=False,
            )
    if not explicit_rows and row_subject_type in {"tenant", "lease"}:
        await compose_work_fact_subject_rows(
            session,
            work=work,
            review=review,
            user_id=user_id,
        )
    session.add(
        ProfessionalWorkComponentRow(
            tenant_id=work.tenant_id,
            workspace_id=work.workspace_id,
            professional_work_id=work.id,
            component_type="tabular",
            tabular_id=review.id,
            role="primary",
            created_by_user_id=user_id,
        )
    )
    if work.status == "scoped":
        await update_work(
            session,
            work=work,
            user_id=user_id,
            expected_version=work.version,
            change_summary="Source-connected schedule production began",
            changes={"status": "in_progress"},
        )
    record_activity(
        session,
        review,
        activity_type="review_created",
        actor_user_id=user_id,
        target_type="review",
        target_id=review.id,
        summary="Created Tabular work",
    )
    await session.flush()
    return review


async def add_work_schedule_column(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    user_id: str,
    definition: dict[str, Any],
) -> TabularColumnRow:
    """Add one typed question and materialize its cells for every subject."""
    from cyrenza.cre.tabular import (
        TabularDomainError,
        record_activity,
        referenced_columns,
        validate_column_definition,
    )

    await _require_editable_review(session, work=work, review=review)
    existing = list(
        (
            await session.scalars(
                select(TabularColumnRow).where(
                    TabularColumnRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    existing_by_key = {item.key: item for item in existing}
    dependency_keys = list(definition.get("dependency_column_keys") or [])
    if not set(dependency_keys).issubset(existing_by_key):
        raise TabularDomainError("Every column dependency key must belong to this Tabular work")
    key_references = referenced_columns(
        dict(definition.get("calculation") or {}),
        list(definition.get("conditions") or []),
        key_name="column_key",
    )
    if not key_references.issubset(set(dependency_keys)):
        raise TabularDomainError("Every calculated column key must be a declared dependency")
    dependencies = list(
        dict.fromkeys(
            [
                *list(definition.get("dependency_column_ids") or []),
                *(existing_by_key[key].id for key in dependency_keys),
            ]
        )
    )
    existing_ids = {item.id for item in existing}
    if not set(dependencies).issubset(existing_ids):
        raise TabularDomainError("Every column dependency must belong to this Tabular work")
    calculation = dict(definition.get("calculation") or {})
    if calculation:
        calculation["operands"] = [
            {"column_id": existing_by_key[str(operand["column_key"])].id}
            if "column_key" in operand and str(operand["column_key"]) in existing_by_key
            else dict(operand)
            for operand in calculation.get("operands") or []
        ]
    conditions = [
        {
            **condition,
            "column_id": existing_by_key[str(condition["column_key"])].id,
        }
        if "column_key" in condition and str(condition["column_key"]) in existing_by_key
        else dict(condition)
        for condition in definition.get("conditions") or []
    ]
    references = referenced_columns(
        calculation,
        conditions,
        key_name="column_id",
    )
    if not references.issubset(set(dependencies)):
        raise TabularDomainError("Every calculated reference must be a declared dependency")
    validate_column_definition(
        mode=str(definition.get("mode") or ""),
        data_type=str(definition.get("data_type") or "text"),
        instruction=definition.get("instruction"),
        dependencies=dependencies,
        calculation=calculation,
        conditions=conditions,
    )
    position = definition.get("position")
    if position is None:
        maximum = await session.scalar(
            select(
                func.coalesce(
                    func.max(TabularColumnRow.position),
                    -1,
                )
            ).where(TabularColumnRow.tabular_id == review.id)
        )
        position = int(maximum if maximum is not None else -1) + 1
    payload = {key: value for key, value in definition.items() if key not in {"position", "dependency_column_keys"}}
    payload["dependency_column_ids"] = dependencies
    payload["calculation"] = calculation
    payload["conditions"] = conditions
    column = TabularColumnRow(
        id=str(uuid.uuid4()),
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        deal_id=work.deal_context_id,
        tabular_id=review.id,
        position=position,
        created_by_user_id=user_id,
        **payload,
    )
    session.add(column)
    await session.flush()
    rows = list(
        (
            await session.scalars(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    for row in rows:
        session.add(
            TabularCellRow(
                tenant_id=work.tenant_id,
                workspace_id=work.workspace_id,
                deal_id=work.deal_context_id,
                tabular_id=review.id,
                row_id=row.id,
                column_id=column.id,
            )
        )
    review.status = "configured"
    review.version += 1
    record_activity(
        session,
        review,
        activity_type="column_added",
        actor_user_id=user_id,
        target_type="column",
        target_id=column.id,
        summary=f"Added Tabular column: {column.label}",
    )
    await session.flush()
    return column


async def add_work_schedule_columns(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    user_id: str,
    definitions: list[dict[str, Any]],
) -> list[TabularColumnRow]:
    """Atomically resolve a stable-key column plan into persisted column IDs."""
    from cyrenza.cre.tabular import TabularDomainError, referenced_columns

    keys = [str(definition.get("key") or "") for definition in definitions]
    if not keys or not all(keys) or len(keys) != len(set(keys)):
        raise TabularDomainError("A Tabular plan requires unique non-empty column keys")
    existing_keys = set(
        (
            await session.scalars(
                select(TabularColumnRow.key).where(
                    TabularColumnRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    if existing_keys.intersection(keys):
        raise TabularDomainError("A planned column key already exists in this Tabular work")
    definition_by_key = {
        str(definition["key"]): {**definition, "position": position} for position, definition in enumerate(definitions)
    }
    visiting: set[str] = set()
    ordered_keys: list[str] = []

    def visit(key: str) -> None:
        if key in ordered_keys:
            return
        if key in visiting:
            raise TabularDomainError("Tabular column dependencies contain a cycle")
        visiting.add(key)
        definition = definition_by_key[key]
        dependency_keys = list(definition.get("dependency_column_keys") or [])
        if not set(dependency_keys).issubset(definition_by_key):
            raise TabularDomainError("Every planned dependency must belong to this Tabular work")
        references = referenced_columns(
            dict(definition.get("calculation") or {}),
            list(definition.get("conditions") or []),
            key_name="column_key",
        )
        if not references.issubset(set(dependency_keys)):
            raise TabularDomainError("Every planned reference must be a declared dependency")
        for dependency_key in dependency_keys:
            visit(str(dependency_key))
        visiting.remove(key)
        ordered_keys.append(key)

    for key in keys:
        visit(key)

    created_by_key: dict[str, TabularColumnRow] = {}
    for key in ordered_keys:
        definition = dict(definition_by_key[key])
        dependency_keys = list(definition.pop("dependency_column_keys", []) or [])
        definition["dependency_column_ids"] = [
            created_by_key[str(dependency_key)].id for dependency_key in dependency_keys
        ]
        calculation = dict(definition.get("calculation") or {})
        if calculation:
            calculation["operands"] = [
                {"column_id": created_by_key[str(operand["column_key"])].id}
                if "column_key" in operand
                else dict(operand)
                for operand in calculation.get("operands") or []
            ]
        definition["calculation"] = calculation
        definition["conditions"] = [
            {
                **condition,
                "column_id": created_by_key[str(condition["column_key"])].id,
            }
            if "column_key" in condition
            else dict(condition)
            for condition in definition.get("conditions") or []
        ]
        created_by_key[key] = await add_work_schedule_column(
            session,
            work=work,
            review=review,
            user_id=user_id,
            definition=definition,
        )
    return [created_by_key[key] for key in keys]


async def add_work_schedule_row(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    user_id: str,
    definition: dict[str, Any],
) -> TabularSubjectRow:
    """Add one CRE subject, exact admitted sources and every existing cell."""
    from cyrenza.cre.tabular import TabularDomainError, record_activity

    await _require_editable_review(session, work=work, review=review)
    if str(definition.get("subject_type") or "") != review.row_subject_type:
        raise TabularDomainError("subject_type must match the Tabular row_subject_type")
    evidence_ids = list(dict.fromkeys(definition.get("work_evidence_ids") or []))
    evidence = {item.id: item for item in await list_evidence(session, work=work)}
    by_file = {item.vault_file_id: item.id for item in evidence.values()}
    files = set(definition.get("source_file_ids") or [])
    if not files.issubset(by_file):
        raise TabularDomainError("Every subject source file must be admitted to this work")
    evidence_ids = list(dict.fromkeys([*evidence_ids, *(by_file[file] for file in sorted(files))]))
    if len(evidence_ids) == 1:
        replaced = await _advance_source_version(session, work=work, review=review,
            evidence=evidence.get(evidence_ids[0]), user_id=user_id)
        if len(replaced) == 1:
            return replaced[0]
    if not set(evidence_ids).issubset(evidence):
        raise TabularDomainError("Every row source must be admitted to this Work")
    position = definition.get("position")
    if position is None:
        maximum = await session.scalar(
            select(
                func.coalesce(
                    func.max(TabularSubjectRow.position),
                    -1,
                )
            ).where(TabularSubjectRow.tabular_id == review.id)
        )
        position = int(maximum if maximum is not None else -1) + 1
    row = TabularSubjectRow(
        id=str(uuid.uuid4()),
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        deal_id=work.deal_context_id,
        tabular_id=review.id,
        record_key=str(definition["record_key"]),
        label=str(definition["label"]),
        subject_type=str(definition["subject_type"]),
        subject_id=definition.get("subject_id"),
        position=position,
        assigned_user_id=definition.get("assigned_user_id"),
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    columns = list(
        (
            await session.scalars(
                select(TabularColumnRow).where(
                    TabularColumnRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    for column in columns:
        session.add(
            TabularCellRow(
                tenant_id=work.tenant_id,
                workspace_id=work.workspace_id,
                deal_id=work.deal_context_id,
                tabular_id=review.id,
                row_id=row.id,
                column_id=column.id,
            )
        )
    if evidence_ids:
        await bind_work_evidence(
            session, work=work, review=review, row=row, evidence_ids=evidence_ids, user_id=user_id, touch_review=False
        )
    review.version += 1
    record_activity(
        session,
        review,
        activity_type="row_added",
        actor_user_id=user_id,
        target_type="row",
        target_id=row.id,
        summary=f"Added Tabular row: {row.label}",
    )
    await session.flush()
    return row


async def bind_work_evidence(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    row: TabularSubjectRow,
    evidence_ids: list[str],
    user_id: str,
    touch_review: bool = True,
) -> int:
    """Bind exact Work evidence versions to any professional row subject."""
    evidence = {item.id: item for item in await list_evidence(session, work=work)}
    sources = list(review.context_sources or [])
    added = 0
    for evidence_id in evidence_ids:
        item = evidence.get(evidence_id)
        if item is None:
            from cyrenza.cre.tabular import TabularDomainError

            raise TabularDomainError("Tabular evidence is not admitted to this Work")
        file = await session.get(VaultFileRow, item.vault_file_id)
        _validate_source(work, item, file)
        if any(
            source.get("row_id") == row.id and (source.get("detail") or {}).get("work_evidence_id") == item.id
            for source in sources
        ):
            continue
        sources.append(
            {
                "context_id": str(uuid.uuid4()),
                "source_type": "vault",
                "source_id": f"{file.id}:{item.vault_file_version}",
                "row_id": row.id,
                "label": file.filename,
                "excerpt": "",
                "citation_marker": None,
                "detail": {
                    "file_id": file.id,
                    "work_evidence_id": item.id,
                    "vault_file_version": item.vault_file_version,
                    "content_hash": item.content_hash,
                },
                "attached_by_user_id": user_id,
            }
        )
        added += 1
    review.context_sources = sources
    if added and touch_review:
        cells = list(
            (
                await session.scalars(
                    select(TabularCellRow).where(
                        TabularCellRow.row_id == row.id,
                        TabularCellRow.is_locked.is_(False),
                    )
                )
            ).all()
        )
        for cell in cells:
            if cell.execution_status not in {"empty", "pending"}:
                cell.is_stale = True
                cell.execution_status = "stale"
        review.version += 1
    return added


async def unbind_work_evidence(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    row: TabularSubjectRow,
    evidence_id: str,
    user_id: str,
) -> None:
    """Detach one admitted version from a row while retaining Work evidence."""
    from cyrenza.cre.tabular import TabularDomainError, record_activity

    await _require_editable_review(session, work=work, review=review)
    if row.tabular_id != review.id:
        raise TabularDomainError("Tabular row is outside this Work boundary")
    evidence = await session.get(ProfessionalWorkEvidenceRow, evidence_id)
    if evidence is None or evidence.professional_work_id != work.id:
        raise TabularDomainError("Tabular evidence is not admitted to this Work")
    if row.record_key == f"work_evidence:{evidence.id}":
        raise TabularDomainError("This document is the row subject; delete the row instead of detaching its source")
    before = list(review.context_sources or [])
    review.context_sources = [
        item
        for item in before
        if not (item.get("row_id") == row.id and (item.get("detail") or {}).get("work_evidence_id") == evidence.id)
    ]
    if len(before) == len(review.context_sources):
        raise TabularDomainError("That evidence is not attached to this Tabular row")
    cells = list(
        (
            await session.scalars(
                select(TabularCellRow).where(
                    TabularCellRow.row_id == row.id,
                    TabularCellRow.is_locked.is_(False),
                )
            )
        ).all()
    )
    for cell in cells:
        cell.is_stale = True
        cell.execution_status = "stale"
    review.version += 1
    record_activity(
        session,
        review,
        activity_type="source_removed",
        actor_user_id=user_id,
        target_type="work_evidence",
        target_id=evidence.id,
        summary=f"Removed evidence from {row.label}",
    )
    await session.flush()


async def _advance_source_version(session, *, work, review, evidence, user_id):
    """A new Vault version replaces its existing bindings in the SAME table.

    Only exact persisted file ancestry qualifies, never filename/label similarity
    or model assertions. Old evidence and output bytes remain retained.
    """
    if evidence is None or review.row_subject_type in {"tenant", "lease"}:
        return []
    file = await session.get(VaultFileRow, evidence.vault_file_id)
    _validate_source(work, evidence, file)
    if not file.parent_file_id or not file.is_latest:
        return []
    from cyrenza.cre.tabular import TabularDomainError

    # Professionals may provide version three after version one. Traverse the
    # exact persisted chain so an unadmitted intermediate version cannot create
    # a duplicate subject or bypass the original row's correction boundary.
    ancestor_ids: set[str] = set()
    current = file
    while current.parent_file_id:
        if current.parent_file_id in ancestor_ids or current.parent_file_id == file.id or len(ancestor_ids) >= 1000:
            raise TabularDomainError("The revised source lineage is cyclic or exceeds its safety bound")
        previous = await session.get(VaultFileRow, current.parent_file_id)
        if (previous is None or previous.tenant_id != file.tenant_id or previous.workspace_id != file.workspace_id
                or previous.owner_id != file.owner_id or previous.is_latest or current.version <= previous.version):
            raise TabularDomainError("The revised source lineage is incomplete or inconsistent")
        ancestor_ids.add(previous.id)
        current = previous
    prior = {item.id for item in await list_evidence(session, work=work) if item.vault_file_id in ancestor_ids}
    rows = list((await session.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == review.id))).all())
    affected = [row for row in rows if prior & set(bound_work_evidence_ids(row=row, review=review))]
    # A workbook can support many established expense subjects. Exact clean
    # file ancestry replaces only those existing bindings in this selected
    # mutable table, not a guessed subject or every table using the source.
    if affected and (review.status == 'accepted' or review.accepted_at is not None or any(row.is_locked for row in affected)
                     or await session.scalar(select(TabularCellRow.id).where(
                         TabularCellRow.row_id.in_([row.id for row in affected]), TabularCellRow.is_locked.is_(True),
                     ).limit(1))):
        raise TabularDomainError('Open an authorized correction before replacing the source of accepted or locked work')
    for row in affected:
        old_ids = prior & set(bound_work_evidence_ids(row=row, review=review))
        # A file-backed row's identity must stop implicitly binding the old
        # version through its record key after the explicit source changes.
        if row.record_key.startswith('work_evidence:'):
            row.record_key = f'source_subject:{row.id}'
        for old_id in old_ids:
            await unbind_work_evidence(session, work=work, review=review, row=row, evidence_id=old_id, user_id=user_id)
        await bind_work_evidence(session, work=work, review=review, row=row, evidence_ids=[evidence.id], user_id=user_id)
        if row.subject_id in ancestor_ids:
            row.subject_id = file.id
    await session.flush()
    return affected


async def sync_work_evidence_rows(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    user_id: str,
) -> list[TabularSubjectRow]:
    """Carry newly admitted evidence into the table without losing existing work."""
    from cyrenza.cre.tabular import TabularDomainError

    await _require_editable_review(session, work=work, review=review)
    if review.row_subject_type in {"tenant", "lease"}:
        return await compose_work_fact_subject_rows(
            session,
            work=work,
            review=review,
            user_id=user_id,
        )
    one_source_subjects = {
        "document",
        "lender",
        "loan_proposal",
        "bid",
        "report",
        "comparable_transaction",
        "finding",
        "research_result",
        "market_record",
        "firm_intelligence",
        "precedent",
        "performance_period",
    }
    if review.row_subject_type not in one_source_subjects | {"property", "custom"}:
        raise TabularDomainError("Interpret the new evidence into professional subjects, then add or bind those rows")
    rows = list(
        (
            await session.scalars(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    already_bound = {evidence_id for row in rows for evidence_id in bound_work_evidence_ids(row=row, review=review)}
    created: list[TabularSubjectRow] = []
    if review.row_subject_type in {"property", "custom"}:
        all_evidence = await list_evidence(session, work=work)
        if not rows and all_evidence:
            return [
                await add_work_schedule_row(
                    session,
                    work=work,
                    review=review,
                    user_id=user_id,
                    definition={
                        "record_key": f"work:{review.row_subject_type}:{work.id}",
                        "label": work.title,
                        "subject_type": review.row_subject_type,
                        "subject_id": work.id,
                        "work_evidence_ids": [item.id for item in all_evidence],
                    },
                )
            ]
        if not rows:
            return created
        for evidence in all_evidence:
            if await _advance_source_version(
                session, work=work, review=review, evidence=evidence, user_id=user_id,
            ):
                already_bound.add(evidence.id)
        target = rows[0]
        # Retained ancestor evidence must not become "new unrelated evidence"
        # on the next sync after its row bindings advanced to the current file.
        current_files = set((await session.scalars(select(VaultFileRow.id).where(
            VaultFileRow.id.in_([item.vault_file_id for item in all_evidence]),
            VaultFileRow.is_latest.is_(True),
        ))).all())
        new_ids = [item.id for item in all_evidence if item.id not in already_bound
                   and item.vault_file_id in current_files]
        if new_ids:
            if len(rows) > 1:
                raise TabularDomainError("New unrelated evidence supports several subjects; establish its subject-specific bindings rather than attaching it to the first row")
            await bind_work_evidence(
                session,
                work=work,
                review=review,
                row=target,
                evidence_ids=new_ids,
                user_id=user_id,
            )
        return created
    for evidence in await list_evidence(session, work=work):
        if await _advance_source_version(session, work=work, review=review, evidence=evidence, user_id=user_id):
            already_bound.add(evidence.id)
            continue
        if evidence.id in already_bound:
            continue
        file = await session.get(VaultFileRow, evidence.vault_file_id)
        _validate_source(work, evidence, file)
        if not file.is_latest:
            continue
        created.append(
            await add_work_schedule_row(
                session,
                work=work,
                review=review,
                user_id=user_id,
                definition={
                    "record_key": (f"work_evidence:{review.row_subject_type}:{evidence.id}"),
                    "label": file.filename,
                    "subject_type": review.row_subject_type,
                    "subject_id": file.id,
                    "work_evidence_ids": [evidence.id],
                },
            )
        )
    return created


async def compose_work_fact_subject_rows(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    user_id: str,
) -> list[TabularSubjectRow]:
    """Compose tenancy rows from admitted Work facts, never from file count.

    Rent-roll table rows and current-effective lease facts have different
    source scopes. This function joins them conservatively by normalized
    premises first and tenant identity second. Ambiguous subjects remain
    separate instead of being silently combined.
    """
    from cyrenza.cre.reconciliation import (
        normalized_premises_identity,
        normalized_tenant_identity,
        tenancy_record_key,
    )
    from cyrenza.cre.tabular import TabularDomainError

    await _require_editable_review(session, work=work, review=review)
    if review.row_subject_type not in {"tenant", "lease"}:
        raise TabularDomainError("Fact subject composition supports tenancy and lease tables")
    records = list(
        (
            await session.execute(
                select(
                    ProfessionalWorkFactRow,
                    ProfessionalWorkFactSourceRow,
                    ProfessionalWorkEvidenceRow,
                )
                .join(
                    ProfessionalWorkFactSourceRow,
                    ProfessionalWorkFactSourceRow.professional_work_fact_id == ProfessionalWorkFactRow.id,
                )
                .join(
                    ProfessionalWorkEvidenceRow,
                    ProfessionalWorkEvidenceRow.id == ProfessionalWorkFactSourceRow.work_evidence_id,
                )
                .where(
                    ProfessionalWorkFactRow.professional_work_id == work.id,
                    ProfessionalWorkFactRow.is_current.is_(True),
                )
            )
        ).all()
    )
    interpretation_runs = list(
        (
            await session.scalars(
                select(ProfessionalWorkDocumentInterpretationRunRow)
                .where(
                    ProfessionalWorkDocumentInterpretationRunRow.professional_work_id == work.id,
                    ProfessionalWorkDocumentInterpretationRunRow.status == "completed",
                )
                .order_by(ProfessionalWorkDocumentInterpretationRunRow.created_at)
            )
        ).all()
    )
    interpreted_kind_by_evidence = {
        run.work_evidence_id: run.evidence_contract_kind for run in interpretation_runs if run.evidence_contract_kind
    }
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for fact, source, evidence in records:
        evidence_kind = evidence.declared_document_kind
        if evidence_kind in {None, "other"}:
            evidence_kind = interpreted_kind_by_evidence.get(evidence.id)
        if evidence_kind == "rent_roll" and fact.scope_type == "document_row":
            family = "rent_roll"
        elif evidence_kind in {"lease", "lease_amendment"} and fact.scope_type == "lease":
            family = "lease"
        else:
            continue
        scope_id = str(fact.scope_id or fact.id)
        group = groups.setdefault(
            (family, scope_id),
            {
                "family": family,
                "scope_id": scope_id,
                "values": {},
                "evidence_ids": set(),
            },
        )
        group["values"][fact.canonical_key] = fact.value
        group["evidence_ids"].add(source.work_evidence_id)

    def identity(group: dict[str, Any]) -> tuple[str, str]:
        values = group["values"]
        tenant = normalized_tenant_identity(values.get("lease.tenant_name"))
        premises = normalized_premises_identity(values.get("lease.suite") or values.get("lease.premises"))
        return tenant, premises

    rent_groups = [group for group in groups.values() if group["family"] == "rent_roll"]
    lease_groups = [group for group in groups.values() if group["family"] == "lease"]
    unmatched_lease_ids = {group["scope_id"] for group in lease_groups}
    specifications: list[tuple[dict[str, Any] | None, dict[str, Any] | None]] = []
    for rent_group in rent_groups:
        rent_tenant, rent_premises = identity(rent_group)
        candidates = [
            group
            for group in lease_groups
            if group["scope_id"] in unmatched_lease_ids and rent_premises and identity(group)[1] == rent_premises
        ]
        if len(candidates) != 1 and rent_tenant:
            candidates = [
                group
                for group in lease_groups
                if group["scope_id"] in unmatched_lease_ids and identity(group)[0] == rent_tenant
            ]
        matched_lease_group = candidates[0] if len(candidates) == 1 else None
        if matched_lease_group is not None:
            unmatched_lease_ids.remove(matched_lease_group["scope_id"])
        specifications.append((rent_group, matched_lease_group))
    specifications.extend((None, group) for group in lease_groups if group["scope_id"] in unmatched_lease_ids)

    existing = {
        row.record_key: row
        for row in (
            await session.scalars(
                select(TabularSubjectRow).where(
                    TabularSubjectRow.tabular_id == review.id,
                )
            )
        ).all()
    }
    created: list[TabularSubjectRow] = []
    used_keys = set(existing)
    for selected_rent_group, selected_lease_group in specifications:
        basis_group = selected_rent_group or selected_lease_group
        if basis_group is None:
            continue
        values = {
            **dict((selected_rent_group or {}).get("values") or {}),
            **dict((selected_lease_group or {}).get("values") or {}),
        }
        tenant = str(values.get("lease.tenant_name") or "").strip()
        premises = str(values.get("lease.suite") or values.get("lease.premises") or "").strip()
        source_scopes = "|".join(
            group["scope_id"] for group in (selected_rent_group, selected_lease_group) if group is not None
        )
        record_key = tenancy_record_key(
            review.row_subject_type,
            tenant_name=tenant,
            premises=premises,
            unresolved_basis=source_scopes,
        )
        if record_key in used_keys and record_key not in existing:
            record_key = record_key[:126] + ":" + hashlib.sha256(source_scopes.encode()).hexdigest()[:32]
        evidence_ids = sorted(
            {
                evidence_id
                for group in (selected_rent_group, selected_lease_group)
                if group is not None
                for evidence_id in group["evidence_ids"]
            }
        )
        current = existing.get(record_key)
        if current is not None:
            already_bound = set(bound_work_evidence_ids(row=current, review=review))
            new_evidence = [item for item in evidence_ids if item not in already_bound]
            if new_evidence:
                await bind_work_evidence(
                    session,
                    work=work,
                    review=review,
                    row=current,
                    evidence_ids=new_evidence,
                    user_id=user_id,
                )
            continue
        label = " · ".join(part for part in (tenant, premises) if part) or "Unresolved tenancy"
        row = await add_work_schedule_row(
            session,
            work=work,
            review=review,
            user_id=user_id,
            definition={
                "record_key": record_key,
                "label": label,
                "subject_type": review.row_subject_type,
                "subject_id": basis_group["scope_id"],
                "work_evidence_ids": evidence_ids,
            },
        )
        used_keys.add(record_key)
        created.append(row)
    return created


async def update_work_schedule_cell(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    cell_id: str,
    user_id: str,
    changes: dict[str, Any],
    fields_set: set[str],
) -> TabularCellRow:
    """Apply a governed professional correction to any bounded Tabular cell."""
    from cyrenza.cre.tabular import (
        TabularDomainError,
        mark_dependents_stale,
        record_activity,
        utcnow,
    )

    await _require_editable_review(session, work=work, review=review)
    cell = await session.scalar(
        select(TabularCellRow)
        .where(
            TabularCellRow.id == cell_id,
            TabularCellRow.tabular_id == review.id,
        )
        .with_for_update()
    )
    if cell is None:
        raise LookupError("Tabular cell not found")
    if cell.revision_number != int(changes["expected_revision"]):
        raise TabularDomainError("Cell changed; reload before saving")
    next_value = changes.get("value") if "value" in fields_set else cell.value
    next_display = changes.get("display_value") if "display_value" in fields_set else cell.display_value
    value_changed = next_value != cell.value or next_display != cell.display_value
    review_status = changes.get("review_status")
    if review_status not in {None, "reviewed", "verified", "rejected"}:
        raise TabularDomainError("Unsupported cell review status")
    if cell.is_locked and (value_changed or changes.get("is_locked") is not False):
        raise TabularDomainError("Unlock this verified cell before changing it")
    if review_status == "verified" and (
        value_changed
        or cell.review_status != "reviewed"
        or not cell.reviewed_by_user_id
        or cell.reviewed_by_user_id == user_id
    ):
        raise TabularDomainError("Verification requires an independently reviewed, unchanged cell")
    resulting_status = review_status or ("reviewed" if value_changed else cell.review_status)
    if changes.get("is_locked") is True and resulting_status != "verified":
        raise TabularDomainError("Only verified cells can be locked")
    if value_changed:
        reason = str(changes.get("reason") or "").strip()
        if not reason:
            raise TabularDomainError("A professional correction reason is required")
        expected_revision = int(changes["expected_revision"])
        reservation = await session.execute(
            update(TabularCellRow)
            .where(
                TabularCellRow.id == cell.id,
                TabularCellRow.tabular_id == review.id,
                TabularCellRow.revision_number == expected_revision,
            )
            .values(revision_number=expected_revision + 1)
            .execution_options(synchronize_session=False)
        )
        if affected_rows(reservation) != 1:
            raise TabularDomainError("Cell changed; reload before saving")
        session.add(
            TabularCellRevisionRow(
                tenant_id=cell.tenant_id,
                workspace_id=cell.workspace_id,
                deal_id=cell.deal_id,
                tabular_id=cell.tabular_id,
                cell_id=cell.id,
                revision_number=expected_revision + 1,
                previous_value=cell.value,
                value=next_value,
                reason=reason,
                changed_by_user_id=user_id,
            )
        )
        cell.value = next_value
        cell.display_value = next_display
        cell.revision_number = expected_revision + 1
        cell.execution_status = "completed"
        cell.error = None
        cell.is_stale = False
        cell.promoted_field_id = None
        cell.basis = f"Professional correction: {reason}"
        cell.provenance_sources = [
            *[
                source
                for source in list(cell.provenance_sources or [])
                if source.get("source_type") != "professional_correction"
            ],
            {
                "source_type": "professional_correction",
                "source_id": f"{cell.id}:{cell.revision_number}",
                "label": "Professional correction",
                "quoted_text": reason,
                "corrected_by_user_id": user_id,
                "corrected_at": utcnow().isoformat(),
            },
        ]
        cell.review_status = "reviewed"
        cell.reviewed_by_user_id = user_id
        cell.reviewed_at = utcnow()
        await mark_dependents_stale(
            session,
            tabular_id=review.id,
            source_column_id=cell.column_id,
            row_id=cell.row_id,
        )
    if review_status:
        cell.review_status = review_status
        if review_status in {"reviewed", "rejected"}:
            cell.reviewed_by_user_id = user_id
            cell.reviewed_at = utcnow()
        if review_status == "verified":
            if cell.reviewed_by_user_id == user_id:
                raise TabularDomainError("Verification must be performed by a different reviewer")
            cell.verified_by_user_id = user_id
            cell.verified_at = utcnow()
    if "is_locked" in fields_set:
        cell.is_locked = changes.get("is_locked")
    if "flag" in fields_set:
        cell.flag = changes.get("flag")
    if "assigned_user_id" in fields_set:
        cell.assigned_user_id = changes.get("assigned_user_id")
    record_activity(
        session,
        review,
        activity_type="cell_updated",
        actor_user_id=user_id,
        target_type="cell",
        target_id=cell.id,
        summary=str(changes.get("reason") or "Updated Tabular cell"),
        metadata={
            "value_changed": value_changed,
            "review_status": cell.review_status,
            "is_locked": cell.is_locked,
            "revision_number": cell.revision_number,
        },
    )
    await session.flush()
    return cell


async def update_work_schedule_column(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    column_id: str,
    user_id: str,
    changes: dict[str, Any],
) -> TabularColumnRow:
    from cyrenza.cre.tabular import (
        TabularDomainError,
        mark_dependents_stale,
        order_columns_by_dependencies,
        record_activity,
        referenced_columns,
        validate_column_definition,
    )

    await _require_editable_review(session, work=work, review=review)
    if review.version != int(changes["expected_version"]):
        raise TabularDomainError("Tabular work changed; reload before saving")
    column = await session.scalar(
        select(TabularColumnRow).where(
            TabularColumnRow.id == column_id,
            TabularColumnRow.tabular_id == review.id,
        )
    )
    if column is None:
        raise LookupError("Tabular column not found")
    mode = changes.get("mode") or column.mode
    data_type = changes.get("data_type") or column.data_type
    instruction = changes.get("instruction") if changes.get("instruction") is not None else column.instruction
    dependencies = changes.get("dependency_column_ids")
    dependencies = list(column.dependency_column_ids or []) if dependencies is None else list(dependencies)
    calculation = changes.get("calculation")
    calculation = dict(column.calculation or {}) if calculation is None else dict(calculation)
    conditions = changes.get("conditions")
    conditions = list(column.conditions or []) if conditions is None else list(conditions)
    existing = list(
        (
            await session.scalars(
                select(TabularColumnRow).where(
                    TabularColumnRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    existing_ids = {item.id for item in existing}
    if "dependency_column_keys" in changes:
        by_key = {item.key: item for item in existing}
        dependency_keys = list(changes["dependency_column_keys"] or [])
        if not set(dependency_keys).issubset(by_key):
            raise TabularDomainError("Every updated dependency must belong to this table")
        key_references = referenced_columns(calculation, conditions, key_name="column_key")
        if not key_references.issubset(set(dependency_keys)):
            raise TabularDomainError("Every updated calculation reference must be declared")
        dependencies = [by_key[key].id for key in dependency_keys]
        if calculation:
            calculation["operands"] = [
                {"column_id":by_key[operand["column_key"]].id} if "column_key" in operand else dict(operand)
                for operand in calculation.get("operands") or []
            ]
        conditions = [{**condition, "column_id":by_key[condition["column_key"]].id}
                      if "column_key" in condition else dict(condition) for condition in conditions]
    if column.id in dependencies or not set(dependencies).issubset(existing_ids):
        raise TabularDomainError("Column dependencies must be other columns in this Tabular work")
    references = referenced_columns(calculation, conditions, key_name="column_id")
    if not references.issubset(set(dependencies)):
        raise TabularDomainError("Every calculated reference must be a declared dependency")
    order_columns_by_dependencies(existing, dependency_overrides={column.id: dependencies})
    validate_column_definition(
        mode=mode,
        data_type=data_type,
        instruction=instruction,
        dependencies=dependencies,
        calculation=calculation,
        conditions=conditions,
    )
    # Repeating an identical, valid question is a read, not a new revision.
    # Resolve keys and enforce authority/version first; never use this shortcut
    # to accept a stale write or conceal an actual change in method or inputs.
    unchanged = all(
        changes.get(field) is None or changes[field] == getattr(column, field)
        for field in ("label", "instruction", "data_type", "mode", "is_required", "format_config", "position")
    ) and (
        dependencies == list(column.dependency_column_ids or [])
        and calculation == dict(column.calculation or {})
        and conditions == list(column.conditions or [])
    )
    if unchanged:
        return column
    # Coverage changes whether evidence is sufficient for the assignment,
    # not what the source says. Do not re-extract verified facts solely to
    # change required/at-least-one metadata. Units and methods still invalidate.
    proposed_format = changes.get('format_config')
    proposed_format = dict(column.format_config or {}) if proposed_format is None else dict(proposed_format)
    coverage_only = all(changes.get(field) is None or changes[field] == getattr(column, field)
        for field in ('label', 'instruction', 'data_type', 'mode', 'position')) and (
            dependencies == list(column.dependency_column_ids or [])
            and calculation == dict(column.calculation or {}) and conditions == list(column.conditions or [])
            and {key: value for key, value in proposed_format.items() if key != 'required_scope'}
            == {key: value for key, value in (column.format_config or {}).items() if key != 'required_scope'})
    position = changes.get("position")
    if position is not None and position != column.position:
        ordered = sorted(existing, key=lambda item: item.position)
        ordered.remove(column)
        ordered.insert(min(int(position), len(ordered)), column)
        for index, item in enumerate(ordered):
            item.position = -(index + 1)
        await session.flush()
        for index, item in enumerate(ordered):
            item.position = index
    for field in ("label", "instruction", "data_type", "mode", "is_required", "format_config"):
        if changes.get(field) is not None:
            setattr(column, field, changes[field])
    column.dependency_column_ids = dependencies
    column.calculation = calculation
    column.conditions = conditions
    review.version += 1
    for cell in [] if coverage_only else list(
        (
            await session.scalars(
                select(TabularCellRow).where(
                    TabularCellRow.column_id == column.id,
                )
            )
        ).all()
    ):
        cell.is_stale = True
        cell.execution_status = "stale"
        await mark_dependents_stale(
            session,
            tabular_id=review.id,
            source_column_id=column.id,
            row_id=cell.row_id,
        )
    record_activity(
        session,
        review,
        activity_type="column_updated",
        actor_user_id=user_id,
        target_type="column",
        target_id=column.id,
        summary=f"Updated Tabular column: {column.label}",
    )
    await session.flush()
    return column


async def delete_work_schedule_column(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    column_id: str,
    user_id: str,
) -> None:
    from cyrenza.cre.tabular import TabularDomainError, record_activity

    await _require_editable_review(session, work=work, review=review)
    column = await session.scalar(
        select(TabularColumnRow).where(
            TabularColumnRow.id == column_id,
            TabularColumnRow.tabular_id == review.id,
        )
    )
    if column is None:
        raise LookupError("Tabular column not found")
    all_columns = list(
        (
            await session.scalars(
                select(TabularColumnRow).where(
                    TabularColumnRow.tabular_id == review.id,
                )
            )
        ).all()
    )
    if any(column.id in (item.dependency_column_ids or []) for item in all_columns):
        raise TabularDomainError("Remove dependent columns before deleting this column")
    record_activity(
        session,
        review,
        activity_type="column_deleted",
        actor_user_id=user_id,
        target_type="column",
        target_id=column.id,
        summary=f"Deleted Tabular column: {column.label}",
    )
    await session.execute(
        delete(TabularCellRow).where(
            TabularCellRow.column_id == column.id,
        )
    )
    await session.delete(column)
    review.version += 1


async def update_work_schedule_row(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    row_id: str,
    user_id: str,
    changes: dict[str, Any],
) -> TabularSubjectRow:
    from cyrenza.cre.tabular import TabularDomainError, record_activity

    await _require_editable_review(session, work=work, review=review)
    if review.version != int(changes["expected_version"]):
        raise TabularDomainError("Tabular work changed; reload before saving")
    row = await session.scalar(
        select(TabularSubjectRow).where(
            TabularSubjectRow.id == row_id,
            TabularSubjectRow.tabular_id == review.id,
        )
    )
    if row is None:
        raise LookupError("Tabular row not found")
    position = changes.get("position")
    if position is not None and position != row.position:
        ordered = list(
            (
                await session.scalars(
                    select(TabularSubjectRow)
                    .where(
                        TabularSubjectRow.tabular_id == review.id,
                    )
                    .order_by(TabularSubjectRow.position)
                )
            ).all()
        )
        ordered.remove(row)
        ordered.insert(min(int(position), len(ordered)), row)
        for index, item in enumerate(ordered):
            item.position = -(index + 1)
        await session.flush()
        for index, item in enumerate(ordered):
            item.position = index
    for field in ("label", "subject_id", "assigned_user_id", "flag", "is_locked", "review_status"):
        if changes.get(field) is not None:
            setattr(row, field, changes[field])
    if changes.get("is_locked") is True and (changes.get("review_status") or row.review_status) != "verified":
        raise TabularDomainError("Only verified rows can be locked")
    review.version += 1
    record_activity(
        session,
        review,
        activity_type="row_updated",
        actor_user_id=user_id,
        target_type="row",
        target_id=row.id,
        summary=f"Updated Tabular row: {row.label}",
    )
    await session.flush()
    return row


async def delete_work_schedule_row(
    session,
    *,
    work: ProfessionalWorkRow,
    review: TabularTableRow,
    row_id: str,
    user_id: str,
) -> None:
    from cyrenza.cre.tabular import TabularDomainError, record_activity

    await _require_editable_review(session, work=work, review=review)
    row = await session.scalar(
        select(TabularSubjectRow).where(
            TabularSubjectRow.id == row_id,
            TabularSubjectRow.tabular_id == review.id,
        )
    )
    if row is None:
        raise LookupError("Tabular row not found")
    if row.is_locked:
        raise TabularDomainError("Unlock this professionally verified row before deleting it")
    record_activity(
        session,
        review,
        activity_type="row_deleted",
        actor_user_id=user_id,
        target_type="row",
        target_id=row.id,
        summary=f"Deleted Tabular row: {row.label}",
    )
    await session.execute(
        delete(TabularCellRow).where(
            TabularCellRow.row_id == row.id,
        )
    )
    review.context_sources = [source for source in review.context_sources or [] if source.get("row_id") != row.id]
    await session.delete(row)
    review.version += 1


async def _require_editable_review(session, *, work, review) -> None:
    from cyrenza.cre.tabular import TabularDomainError

    await session.refresh(work, with_for_update=True)
    if review.professional_work_id != work.id or review.workspace_id != work.workspace_id:
        raise TabularDomainError("Tabular work is outside this Work boundary")
    if work.status in {"in_review", "accepted", "cancelled"} or review.status in {"running", "archived"}:
        raise TabularDomainError("Return or correct the Work before changing its Tabular structure")


def _validate_source(work, source, file) -> None:
    from cyrenza.cre.tabular import TabularDomainError

    if (
        file is None
        or source.professional_work_id != work.id
        or file.tenant_id != work.tenant_id
        or file.workspace_id != work.workspace_id
        or source.tenant_id != work.tenant_id
        or source.workspace_id != work.workspace_id
    ):
        raise TabularDomainError("Schedule evidence is outside its Work boundary")
    if file.deleted_at is not None or file.status != "ready":
        raise TabularDomainError(f"Source {file.filename} is unavailable or not fully processed")
    if file.security_status != "clean":
        raise TabularDomainError(f"Source {file.filename} has not passed security processing")
    if file.version != source.vault_file_version or file.content_hash != source.content_hash:
        raise TabularDomainError("Work evidence changed; admit and confirm the new version before execution")


async def work_row_sources(session, *, row, review) -> list[dict[str, Any]]:
    from cyrenza.cre.tabular import TabularDomainError, _replacement_authority

    work = await session.get(ProfessionalWorkRow, review.professional_work_id)
    if work is None:
        raise TabularDomainError("The row has no authoritative Work boundary")
    evidence_ids = bound_work_evidence_ids(row=row, review=review)
    deal_source_links = list(
        (
            await session.scalars(
                select(TabularSubjectSourceRow).where(
                    TabularSubjectSourceRow.row_id == row.id,
                )
            )
        ).all()
    )
    deal_document_ids = {source.deal_document_id for source in deal_source_links}
    source_by_document_id = {source.deal_document_id: source for source in deal_source_links}
    replacement_authority: dict[str, set[str]] = {}
    authority_as_of = datetime.now(UTC).date()
    if review.deal_id is not None and deal_document_ids:
        relationships = list(
            (
                await session.scalars(
                    select(DealDocumentRelationshipRow).where(
                        DealDocumentRelationshipRow.tenant_id == review.tenant_id,
                        DealDocumentRelationshipRow.workspace_id == review.workspace_id,
                        DealDocumentRelationshipRow.deal_id == review.deal_id,
                        DealDocumentRelationshipRow.status == "confirmed",
                    )
                )
            ).all()
        )
        replacement_authority = _replacement_authority(
            relationships,
            deal_document_ids,
            as_of=authority_as_of,
        )
    payloads: list[dict[str, Any]] = []
    for evidence_id in dict.fromkeys(evidence_ids):
        evidence = await session.get(ProfessionalWorkEvidenceRow, evidence_id)
        if evidence is None or evidence.professional_work_id != work.id:
            raise TabularDomainError("The row has no admitted Work evidence")
        file = await session.get(VaultFileRow, evidence.vault_file_id)
        _validate_source(work, evidence, file)
        deal_document_id = None
        if review.deal_id is not None:
            deal_document_id = await session.scalar(
                select(DealDocumentRow.id)
                .where(
                    DealDocumentRow.deal_id == review.deal_id,
                    DealDocumentRow.vault_file_id == file.id,
                )
                .order_by(DealDocumentRow.created_at.desc())
                .limit(1)
            )
        deal_source = source_by_document_id.get(deal_document_id)
        if (
            deal_source is not None
            and deal_source.source_hash
            and file.content_hash
            and deal_source.source_hash != file.content_hash
        ):
            raise TabularDomainError(
                f"Source version changed for {file.filename}; relink or confirm the current version"
            )
        structure = await session.scalar(
            select(VaultDocumentStructureRow).where(
                VaultDocumentStructureRow.vault_file_id == file.id,
                VaultDocumentStructureRow.representation_version == REPRESENTATION_VERSION,
                VaultDocumentStructureRow.source_hash == file.content_hash,
            )
        )
        if structure is None:
            _, canonical = await create_or_replace_structure(session, file_row=file)
        else:
            canonical = canonical_from_row(structure)
        nodes = citable_nodes(canonical)
        if canonical.status != "complete" or not nodes:
            raise TabularDomainError("Work evidence does not have complete, citeable structure")
        payloads.extend(
            {
                "source_key": f"work_evidence:{evidence.id}:node:{node['node_id']}",
                "source_type": "vault",
                "source_id": file.id,
                "deal_document_id": deal_document_id,
                "filename": file.filename,
                "content": node["content"],
                "source_hash": canonical.source_hash,
                "citation_marker": None,
                "source_role": ("controlling" if deal_document_id in replacement_authority else "context"),
                "authority": {
                    "as_of": authority_as_of.isoformat(),
                    "replaces_document_ids": sorted(
                        replacement_authority.get(deal_document_id, set()) if deal_document_id is not None else set()
                    ),
                },
                "source_locator": {
                    **dict(node.get("locator") or {}),
                    "node_id": node["node_id"],
                    "node_kind": node["kind"],
                    "node_hash": node.get("source_hash"),
                    "work_evidence_id": evidence.id,
                    "vault_file_id": file.id,
                    "vault_file_version": evidence.vault_file_version,
                },
            }
            for node in nodes
        )
    if not payloads:
        raise TabularDomainError("The row has no admitted Work evidence")
    return payloads


def bound_work_evidence_ids(*, row, review) -> list[str]:
    evidence_ids = []
    if row.record_key.startswith("work_evidence:"):
        # Older Work rows included the CRE subject type between the prefix and
        # evidence UUID (for example ``work_evidence:lender:<id>``). The row's
        # subject_type already owns that meaning; source admission must resolve
        # the exact evidence identifier in either representation.
        evidence_ids.append(row.record_key.rsplit(":", 1)[-1])
    evidence_ids.extend(
        str((source.get("detail") or {}).get("work_evidence_id") or "")
        for source in review.context_sources or []
        if source.get("row_id") == row.id and (source.get("detail") or {}).get("work_evidence_id")
    )
    return list(dict.fromkeys(evidence_ids))


async def work_schedule_source_exceptions(session, *, review, rows):
    from cyrenza.cre.tabular import TabularDomainError

    exceptions = []
    bound = {row.id: bound_work_evidence_ids(row=row, review=review) for row in rows}
    identifiers = {identifier for values in bound.values() for identifier in values}
    superseded = set((await session.scalars(select(ProfessionalWorkEvidenceRow.id)
        .join(VaultFileRow, VaultFileRow.id == ProfessionalWorkEvidenceRow.vault_file_id)
        .where(ProfessionalWorkEvidenceRow.id.in_(identifiers),
               ProfessionalWorkEvidenceRow.tenant_id == review.tenant_id,
               VaultFileRow.is_latest.is_(False)))).all()) if identifiers else set()
    for row in rows:
        if superseded.intersection(bound[row.id]):
            exceptions.append({"type": "source_unavailable_or_changed", "row_id": row.id,
                "message": "Linked evidence was superseded; update the table from the current source before producing new work"})
        if review.deal_id is not None and not bound_work_evidence_ids(row=row, review=review):
            # Deal compatibility rows retain their governed Deal-document
            # source graph until they are explicitly migrated to Work evidence.
            continue
        try:
            await work_row_sources(session, row=row, review=review)
        except TabularDomainError as exc:
            exceptions.append({"type": "source_unavailable_or_changed", "row_id": row.id, "message": str(exc)})
    return exceptions
