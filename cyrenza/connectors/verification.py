"""Observed connector verification; configuration alone is never proof."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.connectors.base import ConnectorContext
from cyrenza.models import ConnectorConfigRow, ConnectorSyncLogRow, VaultFileRow

_BROWSABLE_CONNECTORS = frozenset({
    "gmail", "outlook", "google_drive", "onedrive",
})


async def verify_configured_connector(
    session: AsyncSession,
    *,
    config: ConnectorConfigRow,
    user_id: str,
    redis: Any,
    encryption_key: str,
) -> dict[str, Any]:
    """Run read-only provider probes and inspect the persisted ingestion trail."""
    checked_at = datetime.now(UTC)
    checks: list[dict[str, Any]] = []
    connector_type = config.connector_type.removeprefix("runtime:")
    if config.connector_type.startswith("runtime:"):
        checks.append(_check(
            "paid_query_entitlement",
            "not_observed",
            "On-demand paid-source verification requires a successful licensed query.",
        ))
        report = _report(
            connector_type=connector_type,
            checked_at=checked_at,
            checks=checks,
            status="unverified",
            proof_level="configured_only",
        )
        _persist(config, report, checked_at)
        await session.flush()
        return report

    from cyrenza.connectors.registry import get_connector_registry

    connector = get_connector_registry().instantiate(config.connector_type)
    if connector is None:
        checks.append(_check(
            "provider_runtime", "failed", "Connector implementation unavailable.",
        ))
        report = _report(
            connector_type=connector_type,
            checked_at=checked_at,
            checks=checks,
            status="failed",
            proof_level="configured_only",
        )
        _persist(config, report, checked_at)
        await session.flush()
        return report

    context = ConnectorContext(
        tenant_id=config.tenant_id,
        workspace_id=config.workspace_id,
        user_id=user_id,
        db=session,
        redis=redis,
        encryption_key=encryption_key,
        connector_id=config.id,
    )
    try:
        health = await connector.test_connection(context)
        checks.append(_check(
            "credential_health",
            "passed" if health.connected else "failed",
            health.message or (
                "Provider accepted the configured credential."
                if health.connected else "Provider rejected the configured credential."
            ),
            details=_safe_health_details(health.details),
        ))
    # rationale: provider connectors normalize several HTTP/OAuth SDK families;
    # verification records a failed probe without losing the remaining checks.
    except Exception as exc:
        checks.append(_check(
            "credential_health", "failed",
            f"Provider health probe failed: {type(exc).__name__}.",
        ))

    if connector_type in _BROWSABLE_CONNECTORS:
        try:
            from cyrenza.connectors.selection import browse_connected_source

            first = await browse_connected_source(
                config.connector_type,
                context,
                parent_id=None,
                query=None,
                cursor=None,
                limit=10,
            )
            checks.append(_check(
                "read_scope",
                "passed",
                "Provider returned a readable resource page.",
                details={"first_page_item_count": len(first.items)},
            ))
            if first.next_cursor:
                second = await browse_connected_source(
                    config.connector_type,
                    context,
                    parent_id=None,
                    query=None,
                    cursor=first.next_cursor,
                    limit=10,
                )
                first_ids = {item.resource_id for item in first.items}
                second_ids = {item.resource_id for item in second.items}
                duplicate_ids = first_ids & second_ids
                checks.append(_check(
                    "pagination",
                    "failed" if duplicate_ids else "passed",
                    (
                        "Second provider page repeated resource identifiers."
                        if duplicate_ids
                        else "Provider cursor advanced to a distinct second page."
                    ),
                    details={
                        "second_page_item_count": len(second.items),
                        "duplicate_resource_count": len(duplicate_ids),
                    },
                ))
            else:
                checks.append(_check(
                    "pagination", "not_applicable",
                    "The accessible sample fit on one provider page.",
                ))
        # rationale: provider browse implementations expose unrelated HTTP and
        # credential errors; the verification report must fail this bounded probe.
        except Exception as exc:
            checks.append(_check(
                "read_scope", "failed",
                f"Provider browse probe failed: {type(exc).__name__}.",
            ))
            checks.append(_check(
                "pagination", "not_observed",
                "Pagination cannot be tested until the first page succeeds.",
            ))

    latest_success = await session.scalar(
        select(ConnectorSyncLogRow)
        .where(
            ConnectorSyncLogRow.connector_id == config.id,
            ConnectorSyncLogRow.status.in_(("success", "partial")),
        )
        .order_by(ConnectorSyncLogRow.created_at.desc())
        .limit(1)
    )
    if latest_success is None:
        checks.append(_check(
            "sync_execution", "not_observed",
            "No successful or partial provider sync has been recorded.",
        ))
    else:
        checks.append(_check(
            "sync_execution",
            "passed" if latest_success.status == "success" else "failed",
            (
                "A successful provider sync is recorded."
                if latest_success.status == "success"
                else "The latest observed sync was only partially successful."
            ),
            details={
                "sync_log_id": latest_success.id,
                "files_synced": latest_success.files_synced,
                "files_failed": latest_success.files_failed,
            },
        ))

    candidates = list((await session.scalars(
        select(VaultFileRow)
        .where(
            VaultFileRow.tenant_id == config.tenant_id,
            VaultFileRow.workspace_id == config.workspace_id,
            VaultFileRow.deleted_at.is_(None),
        )
        .order_by(VaultFileRow.created_at.desc())
        .limit(2000)
    )).all())
    linked_files = [
        row for row in candidates
        if str((row.metadata_ or {}).get("source_connector_id") or "") == config.id
    ]
    if not linked_files:
        checks.extend([
            _check(
                "provenance_persistence", "not_observed",
                "No Vault file is linked to this exact connector configuration.",
            ),
            _check(
                "ingestion_completion", "not_observed",
                "No linked Vault file exists to inspect for completed ingestion.",
            ),
        ])
    else:
        provenance_failures = [
            row for row in linked_files
            if (row.metadata_ or {}).get("provenance_source") != "connector_sync"
            or (row.metadata_ or {}).get("source_connector")
            != config.connector_type.removeprefix("runtime:")
        ]
        incomplete = [
            row for row in linked_files
            if row.status != "ready" or row.indexing_status != "indexed"
        ]
        checks.extend([
            _check(
                "provenance_persistence",
                "failed" if provenance_failures else "passed",
                (
                    "One or more linked files lost connector provenance."
                    if provenance_failures
                    else "Every linked Vault file preserves connector provenance."
                ),
                details={
                    "linked_file_count": len(linked_files),
                    "provenance_failure_count": len(provenance_failures),
                },
            ),
            _check(
                "ingestion_completion",
                "failed" if incomplete else "passed",
                (
                    "One or more linked files have not completed trusted ingestion."
                    if incomplete
                    else "Every linked Vault file is ready and indexed."
                ),
                details={
                    "linked_file_count": len(linked_files),
                    "incomplete_file_count": len(incomplete),
                },
            ),
        ])

    statuses = {check["status"] for check in checks}
    required = {
        "credential_health", "read_scope", "sync_execution",
        "provenance_persistence", "ingestion_completion",
    }
    by_name = {check["check"]: check["status"] for check in checks}
    fully_verified = all(by_name.get(name) == "passed" for name in required) and (
        by_name.get("pagination") in {"passed", "not_applicable"}
    )
    if fully_verified:
        status = "verified"
        proof_level = "end_to_end_observed"
    elif "failed" in statuses:
        status = "failed"
        proof_level = (
            "credential_validated"
            if by_name.get("credential_health") == "passed"
            else "configured_only"
        )
    else:
        status = "partial"
        proof_level = (
            "credential_and_read_validated"
            if by_name.get("read_scope") == "passed"
            else "configured_only"
        )
    report = _report(
        connector_type=connector_type,
        checked_at=checked_at,
        checks=checks,
        status=status,
        proof_level=proof_level,
    )
    _persist(config, report, checked_at)
    await session.flush()
    return report


def _check(
    name: str,
    status: str,
    summary: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "check": name,
        "status": status,
        "summary": summary,
        "details": details or {},
    }


def _report(
    *,
    connector_type: str,
    checked_at: datetime,
    checks: list[dict[str, Any]],
    status: str,
    proof_level: str,
) -> dict[str, Any]:
    return {
        "connector_type": connector_type,
        "status": status,
        "proof_level": proof_level,
        "checked_at": checked_at.isoformat(),
        "checks": checks,
        "claim_boundary": (
            "Verified means this exact configuration completed the observed checks. "
            "It does not establish future provider availability or permissions "
            "outside the tested account and scope."
        ),
    }


def _persist(
    config: ConnectorConfigRow,
    report: dict[str, Any],
    checked_at: datetime,
) -> None:
    config.verification_status = str(report["status"])
    config.verification_checked_at = checked_at
    config.verification_report = report


def _safe_health_details(details: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "email", "email_address", "display_name", "messages_total",
        "tenant", "account",
    }
    return {
        key: value for key, value in dict(details or {}).items()
        if key in allowed and isinstance(value, (str, int, float, bool, type(None)))
    }


__all__ = ["verify_configured_connector"]
