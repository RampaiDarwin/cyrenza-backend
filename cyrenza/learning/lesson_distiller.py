"""M3.3 — distil mature edit-clusters into recallable firm lessons.

The Tranche 8 Loop B refinement pipeline
(:mod:`cyrenza.learning.refinement`) turns workflow-output edit clusters
into per-agent *prompt-override candidates* an admin approves. M3.3 adds
a second, parallel surface over the SAME signal: when a pattern is
strongly enough supported to be a settled house preference, it graduates
into a firm-wide, industry-scoped ``lesson`` memory that the context
compiler recalls into every turn under ``## FIRM LESSONS`` (the
``agent_learned`` memory layer, M3.1).

Two surfaces, one signal:

  * prompt-override (Loop B) — imperative directive injected into a
    specific agent's system prompt; admin-gated; per-agent-pattern.
  * lesson (M3.3) — descriptive, recallable "the firm prefers X"
    statement; industry-scoped; surfaced as *context*, not prompt text;
    no admin gate (it is recalled, never silently rewrites a prompt).

The distiller reuses :func:`run_edit_clustering` with a higher maturity
threshold (``settings.learning_lesson_cluster_min``, default 8) so a
lesson reflects a settled preference rather than a one-off. It is
idempotent: a near-duplicate lesson for the same (tenant, industry) is
skipped rather than re-written, so a recurring cluster doesn't inflate
the firm-lessons section every night.

The new ``[FIRM-LESSON:...]`` citation marker is deliberately NOT part
of this module — lessons surface as recalled context today; promoting
them to a first-class citation surface is a separate, cross-cutting
change to the marker registry.
"""

from __future__ import annotations

from dataclasses import dataclass

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


# A lesson is descriptive recall, not an imperative prompt directive — the
# framing differs from REFINER_SYSTEM_PROMPT on purpose. A lesson reads as
# something a senior colleague would tell a new hire about how the firm
# likes its work done, so it stays useful when surfaced as plain context.
DISTILLER_SYSTEM_PROMPT = (
    "You distil a sample of user-edited professional outputs into ONE "
    "concise, durable lesson about how this firm prefers its work done — "
    "the kind of standing guidance a senior colleague gives a new hire.\n\n"
    "Rules:\n"
    "- ONE sentence, declarative. Start with \"The firm prefers\", \"The "
    "firm avoids\", or \"The firm expects\". Max 35 words.\n"
    "- Describe the durable preference, not this one edit.\n"
    "- No references to this prompt, any person's name, workflows, or past "
    "conversations.\n"
    "- No URLs, no base64, no code blocks, no markdown.\n"
    "- If the pattern is ambiguous, trivial, or one-off, reply exactly: "
    "NO LESSON.\n\n"
    "Return the lesson sentence directly — no preamble."
)

_NO_LESSON = "NO LESSON"


@dataclass
class DistilledLesson:
    """A lesson ready to persist (or a dry-run preview)."""
    tenant_id: str
    industry: str | None          # None = firm-wide (unscoped)
    content: str
    importance: float
    supporting_edit_count: int
    workflow_id: str
    edit_type: str


def _lesson_importance(count: int) -> float:
    """Map supporting-edit count to a memory importance in [0.6, 0.95].

    Lessons start high (they cleared the maturity threshold) and rise
    gently with support, capped below 1.0 so a hand-curated correction
    can still outrank a distilled lesson if needed.
    """
    return min(0.95, 0.6 + 0.02 * max(0, count))


async def llm_distill_lesson(samples: list[str], *, edit_type: str) -> str:
    """Single non-streaming background call (Haiku tier, provider
    fallback). Returns the lesson sentence or the sentinel ``"NO LESSON"``.

    Best-effort: provider failure returns ``"NO LESSON"`` so the cluster
    is skipped quietly rather than halting the tenant sweep.
    """
    from cyrenza.llm.providers import BlockDelta, stream_with_fallback
    from cyrenza.llm.registry import BACKGROUND_MODEL, get_model

    if not samples:
        return _NO_LESSON

    model = get_model(BACKGROUND_MODEL)
    user = (
        f"Edit type: {edit_type}. Samples of the edited outputs "
        f"(user-produced text that replaced the agent's draft):\n\n"
        + "\n\n---\n\n".join(s[:1500] for s in samples[:5])
    )
    parts: list[str] = []
    try:
        stream, _model, _provider = await stream_with_fallback(
            model=model,
            system_prompt=DISTILLER_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user}],
            tools=None,
            temperature=0.1,
            max_tokens=200,
        )
        async for event in stream:
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                parts.append(event.text)
    # rationale: distillation best-effort; per-tenant failure must not halt the nightly sweep
    except Exception as e:
        logger.warning("lesson_distill_llm_failed", error=str(e)[:200])
        return _NO_LESSON
    return "".join(parts).strip() or _NO_LESSON


async def _resolve_workflow_industry(
    tenant_id: str, workflow_id: str, db: AsyncSession,
) -> str | None:
    """Resolve the industry a workflow's agent belongs to.

    workflow → current-revision ``spec['agent_id']`` (reusing the Loop B
    resolver) → :class:`AgentSpec.industry` via the registry. Returns
    None when the agent can't be resolved (the lesson then lands
    firm-wide / unscoped, which still recalls).
    """
    from cyrenza.learning.refinement import _load_workflow_agent_pattern

    agent_id = await _load_workflow_agent_pattern(tenant_id, workflow_id, db)
    if not agent_id:
        return None
    try:
        from cyrenza.agents.registry import get_registry
        loaded = get_registry().get(agent_id)
        if loaded is not None and loaded.industry:
            return loaded.industry
    # rationale: industry scoping best-effort; fall back to firm-wide lesson
    except Exception:
        return None
    return None


async def _existing_lesson_contents(
    tenant_id: str, industry: str | None, db: AsyncSession,
) -> list[str]:
    """Pull existing lesson contents for (tenant, industry) so the
    distiller can skip near-duplicates. Firm-wide lessons (industry is
    None) are included for every scope so a firm-wide lesson isn't
    re-emitted as an industry-scoped one and vice-versa."""
    from sqlalchemy import or_, select

    from cyrenza.models import MemoryRow

    scope_clause = MemoryRow.entity_type.is_(None)
    if industry:
        scope_clause = or_(
            MemoryRow.entity_type.is_(None),
            MemoryRow.entity_id == industry,
        )
    stmt = select(MemoryRow.content).where(
        MemoryRow.tenant_id == tenant_id,
        MemoryRow.memory_type == "lesson",
        scope_clause,
    )
    return [r[0] for r in (await db.execute(stmt)).all() if r[0]]


async def distill_lessons_for_tenant(
    tenant_id: str,
    db: AsyncSession,
    *,
    window_days: int = 30,
    min_cluster: int | None = None,
    dry_run: bool = False,
) -> list[DistilledLesson]:
    """Run the full M3.3 distillation for one tenant.

    Returns the lessons produced. When ``dry_run`` is True the lessons
    are NOT persisted (used by tests + an admin preview).

    Maturity threshold defaults to ``settings.learning_lesson_cluster_min``
    (8) — higher than the Loop B override threshold so a lesson reflects
    a settled house preference. Idempotent per (tenant, industry):
    near-duplicate lessons are skipped.
    """
    from cyrenza.config import get_settings
    from cyrenza.learning.edit_clustering import run_edit_clustering
    from cyrenza.memory.store import _is_near_duplicate

    settings = get_settings()
    if min_cluster is None:
        min_cluster = int(
            getattr(settings, "learning_lesson_cluster_min", 8) or 8
        )

    clusters = await run_edit_clustering(
        tenant_id=tenant_id, db=db,
        window_days=window_days, min_cluster=min_cluster,
    )
    if not clusters:
        return []

    produced: list[DistilledLesson] = []
    # Track contents we've already accepted this run so two clusters that
    # distil to the same lesson within one sweep don't both land.
    seen_this_run: dict[str | None, list[str]] = {}

    for cluster in clusters:
        if cluster.count < min_cluster:
            continue
        if not cluster.sample_edited_messages:
            continue

        lesson_text = await llm_distill_lesson(
            cluster.sample_edited_messages, edit_type=cluster.edit_type,
        )
        if lesson_text == _NO_LESSON:
            continue

        industry = await _resolve_workflow_industry(
            tenant_id, cluster.workflow_id, db,
        )

        # Idempotency: skip if a near-duplicate already exists (DB) or was
        # accepted earlier in this same run.
        existing = await _existing_lesson_contents(tenant_id, industry, db)
        existing += seen_this_run.get(industry, [])
        if _is_near_duplicate(lesson_text, existing, threshold=0.7):
            logger.debug(
                "lesson_distill_skipped_duplicate",
                tenant_id=tenant_id, industry=industry,
            )
            continue

        lesson = DistilledLesson(
            tenant_id=tenant_id,
            industry=industry,
            content=lesson_text,
            importance=_lesson_importance(cluster.count),
            supporting_edit_count=cluster.count,
            workflow_id=cluster.workflow_id,
            edit_type=cluster.edit_type,
        )
        produced.append(lesson)
        seen_this_run.setdefault(industry, []).append(lesson_text)

    if not dry_run and produced:
        await _persist_lessons(produced, db)

    logger.info(
        "lesson_distill_complete",
        tenant_id=tenant_id,
        clusters=len(clusters),
        lessons=len(produced),
        dry_run=dry_run,
    )
    return produced


async def _persist_lessons(
    lessons: list[DistilledLesson], db: AsyncSession,
) -> None:
    """Write each distilled lesson as a ``memory_type='lesson'`` MemoryRow.

    Industry-scoped lessons carry ``entity_type='industry'`` +
    ``entity_id=<industry>`` so :func:`context._fetch_agent_lessons`
    recalls them only for matching-vertical agents (firm-wide lessons
    stay unscoped and recall everywhere). Scope is ``tenant`` because a
    house preference applies across every workspace.

    Provenance (user_id / workspace_id) is sourced from the lesson's
    workflow row; recall ignores both fields, so they are audit metadata
    only.
    """
    from sqlalchemy import select

    from cyrenza.memory.store import store_memory
    from cyrenza.models import WorkflowRow

    for lesson in lessons:
        # Resolve a provenance user/workspace from the workflow. Recall
        # ignores these; they exist only so the row satisfies the NOT NULL
        # columns and carries an audit trail.
        wf = (
            await db.execute(
                select(WorkflowRow).where(
                    WorkflowRow.tenant_id == lesson.tenant_id,
                    WorkflowRow.id == lesson.workflow_id,
                )
            )
        ).scalar_one_or_none()
        prov_user = wf.created_by if wf else "system"
        prov_workspace = wf.workspace_id if wf else "system"

        entity_type = "industry" if lesson.industry else None
        entity_id = lesson.industry if lesson.industry else None

        await store_memory(
            tenant_id=lesson.tenant_id,
            user_id=prov_user,
            workspace_id=prov_workspace,
            content=lesson.content,
            memory_type="lesson",
            importance=lesson.importance,
            db=db,
            scope="tenant",
            trigger="consolidation",
            auto_generated=True,
            entity_type=entity_type,
            entity_id=entity_id,
        )

    await db.commit()


__all__ = [
    "DISTILLER_SYSTEM_PROMPT",
    "DistilledLesson",
    "distill_lessons_for_tenant",
    "llm_distill_lesson",
]
