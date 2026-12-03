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


class _VaultEvidenceOperations(BaseTool):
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
        return ToolAuthorizationRequirement("viewer", "read", allow_shared_read=True)

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "")
        if action == "search":
            if not str(args.get("query") or "").strip():
                return ToolResult.error("query is required.", code=ErrorCode.VALIDATION)
            scope_source_ids = None
            if ctx.collection_id:
                from cyrenza.auth.middleware import AuthContext
                from cyrenza.collections import collection_files, require_collection

                actor = AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role)
                collection = await require_collection(ctx.collection_id, auth=actor, session=ctx.db,
                                                      workspace_id=ctx.workspace_id)
                bound, unavailable = await collection_files(collection=collection, auth=actor, session=ctx.db)
                if unavailable:
                    return _collection_retrieval_error("Some Collection material is inaccessible.", "denied", ErrorCode.PERMISSION)
                scope_source_ids = [file.id for file in bound if file.status == "ready" and file.is_latest]
                if not scope_source_ids:
                    state = "failed" if any(file.is_latest and file.status in {"failed", "rejected"} for file in bound) else "processing" if any(file.status in {"pending", "quarantined"} for file in bound) else "empty"
                    return ToolResult.success({"query":args["query"], "results":[], "total_found":0,
                                               "retrieval_state":state})
            result = await VaultSearchTool().safe_execute({
                "query": args["query"],
                **({"document_type": args["document_type"]} if args.get("document_type") else {}),
                **({"scope_folder_id": args["folder_id"]} if args.get("folder_id") else {}),
                "semantic": bool(args.get("semantic", False)),
                "limit": min(int(args.get("limit") or 20), 50),
                **({"scope_source_ids": scope_source_ids} if scope_source_ids is not None else {}),
            }, ctx)
            if not result.is_error:
                search_state = result.data.get("retrieval_state", "found" if result.data.get("results") else "empty")
                if ctx.collection_id and search_state in {"found", "empty", "degraded"} and (search_state == "degraded" or any(
                    file.is_latest and (file.status in {"pending", "quarantined"} or not file.is_indexed)
                    for file in bound
                )):
                    result.data = {**result.data, "retrieval_state": "degraded",
                        "retrieval_note": "Some Collection sources are still processing; search coverage is incomplete."}
                    # A partial hit must not hide another authorized source.
                    # Index availability is not file authorization: preserve
                    # degraded retrieval while giving bounded metadata for
                    # canonical direct reads. Never synthesize content matches,
                    # reveal quarantine or recover a denial/failed search here.
                    readable = [file for file in bound
                        if file.is_latest and file.status == "ready" and file.security_status == "clean"
                        and (not args.get("document_type") or file.document_type == args["document_type"])
                        and (not args.get("folder_id") or file.folder_id == args["folder_id"])]
                    limit = min(int(args.get("limit") or 20), 20)
                    if readable:
                        result.data = {**result.data, "available_sources": [{
                            "file_id": file.id, "filename": file.filename, "version": file.version,
                            "indexing_status": file.indexing_status,
                        } for file in readable[:limit]],
                            "available_sources_truncated": len(readable) > limit,
                            "retrieval_note": "Search coverage is incomplete. These are metadata finding aids, not evidence or content matches. Read the relevant exact source IDs before answering; the files are already available, not missing uploads."}
                result.presentation = _vault_search_presentation(
                    result.data,
                    title=f"Vault results for “{str(args['query']).strip()}”",
                ) if result.data.get("results") or not result.data.get("available_sources") else None
            return result
        if action == "read_file":
            if not args.get("file_id"):
                return ToolResult.error("file_id is required.", code=ErrorCode.VALIDATION)
            if str(args.get("query") or "").strip():
                searched = await VaultFetchChunksTool().safe_execute({
                    "file_id": args["file_id"],
                    "query": args["query"],
                    "top_k": min(int(args.get("top_k") or 5), 20),
                }, ctx)
                if not (searched.is_error and searched.data.get("retrieval_state") == "processing"):
                    return searched
                # Indexing can lag an already clean, readable source. Use the
                # canonical authorized reader, not repeated model instructions
                # to try the same unavailable search. Denials/outages above
                # are never reclassified as empty evidence or bypassed here.
                direct = await VaultFetchFileTool().safe_execute({
                    "file_id": args["file_id"], "offset": 0, "max_chars": 50_000,
                    **({"pages": args["pages"]} if args.get("pages") else {}),
                }, ctx)
                if not direct.is_error:
                    direct.data = {**direct.data, "retrieval_state": "degraded",
                        "retrieval_note": "The search index is still processing. This is a direct source read; observe its truncation and page coverage."}
                return direct
            return await VaultFetchFileTool().safe_execute({
                "file_id": args["file_id"],
                **({"pages": args["pages"]} if args.get("pages") else {}),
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
    degraded=payload.get("retrieval_state")=="degraded"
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
        "title": f"{title} — filename matches only" if degraded else title,
        "columns": [
            {"key": "document", "label": "Document"},
            {"key": "type", "label": "Type"},
            {"key": "location", "label": "Location"},
            {"key": "match", "label": "Match"},
        ],
        "rows": rows,
        "empty_message": (
            "Document contents could not be checked. No filenames matched; search again when retrieval is available."
            if degraded else "No Vault evidence matched this request."
        ),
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


def _collection_retrieval_error(message: str, state: str, code: str) -> ToolResult:
    result = ToolResult.error(message, code=code)
    result.data = {"retrieval_state": state}
    return result


def _folder_visible(folder: VaultFolderRow, ctx: ToolContext) -> bool:
    role = ctx.workspace_role or ctx.tenant_role
    if role in {"admin", "owner"}:
        return True
    if folder.access_level in {None, "workspace"}:
        return True
    if folder.owner_id == ctx.user_id:
        return True
    return folder.access_level == "restricted" and ctx.user_id in (folder.allowed_users or [])


class VaultEvidenceTool(BaseTool):
    """Obtain authorized Vault evidence from one professional instruction."""

    _operations = _VaultEvidenceOperations()

    @property
    def name(self) -> str:
        return "vault_evidence"

    @property
    def description(self) -> str:
        return (
            "Find or read authorized files and folders in the current workspace's "
            "Vault. Provide the evidence question and any known file, folder or entity; "
            "the capability handles search, retrieval and exact source grounding."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "instruction": {"type": "string", "minLength": 1},
                "query": {"type": "string"},
                "file_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 20,
                },
                "folder_id": {"type": "string"},
                "pages": {"type": "string"},
                "entity": {"type": "string"},
                "entity_type": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "required": ["instruction"],
            "additionalProperties": False,
        }

    def authorization_requirement(self, args: dict[str, Any]):
        return ToolAuthorizationRequirement("viewer", "read", allow_shared_read=True)

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        query = str(args.get("query") or "").strip()
        # A Collection question searches its authorized current material. A
        # newly attached revision is not an implicit selection of every source
        # the professional intends us to find. Exact explicit reads still win.
        default_files = () if ctx.collection_id and (query or args.get("entity")) else ctx.vault_file_ids
        file_ids = list(
            dict.fromkeys(list(args.get("file_ids") or default_files))
        )
        if ctx.collection_id:
            from cyrenza.auth.middleware import AuthContext
            from cyrenza.collections import collection_files, require_collection, unresolved_collection_versions

            actor = AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role)
            collection = await require_collection(ctx.collection_id, auth=actor, session=ctx.db,
                                                  workspace_id=ctx.workspace_id)
            bound, unavailable = await collection_files(collection=collection, auth=actor, session=ctx.db)
            admitted = {file.id: file for file in bound}
            if not set(file_ids) <= set(admitted):
                return _collection_retrieval_error("A selected file is not available in this Collection.", "denied", ErrorCode.PERMISSION)
            if unavailable:
                return _collection_retrieval_error("Some Collection material is no longer accessible.", "denied", ErrorCode.PERMISSION)
            if any(admitted[identifier].status in {"pending", "quarantined"} for identifier in file_ids):
                return _collection_retrieval_error("A selected source is still processing.", "processing", ErrorCode.CONFLICT)
            if any(admitted[identifier].status in {"failed", "rejected"} for identifier in file_ids):
                return _collection_retrieval_error("A selected source could not be processed safely.", "failed", ErrorCode.CONFLICT)
            if any(not admitted[identifier].is_latest for identifier in file_ids):
                return _collection_retrieval_error("A selected source is superseded; use its current version.", "degraded", ErrorCode.CONFLICT)
            unresolved = await unresolved_collection_versions(bound, session=ctx.db)
            if not file_ids and unresolved:
                return _collection_retrieval_error("A current replacement for Collection material is unavailable.", "degraded", ErrorCode.CONFLICT)
            if not file_ids and args.get("folder_id"):
                return ToolResult.error("Search the Collection or name a file; folder browsing is not a Collection-wide grant.",
                                        code=ErrorCode.VALIDATION, effect_not_started=True)
            if not file_ids and args.get("entity"):
                # Within a Collection this is a finding description, not a
                # grant to browse account-wide entity relationships. Resolve it
                # through the same exact admitted-source search boundary.
                query = query or str(args["entity"]).strip()
            if not file_ids and not query:
                files = [file for file in bound if file.is_latest]
                failed = any(file.status in {"failed", "rejected"} for file in files)
                state = "degraded" if failed and any(file.status == "ready" for file in files) else "failed" if failed else "processing" if any(file.status in {"pending", "quarantined"} for file in files) else "found" if files else "empty"
                limit = int(args.get("limit") or 50)
                return ToolResult.success({"files": [{"file_id": file.id, "filename": file.filename,
                    "version": file.version, "status": file.status, "indexing_status": file.indexing_status}
                    for file in files[:limit]], "retrieval_state": state,
                    "truncated": len(files) > limit, "retained_version_count": len(bound) - len(files)},
                    presentation=_vault_folder_presentation(current_name=collection.name, files=files))
        if not ctx.collection_id and not file_ids and ctx.deal_id and not args.get("folder_id") and not args.get("entity"):
            from cyrenza.security.deal_sharing import current_deal_share

            share = await current_deal_share(session=ctx.db, tenant_id=ctx.tenant_id, user_id=ctx.user_id, deal_id=ctx.deal_id)
            if share is not None:
                file_ids = [item["file_id"] for item in share.evidence]
                if not file_ids:
                    return ToolResult.success({"files":[], "count":0, "scope":"No files were selected for this Deal invitation."})
        if file_ids:
            results: list[dict[str, Any]] = []
            for file_id in file_ids:
                result = await self._operations.safe_execute(
                    {
                        "action": "read_file",
                        "file_id": file_id,
                        **({"query": query} if query else {}),
                        **({"pages": args["pages"]} if args.get("pages") else {}),
                    },
                    ctx,
                )
                if result.is_error:
                    return result
                results.append(dict(result.data or {}))
            return ToolResult.success(
                {"files": results, "count": len(results)},
                preview_text=f"Read {len(results)} Vault file(s)",
            )
        if args.get("entity") and not ctx.collection_id:
            return await self._operations.safe_execute(
                {
                    "action": "find_entity",
                    "entity": args["entity"],
                    **({"entity_type": args["entity_type"]} if args.get("entity_type") else {}),
                    "limit": int(args.get("limit") or 25),
                },
                ctx,
            )
        if query:
            return await self._operations.safe_execute(
                {
                    "action": "search",
                    "query": query,
                    **({"folder_id": args["folder_id"]} if args.get("folder_id") else {}),
                    "limit": int(args.get("limit") or 20),
                },
                ctx,
            )
        return await self._operations.safe_execute(
            {
                "action": "list_folder",
                **({"folder_id": args["folder_id"]} if args.get("folder_id") else {}),
                "limit": int(args.get("limit") or 50),
            },
            ctx,
        )


VaultEvidenceOperations = _VaultEvidenceOperations


__all__ = ["VaultEvidenceOperations", "VaultEvidenceTool"]
