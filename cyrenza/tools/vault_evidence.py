"""One Assistant boundary for canonical Vault evidence."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.models import VaultFileRow, VaultFolderRow
from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult
from cyrenza.tools.vault_entity_search import VaultEntitySearchTool
from cyrenza.tools.vault_fetch_chunks import VaultFetchChunksTool
from cyrenza.tools.vault_fetch_file import VaultFetchFileTool
from cyrenza.tools.vault_search import VaultSearchTool


class VaultEvidenceTool(BaseTool):
    """Find and read evidence without exposing retrieval plumbing."""

    @property
    def name(self) -> str:
        return "vault_evidence"

    @property
    def description(self) -> str:
        return (
            "Search, list and read canonical evidence in the current workspace's "
            "Vault. Use filenames and source-linked content to ground work. This "
            "tool does not create parallel document analyses or professional "
            "outputs; put structured evidence work into evidence_review or "
            "tabular_review."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["search", "read_file", "list_folder", "find_entity"],
                },
                "query": {"type": "string"},
                "file_id": {"type": "string"},
                "folder_id": {"type": "string"},
                "pages": {"type": "string"},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 20},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200},
                "document_type": {"type": "string"},
                "semantic": {"type": "boolean"},
                "entity": {"type": "string"},
                "entity_type": {"type": "string"},
                "related_to_document_id": {"type": "string"},
            },
            "required": ["action"],
        }

    def authorization_requirement(self, args: dict[str, Any]):
        return ToolAuthorizationRequirement("viewer", "read")

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        if action == "search":
            if not str(args.get("query") or "").strip():
                return ToolResult.error("query is required.", code=ErrorCode.VALIDATION)
            result = await VaultSearchTool().safe_execute({
                "query": args["query"],
                "document_type": args.get("document_type"),
                "scope_folder_id": args.get("folder_id"),
                "semantic": bool(args.get("semantic", False)),
                "limit": min(int(args.get("limit") or 20), 50),
            }, ctx)
            if not result.is_error:
                result.presentation = _vault_search_presentation(
                    result.data,
                    title=f"Vault results for “{str(args['query']).strip()}”",
                )
            return result
        if action == "read_file":
            if not args.get("file_id"):
                return ToolResult.error("file_id is required.", code=ErrorCode.VALIDATION)
            if str(args.get("query") or "").strip():
                return await VaultFetchChunksTool().safe_execute({
                    "file_id": args["file_id"],
                    "query": args["query"],
                    "top_k": min(int(args.get("top_k") or 5), 20),
                }, ctx)
            return await VaultFetchFileTool().safe_execute({
                "file_id": args["file_id"],
                "pages": args.get("pages"),
                "offset": int(args.get("offset") or 0),
                "max_chars": 50_000,
            }, ctx)
        if action == "list_folder":
            return await _browse_folder(
                ctx,
                folder_id=str(args.get("folder_id") or "") or None,
                limit=min(int(args.get("limit") or 100), 200),
            )
        if action == "find_entity":
            return await VaultEntitySearchTool().safe_execute({
                "entity": args.get("entity"),
                "entity_type": args.get("entity_type"),
                "related_to_document_id": args.get("related_to_document_id"),
                "limit": min(int(args.get("limit") or 50), 200),
            }, ctx)
        return ToolResult.error("Unsupported Vault evidence action.", code=ErrorCode.VALIDATION)


__all__ = ["VaultEvidenceTool"]


async def _browse_folder(
    ctx: ToolContext,
    *,
    folder_id: str | None,
    limit: int,
) -> ToolResult:
    """Return one folder level: folders first, then canonical files."""
    from cyrenza.vault.folders import get_folder_or_none, list_children

    try:
        current = await get_folder_or_none(
            folder_id,
            ctx.tenant_id,
            ctx.workspace_id,
            ctx.db,
        )
    except HTTPException:
        return ToolResult.error("Vault folder not found.", code=ErrorCode.NOT_FOUND)

    children = await list_children(
        workspace_id=ctx.workspace_id,
        tenant_id=ctx.tenant_id,
        parent_id=folder_id,
        db=ctx.db,
    )
    children = [folder for folder in children if _folder_visible(folder, ctx)]

    from cyrenza.vault.acl import apply_vault_acl_with_walls

    stmt = select(VaultFileRow).where(
        VaultFileRow.folder_id == folder_id,
        VaultFileRow.is_latest.is_(True),
    ).order_by(VaultFileRow.filename).limit(limit)
    stmt, allowed = await apply_vault_acl_with_walls(stmt, ctx, ctx.db)
    files = [row for row in (await ctx.db.scalars(stmt)).all() if allowed(row)]
    return ToolResult.success({
        "folder": {
            "folder_id": current.id if current else None,
            "name": current.name if current else "Vault",
            "path": current.path if current else "/",
        },
        "folders": [{
            "folder_id": row.id,
            "name": row.name,
            "path": row.path,
            "parent_id": row.parent_id,
        } for row in children[:limit]],
        "files": [{
            "file_id": row.id,
            "filename": row.filename,
            "document_type": row.document_type,
            "indexing_status": row.indexing_status,
            "version": row.version,
            "updated_at": row.updated_at,
        } for row in files],
        "truncated": len(children) > limit or len(files) >= limit,
    }, presentation=_vault_folder_presentation(
        current_name=current.name if current else "Vault",
        files=files,
    ))


def _vault_search_presentation(
    payload: dict[str, Any],
    *,
    title: str,
) -> dict[str, Any]:
    rows = []
    for item in list(payload.get("results") or [])[:25]:
        file_id = str(item.get("file_id") or "")
        filename = str(item.get("filename") or "Document")
        rows.append({
            "id": file_id,
            "reference": {
                "kind": "vault_file",
                "id": file_id,
                "title": filename,
            },
            "values": {
                "document": filename,
                "type": _human_document_type(item.get("document_type")),
                "location": item.get("folder_path") or "Vault",
                "match": _human_document_type(item.get("match_type")),
            },
        })
    return {
        "kind": "collection",
        "title": title,
        "columns": [
            {"key": "document", "label": "Document"},
            {"key": "type", "label": "Type"},
            {"key": "location", "label": "Location"},
            {"key": "match", "label": "Match"},
        ],
        "rows": rows,
        "empty_message": "No Vault evidence matched this request.",
    }


def _vault_folder_presentation(
    *,
    current_name: str,
    files: list[VaultFileRow],
) -> dict[str, Any]:
    return {
        "kind": "collection",
        "title": current_name,
        "columns": [
            {"key": "document", "label": "Document"},
            {"key": "type", "label": "Type"},
            {"key": "state", "label": "Evidence state"},
            {"key": "version", "label": "Version", "align": "right"},
        ],
        "rows": [{
            "id": row.id,
            "reference": {
                "kind": "vault_file",
                "id": row.id,
                "title": row.filename,
            },
            "values": {
                "document": row.filename,
                "type": _human_document_type(row.document_type),
                "state": _human_document_type(row.indexing_status),
                "version": row.version,
            },
        } for row in files[:25]],
        "empty_message": "This Vault location contains no documents.",
    }


def _human_document_type(value: Any) -> str:
    return str(value or "—").replace("_", " ").strip().title()


def _folder_visible(folder: VaultFolderRow, ctx: ToolContext) -> bool:
    role = ctx.workspace_role or ctx.tenant_role
    if role in {"admin", "owner"}:
        return True
    if folder.access_level in {None, "workspace"}:
        return True
    if folder.owner_id == ctx.user_id:
        return True
    return folder.access_level == "restricted" and ctx.user_id in (folder.allowed_users or [])
