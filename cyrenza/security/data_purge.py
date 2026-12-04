"""Retention-aware account cleanup with fenced, retryable external deletion.

This module enforces the implemented scope; it is not a claim that every
historical record or provider backup is covered by automated erasure.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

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
    from cyrenza.security.purge_lock import is_purge_in_progress

    user = await db.scalar(select(UserRow).where(UserRow.id == user_id, UserRow.tenant_id == tenant_id)
                           .with_for_update().execution_options(populate_existing=True))
    if user is None or user.status != "deletion_pending":
        raise PurgeDeferredError("No pending deletion request")
    if user.deletion_started_at or await is_purge_in_progress(db, user_id, tenant_id=tenant_id):
        raise PurgeDeferredError("Account cleanup has started and can no longer be cancelled")
    user.status = "active"
    user.deletion_requested_at = None
    logger.info("data_purge_cancelled", user_id=user_id)


class PurgeLockHeldError(RuntimeError):
    """Raised when :func:`execute_data_purge` is called while another
    purge for the same user is already in progress (Phase 7 B4)."""


class PurgeDeferredError(RuntimeError):
    """Deletion needs a resolved retention/ownership basis before touching data."""


async def _assert_account_purge_ready(db: AsyncSession, user_id: str, tenant_id: str) -> list[str]:
    """Preflight the existing deletion scope before any external deletion.

    Account ownership is not authority to destroy firm production. Referenced
    professional records remain intact; this guard does not invent a retention
    duration, rewrite authorship or automatically transfer ownership.
    """
    from cyrenza.models import (
        ArtifactRow,
        Base,
        ConversationRow,
        NativeContextRow,
        NativeEditRow,
        UsageEventRow,
        UserRow,
        VaultFileRow,
        WorkspaceRow,
    )

    user = await db.scalar(select(UserRow).where(UserRow.id == user_id, UserRow.tenant_id == tenant_id)
                           .with_for_update().execution_options(populate_existing=True))
    if user is None:
        raise PurgeDeferredError("Account not found in this firm")
    requested = user.deletion_requested_at
    if requested is not None and requested.tzinfo is None:
        requested = requested.replace(tzinfo=UTC)
    if user.role == "owner" or user.status != "deletion_pending" or requested is None:
        raise PurgeDeferredError("Account deletion is not authorized")
    if requested > datetime.now(UTC)-timedelta(days=DELETION_RETENTION_DAYS):
        raise PurgeDeferredError("Account deletion waiting period has not elapsed")
    if await db.scalar(select(UsageEventRow.id).where(
        UsageEventRow.tenant_id==tenant_id, UsageEventRow.user_id==user_id,
        UsageEventRow.metadata_["stripe_metering"]["state"].as_string().in_(
            ("pending", "unmapped", "reconciliation_required"),
        ),
    ).limit(1)):
        raise PurgeDeferredError("Unsettled billing records require disposition before account cleanup")
    owned = list((await db.scalars(select(WorkspaceRow).where(
        WorkspaceRow.tenant_id == tenant_id, WorkspaceRow.owner_id == user_id).with_for_update())).all())
    if any(not workspace.is_personal for workspace in owned):
        raise PurgeDeferredError("Shared work ownership must be resolved before account deletion")
    personal_ids = [workspace.id for workspace in owned]
    outside_file = await db.scalar(select(VaultFileRow.id).where(
        VaultFileRow.tenant_id == tenant_id, VaultFileRow.owner_id == user_id,
        VaultFileRow.workspace_id.not_in(personal_ids)).limit(1))
    if outside_file:
        raise PurgeDeferredError("Shared evidence must be retained independently of the account")
    if await db.scalar(select(ConversationRow.id).where(
        ConversationRow.tenant_id == tenant_id, ConversationRow.user_id == user_id,
        ConversationRow.workspace_id.not_in(personal_ids)).limit(1)):
        raise PurgeDeferredError("Shared-context conversation retention must be resolved before cleanup")
    artifact_ids = list((await db.scalars(select(ArtifactRow.id).join(
        ConversationRow, ConversationRow.id == ArtifactRow.conversation_id).where(
        ArtifactRow.tenant_id == tenant_id, ConversationRow.tenant_id == tenant_id,
        ConversationRow.user_id == user_id).with_for_update(of=ArtifactRow))).all())
    from cyrenza.security.artifact_retention import (
        artifact_storage_backend,
        require_artifact_retention_release,
    )
    from cyrenza.vault.trash import EvidenceRetentionError, require_unreferenced_vault_file

    deleting_conversations = frozenset((await db.scalars(select(ConversationRow.id).where(
        ConversationRow.tenant_id == tenant_id, ConversationRow.user_id == user_id,
    ))).all())
    native_context_ids = frozenset((await db.scalars(select(NativeContextRow.id).where(
        NativeContextRow.tenant_id == tenant_id, NativeContextRow.owner_id == user_id,
        NativeContextRow.workspace_id.in_(personal_ids),
        NativeContextRow.conversation_id.in_(deleting_conversations),
    ).with_for_update())).all())
    if await db.scalar(select(NativeContextRow.id).where(
        NativeContextRow.tenant_id == tenant_id,
        ((NativeContextRow.owner_id == user_id) | NativeContextRow.conversation_id.in_(deleting_conversations)),
        NativeContextRow.id.not_in(native_context_ids),
    ).limit(1)) or await db.scalar(select(NativeEditRow.id).where(
        NativeEditRow.tenant_id == tenant_id, NativeEditRow.owner_id == user_id,
        NativeEditRow.context_id.not_in(native_context_ids),
    ).limit(1)):
        raise PurgeDeferredError("Native work outside the private account requires disposition")
    for artifact_id in artifact_ids:
        artifact = await db.get(ArtifactRow, artifact_id)
        assert artifact is not None
        try:
            await require_artifact_retention_release(
                db, artifact, deleting_conversation_ids=deleting_conversations,
                deleting_artifact_ids=frozenset(artifact_ids),
            )
            artifact_storage_backend(artifact)
        except EvidenceRetentionError as exc:
            raise PurgeDeferredError(str(exc)) from exc

    files = list((await db.scalars(select(VaultFileRow).where(
        VaultFileRow.tenant_id == tenant_id, VaultFileRow.owner_id == user_id).with_for_update())).all())
    for file in files:
        if file.status in {"pending", "quarantined"}:
            raise PurgeDeferredError("A reserved upload must finish or fail before account cleanup")
        try:
            await require_unreferenced_vault_file(db, file, deleting_native_context_ids=native_context_ids)
        except EvidenceRetentionError as exc:
            raise PurgeDeferredError(str(exc)) from exc
    # The old cascade covered these personal records only. Any other reference
    # to this identity or its workspace must be handled deliberately before the
    # existing cascade is safe. Include SET NULL and CASCADE references: their
    # SQL behavior is not permission to erase professional attribution.
    # Collections in personal accounts are removed below. Historical rows in
    # other workspaces need explicit disposition before deleting their owner.
    from cyrenza.models import CollectionRow

    if await db.scalar(select(CollectionRow.id).where(
        CollectionRow.tenant_id == tenant_id,
        CollectionRow.owner_id == user_id,
        ~CollectionRow.workspace_id.in_(personal_ids),
    ).limit(1)):
        raise PurgeDeferredError("A Collection outside the private account requires disposition")

    handled = {"workspaces", "workspace_members", "conversations", "messages", "artifacts",
               "vault_files", "vault_folders", "memories", "collections", "collection_files",
               "assistant_native_contexts", "assistant_native_edits"}
    for table in Base.metadata.tables.values():
        if table.name in handled:
            continue
        for foreign_key in table.foreign_keys:
            parent = foreign_key.column.table.name
            if parent not in {"users", "workspaces", "artifacts"}:
                continue
            # Own artifact provenance is a disposable derivative; production
            # output links and references from other work are not.
            if parent == "artifacts" and table.name == "artifact_provenance":
                continue
            targets = {"users": [user_id], "workspaces": personal_ids, "artifacts": artifact_ids}[parent]
            if not targets:
                continue
            query = select(foreign_key.parent).where(foreign_key.parent.in_(targets)).limit(1)
            if "tenant_id" in table.c:
                query = query.where(table.c.tenant_id == tenant_id)
            if await db.scalar(query) is not None:
                raise PurgeDeferredError("Retained linked records require a separate disposition")
    return personal_ids


async def execute_data_purge(
    user_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> dict[str, int]:
    """Clean an eligible account, or defer before touching retained records.

    The scheduler retries pending accounts after the waiting period. A unique
    lease fences the attempt; upload checks block active cleanup and retry gaps.
    Completed database deletion commits explicitly. Every interruption rolls
    back before owner-checked lease release, retaining the retry basis.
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
        PurgeLeaseLostError,
        acquire_purge_lock,
        release_purge_lock,
        renew_purge_lock,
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
        personal_workspace_ids = await _assert_account_purge_ready(db, user_id, tenant_id)
        from cyrenza.models import UserRow

        user = await db.get(UserRow, user_id)
        assert user is not None
        if user.deletion_started_at is None:
            user.deletion_started_at = datetime.now(UTC)
        if not await renew_purge_lock(db, user_id, tenant_id=tenant_id, owner_token=acquired):
            raise PurgeLeaseLostError("Cleanup lease was lost before dispatch")
        # Persist that irreversible cleanup began. A later failure must not
        # reactivate an account whose external files were partially removed.
        await db.commit()
        personal_workspace_ids = await _assert_account_purge_ready(db, user_id, tenant_id)
        async def checkpoint() -> None:
            if not await renew_purge_lock(db, user_id, tenant_id=tenant_id, owner_token=acquired):
                raise PurgeLeaseLostError("Cleanup lease was lost")
        await checkpoint()
        counts = await _execute_data_purge_body(
            user_id, tenant_id, db,
            ConversationRow, MessageRow, ArtifactRow, VaultFileRow,
            MemoryRow, ApiKeyRow, UsageEventRow,
            personal_workspace_ids=personal_workspace_ids,
            checkpoint=checkpoint,
        )
        await checkpoint()
        await db.commit()
        return counts
    # rationale: a GDPR purge spans database and external stores; every
    # unexpected provider failure must rollback before releasing the lock.
    except BaseException:
        # The body deliberately spans database and external stores. Never let
        # lock release commit a half-finished database transaction after an
        # object/vector/provider failure. External deletions are idempotent;
        # durable rows remain as the retry ledger.
        await db.rollback()
        raise
    finally:
        # Release only our token. A started cleanup remains upload-blocked
        # between retries by the durable start marker, not by this lease alone.
        try:
            await release_purge_lock(db, user_id, tenant_id=tenant_id, owner_token=acquired)
            await db.commit()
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
    *, personal_workspace_ids: list[str], checkpoint,
) -> dict[str, int]:
    """Execute the preflighted scope without taking ownership of its commit."""
    counts: dict[str, int] = {}

    # 1. Delete messages (by user's conversations)
    conv_ids_stmt = select(conversation_row.id).where(
        conversation_row.user_id == user_id,
        conversation_row.tenant_id == tenant_id,
    )
    conv_ids = [r[0] for r in (await db.execute(conv_ids_stmt)).all()]

    # Retention has already passed twice, including all exact capture/result
    # references. Remove transport receipts explicitly before their RESTRICT
    # conversation/Vault parents, within this same retryable transaction.
    from cyrenza.models import NativeContextRow, NativeEditRow

    native_context_ids = select(NativeContextRow.id).where(
        NativeContextRow.tenant_id == tenant_id, NativeContextRow.owner_id == user_id,
        NativeContextRow.workspace_id.in_(personal_workspace_ids),
        NativeContextRow.conversation_id.in_(conv_ids),
    )
    result = await db.execute(delete(NativeEditRow).where(
        NativeEditRow.tenant_id == tenant_id, NativeEditRow.owner_id == user_id,
        NativeEditRow.context_id.in_(native_context_ids),
    ))
    counts["assistant_native_edits"] = affected_rows(result)
    result = await db.execute(delete(NativeContextRow).where(NativeContextRow.id.in_(native_context_ids)))
    counts["assistant_native_contexts"] = affected_rows(result)

    if conv_ids:
        # Preserve SQL references until external deletion succeeds. Any failed
        # blob prevents completion; retry uses the same stable object identity.
        from cyrenza.security.artifact_retention import delete_artifact_objects

        artifact_rows = (await db.execute(
            select(artifact_row).where(artifact_row.conversation_id.in_(conv_ids))
        )).scalars().all()
        blob_failures: list[str] = []
        for a in artifact_rows:
            if not a.storage_path:
                continue
            try:
                await checkpoint()
                await delete_artifact_objects(db, a)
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
                await checkpoint()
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
                await checkpoint()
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

    # Private Collections are organizational references, not retained firm
    # authority. Conversations and exact file links have already been removed;
    # deleting a Collection cannot delete a Deal or another user's evidence.
    from cyrenza.models import CollectionRow

    collection_result = await db.execute(delete(CollectionRow).where(
        CollectionRow.tenant_id == tenant_id,
        CollectionRow.owner_id == user_id,
        CollectionRow.workspace_id.in_(personal_workspace_ids),
    ))
    counts["collections"] = affected_rows(collection_result)

    # Searchable memory is part of the deletion, not merely its SQL row.
    if await db.scalar(select(memory_row.id).where(
        memory_row.user_id == user_id, memory_row.tenant_id == tenant_id).limit(1)):
        from cyrenza.rag.vector_store import get_vector_store

        await checkpoint()
        store = await get_vector_store()
        counts["memory_vectors"] = await store.delete_user_memories(tenant_id, user_id)

    # 3. Delete memories only after their searchable copies are gone.
    result = await db.execute(
        delete(memory_row).where(
            memory_row.user_id == user_id,
            memory_row.tenant_id == tenant_id,
        )
    )
    counts["memories"] = affected_rows(result)

    # 4. Delete API keys
    result = await db.execute(
        delete(api_key_row).where(api_key_row.user_id == user_id, api_key_row.tenant_id == tenant_id)
    )
    counts["api_keys"] = affected_rows(result)

    # 5. Anonymize usage events (keep for billing, remove user linkage)
    await db.execute(
        update(usage_event_row)
        .where(usage_event_row.user_id == user_id, usage_event_row.tenant_id == tenant_id)
        .values(user_id="[purged]")
    )
    counts["usage_anonymized"] = True

    # 6. Delete the user account
    from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow
    await db.execute(delete(WorkspaceMemberRow).where(
        WorkspaceMemberRow.tenant_id == tenant_id, WorkspaceMemberRow.user_id == user_id))
    await db.execute(delete(WorkspaceRow).where(
        WorkspaceRow.tenant_id == tenant_id, WorkspaceRow.id.in_(personal_workspace_ids),
        WorkspaceRow.is_personal.is_(True), WorkspaceRow.owner_id == user_id))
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
    pending_users = [(user.id, user.tenant_id) for user in result.scalars().all()]

    purged = 0
    for user_id, tenant_id in pending_users:
        try:
            await execute_data_purge(user_id, tenant_id, db)
            purged += 1
        except PurgeDeferredError as exc:
            await db.rollback()
            logger.warning("account_purge_deferred", user_id=user_id, tenant_id=tenant_id, reason=str(exc))
        # rationale: cascading purge best-effort; partial purge logs incomplete records for retry
        except Exception as e:
            await db.rollback()
            logger.error("purge_failed", user_id=user_id, error=str(e))

    if purged:
        await db.commit()
        logger.info("scheduled_purge_complete", purged=purged)

    return purged
