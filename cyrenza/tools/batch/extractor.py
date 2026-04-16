"""Phase 2: Parallel document extraction with agent-driven analysis."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import structlog

from cyrenza.tools.batch.models import DocumentResult, DocumentRole, ExtractionPlan
from cyrenza.tools.batch.prompts import (
    EXTRACTION_SYSTEM_PROMPT,
    build_analysis_extraction_prompt,
    build_extraction_user_prompt,
)

logger = structlog.get_logger(__name__)

# Model tier escalation order for retries
_TIER_ESCALATION = {"basic": "standard", "standard": "advanced", "advanced": "advanced"}


def _model_tier_for_size(size_bytes: int, has_agent_prompt: bool = False) -> str:
    """Select model tier based on document size. Floors at 'standard' for analysis."""
    if size_bytes < 10_000:
        tier = "basic"
    elif size_bytes < 100_000:
        tier = "standard"
    else:
        tier = "advanced"

    # Analysis extraction needs at least standard tier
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


async def extract_all_documents(
    plan: ExtractionPlan, file_rows: dict[str, Any], agent_prompt: str = "",
) -> list[DocumentResult]:
    """Extract data from all target documents in parallel (semaphore=25)."""
    from cyrenza.vault.reader import read_file_content

    async def _load_role_content(role: DocumentRole, max_chars: int) -> str:
        """Load and concatenate content from all docs of a given role."""
        parts = []
        for cat in plan.categories:
            if cat.role != role:
                continue
            for fid in cat.file_ids:
                row = file_rows.get(fid)
                if not row:
                    continue
                try:
                    text = await read_file_content(
                        storage_path=row.storage_path, document_type=row.document_type)
                    if text:
                        parts.append(f"\n--- {row.filename} ---\n{text[:max_chars]}\n")
                        logger.info(f"loaded_{role.value}_doc", filename=row.filename,
                                     chars=len(text))
                except Exception as e:
                    logger.warning(f"{role.value}_doc_failed", file_id=fid, error=str(e))
        return "".join(parts)

    reference_content = await _load_role_content(DocumentRole.REFERENCE, 30000)
    context_content = await _load_role_content(DocumentRole.CONTEXT, 20000)

    # Load linking documents indexed by target file_id
    linking_content: dict[str, str] = {}
    for cat in plan.categories:
        if cat.role != DocumentRole.LINKING:
            continue
        for fid in cat.file_ids:
            row = file_rows.get(fid)
            if not row:
                continue
            try:
                text = await read_file_content(
                    storage_path=row.storage_path, document_type=row.document_type)
                if text:
                    amendment = f"\n--- Amendment: {row.filename} ---\n{text[:20000]}\n"
                    for target_fid in cat.linked_to:
                        linking_content.setdefault(target_fid, "")
                        linking_content[target_fid] += amendment
            except Exception as e:
                logger.warning("linking_doc_failed", file_id=fid, error=str(e))

    # Build task list — only target categories
    tasks: list[tuple[str, str, dict[str, str]]] = []
    for category in plan.categories:
        if category.role != DocumentRole.TARGET:
            continue
        for file_id in category.file_ids:
            tasks.append((file_id, category.category_id, category.extraction_schema))

    total = len(tasks)
    semaphore = asyncio.Semaphore(25)

    async def _extract_one(
        file_id: str, category_id: str, schema: dict[str, str],
        tier_override: str | None = None,
    ) -> DocumentResult:
        start = time.monotonic()

        async with semaphore:
            row = file_rows.get(file_id)
            if not row:
                return DocumentResult(
                    file_id=file_id, filename=file_id, category_id=category_id,
                    error="File not found in batch",
                )

            try:
                content = await read_file_content(
                    storage_path=row.storage_path, document_type=row.document_type,
                )
                if not content or content.startswith("["):
                    return DocumentResult(
                        file_id=file_id, filename=row.filename, category_id=category_id,
                        error="Could not extract text from document",
                        processing_time_ms=(time.monotonic() - start) * 1000,
                    )

                # Append linking document content if available
                if file_id in linking_content:
                    content = (
                        f"--- PRIMARY DOCUMENT ---\n{content}\n\n"
                        f"--- AMENDMENTS/ADDENDA ---\n{linking_content[file_id]}"
                    )

                # Find category display name
                cat_name = category_id
                for cat in plan.categories:
                    if cat.category_id == category_id:
                        cat_name = cat.display_name
                        break

                # Build prompts — agent-driven analysis or generic field extraction
                if agent_prompt:
                    system_prompt = agent_prompt
                    user_content = build_analysis_extraction_prompt(
                        content=content,
                        schema=schema,
                        category_name=cat_name,
                        reference_content=reference_content,
                        context_content=context_content,
                    )
                else:
                    system_prompt = EXTRACTION_SYSTEM_PROMPT.format(policy_section="")
                    ref_section = ""
                    if reference_content:
                        ref_section = (
                            f"Reference criteria (screen against this):\n"
                            f"{reference_content[:20000]}\n\n"
                        )
                    user_content = ref_section + build_extraction_user_prompt(
                        content, schema, cat_name,
                    )

                # Select model tier
                from cyrenza.llm.registry import resolve_model
                from cyrenza.llm.providers import get_provider, BlockDelta

                tier = tier_override or _model_tier_for_size(
                    row.size_bytes or 0, has_agent_prompt=bool(agent_prompt),
                )
                model = resolve_model(tier)
                provider = get_provider(model.provider)

                content_len = len(content)
                max_tokens_ceiling = 16384 if agent_prompt else 8192
                max_tokens = max(2048, min(content_len // 4, max_tokens_ceiling))

                response_text = ""
                async with asyncio.timeout(120):  # 2 min per document
                    async for event in provider.stream(
                        model=model,
                        system_prompt=system_prompt,
                        messages=[{"role": "user", "content": user_content}],
                        tools=None,
                        temperature=0.0,
                        max_tokens=max_tokens,
                    ):
                        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                            response_text += event.text

                raw = _strip_json_fences(response_text)
                parsed = json.loads(raw)
                elapsed = (time.monotonic() - start) * 1000

                # Extract structured sub-fields
                confidence = parsed.pop("confidence", {})
                risk_assessment = parsed.pop("risk_assessment", None)

                # Calculate completeness score
                schema_fields = set(schema.keys())
                extracted_fields = parsed.get("extracted_fields", parsed)
                if isinstance(extracted_fields, dict):
                    populated = sum(
                        1 for k in schema_fields
                        if extracted_fields.get(k) is not None
                    )
                    completeness = populated / len(schema_fields) if schema_fields else 0.0
                else:
                    completeness = 0.0

                return DocumentResult(
                    file_id=file_id,
                    filename=row.filename,
                    category_id=category_id,
                    extracted_data=parsed,
                    confidence=confidence,
                    risk_assessment=risk_assessment,
                    completeness_score=round(completeness, 2),
                    processing_time_ms=elapsed,
                )

            except asyncio.TimeoutError:
                elapsed = (time.monotonic() - start) * 1000
                logger.warning("extraction_timeout", file_id=file_id,
                               filename=row.filename, elapsed_ms=elapsed)
                return DocumentResult(
                    file_id=file_id, filename=row.filename, category_id=category_id,
                    error="Document extraction timed out after 120s",
                    processing_time_ms=elapsed,
                )
            except json.JSONDecodeError as e:
                logger.warning("extraction_json_failed", file_id=file_id, error=str(e))
                return DocumentResult(
                    file_id=file_id, filename=row.filename, category_id=category_id,
                    error=f"LLM returned invalid JSON: {e}",
                    processing_time_ms=(time.monotonic() - start) * 1000,
                )
            except Exception as e:
                logger.warning("extraction_failed", file_id=file_id, error=str(e)[:300])
                return DocumentResult(
                    file_id=file_id,
                    filename=getattr(row, "filename", file_id),
                    category_id=category_id,
                    error=str(e)[:500],
                    processing_time_ms=(time.monotonic() - start) * 1000,
                )

    # Run all extractions concurrently
    coros = [_extract_one(fid, cat_id, schema) for fid, cat_id, schema in tasks]
    results = await asyncio.gather(*coros, return_exceptions=True)

    # Convert exceptions to failed results
    final_results: list[DocumentResult] = []
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            file_id = tasks[i][0]
            row = file_rows.get(file_id)
            final_results.append(DocumentResult(
                file_id=file_id,
                filename=getattr(row, "filename", file_id) if row else file_id,
                category_id=tasks[i][1],
                error=str(r)[:500],
            ))
        else:
            final_results.append(r)  # type: ignore[arg-type]

    # Retry failed extractions with escalated model tier (up to 30% failure rate)
    failed_indices = [
        i for i, r in enumerate(final_results) if r.extracted_data is None and r.error
    ]
    if failed_indices and len(failed_indices) <= len(final_results) * 0.3:
        logger.info("retrying_failed", count=len(failed_indices), total=len(final_results))
        for idx in failed_indices:
            task = tasks[idx]
            original_tier = _model_tier_for_size(
                getattr(file_rows.get(task[0]), "size_bytes", 0) or 0,
                has_agent_prompt=bool(agent_prompt),
            )
            escalated_tier = _TIER_ESCALATION.get(original_tier, "advanced")
            try:
                retry_result = await _extract_one(
                    task[0], task[1], task[2], tier_override=escalated_tier,
                )
                if retry_result.extracted_data is not None:
                    final_results[idx] = retry_result
                    logger.info("retry_succeeded", filename=retry_result.filename,
                                 tier=escalated_tier)
            except Exception:
                pass

    successful = sum(1 for r in final_results if r.extracted_data is not None)
    failed = len(final_results) - successful
    logger.info("extraction_complete", successful=successful, failed=failed, total=total)

    return final_results
