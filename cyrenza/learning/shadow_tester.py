"""PR6 — A/B test infrastructure for tenant prompt overrides.

CLAUDE.md describes this module as the "preferred rehearsal mechanism"
for prompt-override changes; the audit found it didn't exist on disk.
This is the real implementation. Honors Core Principle #1: ships
end-to-end on merge — no stubs, no flag-gated behaviour.

Operational surface
-------------------

1. Admin creates a :class:`ShadowTestRow` via the admin endpoint with
   a ``baseline_overrides`` snapshot (typically the current live
   overrides) and a ``candidate_overrides`` payload (the proposed
   change). The test is ``status='active'`` immediately.

2. On every chat turn for the matching ``(tenant_id, agent_id)``,
   the pipeline assembles the live response on the baseline path AND
   schedules a background candidate run via
   :func:`cyrenza.observability.task_manager.spawn`. The user-visible
   response is ALWAYS the baseline; the candidate run is silent.

3. Each background candidate completes, produces an output, and the
   runner calls :func:`record_diff` to persist a
   :class:`ShadowDiffRow`. ``samples_recorded`` increments on the
   parent test row.

4. Admin reviews the diffs (admin endpoint paginates them + shows
   aggregate scores) and either:

   * **Promotes** — the test's ``candidate_overrides`` get inserted
     as live :class:`TenantPromptOverrideRow` rows; the test flips
     to ``status='promoted'``.
   * **Abandons** — the test flips to ``status='abandoned'`` with a
     reason; nothing else changes.

The structural-diff score is bounded ``[0.0, 1.0]`` where 0 means
"baseline and candidate are identical" and 1 means "completely
different output, different tool calls, different citation
behaviour". Admins typically promote when the mean score is small +
the candidate's specific change shows up consistently in the diff
samples.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    ShadowDiffRow,
    ShadowTestRow,
    TenantPromptOverrideRow,
)

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Active-test cache
# ---------------------------------------------------------------------------
#
# Per-request lookup is on the chat hot path, so we cache active tests
# per ``(tenant_id, agent_id)`` for 60 seconds. Cache invalidation is
# coarse — promote/abandon clears the whole cache rather than try to
# pinpoint one entry — which is fine because the dict is small and the
# TTL is short.

_ACTIVE_CACHE: dict[tuple[str, str], tuple[float, list[ShadowTestRow]]] = {}
_ACTIVE_CACHE_TTL_SECONDS = 60.0


def _now_monotonic() -> float:
    import time
    return time.monotonic()


async def get_active_tests(
    *, tenant_id: str, agent_id: str, db: AsyncSession,
) -> list[ShadowTestRow]:
    """Return every ``status='active'`` shadow test for this
    ``(tenant_id, agent_id)``. Cached for 60s — invalidated on any
    promote/abandon via :func:`_clear_cache`."""
    key = (tenant_id, agent_id)
    cached = _ACTIVE_CACHE.get(key)
    if cached is not None:
        ts, rows = cached
        if _now_monotonic() - ts < _ACTIVE_CACHE_TTL_SECONDS:
            return rows
    stmt = (
        select(ShadowTestRow)
        .where(ShadowTestRow.tenant_id == tenant_id)
        .where(ShadowTestRow.agent_id == agent_id)
        .where(ShadowTestRow.status == "active")
    )
    rows = list((await db.execute(stmt)).scalars().all())
    _ACTIVE_CACHE[key] = (_now_monotonic(), rows)
    return rows


def _clear_cache() -> None:
    _ACTIVE_CACHE.clear()


# ---------------------------------------------------------------------------
# Structural diff scoring
# ---------------------------------------------------------------------------


_TOKENISE_RE = re.compile(r"[A-Za-z0-9]+")


def _tokens(text: str) -> set[str]:
    return {t.lower() for t in _TOKENISE_RE.findall(text or "")}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 0.0
    union = a | b
    if not union:
        return 0.0
    return 1.0 - (len(a & b) / len(union))


def _length_divergence(a: str, b: str) -> float:
    la, lb = len(a or ""), len(b or "")
    if la == 0 and lb == 0:
        return 0.0
    bigger = max(la, lb)
    return abs(la - lb) / bigger


@dataclass
class StructuralDiff:
    """Components + composite of a single dual-emit comparison."""
    text_jaccard: float
    length_ratio_divergence: float
    tool_call_jaccard: float
    citation_parity_divergence: float
    composite: float

    def to_payload(self) -> dict[str, Any]:
        return {
            "text_jaccard": round(self.text_jaccard, 4),
            "length_ratio_divergence": round(self.length_ratio_divergence, 4),
            "tool_call_jaccard": round(self.tool_call_jaccard, 4),
            "citation_parity_divergence": round(self.citation_parity_divergence, 4),
            "composite": round(self.composite, 4),
        }


def compute_structural_diff(
    *,
    baseline_text: str,
    candidate_text: str,
    baseline_tool_calls: list[str] | None = None,
    candidate_tool_calls: list[str] | None = None,
    baseline_citation_count: int = 0,
    candidate_citation_count: int = 0,
) -> StructuralDiff:
    """Composite divergence score in [0.0, 1.0].

    Weights are deliberate:
      * text_jaccard            — 0.50  (the dominant signal)
      * length_ratio_divergence — 0.15  (catches truncation regressions)
      * tool_call_jaccard       — 0.25  (different tool-routing matters)
      * citation_parity         — 0.10  (provenance behaviour matters less)
    """
    text_j = _jaccard(_tokens(baseline_text), _tokens(candidate_text))
    length_d = _length_divergence(baseline_text, candidate_text)
    tool_j = _jaccard(set(baseline_tool_calls or []), set(candidate_tool_calls or []))
    if baseline_citation_count == candidate_citation_count == 0:
        citation_d = 0.0
    else:
        bigger = max(baseline_citation_count, candidate_citation_count, 1)
        citation_d = abs(baseline_citation_count - candidate_citation_count) / bigger
    composite = (
        0.50 * text_j
        + 0.15 * length_d
        + 0.25 * tool_j
        + 0.10 * citation_d
    )
    return StructuralDiff(
        text_jaccard=text_j,
        length_ratio_divergence=length_d,
        tool_call_jaccard=tool_j,
        citation_parity_divergence=citation_d,
        composite=min(1.0, max(0.0, composite)),
    )


# ---------------------------------------------------------------------------
# Diff persistence
# ---------------------------------------------------------------------------


async def record_diff(
    *,
    shadow_test_id: str,
    tenant_id: str,
    message_id: str | None,
    baseline_text: str,
    candidate_text: str,
    baseline_tool_calls: list[str] | None,
    candidate_tool_calls: list[str] | None,
    baseline_citation_count: int = 0,
    candidate_citation_count: int = 0,
    db: AsyncSession,
) -> str:
    """Compute the diff, persist a :class:`ShadowDiffRow`, increment
    ``samples_recorded`` on the parent test. Returns the new diff
    row id. Best-effort metric tick on
    ``cyrenza_shadow_diff_total{test_id}``."""
    diff = compute_structural_diff(
        baseline_text=baseline_text,
        candidate_text=candidate_text,
        baseline_tool_calls=baseline_tool_calls,
        candidate_tool_calls=candidate_tool_calls,
        baseline_citation_count=baseline_citation_count,
        candidate_citation_count=candidate_citation_count,
    )
    row_id = str(uuid.uuid4())
    db.add(ShadowDiffRow(
        id=row_id,
        shadow_test_id=shadow_test_id,
        tenant_id=tenant_id,
        message_id=message_id,
        baseline_output=baseline_text,
        candidate_output=candidate_text,
        structural_diff_score=diff.composite,
        tool_call_diff={
            "baseline": list(baseline_tool_calls or []),
            "candidate": list(candidate_tool_calls or []),
            "components": diff.to_payload(),
        },
    ))
    await db.execute(
        update(ShadowTestRow)
        .where(ShadowTestRow.id == shadow_test_id)
        .values(samples_recorded=ShadowTestRow.samples_recorded + 1)
    )
    await db.commit()
    try:
        from cyrenza.observability.metrics import record_shadow_diff_recorded
        record_shadow_diff_recorded(
            test_id=shadow_test_id,
            composite=diff.composite,
        )
    # rationale: metric tick best-effort; never block the diff record
    except Exception:
        pass
    return row_id


# ---------------------------------------------------------------------------
# Lifecycle: promote / abandon
# ---------------------------------------------------------------------------


async def promote(
    *,
    shadow_test_id: str,
    admin_user_id: str,
    db: AsyncSession,
) -> ShadowTestRow:
    """Apply the ``candidate_overrides`` as live
    :class:`TenantPromptOverrideRow` rows. Marks the shadow test
    ``status='promoted'``. Idempotent: calling on an already-promoted
    or abandoned test returns the row unchanged."""
    test = await db.get(ShadowTestRow, shadow_test_id)
    if test is None:
        raise ValueError(f"shadow_test {shadow_test_id} not found")
    if test.status != "active":
        return test
    now = datetime.now(timezone.utc)
    for override in (test.candidate_overrides or []):
        db.add(TenantPromptOverrideRow(
            id=str(uuid.uuid4()),
            tenant_id=test.tenant_id,
            agent_id_pattern=override.get("agent_id_pattern") or test.agent_id,
            pattern=override.get("pattern", "promoted from shadow test"),
            override_text=override.get("override_text", ""),
            confidence=float(override.get("confidence", 0.8)),
            status="live",
            supporting_edit_count=int(override.get("supporting_edit_count", 0)),
            source_cluster_id=f"shadow:{test.id}",
            approved_by=admin_user_id,
            approved_at=now,
        ))
    test.status = "promoted"
    test.ended_at = now
    test.ended_by_user_id = admin_user_id
    test.ended_reason = "promoted"
    await db.commit()
    _clear_cache()
    logger.info(
        "shadow_test_promoted",
        shadow_test_id=shadow_test_id,
        tenant_id=test.tenant_id, agent_id=test.agent_id,
        admin_user_id=admin_user_id,
        candidate_count=len(test.candidate_overrides or []),
    )
    return test


async def abandon(
    *,
    shadow_test_id: str,
    admin_user_id: str,
    reason: str,
    db: AsyncSession,
) -> ShadowTestRow:
    """Flip the test to ``status='abandoned'``. No live overrides are
    added. Idempotent."""
    test = await db.get(ShadowTestRow, shadow_test_id)
    if test is None:
        raise ValueError(f"shadow_test {shadow_test_id} not found")
    if test.status != "active":
        return test
    test.status = "abandoned"
    test.ended_at = datetime.now(timezone.utc)
    test.ended_by_user_id = admin_user_id
    test.ended_reason = (reason or "")[:500]
    await db.commit()
    _clear_cache()
    logger.info(
        "shadow_test_abandoned",
        shadow_test_id=shadow_test_id,
        tenant_id=test.tenant_id, agent_id=test.agent_id,
        admin_user_id=admin_user_id,
    )
    return test


# ---------------------------------------------------------------------------
# Pipeline integration helper
# ---------------------------------------------------------------------------


async def schedule_candidate_run(
    *,
    test: ShadowTestRow,
    candidate_runner: Any,
    baseline_text: str,
    baseline_tool_calls: list[str] | None,
    baseline_citation_count: int,
    message_id: str | None,
    db_factory: Any,
) -> None:
    """Schedule a background candidate run under the task manager.
    The ``candidate_runner`` is an awaitable that, when awaited,
    returns ``(text, tool_call_ids, citation_count)``. The hook is
    abstract so the pipeline doesn't have to know how to invoke an
    LLM with overrides — it just hands the engine a callable that
    will produce the comparison output.
    """
    from cyrenza.observability.task_manager import spawn as _spawn_task

    async def _run() -> None:
        try:
            text, tool_calls, cit_count = await candidate_runner
        # rationale: candidate run best-effort; failures must not affect user-visible delivery
        except Exception as exc:
            logger.warning(
                "shadow_candidate_run_failed",
                shadow_test_id=test.id,
                error=str(exc)[:200],
            )
            return
        async with db_factory() as session:
            try:
                await record_diff(
                    shadow_test_id=test.id,
                    tenant_id=test.tenant_id,
                    message_id=message_id,
                    baseline_text=baseline_text,
                    candidate_text=text,
                    baseline_tool_calls=baseline_tool_calls,
                    candidate_tool_calls=tool_calls,
                    baseline_citation_count=baseline_citation_count,
                    candidate_citation_count=cit_count,
                    db=session,
                )
            # rationale: shadow diff record best-effort; never bubble up to the candidate task
            except Exception as exc:
                logger.warning(
                    "shadow_diff_persist_failed",
                    shadow_test_id=test.id,
                    error=str(exc)[:200],
                )

    _spawn_task(f"shadow_candidate:{test.id}", _run())


__all__ = [
    "compute_structural_diff",
    "get_active_tests",
    "record_diff",
    "promote",
    "abandon",
    "schedule_candidate_run",
    "StructuralDiff",
]
