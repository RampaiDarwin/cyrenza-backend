"""Internal query-scoped Vault reader used by ``vault_evidence``."""

from __future__ import annotations

from time import perf_counter
from typing import Any

from cyrenza.models import VaultFileRow
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class VaultFetchChunksTool(BaseTool):
    def authorization_requirement(self, args: dict[str, Any]):
        from cyrenza.tools.authorization import ToolAuthorizationRequirement

        return ToolAuthorizationRequirement("viewer", "read", allow_shared_read=True)

    @property
    def name(self) -> str:
        return "vault_fetch_chunks"

    @property
    def description(self) -> str:
        return (
            "Return only the top-K semantically relevant chunks from ONE "
            "indexed file for a specific query. Massive token savings on "
            "large PDFs — don't read a 40-page document when you want "
            "three specific passages. "
            "\n"
            "USE FOR: 'what does this contract say about termination', "
            "'find the revenue figures in this 10-K', 'which clauses "
            "cover indemnity'. "
            "\n"
            "File must be indexed (ready with is_indexed=true). Returns "
            "chunks sorted by relevance score. "
            "\n"
            "If the file is NOT indexed, fall back to vault_fetch_file."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "The file ID (UUID). Must be indexed.",
                },
                "query": {
                    "type": "string",
                    "description": (
                        "Natural-language question or phrase. Semantic "
                        "similarity drives ranking."
                    ),
                },
                "top_k": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "description": "Chunks to return (default 5, max 20).",
                    "default": 5,
                },
            },
            "required": ["file_id", "query"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from sqlalchemy import select

        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            OUTCOME_SOFT_FAIL,
            record_invocation,
        )
        from cyrenza.tools.vault.chunk_select import top_chunks_for_query
        from cyrenza.vault.acl import apply_vault_acl_with_walls
        from cyrenza.vault.queries import is_row_user_visible
        from cyrenza.vault.storage import get_download_url

        file_id = args.get("file_id")
        query = (args.get("query") or "").strip()
        if not file_id:
            return ToolResult.error(
                "file_id is required", code=ErrorCode.VALIDATION,
            )
        if not query:
            return ToolResult.error(
                "query is required", code=ErrorCode.VALIDATION,
            )

        k = min(int(args.get("top_k", 5)), 20)
        start = perf_counter()
        try:
            # Phase F (2026-05-15) — file-level ACL + walls.
            # Pre-Phase-F: vault_fetch_chunks only checked tenant_id
            # + workspace_id, so a confidential file (access_level=
            # 'confidential', owner != caller) was reachable by anyone
            # in the workspace who knew the file_id. And walls had no
            # enforcement here at all — a walled entity_id's chunks
            # were retrievable bypassing vault_search.
            #
            # The fix routes the lookup through the same
            # apply_vault_acl_with_walls pipeline that vault_search
            # uses on its filename + semantic legs: file-level ACL,
            # restricted/allowed_users, AND wall exclusions for the
            # caller's entity_type. Identical contract; one source of
            # truth.
            ent_type = "deal" if ctx.deal_id else None
            ent_id = ctx.deal_id
            base = select(VaultFileRow).where(VaultFileRow.id == file_id)
            stmt, py_filter = await apply_vault_acl_with_walls(
                base, ctx, ctx.db,
                entity_type=ent_type, entity_id=ent_id,
            )
            file_row = (await ctx.db.execute(stmt)).scalar_one_or_none()
            if file_row is None:
                from cyrenza.vault.acl import authorized_vault_file

                file_row = await authorized_vault_file(tenant_id=ctx.tenant_id, user_id=ctx.user_id,
                                                       file_id=file_id, db=ctx.db, tenant_role=ctx.tenant_role)
                admitted_by_share = file_row is not None and file_row.workspace_id != ctx.workspace_id
            else:
                admitted_by_share = False
            if file_row is None or (not admitted_by_share and not py_filter(file_row)):
                # Distinguish "file does not exist for this tenant"
                # from "file exists but you can't see it". We do one
                # extra cheap check — no ACL — to pick the right code,
                # but we always return the same opaque message so a
                # walled-off file isn't observably different from a
                # missing file.
                raw = await ctx.db.get(VaultFileRow, file_id)
                if raw is None or raw.tenant_id != ctx.tenant_id:
                    return ToolResult.error(
                        f"File not found: {file_id}", code=ErrorCode.NOT_FOUND,
                    )
                return ToolResult.error(
                    f"Access denied to file: {file_id}",
                    code=ErrorCode.PERMISSION,
                )
            if not is_row_user_visible(file_row):
                return ToolResult.error(
                    f"File not found: {file_id}", code=ErrorCode.NOT_FOUND,
                )
            if not file_row.is_indexed:
                return ToolResult(
                    is_error=True,
                    error_message=f"File is not indexed; read the canonical file instead "
                    f"(file_id={file_id})",
                    error_code=ErrorCode.VALIDATION,
                    data={"retrieval_state": "processing" if file_row.indexing_status in {"pending", "processing"} else "failed"},
                )

            try:
                chunks = await top_chunks_for_query(
                    file_id=file_id, query=query,
                    tenant_id=ctx.tenant_id, k=k,
                )
            # rationale: provider/embedding failures are failed retrieval, not
            # empty evidence. Do not leak vendor errors or signed URLs.
            except Exception as exc:
                await record_invocation(ctx=ctx, tool_name="vault_fetch_chunks",
                    input_summary={"file_id": file_id},
                    duration_ms=int((perf_counter() - start) * 1000),
                    outcome=OUTCOME_HARD_FAIL, error=type(exc).__name__)
                return ToolResult(
                    is_error=True,
                    error_message="Document search could not be completed. This does not establish that the document contains no matching evidence.",
                    error_code=ErrorCode.PROVIDER, data={"retrieval_state": "failed"},
                )
            download_url = await get_download_url(
                file_row.storage_path, backend=file_row.storage_backend,
            )
            result = ToolResult.success({
                "file_id": file_row.id,
                "filename": file_row.filename,
                "document_type": file_row.document_type,
                "mode": "query_scoped",
                "query": query,
                "chunks": chunks,
                "retrieval_state": "found" if chunks else "empty",
                "size_bytes": file_row.size_bytes,
                "download_url": download_url,
            })
            await record_invocation(
                ctx=ctx, tool_name="vault_fetch_chunks",
                input_summary={
                    "file_id": file_id,
                    "query": query[:120],
                    "top_k": k,
                    "chunks_returned": len(chunks),
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_OK if chunks else OUTCOME_SOFT_FAIL,
            )
            return result
        # rationale: vault chunk read best-effort; wrapped by ToolResult.error at the outer boundary
        except Exception as e:
            await record_invocation(
                ctx=ctx, tool_name="vault_fetch_chunks",
                input_summary={"file_id": file_id, "query": query[:120]},
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            raise
