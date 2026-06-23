"""Edit → prompt-override refinement pipeline (Tranche 8 Loop B).

Turns the clusters produced by :mod:`cyrenza.learning.edit_clustering`
into TenantPromptOverrideRow candidates that admins can approve.

Flow:

  1. Run the nightly clustering job per tenant.
  2. For each cluster with ≥ ``settings.learning_edit_cluster_min``
     supporting edits, apply TF-IDF cosine similarity on the edited
     message samples. Sub-clusters with similarity ≥ 0.75 become
     refinement candidates (the plan's "This firm prefers X over Y"
     pattern).
  3. Run a Haiku-tier LLM to propose an ``override_text`` directive
     for each sub-cluster.
  4. Validate the directive against the Loop B validators.
  5. Write passing candidates as ``status='candidate'`` into
     ``tenant_prompt_overrides``.
  6. (2026-06-12) Auto-promote candidates whose confidence clears
     ``settings.learning_auto_promote_min_confidence`` to ``live``
     with ``approved_by='auto:refinement'`` — this is what makes the
     learning loop close UNATTENDED. Pre-fix, candidates were written
     nightly, the loader read only ``live``, and the sole promotion
     path was a human polling the admin queue: "agents learn your
     firm" structurally could not happen on its own. Weak signals
     still queue for human approval; the admin archive endpoint is
     the rollback.

The pipeline is idempotent per (workflow_id, cluster_hash) — if the
same cluster re-appears the next night, we update the existing
candidate row rather than create a duplicate.
"""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from dataclasses import dataclass

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.learning.edit_clustering import run_edit_clustering
from cyrenza.learning.validators import (  # noqa: F401 — re-exported for callers/tests
    confidence_from_count,
    validate_override_candidate,
)
from cyrenza.models import (
    TenantPromptOverrideRow,
    WorkflowRevisionRow,
    WorkflowRow,
)

logger = structlog.get_logger(__name__)


# Threshold for sub-clustering inside an EditCluster. Two edited
# messages above this cosine are considered "the same pattern" for
# refinement purposes.
SIMILARITY_THRESHOLD = 0.75


@dataclass
class RefinementCandidate:
    """Produced by the refiner — not yet persisted."""
    cluster_id: str
    tenant_id: str
    workflow_id: str
    agent_id_pattern: str | None
    pattern: str
    override_text: str
    confidence: float
    supporting_edit_count: int


# ---------------------------------------------------------------------------
# TF-IDF cosine (no external deps)
# ---------------------------------------------------------------------------

_WORD_RE = re.compile(r"\b\w{3,}\b")


def _tokenize(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(text or "")]


def _tf(doc: list[str]) -> dict[str, int]:
    tf: dict[str, int] = {}
    for w in doc:
        tf[w] = tf.get(w, 0) + 1
    return tf


def _idf(corpus: list[list[str]]) -> dict[str, float]:
    df: dict[str, int] = {}
    for doc in corpus:
        for w in set(doc):
            df[w] = df.get(w, 0) + 1
    n = max(1, len(corpus))
    return {w: math.log(n / (1 + df_w)) + 1.0 for w, df_w in df.items()}


def _tfidf_vec(doc: list[str], idf: dict[str, float]) -> dict[str, float]:
    tf = _tf(doc)
    return {w: count * idf.get(w, 0.0) for w, count in tf.items()}


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    if not common:
        return 0.0
    num = sum(a[w] * b[w] for w in common)
    den_a = math.sqrt(sum(v * v for v in a.values()))
    den_b = math.sqrt(sum(v * v for v in b.values()))
    if den_a == 0 or den_b == 0:
        return 0.0
    return num / (den_a * den_b)


def _sub_cluster_by_similarity(
    samples: list[str],
    threshold: float = SIMILARITY_THRESHOLD,
) -> list[list[int]]:
    """Greedy agglomerative sub-clustering. Two samples above
    ``threshold`` cosine land in the same sub-cluster.

    Returns a list of index-groups over ``samples``.
    """
    if not samples:
        return []
    docs = [_tokenize(s) for s in samples]
    idf = _idf(docs)
    vecs = [_tfidf_vec(d, idf) for d in docs]

    clusters: list[list[int]] = []
    assigned = [False] * len(samples)
    for i in range(len(samples)):
        if assigned[i]:
            continue
        group = [i]
        assigned[i] = True
        for j in range(i + 1, len(samples)):
            if assigned[j]:
                continue
            if _cosine(vecs[i], vecs[j]) >= threshold:
                group.append(j)
                assigned[j] = True
        clusters.append(group)
    return clusters


# ---------------------------------------------------------------------------
# LLM refiner — Haiku tier
# ---------------------------------------------------------------------------
#
# PR8 — the LLM call + cluster→candidate adaptation moved to
# cyrenza/learning/prompt_refiner.py. We re-export the names that
# tests historically reached at this module path so the move is a
# pure refactor; new code should import from prompt_refiner directly.
from cyrenza.learning.prompt_refiner import (  # noqa: E402, F401
    REFINER_SYSTEM_PROMPT as _REFINER_SYSTEM,
)
from cyrenza.learning.prompt_refiner import (
    cluster_to_candidate as _cluster_to_candidate,
)
from cyrenza.learning.prompt_refiner import (  # noqa: E402, F401
    llm_refine_cluster as _llm_refine,
)

# ---------------------------------------------------------------------------
# Refinement driver
# ---------------------------------------------------------------------------


def _cluster_hash(workflow_id: str, edit_type: str, subindexes: list[int]) -> str:
    """Stable hash so re-running the pipeline on the same cluster is idempotent."""
    h = hashlib.sha256(
        f"{workflow_id}:{edit_type}:{':'.join(str(i) for i in sorted(subindexes))}".encode()
    ).hexdigest()[:24]
    return f"cluster:{h}"


async def _load_workflow_agent_pattern(
    tenant_id: str, workflow_id: str, db: AsyncSession,
) -> str | None:
    """Resolve the agent_id_pattern for a workflow.

    ``agent_id`` lives in the workflow's current revision spec — NOT on
    ``WorkflowRow`` itself (the row has no such column). Phase A
    (2026-05-15) fixed a silent bug where a prior ``getattr(row,
    "agent_id", None)`` always returned ``None``, causing every learned
    prompt-override to land as a tenant-wide override instead of an
    agent-scoped one.

    Returns ``spec["agent_id"]`` of the current revision, or None when
    the workflow has no current revision or the field is unset (the
    override becomes tenant-wide in that case).
    """
    workflow_stmt = select(WorkflowRow).where(
        WorkflowRow.tenant_id == tenant_id, WorkflowRow.id == workflow_id,
    )
    workflow = (await db.execute(workflow_stmt)).scalar_one_or_none()
    if workflow is None or not workflow.current_revision_id:
        return None

    revision_stmt = select(WorkflowRevisionRow).where(
        WorkflowRevisionRow.id == workflow.current_revision_id,
        WorkflowRevisionRow.workflow_id == workflow.id,
    )
    revision = (await db.execute(revision_stmt)).scalar_one_or_none()
    if revision is None or not isinstance(revision.spec, dict):
        return None
    agent_id = revision.spec.get("agent_id")
    return agent_id if isinstance(agent_id, str) and agent_id.strip() else None


async def refine_tenant_edits(
    tenant_id: str, db: AsyncSession,
    *, window_days: int = 7, min_cluster: int | None = None,
    dry_run: bool = False,
) -> list[RefinementCandidate]:
    """Run the full Loop B pipeline for one tenant.

    Returns the list of candidates. When ``dry_run`` is True, the
    candidates are NOT persisted — used by tests and by the admin
    "preview" endpoint.
    """
    clusters = await run_edit_clustering(
        tenant_id=tenant_id, db=db,
        window_days=window_days, min_cluster=min_cluster,
    )
    if not clusters:
        return []

    candidates: list[RefinementCandidate] = []
    for cluster in clusters:
        for sub_indexes in _sub_cluster_by_similarity(
            cluster.sample_edited_messages,
        ):
            candidate = await _cluster_to_candidate(
                cluster=cluster,
                sub_indexes=sub_indexes,
                tenant_id=tenant_id,
                db=db,
            )
            if candidate is not None:
                candidates.append(candidate)

    if not dry_run and candidates:
        await _persist_candidates(candidates, db)
        await auto_promote_strong_candidates(tenant_id, db)

    return candidates


async def auto_promote_strong_candidates(
    tenant_id: str, db: AsyncSession,
) -> int:
    """Flip ``candidate`` rows whose confidence clears the configured
    floor to ``live`` (``approved_by='auto:refinement'``). Runs at the
    end of every non-dry refinement pass so a cluster that crossed the
    floor — freshly created OR refreshed upward by new edits — goes
    live the same night. Admin-decided rows (rejected/archived/live)
    are never touched. Returns the number promoted.
    """
    from datetime import UTC, datetime

    from cyrenza.config import get_settings

    s = get_settings()
    if not getattr(s, "learning_auto_promote", True):
        return 0
    floor = float(
        getattr(s, "learning_auto_promote_min_confidence", 0.8)
    )

    stmt = select(TenantPromptOverrideRow).where(
        TenantPromptOverrideRow.tenant_id == tenant_id,
        TenantPromptOverrideRow.status == "candidate",
        TenantPromptOverrideRow.confidence >= floor,
    )
    rows = (await db.execute(stmt)).scalars().all()
    if not rows:
        return 0

    now = datetime.now(UTC)
    for row in rows:
        row.status = "live"
        row.approved_by = "auto:refinement"
        row.approved_at = now
        logger.info(
            "learning_override_auto_promoted",
            tenant_id=tenant_id,
            override_id=row.id,
            confidence=row.confidence,
            supporting_edit_count=row.supporting_edit_count,
            agent_id_pattern=row.agent_id_pattern,
        )
    await db.commit()
    return len(rows)


async def _persist_candidates(
    candidates: list[RefinementCandidate], db: AsyncSession,
) -> None:
    """Upsert candidates by ``source_cluster_id``. When a cluster
    re-appears with a new supporting count, we refresh confidence +
    edit count but preserve status (don't un-live an approved override
    or re-open a rejected one)."""
    for c in candidates:
        stmt = select(TenantPromptOverrideRow).where(
            TenantPromptOverrideRow.tenant_id == c.tenant_id,
            TenantPromptOverrideRow.source_cluster_id == c.cluster_id,
        )
        existing = (await db.execute(stmt)).scalar_one_or_none()
        if existing is None:
            row = TenantPromptOverrideRow(
                id=str(uuid.uuid4()),
                tenant_id=c.tenant_id,
                agent_id_pattern=c.agent_id_pattern,
                pattern=c.pattern,
                override_text=c.override_text,
                confidence=c.confidence,
                status="candidate",
                supporting_edit_count=c.supporting_edit_count,
                source_cluster_id=c.cluster_id,
            )
            db.add(row)
        else:
            # Refresh confidence + supporting count. Don't change status;
            # if admin already approved/rejected, respect that.
            await db.execute(
                update(TenantPromptOverrideRow)
                .where(TenantPromptOverrideRow.id == existing.id)
                .values(
                    pattern=c.pattern,
                    override_text=(
                        c.override_text
                        if existing.status == "candidate"
                        else existing.override_text
                    ),
                    confidence=c.confidence,
                    supporting_edit_count=c.supporting_edit_count,
                )
            )
    await db.commit()

    # Metric — ticks once per candidate written.
    try:
        from cyrenza.observability.metrics import (
            record_edit_cluster_created,
        )
        for c in candidates:
            record_edit_cluster_created(tenant_id=c.tenant_id)
    # rationale: refinement pipeline best-effort; per-tenant failure must not halt the sweep
    except Exception:
        pass
