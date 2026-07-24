"""
Document extraction tool — parse uploaded documents into structured data.
OCR for scanned docs, layout-aware text, table extraction, and optional
LLM-assisted structured extraction using the calling agent's domain expertise.
"""

from __future__ import annotations

import json
import time
from typing import Any

import structlog

from cyrenza.models import VaultFileRow
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult

logger = structlog.get_logger(__name__)

# Structured extraction prompt — agent's system_prompt is the system message
STRUCTURED_EXTRACTION_PROMPT = """\
Analyze this {document_type} document and extract structured data.
{hint_section}

Respond ONLY with valid JSON containing:
{{
  "extracted_fields": {{ ... key fields identified in the document ... }},
  "analysis": "Your complete domain analysis per your professional framework",
  "risk_assessment": {{"severity": "critical|high|medium|low", "flags": ["specific concern"]}},
  "confidence": {{"field_name": 0.0-1.0}},
  "summary": "2-3 sentence executive summary"
}}

Document ({filename}):
---
{content}
---
{table_section}"""

GENERIC_SYSTEM_PROMPT = (
    "You are a document analysis specialist. Extract structured data from documents "
    "with high precision. Identify key fields, assess risks, and provide confidence "
    "scores for each extracted value."
)


class DocumentExtractTool(BaseTool):
    @property
    def name(self) -> str:
        return "document_extract"

    @property
    def description(self) -> str:
        return (
            "Parse and extract structured content from uploaded documents. "
            "Handles PDFs (including scanned/OCR), images, spreadsheets, and "
            "other formats. Returns extracted text, tables, and quality metadata. "
            "Use for newly uploaded files or when you need table/OCR extraction. "
            "For documents already in the vault, prefer vault_fetch (faster, no re-parsing). "
            "Set structured=true for AI-powered field extraction with domain "
            "analysis, risk assessment, and confidence scores."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "The vault file ID to extract from",
                },
                "extract_tables": {
                    "type": "boolean",
                    "description": "Whether to extract tables as structured data (default true)",
                    "default": True,
                },
                "pages": {
                    "type": "string",
                    "description": "Page range (e.g., '1-5'). PDFs only.",
                },
                "structured": {
                    "type": "boolean",
                    "description": (
                        "Extract structured fields using AI analysis. Returns "
                        "domain-specific extracted_fields, analysis, risk_assessment, "
                        "and confidence scores."
                    ),
                    "default": False,
                },
                "extraction_hint": {
                    "type": "string",
                    "description": (
                        "What to extract (e.g., 'key contract terms', 'financial "
                        "figures', 'claim details'). Guides structured extraction."
                    ),
                },
            },
            "required": ["file_id"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        file_id = args["file_id"]
        structured = args.get("structured", False)
        extraction_hint = args.get("extraction_hint", "")

        # Fetch file with tenant isolation
        file_row = await ctx.db.get(VaultFileRow, file_id)
        if not file_row:
            return ToolResult.error(f"File not found: {file_id}")
        if file_row.tenant_id != ctx.tenant_id:
            return ToolResult.error(f"Access denied to file: {file_id}")

        try:
            from cyrenza.vault.reader import read_file_with_quality

            extraction = await read_file_with_quality(
                storage_path=file_row.storage_path,
                storage_backend=file_row.storage_backend,
                document_type=file_row.document_type,
                pages=args.get("pages"),
            )

            text = extraction["text"]
            tables = extraction.get("tables", [])
            quality = extraction["quality"]

            # Override page_count from file row if reader didn't detect it
            if quality.get("page_count") is None and file_row.page_count:
                quality["page_count"] = file_row.page_count

            # Build base result (backward compatible)
            result_data: dict[str, Any] = {
                "file_id": file_id,
                "filename": file_row.filename,
                "document_type": file_row.document_type,
                "text": text[:100_000],
                "text_length": len(text),
                "truncated": len(text) > 100_000,
                "page_count": quality.get("page_count") or file_row.page_count,
                "quality": quality,
            }

            # Include tables if requested (default true)
            if args.get("extract_tables", True) and tables:
                result_data["tables"] = tables[:20]
                result_data["table_count"] = len(tables)
            else:
                result_data["tables"] = []
                result_data["table_count"] = 0

            # Structured extraction via LLM
            if structured and text.strip():
                structured_result = await _structured_extract(
                    text=text[:40_000],
                    tables=tables[:10],
                    document_type=file_row.document_type,
                    filename=file_row.filename,
                    size_bytes=file_row.size_bytes or 0,
                    agent_prompt=ctx.agent_prompt,
                    extraction_hint=extraction_hint,
                )
                if structured_result:
                    result_data.update(structured_result)

            return ToolResult.success(result_data)

        # rationale: document extraction best-effort; wrapped by ToolResult.error at the outer boundary
        except Exception as e:
            logger.error("document_extract_failed", file_id=file_id, error=str(e))
            return ToolResult.error(f"Extraction failed: {e}")


# ---------------------------------------------------------------------------
# LLM-assisted structured extraction
# ---------------------------------------------------------------------------

def _select_tier(size_bytes: int, has_agent_prompt: bool) -> str:
    """Select model tier based on document size."""
    if size_bytes < 10_000:
        tier = "basic"
    elif size_bytes < 100_000:
        tier = "standard"
    else:
        tier = "advanced"
    if has_agent_prompt and tier == "basic":
        tier = "standard"
    return tier


def _strip_json_fences(text: str) -> str:
    """Strip markdown ```json ... ``` fences from LLM output."""
    raw = text.strip()
    if raw.startswith("```"):
        lines = raw.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        raw = "\n".join(lines)
    return raw


def _format_tables_for_prompt(tables: list[dict[str, Any]]) -> str:
    """Format tables as text for the extraction prompt."""
    if not tables:
        return ""
    parts = ["\nExtracted tables:"]
    for i, table in enumerate(tables):
        headers = table.get("headers", [])
        rows = table.get("rows", [])[:50]
        parts.append(f"\nTable {i + 1}:")
        if headers:
            parts.append(" | ".join(str(h) for h in headers))
            parts.append("-" * 40)
        for row in rows:
            parts.append(" | ".join(str(c) for c in row))
    return "\n".join(parts)


async def _structured_extract(
    text: str,
    tables: list[dict[str, Any]],
    document_type: str,
    filename: str,
    size_bytes: int,
    agent_prompt: str,
    extraction_hint: str,
) -> dict[str, Any] | None:
    """Run LLM-assisted structured extraction. Returns None on failure."""
    start = time.monotonic()

    try:
        from cyrenza.llm.providers import BlockDelta, stream_with_fallback
        from cyrenza.llm.registry import resolve_model

        # System prompt: agent's domain expertise or generic fallback
        system_prompt = agent_prompt if agent_prompt else GENERIC_SYSTEM_PROMPT

        # Build user prompt
        hint_section = f"Focus on: {extraction_hint}" if extraction_hint else ""
        table_section = _format_tables_for_prompt(tables)

        user_prompt = STRUCTURED_EXTRACTION_PROMPT.format(
            document_type=document_type,
            hint_section=hint_section,
            filename=filename,
            content=text,
            table_section=table_section,
        )

        # Select model tier
        tier = _select_tier(size_bytes, has_agent_prompt=bool(agent_prompt))
        model = resolve_model(tier)

        max_tokens = max(2048, min(len(text) // 4, 8192))

        # Stream LLM response with provider failover (Anthropic→OpenAI→Google)
        # so a single-document extraction doesn't fail just because the pinned
        # provider is down while others are healthy.
        response_text = ""
        stream, _active_model, _active_provider = await stream_with_fallback(
            model=model,
            system_prompt=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
            tools=None,
            temperature=0.0,
            max_tokens=max_tokens,
        )
        async for event in stream:
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                response_text += event.text

        # Parse JSON response
        raw = _strip_json_fences(response_text)
        parsed = json.loads(raw)
        elapsed = round((time.monotonic() - start) * 1000, 1)

        result: dict[str, Any] = {}
        if "extracted_fields" in parsed:
            result["extracted_fields"] = parsed["extracted_fields"]
        if "analysis" in parsed:
            result["analysis"] = parsed["analysis"]
        if "risk_assessment" in parsed:
            result["risk_assessment"] = parsed["risk_assessment"]
        if "confidence" in parsed:
            result["field_confidence"] = parsed["confidence"]
        if "summary" in parsed:
            result["summary"] = parsed["summary"]
        result["structured_extraction_ms"] = elapsed

        logger.info("structured_extraction_complete", filename=filename,
                     tier=tier, duration_ms=elapsed)
        return result

    except json.JSONDecodeError as e:
        logger.warning("structured_extraction_json_failed", error=str(e))
        return None
    # rationale: document extraction best-effort; wrapped by ToolResult.error at the outer boundary
    except Exception as e:
        logger.warning("structured_extraction_failed", error=str(e)[:300])
        return None
