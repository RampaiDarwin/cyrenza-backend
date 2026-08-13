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
    strip_json_fences,
)

logger = structlog.get_logger(__name__)

# Characters the extraction prompt can consume per document. Kept in sync
# with the inner cap inside build_analysis_extraction_prompt.
_EXTRACT_CONTENT_CHARS = 40000

# Reference/context/linking content caps (chars). Reduced to match the
# downstream prompt's inner cap so one cap is documented in one place.
_REFERENCE_CHARS = 20000
_CONTEXT_CHARS = 15000
_LINKING_CHARS = 20000

# Upper bound on documents retried at the escalated tier — protects LLM
# spend on pathological batches.
_RETRY_BUDGET_MAX = 10
_RETRY_BUDGET_FRACTION = 0.3

# Tier D1 #15 — low-confidence retry threshold. Extractions that came
# back with a mean confidence below this floor are treated as recovery
# candidates alongside errored rows. The retry budget still bounds the
# total pass count; low-confidence rows are enqueued after errored
# rows so a partially-extracted batch with many shaky rows doesn't
# starve a small number of hard-failed ones.
_LOW_CONFIDENCE_RETRY_FLOOR = 0.5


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


async def extract_all_documents(
    plan: ExtractionPlan,
    file_rows: dict[str, Any],
    agent_prompt: str = "",
    skip_file_ids: set[str] | None = None,
    synthetic_content: dict[str, str] | None = None,
) -> list[DocumentResult]:
    """Extract data from all target documents in parallel.

    ``skip_file_ids`` (Tier A2) is the set of file_ids that already
    have a :class:`BatchExtractionRow` checkpoint — the orchestrator
    passes them in on resume so the extractor skips re-extracting
    them. The caller is responsible for merging the skipped docs'
    prior results back into the final list.

    ``synthetic_content`` (Tier E2) is the pyramid second-pass hand-off.
    When populated for a file_id, the extractor **skips
    ``read_file_content``** and uses the supplied text directly — that
    text is typically a cluster-summary document synthesised from
    first-pass results, not a vault file. Normal extractions are
    unaffected (``synthetic_content`` defaults to ``None``).
    """
    from cyrenza.vault.reader import read_file_content
    skip_file_ids = skip_file_ids or set()
    synthetic_content = synthetic_content or {}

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
                # rationale: per-document extraction best-effort; failures logged + recorded in the result row
                except Exception as e:
                    logger.warning(f"{role.value}_doc_failed", file_id=fid, error=str(e))
        return "".join(parts)

    reference_content = await _load_role_content(DocumentRole.REFERENCE, _REFERENCE_CHARS)
    context_content = await _load_role_content(DocumentRole.CONTEXT, _CONTEXT_CHARS)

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
                    amendment = (
                        f"\n--- Amendment: {row.filename} ---"
                        f"\n{text[:_LINKING_CHARS]}\n"
                    )
                    for target_fid in cat.linked_to:
                        linking_content.setdefault(target_fid, "")
                        linking_content[target_fid] += amendment
            # rationale: per-document extraction best-effort; failures logged + recorded in the result row
            except Exception as e:
                logger.warning("linking_doc_failed", file_id=fid, error=str(e))

    # Tier A3 #12 — pre-extraction dedup. For each dedup group, pick
    # one "leader" file_id; the remaining members ("followers") get
    # the leader's extracted_data copied wholesale without a second
    # LLM call. Leaders and followers both land in ``final_results``
    # so downstream XLSX + cross-intel see every target.
    dedup_groups = dict(plan.dedup_groups or {})
    dedup_leaders: set[str] = set()
    dedup_followers_by_leader: dict[str, list[str]] = {}
    dedup_leader_for_follower: dict[str, str] = {}
    for _hash, members in dedup_groups.items():
        if not members:
            continue
        leader = members[0]
        followers = members[1:]
        dedup_leaders.add(leader)
        dedup_followers_by_leader[leader] = followers
        for f in followers:
            dedup_leader_for_follower[f] = leader

    # Build task list — only target categories, skip resumed docs,
    # skip dedup followers (their result is copied from the leader).
    tasks: list[tuple[str, str, dict[str, str]]] = []
    followers_by_category: dict[str, list[tuple[str, str]]] = {}
    for category in plan.categories:
        if category.role != DocumentRole.TARGET:
            continue
        for file_id in category.file_ids:
            if file_id in skip_file_ids:
                continue
            if file_id in dedup_leader_for_follower:
                # Follower — wait for the leader, then copy.
                leader = dedup_leader_for_follower[file_id]
                followers_by_category.setdefault(leader, []).append(
                    (file_id, category.category_id),
                )
                continue
            tasks.append((file_id, category.category_id, category.extraction_schema))

    if dedup_leaders:
        logger.info(
            "batch_dedup_applied",
            leaders=len(dedup_leaders),
            followers_saved=len(dedup_leader_for_follower),
        )

    total = len(tasks)
    # Soft per-batch backpressure cap: protects the event loop from
    # scheduling 10K coroutines for a corpus-scale run. Real rate limiting
    # lives in the process-wide (provider, tier) CapacityLimiter acquired
    # inside the per-doc body once the tier is known.
    batch_backpressure = asyncio.Semaphore(100)

    async def _extract_one(
        file_id: str, category_id: str, schema: dict[str, str],
        tier_override: str | None = None,
        content_override: str | None = None,
    ) -> DocumentResult:
        start = time.monotonic()

        async with batch_backpressure:
            row = file_rows.get(file_id)
            if not row:
                return DocumentResult(
                    file_id=file_id, filename=file_id, category_id=category_id,
                    error="File not found in batch",
                )

            try:
                # Tier E2 — synthetic-doc mode. Pyramid second-pass
                # passes cluster-summary text directly; skip the vault
                # read entirely for those file_ids.
                # Tier F2 — content_override lets the retry path pass
                # higher-fidelity OCR text directly without re-reading
                # the vault inside this coroutine.
                synthetic_body = synthetic_content.get(file_id)
                if content_override is not None:
                    content = content_override
                elif synthetic_body is not None:
                    content = synthetic_body
                else:
                    content = await read_file_content(
                        storage_path=row.storage_path, document_type=row.document_type,
                    )
                # Empty content is the only failure surface — read_file_content
                # raises VaultReadError on extraction failure, so we don't need
                # a bracket-prefix sniff here.
                if not content:
                    return DocumentResult(
                        file_id=file_id, filename=row.filename, category_id=category_id,
                        error="Could not extract text from document",
                        processing_time_ms=(time.monotonic() - start) * 1000,
                    )

                # Flag truncation so the caller can surface it to the user
                # (the LLM never sees past _EXTRACT_CONTENT_CHARS).
                content_truncated = len(content) > _EXTRACT_CONTENT_CHARS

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
                    system_prompt: str | list[dict[str, Any]] = agent_prompt
                    user_content = build_analysis_extraction_prompt(
                        content=content,
                        schema=schema,
                        category_name=cat_name,
                        reference_content=reference_content,
                        context_content=context_content,
                        # Tier D1 #14 — prior-batch patterns retrieved
                        # during planning. Empty string when firm RAG
                        # is disabled or nothing matched.
                        prior_patterns=(plan.prior_patterns or ""),
                    )
                else:
                    system_prompt = EXTRACTION_SYSTEM_PROMPT
                    ref_section = ""
                    if reference_content:
                        ref_section = (
                            f"Reference criteria (screen against this):\n"
                            f"{reference_content}\n\n"
                        )
                    user_content = ref_section + build_extraction_user_prompt(
                        content, schema, cat_name,
                    )

                # Select model tier
                from cyrenza.llm.capacity import get_capacity_limiter
                from cyrenza.llm.providers import BlockDelta, get_provider
                from cyrenza.llm.registry import (
                    live_equivalent_model,
                    resolve_model,
                )

                tier = tier_override or _model_tier_for_size(
                    row.size_bytes or 0, has_agent_prompt=bool(agent_prompt),
                )
                # Redirect the billing-dead model id to the live equivalent so
                # the direct provider.stream() call never hits a dead provider
                # (the all-Bedrock config maps the OpenAI tier model to Claude
                # on Bedrock). stream_with_fallback does this for the main loop.
                model = live_equivalent_model(resolve_model(tier))
                provider = get_provider(model.provider)

                # Tier F1 — Anthropic prompt-prefix caching. When the
                # provider supports it AND the system_prompt is the
                # same agent prompt that every doc in this batch sees
                # (i.e. agent_prompt is set and non-empty), rewrap the
                # system_prompt as a cacheable block list. Below the
                # ~1024-token floor the helper falls back to a plain
                # string, so the call stays valid on short prompts.
                if (
                    getattr(model, "supports_prompt_cache", False)
                    and agent_prompt
                ):
                    from cyrenza.llm.cache_control import (
                        build_cacheable_system_prompt,
                    )
                    system_prompt = build_cacheable_system_prompt(
                        cached_prefix=agent_prompt,
                    )

                content_len = len(content)
                max_tokens_ceiling = 16384 if agent_prompt else 8192
                max_tokens = max(2048, min(content_len // 4, max_tokens_ceiling))

                response_text = ""
                # Process-wide (provider, tier) limiter enforces the real
                # rpm budget. The per-doc 120s timeout wraps only the
                # provider stream — not the limiter wait — so a queued
                # doc doesn't timeout from merely waiting for capacity.
                limiter = get_capacity_limiter(model.provider, tier)
                async with limiter:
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

                raw = strip_json_fences(response_text)
                parsed = json.loads(raw)
                elapsed = (time.monotonic() - start) * 1000

                # Extract structured sub-fields
                confidence = parsed.pop("confidence", {})
                risk_assessment = parsed.pop("risk_assessment", None)

                # Tier A3 #13 — schema coercion. Normalise date /
                # currency / number / boolean values so downstream
                # (XLSX + cross-intel stats) sees one canonical shape.
                # Failed coercions keep the raw value and land in
                # ``_coercion_failures`` for reviewer visibility.
                from cyrenza.tools.batch.coercion import (
                    coerce_extracted_fields,
                )
                # Coerce both the flat "extracted_fields" nested dict
                # (analysis prompt shape) and the parsed root (generic
                # extraction shape), so either branch gets cleaned.
                coercion_failures: list[str] = []
                if isinstance(parsed.get("extracted_fields"), dict):
                    cleaned, fails = coerce_extracted_fields(
                        parsed["extracted_fields"], schema,
                    )
                    parsed["extracted_fields"] = cleaned
                    coercion_failures.extend(fails)
                else:
                    # Root-level extraction — coerce every schema key.
                    root_keys = set(schema.keys()) & set(parsed.keys())
                    if root_keys:
                        root_extract = {k: parsed[k] for k in root_keys}
                        cleaned, fails = coerce_extracted_fields(
                            root_extract, schema,
                        )
                        parsed.update(cleaned)
                        coercion_failures.extend(fails)
                if coercion_failures:
                    parsed["_coercion_failures"] = coercion_failures

                # Tier A3 #11 — trust-weighted completeness.
                # ``completeness_score`` is ``populated_ratio × mean(confidence)``,
                # so a doc with 100% populated at 0.3 confidence (0.30) ranks
                # BELOW 80% populated at 0.95 confidence (0.76). A single
                # number the reviewer can trust, not a raw fill-rate.
                #
                # Still None when schema is empty (non-target / free-form)
                # — preserves the A3 #7 "not applicable" signal.
                schema_fields = set(schema.keys())
                extracted_fields = parsed.get("extracted_fields", parsed)
                completeness: float | None
                if not schema_fields:
                    completeness = None
                elif isinstance(extracted_fields, dict):
                    populated = sum(
                        1 for k in schema_fields
                        if extracted_fields.get(k) is not None
                    )
                    populated_ratio = populated / len(schema_fields)
                    # Weight by average confidence across the scored fields.
                    # Missing confidence → default 1.0 (the model didn't report
                    # it, treat as "unweighted" rather than penalising).
                    conf_vals = [
                        float(v) for v in (confidence or {}).values()
                        if isinstance(v, (int, float)) and not isinstance(v, bool)
                    ]
                    mean_conf = (
                        sum(conf_vals) / len(conf_vals) if conf_vals else 1.0
                    )
                    completeness = populated_ratio * mean_conf
                else:
                    completeness = 0.0

                return DocumentResult(
                    file_id=file_id,
                    filename=row.filename,
                    category_id=category_id,
                    extracted_data=parsed,
                    confidence=confidence,
                    risk_assessment=risk_assessment,
                    completeness_score=(
                        round(completeness, 2) if completeness is not None else None
                    ),
                    content_truncated=content_truncated,
                    processing_time_ms=elapsed,
                )

            except TimeoutError:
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
            # rationale: per-document extraction best-effort; failures logged + recorded in the result row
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

    # Retry failed + low-confidence extractions with escalated tier.
    # Bounded retry budget: min(candidate count, 30% of total,
    # _RETRY_BUDGET_MAX). Hard-failed rows go first (no data at all);
    # low-confidence rows fill the remaining budget (Tier D1 #15).
    from cyrenza.llm.registry import escalate_tier
    failed_indices = [
        i for i, r in enumerate(final_results) if r.extracted_data is None and r.error
    ]

    def _mean_confidence(conf: dict[str, float] | None) -> float | None:
        if not conf:
            return None
        vals = [
            float(v) for v in conf.values()
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        ]
        return sum(vals) / len(vals) if vals else None

    low_confidence_indices: list[int] = []
    for i, r in enumerate(final_results):
        if i in failed_indices:
            continue
        if r.extracted_data is None:
            continue
        mean_conf = _mean_confidence(r.confidence)
        if mean_conf is not None and mean_conf < _LOW_CONFIDENCE_RETRY_FLOOR:
            low_confidence_indices.append(i)

    candidate_indices = failed_indices + low_confidence_indices

    if candidate_indices:
        budget = min(
            len(candidate_indices),
            max(1, int(len(final_results) * _RETRY_BUDGET_FRACTION)),
            _RETRY_BUDGET_MAX,
        )
        # Hard-failed rows first (they have no data at all), then
        # low-confidence. Within each group, largest size_bytes wins
        # because big docs carry proportionally more load-bearing
        # content.
        def _prio_key(i: int) -> tuple[int, float]:
            size = -(getattr(file_rows.get(tasks[i][0]), "size_bytes", 0) or 0)
            # Failed rows sort before low-confidence (0 < 1).
            group = 0 if i in failed_indices else 1
            return (group, size)

        prioritised = sorted(candidate_indices, key=_prio_key)[:budget]
        retried_low_conf = sum(
            1 for i in prioritised if i in low_confidence_indices
        )
        logger.info(
            "retrying_extraction",
            count=len(prioritised),
            failed_total=len(failed_indices),
            low_confidence_total=len(low_confidence_indices),
            total=len(final_results), budget=budget,
        )
        if retried_low_conf:
            try:
                from cyrenza.observability.metrics import (
                    record_batch_low_confidence_retry,
                )
                record_batch_low_confidence_retry(count=retried_low_conf)
            # rationale: metric best-effort
            except Exception:
                pass
        for idx in prioritised:
            task = tasks[idx]
            original_tier = _model_tier_for_size(
                getattr(file_rows.get(task[0]), "size_bytes", 0) or 0,
                has_agent_prompt=bool(agent_prompt),
            )
            escalated = escalate_tier(original_tier)

            # Tier F2 — for low-confidence rows, re-read the source
            # with hi-fi OCR BEFORE escalating the LLM. If the first
            # pass had shaky confidence on scanned-PDF content, a
            # smarter LLM on the same noisy text won't improve
            # results — we need cleaner input.
            hi_fi_content: str | None = None
            if idx in low_confidence_indices:
                row_for_retry = file_rows.get(task[0])
                if (
                    row_for_retry is not None
                    and getattr(row_for_retry, "storage_path", None)
                    and getattr(row_for_retry, "document_type", None)
                    and task[0] not in synthetic_content
                ):
                    try:
                        orig_content = (
                            final_results[idx].extracted_data
                            and str(final_results[idx].extracted_data)
                        ) or ""
                        hi_fi_content = await read_file_content(
                            storage_path=row_for_retry.storage_path,
                            document_type=row_for_retry.document_type,
                            strategy="hi_fi",
                        )
                        logger.info(
                            "hi_fi_ocr_retry",
                            file_id=task[0],
                            orig_chars=len(orig_content),
                            new_chars=len(hi_fi_content or ""),
                        )
                        try:
                            from cyrenza.observability.metrics import (
                                record_batch_hi_fi_ocr_retry,
                            )
                            # agent_industry isn't in scope here — the
                            # label defaults to "unknown" per helper
                            # contract.
                            record_batch_hi_fi_ocr_retry()
                        # rationale: metric best-effort
                        except Exception:
                            pass
                    # rationale: hi-fi retry is best-effort — a reader
                    # failure falls back to re-running the original
                    # content through the escalated LLM tier (same as
                    # the pre-F2 retry path).
                    # rationale: per-document extraction best-effort; surface error in DocumentResult, never crash the batch
                    except Exception as exc:
                        logger.debug(
                            "hi_fi_ocr_retry_failed",
                            file_id=task[0], error=str(exc)[:200],
                        )
                        hi_fi_content = None

            try:
                retry_result = await _extract_one(
                    task[0], task[1], task[2], tier_override=escalated,
                    content_override=hi_fi_content,
                )
                if retry_result.extracted_data is None:
                    continue
                # For low-confidence retries, only replace when the
                # retry's mean confidence actually beats the original
                # — otherwise we'd churn LLM spend for no gain.
                if idx in low_confidence_indices:
                    original_conf = _mean_confidence(
                        final_results[idx].confidence,
                    ) or 0.0
                    retry_conf = _mean_confidence(retry_result.confidence) or 0.0
                    if retry_conf <= original_conf:
                        continue
                final_results[idx] = retry_result
                logger.info(
                    "retry_succeeded", filename=retry_result.filename,
                    tier=escalated,
                    was_low_confidence=idx in low_confidence_indices,
                )
            # rationale: per-document extraction best-effort; failures logged + recorded in the result row
            except Exception:
                pass

    # Tier A3 #12 — copy leader results to their dedup followers.
    # A leader whose extraction failed propagates its error to
    # followers unchanged (same doc content = same failure mode).
    if followers_by_category:
        by_leader = {r.file_id: r for r in final_results}
        for leader_id, follower_meta in followers_by_category.items():
            leader_result = by_leader.get(leader_id)
            if leader_result is None:
                continue
            for follower_id, follower_cat in follower_meta:
                follower_row = file_rows.get(follower_id)
                follower_filename = (
                    getattr(follower_row, "filename", follower_id)
                    if follower_row else follower_id
                )
                final_results.append(DocumentResult(
                    file_id=follower_id,
                    filename=follower_filename,
                    category_id=follower_cat,
                    extracted_data=leader_result.extracted_data,
                    confidence=dict(leader_result.confidence or {}),
                    risk_assessment=leader_result.risk_assessment,
                    completeness_score=leader_result.completeness_score,
                    content_truncated=leader_result.content_truncated,
                    error=leader_result.error,
                    processing_time_ms=0.0,
                ))

    successful = sum(1 for r in final_results if r.extracted_data is not None)
    failed = len(final_results) - successful
    logger.info("extraction_complete", successful=successful, failed=failed, total=total)

    return final_results
