"""Import explicitly selected connected-source evidence into Deal Intake."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import select

from cyrenza.connectors.selection import SUPPORTED_SELECTION_CONNECTORS
from cyrenza.cre.deal_intake import (
    append_intake_event,
    attach_vault_file,
    begin_intake_preparation,
    prepare_intake,
)
from cyrenza.models import (
    ConnectorConfigRow,
    DealIntakeEventRow,
    DealIntakeRow,
    VaultFileRow,
)

logger = structlog.get_logger(__name__)


async def import_already_completed(
    session: Any,
    *,
    intake_id: str,
    idempotency_key: str,
) -> bool:
    events = list((await session.scalars(
        select(DealIntakeEventRow)
        .where(
            DealIntakeEventRow.intake_id == intake_id,
            DealIntakeEventRow.event_type == "connected_import_completed",
        )
        .order_by(DealIntakeEventRow.sequence.desc())
        .limit(100)
    )).all())
    return any(
        str((event.payload or {}).get("idempotency_key") or "") == idempotency_key
        for event in events
    )


async def start_connected_intake_import(
    session: Any,
    *,
    intake: DealIntakeRow,
    connector: ConnectorConfigRow,
    resource_ids: list[str],
    idempotency_key: str,
    user_id: str,
) -> bool:
    """Validate, durably start and supervise one selected-source import.

    Returns ``False`` when the same idempotency key already completed and
    ``True`` when a new supervised import was queued.
    """
    selected = list(dict.fromkeys(str(item) for item in resource_ids if item))
    if not 1 <= len(selected) <= 100:
        raise ValueError("Select between 1 and 100 connected-source items")
    if len(idempotency_key.strip()) < 8:
        raise ValueError("idempotency_key must contain at least 8 characters")
    if await import_already_completed(
        session,
        intake_id=intake.id,
        idempotency_key=idempotency_key,
    ):
        return False
    if intake.status == "processing":
        raise ValueError("This Deal intake is already processing evidence")
    if (
        connector.tenant_id != intake.tenant_id
        or connector.workspace_id != intake.workspace_id
        or not connector.is_active
        or connector.connector_type not in SUPPORTED_SELECTION_CONNECTORS
    ):
        raise ValueError("Connected source not found")

    existing_file_count = int((intake.document_summary or {}).get("file_count") or 0)
    intake.evidence_mode = "mixed" if existing_file_count else "connected"
    intake.status = "processing"
    await append_intake_event(
        session,
        intake=intake,
        event_type="connected_import_started",
        payload={
            "idempotency_key": idempotency_key,
            "connector_id": connector.id,
            "source_provider": connector.connector_type,
            "selected_count": len(selected),
            "resource_ids": selected,
            "requested_by_user_id": user_id,
        },
    )
    await session.commit()

    from cyrenza.observability.task_manager import spawn

    spawn(
        f"deal_intake_connected_import:{intake.id}",
        run_connected_intake_import(
            intake_id=intake.id,
            connector_id=connector.id,
            resource_ids=selected,
            idempotency_key=idempotency_key,
            tenant_id=intake.tenant_id,
            user_id=user_id,
        ),
    )
    return True


async def recover_interrupted_connected_intakes(
    session: Any,
    *,
    stale_before: datetime,
    limit: int = 100,
) -> int:
    """Return stale connected imports to a retryable state.

    Connected-source transfer runs as a supervised in-process task after the
    ``connected_import_started`` event commits. A hard process exit cannot run
    that task's exception handler, so the durable Intake row would otherwise
    remain ``processing`` forever. The scheduler calls this recovery boundary
    and records a visible event; the original idempotency key may then be
    retried without creating a second Deal or duplicating completed imports.
    """
    rows = list((await session.scalars(
        select(DealIntakeRow)
        .where(
            DealIntakeRow.status == "processing",
            DealIntakeRow.evidence_mode.in_({"connected", "mixed"}),
            DealIntakeRow.updated_at < stale_before,
        )
        .order_by(DealIntakeRow.updated_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )).all())
    recovered = 0
    for intake in rows:
        started = await session.scalar(
            select(DealIntakeEventRow)
            .where(
                DealIntakeEventRow.intake_id == intake.id,
                DealIntakeEventRow.event_type == "connected_import_started",
            )
            .order_by(DealIntakeEventRow.sequence.desc())
            .limit(1)
        )
        if started is None:
            continue
        terminal = await session.scalar(
            select(DealIntakeEventRow)
            .where(
                DealIntakeEventRow.intake_id == intake.id,
                DealIntakeEventRow.event_type.in_({
                    "connected_import_completed",
                    "connected_import_failed",
                    "connected_import_interrupted",
                }),
            )
            .order_by(DealIntakeEventRow.sequence.desc())
            .limit(1)
        )
        if terminal is not None and terminal.sequence > started.sequence:
            continue
        payload = dict(started.payload or {})
        intake.status = "draft"
        intake.processing_errors = [
            *list(intake.processing_errors or []),
            {
                "operation": "connected_import",
                "connector_id": payload.get("connector_id"),
                "message": (
                    "Connected-source import was interrupted before completion; "
                    "the same selection can be retried safely"
                ),
            },
        ][-20:]
        intake.updated_at = datetime.now(UTC)
        await append_intake_event(
            session,
            intake=intake,
            event_type="connected_import_interrupted",
            payload={
                "idempotency_key": payload.get("idempotency_key"),
                "connector_id": payload.get("connector_id"),
                "retryable": True,
            },
        )
        recovered += 1
    if recovered:
        await session.commit()
    return recovered


async def run_connected_intake_import(
    *,
    intake_id: str,
    connector_id: str,
    resource_ids: list[str],
    idempotency_key: str,
    tenant_id: str,
    user_id: str,
) -> None:
    """Background import using the authoritative connector and Vault paths."""
    from cyrenza.config import get_settings
    from cyrenza.connectors.base import ConnectorContext, SyncOptions
    from cyrenza.connectors.registry import get_connector_registry
    from cyrenza.db import (
        get_redis,
        get_worker_session_factory,
        set_current_tenant,
    )

    session_factory = get_worker_session_factory()
    try:
        set_current_tenant(tenant_id)
        async with session_factory() as session:
            intake = await session.get(DealIntakeRow, intake_id)
            config = await session.get(ConnectorConfigRow, connector_id)
            if (
                intake is None
                or config is None
                or intake.tenant_id != tenant_id
                or config.tenant_id != tenant_id
                or config.workspace_id != intake.workspace_id
                or not config.is_active
                or config.connector_type not in SUPPORTED_SELECTION_CONNECTORS
            ):
                raise RuntimeError("The connected source is no longer available")

            connector = get_connector_registry().instantiate(config.connector_type)
            if connector is None:
                raise RuntimeError("The connected source provider is unavailable")
            ctx = ConnectorContext(
                tenant_id=tenant_id,
                workspace_id=intake.workspace_id,
                user_id=user_id,
                db=session,
                redis=get_redis(),
                encryption_key=get_settings().connector_encryption_key,
                connector_id=config.id,
            )
            result = await connector.sync(
                ctx,
                SyncOptions(resource_ids=resource_ids),
            )
            imported_files = list(result.source_metadata.get("imported_files") or [])
            if not imported_files:
                raise RuntimeError(
                    "No supported evidence was found in the selected source"
                )

            for imported in imported_files:
                vault_file_id = str(imported.get("vault_file_id") or "")
                vault_file = await session.get(VaultFileRow, vault_file_id)
                if (
                    vault_file is None
                    or vault_file.tenant_id != tenant_id
                    or vault_file.workspace_id != intake.workspace_id
                ):
                    continue
                await attach_vault_file(
                    session,
                    intake=intake,
                    vault_file=vault_file,
                    source_provider=config.connector_type,
                    source_reference=str(imported.get("source_reference") or "") or None,
                    source_path=str(imported.get("source_path") or "") or None,
                    metadata={
                        **dict(imported.get("metadata") or {}),
                        "connector_id": connector_id,
                    },
                )
                await append_intake_event(
                    session,
                    intake=intake,
                    event_type="connected_item_imported",
                    payload={
                        "idempotency_key": idempotency_key,
                        "vault_file_id": vault_file.id,
                        "filename": vault_file.filename,
                        "source_provider": config.connector_type,
                    },
                )
                # Make each imported item and its classification visible to an
                # already-connected browser instead of batching all progress
                # behind the final provider response.
                intake.updated_at = datetime.now(UTC)
                await session.commit()

            await begin_intake_preparation(session, intake=intake)
            await session.commit()
            await prepare_intake(
                session, intake=intake, emit_started=False,
            )
            await append_intake_event(
                session,
                intake=intake,
                event_type="connected_import_completed",
                payload={
                    "idempotency_key": idempotency_key,
                    "connector_id": connector_id,
                    "source_provider": config.connector_type,
                    "file_count": len(imported_files),
                },
            )
            await session.commit()
    # rationale: this is the terminal boundary of a supervised background job;
    # every provider, storage, and database failure must become durable Intake
    # failure state instead of escaping the task and leaving the UI processing.
    except Exception as exc:
        logger.warning(
            "connected_deal_intake_import_failed",
            intake_id=intake_id,
            connector_id=connector_id,
            error=str(exc)[:300],
        )
        set_current_tenant(tenant_id)
        async with session_factory() as recovery_session:
            intake = await recovery_session.get(DealIntakeRow, intake_id)
            if intake is None or intake.tenant_id != tenant_id:
                return
            intake.status = "draft"
            intake.processing_errors = [
                *list(intake.processing_errors or []),
                {
                    "operation": "connected_import",
                    "connector_id": connector_id,
                    "message": str(exc)[:500],
                },
            ][-20:]
            await append_intake_event(
                recovery_session,
                intake=intake,
                event_type="connected_import_failed",
                payload={
                    "idempotency_key": idempotency_key,
                    "connector_id": connector_id,
                    "message": str(exc)[:500],
                },
            )
            await recovery_session.commit()


__all__ = [
    "import_already_completed",
    "recover_interrupted_connected_intakes",
    "run_connected_intake_import",
    "start_connected_intake_import",
]
