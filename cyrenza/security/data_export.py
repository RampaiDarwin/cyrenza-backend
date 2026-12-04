"""
GDPR Article 20 — data portability export.
Generates a ZIP file containing all user data in portable JSON format.
"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, datetime
from typing import Any

import structlog
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.security.audit import log_security_event

logger = structlog.get_logger(__name__)


async def generate_user_export(
    user_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> bytes:
    """
    Export all user data as a ZIP file containing JSON files per category.
    Returns the ZIP bytes.
    """
    from cyrenza.app_deps import AuthContext
    from cyrenza.collections import collection_files, require_collection
    from cyrenza.models import (
        ArtifactRow,
        CollectionRow,
        ConversationRow,
        MemoryRow,
        MessageRow,
        NativeContextRow,
        NativeEditRow,
        UserRow,
        VaultFileRow,
        VaultFolderRow,
    )
    from cyrenza.security.derived_access import require_conversation_evidence_access, visible_artifacts
    from cyrenza.vault.acl import authorized_vault_files, authorized_vault_folders

    user = await db.get(UserRow, user_id)
    if user is None or user.tenant_id != tenant_id:
        raise HTTPException(404, "User not found")
    auth = AuthContext(user_id=user_id, tenant_id=tenant_id, role=user.role)

    export_data: dict[str, Any] = {
        "export_metadata": {
            "user_id": user_id,
            "tenant_id": tenant_id,
            "exported_at": datetime.now(UTC).isoformat(),
            "format_version": "1.0",
            # Phase 7 L3: point consumers at the authoritative schema.
            # Relative path is portable across on-prem + cloud; the
            # cloud deployment is expected to redirect the relative
            # URL to its docs site at ingress.
            "format_spec_url": "docs/vault/export_format_v1.md",
        }
    }

    # 1. User profile
    if user:
        export_data["profile"] = {
            "user_id": user.id,
            "email": user.email,
            "username": user.username,
            "role": user.role,
            "profile": user.profile,
            "preferences": user.preferences,
            "created_at": user.created_at.isoformat() if user.created_at else None,
        }

    # 2. Conversations + messages
    conv_stmt = select(ConversationRow).where(
        ConversationRow.user_id == user_id,
        ConversationRow.tenant_id == tenant_id,
    ).order_by(ConversationRow.created_at)
    conversations = (await db.execute(conv_stmt)).scalars().all()

    export_conversations = []
    accessible_conversations = []
    for conv in conversations:
        try:
            await require_conversation_evidence_access(conversation=conv, auth=auth, session=db)
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
            continue
        accessible_conversations.append(conv)
        msg_stmt = select(MessageRow).where(
            MessageRow.conversation_id == conv.id,
            MessageRow.tenant_id == tenant_id,
        ).order_by(MessageRow.sequence)
        messages = (await db.execute(msg_stmt)).scalars().all()

        export_conversations.append({
            "conversation_id": conv.id,
            "collection_id": conv.collection_id,
            "title": conv.title,
            "agent_id": conv.agent_id,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "messages": [
                {
                    "role": m.role,
                    "content": m.content,
                    "agent_id": m.agent_id,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in messages
            ],
        })
    export_data["conversations"] = export_conversations

    collections = (await db.scalars(select(CollectionRow).where(
        CollectionRow.tenant_id == tenant_id, CollectionRow.owner_id == user_id,
    ).order_by(CollectionRow.created_at))).all()
    export_collections = []
    for collection in collections:
        try:
            await require_collection(collection.id, auth=auth, session=db)
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
            continue
        files, _ = await collection_files(collection=collection, auth=auth, session=db)
        export_collections.append({
            "id": collection.id, "name": collection.name,
            "deal_id": collection.deal_id,
            "file_ids": [file.id for file in files],
            "archived_at": collection.archived_at.isoformat() if collection.archived_at else None,
            "created_at": collection.created_at.isoformat() if collection.created_at else None,
        })
    export_data["collections"] = export_collections

    # 3. Vault files (metadata only — actual files too large for export)
    vault_stmt = select(VaultFileRow).where(
        VaultFileRow.owner_id == user_id,
        VaultFileRow.tenant_id == tenant_id,
    )
    vault_files = (await db.execute(vault_stmt)).scalars().all()
    authorized_files = []
    for workspace_id in {file.workspace_id for file in vault_files}:
        authorized_files.extend(await authorized_vault_files(
            tenant_id=tenant_id, workspace_id=workspace_id, user_id=user_id,
            db=db, requested_ids=[file.id for file in vault_files if file.workspace_id == workspace_id],
            latest_only=False, tenant_role=user.role,
        ))
    vault_files = authorized_files

    # Tranche 4: folders are first-class — export them as their own
    # section. Includes every folder owned by the user (independent of
    # whether they currently hold any files).
    folders_stmt = select(VaultFolderRow).where(
        VaultFolderRow.owner_id == user_id,
        VaultFolderRow.tenant_id == tenant_id,
        VaultFolderRow.deleted_at.is_(None),
    )
    folders = (await db.execute(folders_stmt)).scalars().all()
    authorized_folders = []
    for workspace_id in {folder.workspace_id for folder in folders}:
        authorized_folders.extend(await authorized_vault_folders(
            tenant_id=tenant_id, workspace_id=workspace_id, user_id=user_id,
            db=db, requested_ids=[folder.id for folder in folders if folder.workspace_id == workspace_id],
            tenant_role=user.role,
        ))
    folders = authorized_folders
    export_data["folders"] = [
        {
            "folder_id": f.id,
            "name": f.name,
            "path": f.path,
            "parent_id": f.parent_id,
            "workspace_id": f.workspace_id,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }
        for f in folders
    ]

    export_data["vault_files"] = [
        {
            "file_id": f.id,
            "filename": f.filename,
            "document_type": f.document_type,
            "size_bytes": f.size_bytes,
            "folder_id": f.folder_id,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }
        for f in vault_files
    ]

    # 4. Memories
    mem_stmt = select(MemoryRow).where(
        MemoryRow.user_id == user_id,
        MemoryRow.tenant_id == tenant_id,
    )
    memories = (await db.execute(mem_stmt)).scalars().all()
    export_data["memories"] = [
        {
            "content": m.content,
            "memory_type": m.memory_type,
            "importance": m.importance,
            "entities": m.entities,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in memories
    ]

    # 5. Artifacts (metadata) — Phase 7 H6: pre-scope to the user's
    # own conversation_ids in SQL rather than fetching every artifact
    # in the tenant and filtering in Python. Prevents cross-user
    # leakage on shared conversations and is far cheaper on tenants
    # with heavy artifact volume.
    user_conv_ids = {c.id for c in accessible_conversations}
    if user_conv_ids:
        art_stmt = select(ArtifactRow).where(
            ArtifactRow.tenant_id == tenant_id,
            ArtifactRow.conversation_id.in_(user_conv_ids),
        )
        artifacts = await visible_artifacts((await db.execute(art_stmt)).scalars().all(), auth=auth, session=db)
    else:
        artifacts = []
    export_data["artifacts"] = [
        {
            "artifact_id": a.id,
            "title": a.title,
            "format": a.format,
            "size_bytes": a.size_bytes,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in artifacts
    ]

    # Native host identity is not authority. Export only the user's bindings
    # whose conversation and exact captures remain accessible; never use a
    # portable receipt to bypass source/result revocation. Snapshot bytes are
    # already included through the canonical Vault export below.
    from cyrenza.security.tabular_access import require_tabular_access

    file_ids = {file.id for file in vault_files}
    artifact_ids = {artifact.id for artifact in artifacts}
    native_contexts = (await db.scalars(select(NativeContextRow).where(
        NativeContextRow.tenant_id == tenant_id, NativeContextRow.owner_id == user_id,
        NativeContextRow.conversation_id.in_(user_conv_ids),
    ).order_by(NativeContextRow.created_at))).all()
    export_native_contexts = []
    accessible_native_ids = set()
    for context in native_contexts:
        if context.current_capture_file_id and context.current_capture_file_id not in file_ids:
            continue
        result_id = context.result_id
        if context.result_kind == "artifact" and result_id not in artifact_ids:
            continue
        if context.result_kind == "tabular" and result_id:
            try:
                await require_tabular_access(tabular_id=result_id, auth=auth, session=db)
            except HTTPException as exc:
                if exc.status_code not in {403, 404}:
                    raise
                continue
        accessible_native_ids.add(context.id)
        export_native_contexts.append({
            "id": context.id, "conversation_id": context.conversation_id,
            "host": context.host, "object_key_hash": context.object_key_hash,
            "target_id": context.target_id, "result_kind": context.result_kind,
            "result_id": result_id, "current_capture_file_id": context.current_capture_file_id,
            "content_hash": context.content_hash, "external_version": context.external_version,
            "revision": context.revision,
            "created_at": context.created_at.isoformat(), "updated_at": context.updated_at.isoformat(),
        })
    export_data["native_contexts"] = export_native_contexts
    native_edits = (await db.scalars(select(NativeEditRow).where(
        NativeEditRow.tenant_id == tenant_id, NativeEditRow.owner_id == user_id,
        NativeEditRow.context_id.in_(accessible_native_ids),
    ).order_by(NativeEditRow.created_at))).all()
    export_data["native_edits"] = [{
        "id": edit.id, "context_id": edit.context_id,
        "idempotency_key": edit.idempotency_key, "base_revision": edit.base_revision,
        "base_capture_file_id": edit.base_capture_file_id, "after_hash": edit.after_hash,
        "status": edit.status, "observed_file_id": edit.observed_file_id,
        "created_at": edit.created_at.isoformat(), "updated_at": edit.updated_at.isoformat(),
    } for edit in native_edits if edit.base_capture_file_id in file_ids
        and (edit.observed_file_id is None or edit.observed_file_id in file_ids)]

    # Phase 7 H8: include binary file contents in the export so it
    # satisfies GDPR Article 20 (data portability) rather than just
    # Article 15 (metadata-only access). Caps the total embedded
    # bytes at `max_binary_bytes` — files that would push past the
    # cap are recorded in the metadata manifest but not embedded, so
    # the export always completes.
    #
    # The old pure-JSON shape is preserved so any downstream tooling
    # that parses `export_metadata.json`, `vault_files.json`, etc.,
    # keeps working. New entries live under `files/` and `artifacts/`.
    max_binary_bytes = 5 * 1024**3  # 5 GB cap
    included_bytes = 0
    manifest_files: list[dict[str, Any]] = []
    manifest_artifacts: list[dict[str, Any]] = []

    # Import inside the function to keep module-import cost low and
    # avoid a hard dependency when this module is imported in contexts
    # where storage creds aren't configured (e.g. test bootstrap).
    from cyrenza.vault.storage import read_file_bytes as _read_bytes

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "export_metadata.json",
            json.dumps(export_data["export_metadata"], indent=2, default=str),
        )
        zf.writestr(
            "profile.json",
            json.dumps(export_data.get("profile", {}), indent=2, default=str),
        )
        zf.writestr(
            "conversations.json",
            json.dumps(export_data["conversations"], indent=2, default=str),
        )
        zf.writestr("collections.json", json.dumps(export_data["collections"], indent=2, default=str))
        zf.writestr(
            "vault_files.json",
            json.dumps(export_data["vault_files"], indent=2, default=str),
        )
        # Tranche 4: folder tree as its own section.
        zf.writestr(
            "folders.json",
            json.dumps(export_data.get("folders", []), indent=2, default=str),
        )
        zf.writestr(
            "memories.json",
            json.dumps(export_data["memories"], indent=2, default=str),
        )
        zf.writestr(
            "artifacts.json",
            json.dumps(export_data["artifacts"], indent=2, default=str),
        )
        zf.writestr(
            "native_contexts.json",
            json.dumps(export_data["native_contexts"], indent=2, default=str),
        )
        zf.writestr(
            "native_edits.json",
            json.dumps(export_data["native_edits"], indent=2, default=str),
        )

        # Phase 7 H8: stream every user-owned vault file's binary into
        # files/<file_id>/<filename>. Skip pending/failed rows — only
        # READY content is portable.
        for f in vault_files:
            if getattr(f, "status", "ready") != "ready":
                continue
            size = int(f.size_bytes or 0)
            if included_bytes + size > max_binary_bytes:
                manifest_files.append({
                    "file_id": f.id, "filename": f.filename,
                    "included": False, "reason": "binary_cap_exceeded",
                })
                continue
            try:
                data = await _read_bytes(
                    f.storage_path, backend=getattr(f, "storage_backend", None),
                )
                zf.writestr(f"files/{f.id}/{f.filename}", data)
                included_bytes += len(data)
                manifest_files.append({
                    "file_id": f.id, "filename": f.filename,
                    "included": True, "size_bytes": len(data),
                })
            # rationale: export best-effort; partial export better than aborted request
            except Exception as e:
                logger.warning(
                    "data_export_file_read_failed",
                    file_id=f.id, error=str(e)[:200],
                )
                manifest_files.append({
                    "file_id": f.id, "filename": f.filename,
                    "included": False, "reason": "read_failed",
                })

        # Same treatment for the user's artifacts.
        for a in artifacts:
            size = int(a.size_bytes or 0)
            if included_bytes + size > max_binary_bytes:
                manifest_artifacts.append({
                    "artifact_id": a.id, "title": a.title,
                    "included": False, "reason": "binary_cap_exceeded",
                })
                continue
            if not a.storage_path:
                manifest_artifacts.append({
                    "artifact_id": a.id, "title": a.title,
                    "included": False, "reason": "no_storage_path",
                })
                continue
            try:
                data = await _read_bytes(a.storage_path, backend=None)
                # Preserve the on-disk extension where present.
                fname = (a.title or a.id).replace("/", "_")
                ext = f".{a.format}" if a.format and not fname.endswith(f".{a.format}") else ""
                zf.writestr(f"artifacts/{a.id}/{fname}{ext}", data)
                included_bytes += len(data)
                manifest_artifacts.append({
                    "artifact_id": a.id, "title": a.title,
                    "included": True, "size_bytes": len(data),
                })
            # rationale: export best-effort; partial export better than aborted request
            except Exception as e:
                logger.warning(
                    "data_export_artifact_read_failed",
                    artifact_id=a.id, error=str(e)[:200],
                )
                manifest_artifacts.append({
                    "artifact_id": a.id, "title": a.title,
                    "included": False, "reason": "read_failed",
                })

        zf.writestr(
            "manifest.json",
            json.dumps(
                {
                    "binary_cap_bytes": max_binary_bytes,
                    "included_bytes_total": included_bytes,
                    "files": manifest_files,
                    "artifacts": manifest_artifacts,
                    "format_version": "1.0",
                },
                indent=2, default=str,
            ),
        )

    await log_security_event(
        event_type="data.exported",
        tenant_id=tenant_id,
        actor_id=user_id,
        resource_type="user",
        resource_id=user_id,
        db=db,
    )

    logger.info(
        "data_export_generated",
        user_id=user_id,
        conversations=len(export_conversations),
        vault_files=len(export_data["vault_files"]),
        memories=len(export_data["memories"]),
        included_binary_bytes=included_bytes,
    )

    return zip_buffer.getvalue()
