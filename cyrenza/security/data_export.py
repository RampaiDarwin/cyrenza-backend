"""
GDPR Article 20 — data portability export.
Generates a ZIP file containing all user data in portable JSON format.
"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timezone
from typing import Any

import structlog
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
    from cyrenza.models import (
        ActivityLogRow,
        ArtifactRow,
        ConversationRow,
        MemoryRow,
        MessageRow,
        UserRow,
        VaultFileRow,
        VaultFolderRow,
    )

    export_data: dict[str, Any] = {
        "export_metadata": {
            "user_id": user_id,
            "tenant_id": tenant_id,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "format_version": "1.0",
            # Phase 7 L3: point consumers at the authoritative schema.
            # Relative path is portable across on-prem + cloud; the
            # cloud deployment is expected to redirect the relative
            # URL to its docs site at ingress.
            "format_spec_url": "docs/vault/export_format_v1.md",
        }
    }

    # 1. User profile
    user = await db.get(UserRow, user_id)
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
    for conv in conversations:
        msg_stmt = select(MessageRow).where(
            MessageRow.conversation_id == conv.id,
            MessageRow.tenant_id == tenant_id,
        ).order_by(MessageRow.sequence)
        messages = (await db.execute(msg_stmt)).scalars().all()

        export_conversations.append({
            "conversation_id": conv.id,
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

    # 3. Vault files (metadata only — actual files too large for export)
    vault_stmt = select(VaultFileRow).where(
        VaultFileRow.owner_id == user_id,
        VaultFileRow.tenant_id == tenant_id,
    )
    vault_files = (await db.execute(vault_stmt)).scalars().all()

    # Tranche 4: folders are first-class — export them as their own
    # section. Includes every folder owned by the user (independent of
    # whether they currently hold any files).
    folders_stmt = select(VaultFolderRow).where(
        VaultFolderRow.owner_id == user_id,
        VaultFolderRow.tenant_id == tenant_id,
        VaultFolderRow.deleted_at.is_(None),
    )
    folders = (await db.execute(folders_stmt)).scalars().all()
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
    user_conv_ids = {c.id for c in conversations}
    if user_conv_ids:
        art_stmt = select(ArtifactRow).where(
            ArtifactRow.tenant_id == tenant_id,
            ArtifactRow.conversation_id.in_(user_conv_ids),
        )
        artifacts = (await db.execute(art_stmt)).scalars().all()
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
