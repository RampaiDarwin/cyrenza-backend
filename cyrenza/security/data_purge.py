"""
GDPR Article 17 — cascade data deletion.
Marks accounts for deletion, then purges all associated data after retention period.
"""

from __future__ import annotations

from datetime import UTC, datetime

import structlog
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.db_typing import affected_rows
from cyrenza.security.audit import log_security_event

logger = structlog.get_logger(__name__)

# Retention period before permanent deletion (days)
DELETION_RETENTION_DAYS = 30


async def schedule_data_purge(
    user_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> datetime:
    """
    Mark a user account for deletion. Returns the scheduled purge date.
    The actual purge runs via the scheduler after DELETION_RETENTION_DAYS.
    """
    from cyrenza.models import UserRow

    now = datetime.now(UTC)

    await db.execute(
        update(UserRow)
        .where(UserRow.id == user_id, UserRow.tenant_id == tenant_id)
        .values(
            status="deletion_pending",
            deletion_requested_at=now,
        )
    )

    await log_security_event(
        event_type="account.deletion_requested",
        tenant_id=tenant_id,
        actor_id=user_id,
        resource_type="user",
        resource_id=user_id,
        db=db,
    )

    from datetime import timedelta
    purge_date = now + timedelta(days=DELETION_RETENTION_DAYS)
    logger.info("data_purge_scheduled", user_id=user_id, purge_date=purge_date.isoformat())
    return purge_date


async def cancel_data_purge(
    user_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> None:
    """Cancel a pending deletion request (within retention period)."""
    from cyrenza.models import UserRow

    await db.execute(
        update(UserRow)
        .where(UserRow.id == user_id, UserRow.tenant_id == tenant_id)
        .values(status="active", deletion_requested_at=None)
    )
    logger.info("data_purge_cancelled", user_id=user_id)


class PurgeLockHeldError(RuntimeError):
    """Raised when :func:`execute_data_purge` is called while another
    purge for the same user is already in progress (Phase 7 B4)."""


async def execute_data_purge(
    user_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> dict[str, int]:
    """Permanently delete all user data.

    Phase 7 B4: acquires the per-user purge lock for the duration of
    the run. Concurrent upload attempts are short-circuited with
    HTTP 423 Locked via
    :func:`cyrenza.security.purge_lock.is_purge_in_progress`. Raises
    :class:`PurgeLockHeldError` if the lock is already held by another
    caller.

    Called by the scheduler after the retention window or by the
    admin endpoint for immediate purges. Returns counts of deleted
    records per table.
    """
    from cyrenza.models import (
        ApiKeyRow,
        ArtifactRow,
        ConversationRow,
        MemoryRow,
        MessageRow,
        UsageEventRow,
        VaultFileRow,
    )
    from cyrenza.security.purge_lock import (
        acquire_purge_lock,
        release_purge_lock,
    )

    # Phase 7 B4: serialise per-user purges.
    acquired = await acquire_purge_lock(
        db, user_id,
        tenant_id=tenant_id,
        reason=f"data_purge tenant={tenant_id}",
    )
    if not acquired:
        logger.warning("data_purge_lock_held", user_id=user_id)
        raise PurgeLockHeldError(
            f"Another purge for user {user_id} is already in progress"
        )

    try:
        return await _execute_data_purge_body(
            user_id, tenant_id, db,
            ConversationRow, MessageRow, ArtifactRow, VaultFileRow,
            MemoryRow, ApiKeyRow, UsageEventRow,
        )
    # rationale: a GDPR purge spans database and external stores; every
    # unexpected provider failure must rollback before releasing the lock.
    except Exception:
        # The body deliberately spans database and external stores. Never let
        # lock release commit a half-finished database transaction after an
        # object/vector/provider failure. External deletions are idempotent;
        # durable rows remain as the retry ledger.
        await db.rollback()
        raise
    finally:
        # Always release, even if the body raised. The lease would
        # eventually expire via the reconciler, but a prompt release
        # unblocks the user's uploads immediately.
        try:
            await release_purge_lock(db, user_id, tenant_id=tenant_id)
        # rationale: cascading purge best-effort; partial purge logs incomplete records for retry
        except Exception as e:
            logger.warning(
                "data_purge_lock_release_failed",
                user_id=user_id, error=str(e),
            )


async def _execute_data_purge_body(
    user_id: str,
    tenant_id: str,
    db: AsyncSession,
    conversation_row, message_row, artifact_row, vault_file_row,
    memory_row, api_key_row, usage_event_row,
) -> dict[str, int]:
    """Pre-Phase-7 body of ``execute_data_purge``, wrapped by the lock
    acquire/release layer above. Kept as a separate function so the
    lock lifecycle is obvious in the public entrypoint."""
    counts: dict[str, int] = {}

    # 1. Delete messages (by user's conversations)
    conv_ids_stmt = select(conversation_row.id).where(
        conversation_row.user_id == user_id,
        conversation_row.tenant_id == tenant_id,
    )
    conv_ids = [r[0] for r in (await db.execute(conv_ids_stmt)).all()]

    if conv_ids:
        # Phase 7 H7: delete artifact storage blobs BEFORE the DB row
        # so there's no window during which the blob is unreferenced
        # forever. Failures per blob are logged but don't block the
        # purge — the vault reconciler sweeps any stragglers.
        from cyrenza.vault.storage import delete_blob as _delete_blob

        artifact_rows = (await db.execute(
            select(artifact_row).where(artifact_row.conversation_id.in_(conv_ids))
        )).scalars().all()
        blob_failures: list[str] = []
        for a in artifact_rows:
            if not a.storage_path:
                continue
            try:
                # ArtifactRow pre-Phase-7 doesn't carry a per-file
                # backend; dispatch on the current default.
                await _delete_blob(a.storage_path, backend=None)
            # rationale: cascading purge best-effort; partial purge logs incomplete records for retry
            except Exception as e:
                blob_failures.append(a.id)
                logger.warning(
                    "gdpr_purge_artifact_blob_delete_failed",
                    artifact_id=a.id, error=str(e)[:200],
                )
        if blob_failures:
            raise RuntimeError(
                "GDPR purge: artifact object deletion failed for "
                f"{len(blob_failures)} artifact(s); durable rows retained",
            )
        counts["artifact_blobs_failed"] = 0

        # Delete artifacts linked to user's conversations
        result = await db.execute(
            delete(artifact_row).where(artifact_row.conversation_id.in_(conv_ids))
        )
        counts["artifacts"] = affected_rows(result)

        # Delete messages
        result = await db.execute(
            delete(message_row).where(message_row.conversation_id.in_(conv_ids))
        )
        counts["messages"] = affected_rows(result)

        # Delete conversations
        result = await db.execute(
            delete(conversation_row).where(conversation_row.id.in_(conv_ids))
        )
        counts["conversations"] = affected_rows(result)

    # 2. Delete vault files (owned by user)
    # GDPR requires that data removal be complete before this function returns
    # successfully. Cascade to the vector store SYNCHRONOUSLY (awaited) before
    # deleting the Postgres rows, so no RAG chunks can survive the purge.
    vault_file_rows = (await db.execute(
        select(vault_file_row).where(
            vault_file_row.owner_id == user_id,
            vault_file_row.tenant_id == tenant_id,
        )
    )).scalars().all()
    file_ids = [f.id for f in vault_file_rows]
    if file_ids:
        # Vector cascade — see docstring at call site.
        try:
            from cyrenza.rag.vector_store import get_vector_store
            store = await get_vector_store()
            total_chunks = 0
            for fid in file_ids:
                total_chunks += await store.delete_by_source(fid, tenant_id)
            counts["vector_chunks"] = total_chunks
        # rationale: cascading purge best-effort; partial purge logs incomplete records for retry
        except Exception as e:  # pragma: no cover — surfaces as GDPR failure
            raise RuntimeError(
                f"GDPR purge: vector store cascade failed for {len(file_ids)} "
                f"files, aborting before Postgres delete: {e}"
            ) from e

        # Delete each physical object once and only when no file outside this
        # purge references it. Content-hash deduplication allows several rows
        # to share a storage path; row-by-row deletion would corrupt the
        # surviving file or leak a blob when all duplicate rows are purged.
        from cyrenza.vault.storage import delete_vault_blob_if_unreferenced

        target_file_ids = set(file_ids)
        unique_blobs: dict[str, str | None] = {}
        for file_row in vault_file_rows:
            if file_row.storage_path:
                unique_blobs.setdefault(
                    file_row.storage_path,
                    file_row.storage_backend,
                )
        vault_blob_failures: list[str] = []
        for storage_path, backend in unique_blobs.items():
            try:
                await delete_vault_blob_if_unreferenced(
                    db,
                    storage_path,
                    backend=backend,
                    excluding_file_ids=target_file_ids,
                )
            # rationale: deletion is best-effort per blob and every failed
            # object remains in the durable retry ledger.
            except Exception as error:
                vault_blob_failures.append(storage_path)
                logger.warning(
                    "gdpr_purge_vault_blob_delete_failed",
                    storage_path=storage_path,
                    error=str(error)[:200],
                )
        if vault_blob_failures:
            raise RuntimeError(
                "GDPR purge: Vault object deletion failed for "
                f"{len(vault_blob_failures)} object(s); durable rows retained",
            )
        counts["vault_blobs_failed"] = 0

    result = await db.execute(
        delete(vault_file_row).where(
            vault_file_row.owner_id == user_id,
            vault_file_row.tenant_id == tenant_id,
        )
    )
    counts["vault_files"] = affected_rows(result)

    # Tranche 4: cascade-delete folders owned by the purged user.
    # The FK is ON DELETE RESTRICT so we MUST delete files first
    # (which we just did). Any folder still holding files belonging
    # to other users stays intact.
    from cyrenza.models import VaultFolderRow
    folder_result = await db.execute(
        delete(VaultFolderRow).where(
            VaultFolderRow.owner_id == user_id,
            VaultFolderRow.tenant_id == tenant_id,
        )
    )
    counts["vault_folders"] = affected_rows(folder_result)

    # 3. Delete memories
    result = await db.execute(
        delete(memory_row).where(
            memory_row.user_id == user_id,
            memory_row.tenant_id == tenant_id,
        )
    )
    counts["memories"] = affected_rows(result)

    # 4. Delete API keys
    result = await db.execute(
        delete(api_key_row).where(api_key_row.user_id == user_id)
    )
    counts["api_keys"] = affected_rows(result)

    # 5. Anonymize usage events (keep for billing, remove user linkage)
    await db.execute(
        update(usage_event_row)
        .where(usage_event_row.user_id == user_id)
        .values(user_id="[purged]")
    )
    counts["usage_anonymized"] = True

    # 6. Delete the user account
    from cyrenza.models import UserRow
    await db.execute(
        delete(UserRow).where(
            UserRow.id == user_id,
            UserRow.tenant_id == tenant_id,
        )
    )
    counts["user"] = 1

    # Phase 7 L2: flag the purge audit entry as immutable so it
    # survives any future audit-log retention sweep. GDPR allows —
    # and regulators often require — that the record of a purge
    # remains even after the purge has executed.
    await log_security_event(
        event_type="account.purged",
        tenant_id=tenant_id,
        actor_id="system",
        resource_type="user",
        resource_id=user_id,
        details=counts,
        db=db,
        immutable=True,
    )

    logger.info("data_purge_executed", user_id=user_id, counts=counts)
    return counts


async def check_and_run_pending_purges(db: AsyncSession) -> int:
    """
    Called by the scheduler. Finds accounts past retention period and purges them.
    Returns number of accounts purged.
    """
    from datetime import timedelta

    from cyrenza.models import UserRow

    cutoff = datetime.now(UTC) - timedelta(days=DELETION_RETENTION_DAYS)

    stmt = select(UserRow).where(
        UserRow.status == "deletion_pending",
        UserRow.deletion_requested_at <= cutoff,
    )
    result = await db.execute(stmt)
    pending_users = result.scalars().all()

    purged = 0
    for user in pending_users:
        try:
            await execute_data_purge(user.id, user.tenant_id, db)
            purged += 1
        # rationale: cascading purge best-effort; partial purge logs incomplete records for retry
        except Exception as e:
            logger.error("purge_failed", user_id=user.id, error=str(e))

    if purged:
        await db.commit()
        logger.info("scheduled_purge_complete", purged=purged)

    return purged
