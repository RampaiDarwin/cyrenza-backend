"""Vault fetch: single file (Tranche 7 split).

Replaces one mode of the old four-mode ``vault_fetch`` tool. This
tool has exactly one job — return the full (or paginated) content of
ONE file referenced by ``file_id``. csv/xlsx files auto-dispatch to
tabular mode for structured output.

Sibling tools:
* ``vault_fetch_chunks`` — file_id + query → top-K semantic chunks.
* ``vault_fetch_folder`` — folder_id → per-file overview (fan-out).

Routing guardrails (Tranche 6) continue to apply: the stream-layer
loop detector counts single-file fetches on this tool (not on the
chunks/folder variants) and nudges/refuses past the threshold.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

from cyrenza.models import VaultFileRow
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class VaultFetchFileTool(BaseTool):
    @property
    def name(self) -> str:
        return "vault_fetch_file"

    @property
    def description(self) -> str:
        return (
            "Retrieve the full content of ONE vault file by file_id. "
            "For csv/xlsx files, returns structured {headers, rows}. "
            "For other formats, returns text content with optional "
            "pagination via max_chars + offset. "
            "\n"
            "USE FOR: 'read file_id abc', 'extract all clauses from this "
            "contract'. "
            "\n"
            "DO NOT USE FOR: semantic scoped reads of large PDFs → use "
            "vault_fetch_chunks; folder-wide overviews → use "
            "vault_fetch_folder; multi-file analysis → use batch_process "
            "or vault_analyze_folder. "
            "\n"
            "NEVER loop this over many file_ids — the system will refuse "
            "at the 11th call."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "The file ID (UUID).",
                },
                "pages": {
                    "type": "string",
                    "description": "Page range for PDFs (e.g. '1-5').",
                },
                "max_chars": {
                    "type": "integer",
                    "description": "Max characters to return (default 50000).",
                    "default": 50000,
                },
                "offset": {
                    "type": "integer",
                    "description": (
                        "Character offset for paginating large files."
                    ),
                    "default": 0,
                },
                "max_rows": {
                    "type": "integer",
                    "description": (
                        "Row cap in tabular (csv/xlsx) mode "
                        "(default 500, max 5000)."
                    ),
                    "default": 500,
                },
                "use_indexed_chunks": {
                    "type": "boolean",
                    "description": (
                        "When True and the file is indexed, assemble "
                        "content from vector-store chunks instead of "
                        "reading the raw blob."
                    ),
                    "default": False,
                },
            },
            "required": ["file_id"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            record_invocation,
        )
        from cyrenza.vault.queries import is_row_user_visible

        file_id = args.get("file_id")
        if not file_id:
            return ToolResult.error(
                "file_id is required", code=ErrorCode.VALIDATION,
            )

        start = perf_counter()
        try:
            file_row = await ctx.db.get(VaultFileRow, file_id)
            if not file_row:
                return ToolResult.error(
                    f"File not found: {file_id}", code=ErrorCode.NOT_FOUND,
                )
            if file_row.tenant_id != ctx.tenant_id:
                return ToolResult.error(
                    f"Access denied to file: {file_id}",
                    code=ErrorCode.PERMISSION,
                )
            if file_row.workspace_id != ctx.workspace_id:
                return ToolResult.error(
                    f"Access denied to file: {file_id}",
                    code=ErrorCode.PERMISSION,
                )
            if not is_row_user_visible(file_row):
                return ToolResult.error(
                    f"File not found: {file_id}", code=ErrorCode.NOT_FOUND,
                )

            # Auto-dispatch tabular mode for spreadsheet-ish files.
            if file_row.document_type in ("csv", "xlsx", "xls"):
                result = await self._tabular_mode(file_row, args, ctx)
            elif args.get("use_indexed_chunks") and file_row.is_indexed:
                result = await self._indexed_chunks_mode(file_id, file_row, ctx)
            else:
                result = await self._single_file_mode(file_row, args)

            await record_invocation(
                ctx=ctx, tool_name="vault_fetch_file",
                input_summary={
                    "file_id": file_id,
                    "document_type": file_row.document_type,
                    "mode": result.data.get("mode") if not result.is_error else "error",
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_OK if not result.is_error else OUTCOME_HARD_FAIL,
                error=result.error_message if result.is_error else None,
            )
            return result
        # rationale: vault read best-effort; wrapped by ToolResult.error at the outer boundary
        except Exception as e:
            await record_invocation(
                ctx=ctx, tool_name="vault_fetch_file",
                input_summary={"file_id": file_id},
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            raise

    async def _tabular_mode(
        self, file_row: VaultFileRow, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        from cyrenza.tools.vault.tabular import read_tabular
        from cyrenza.vault.storage import get_download_url

        max_rows = min(int(args.get("max_rows", 500)), 5000)
        data = await read_tabular(
            storage_path=file_row.storage_path,
            document_type=file_row.document_type,
            storage_backend=file_row.storage_backend,
            max_rows=max_rows,
        )
        if "error" in data:
            return ToolResult.error(
                f"Tabular read failed: {data['error']}",
                code=ErrorCode.INTERNAL,
            )
        download_url = await get_download_url(
            file_row.storage_path, backend=file_row.storage_backend,
        )
        return ToolResult.success({
            "file_id": file_row.id,
            "filename": file_row.filename,
            "document_type": file_row.document_type,
            "mode": "tabular",
            "headers": data.get("headers", []),
            "rows": data.get("rows", []),
            "row_count": data.get("row_count", 0),
            "truncated_rows": data.get("truncated_rows", 0),
            "sheet": data.get("sheet"),
            "other_sheets": data.get("other_sheets", []),
            "download_url": download_url,
        })

    async def _single_file_mode(
        self, file_row: VaultFileRow, args: dict[str, Any],
    ) -> ToolResult:
        from cyrenza.vault.reader import read_file_content
        from cyrenza.vault.storage import get_download_url

        max_chars = int(args.get("max_chars", 50000))
        offset = int(args.get("offset", 0))

        content = await read_file_content(
            storage_path=file_row.storage_path,
            document_type=file_row.document_type,
            pages=args.get("pages"),
        )
        total_chars = len(content)
        if offset > 0:
            content = content[offset:]

        truncated = False
        has_more = False
        if len(content) > max_chars:
            content = content[:max_chars]
            truncated = True
            has_more = (offset + max_chars) < total_chars

        download_url = await get_download_url(
            file_row.storage_path, backend=file_row.storage_backend,
        )
        # 2026-05-19 — prefix the returned content with a [SRC:...]
        # citation seed so the model can copy it verbatim into a
        # [PROV:chunk_id:source_file_id:page] marker per the system
        # prompt's INLINE CITATIONS contract. For a full-file read
        # we use chunk_id == file_id and page=0 (no chunk-level
        # granularity available off raw bytes).
        src_tag = f"[SRC:{file_row.id}:{file_row.id}:0]"
        tagged_content = (
            f"{src_tag}\nfilename: {file_row.filename}\n\n{content}"
        )
        return ToolResult.success({
            "file_id": file_row.id,
            "filename": file_row.filename,
            "document_type": file_row.document_type,
            "mode": "single_file",
            "content": tagged_content,
            "truncated": truncated,
            "total_chars": total_chars,
            "total_bytes": total_chars,
            "offset": offset,
            "has_more": has_more,
            "size_bytes": file_row.size_bytes,
            "page_count": file_row.page_count,
            "download_url": download_url,
        })

    async def _indexed_chunks_mode(
        self, file_id: str, file_row: VaultFileRow, ctx: ToolContext,
    ) -> ToolResult:
        """Assemble all indexed chunks for a single file (legacy path)."""
        try:
            import weaviate.classes.query as wq

            from cyrenza.rag.vector_store import (
                COLLECTION_NAME,
                get_vector_store,
            )

            store = await get_vector_store()
            collection = store._tenant_collection(
                COLLECTION_NAME,
                ctx.tenant_id,
                create=False,
            )
            if collection is None:
                return ToolResult.error("Indexed content is unavailable")
            filters = (
                wq.Filter.by_property("tenant_id").equal(ctx.tenant_id)
                & wq.Filter.by_property("source_id").equal(file_id)
                & wq.Filter.by_property("chunk_type").contains_any(["parent", "standard"])
            )
            response = collection.query.fetch_objects(filters=filters, limit=500)
            chunks = sorted(
                response.objects,
                key=lambda o: o.properties.get("chunk_index", 0),
            )
            # 2026-05-19 — interleave [SRC:chunk_id:source_id:page]
            # citation seeds with each chunk so the model can cite
            # per-chunk granularity (vs the full-file fallback which
            # has no chunk_id). Each block is "[SRC:...]\n<content>".
            _src_blocks: list[str] = []
            for o in chunks:
                _cid = str(o.uuid) if getattr(o, "uuid", None) else ""
                _pg = int(o.properties.get("page") or 0)
                _src_blocks.append(
                    f"[SRC:{_cid}:{file_id}:{_pg}]\n"
                    + (o.properties.get("content") or "")
                )
            assembled = "\n\n".join(_src_blocks)

            from cyrenza.vault.storage import get_download_url
            download_url = await get_download_url(
                file_row.storage_path, backend=file_row.storage_backend,
            )
            return ToolResult.success({
                "file_id": file_id,
                "filename": file_row.filename,
                "document_type": file_row.document_type,
                "mode": "indexed_chunks",
                "content": assembled,
                "truncated": False,
                "total_chars": len(assembled),
                "chunk_count": len(chunks),
                "source": "indexed_chunks",
                "size_bytes": file_row.size_bytes,
                "download_url": download_url,
            })
        # rationale: vault read best-effort; wrapped by ToolResult.error at the outer boundary
        except Exception as e:
            return ToolResult.error(f"Failed to fetch indexed chunks: {e}")
