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
from typing import Any

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.learning.edit_clustering import EditCluster, run_edit_clustering
from cyrenza.learning.validators import (
    confidence_from_count, validate_override_candidate,
)
from cyrenza.models import (
    TenantPromptOverrideRow,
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


_REFINER_SYSTEM = (
    "You turn a sample of user-edited professional outputs into ONE concise "
    "directive that, when added to an agent's system prompt, would make "
    "future outputs match the edit pattern.\n\n"
    "Rules:\n"
    "- ONE sentence, imperative mood. Max 40 words.\n"
    "- No references to this prompt, the user's name, or past conversations.\n"
    "- No URLs, no base64, no code blocks.\n"
    "- If the pattern is ambiguous or trivial, reply exactly: NO OVERRIDE.\n\n"
    "Return the directive text directly — no markdown, no preamble."
)


async def _llm_refine(samples: list[str], *, edit_type: str) -> str:
    """Single non-streaming Haiku call. Returns raw directive text or
    the string ``"NO OVERRIDE"`` when the samples don't support a
    confident directive."""
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import BACKGROUND_MODEL, get_model

    model = get_model(BACKGROUND_MODEL)
    provider = get_provider(model.provider)
    user = (
        f"Edit type: {edit_type}. Samples of the edited outputs "
        f"(user-produced text that replaced the agent's draft):\n\n"
        + "\n\n---\n\n".join(s[:1500] for s in samples[:5])
    )
    parts: list[str] = []
    try:
        async for event in provider.stream(
            model=model, system_prompt=_REFINER_SYSTEM,
            messages=[{"role": "user", "content": user}],
            tools=None, temperature=0.1, max_tokens=200,
        ):
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                parts.append(event.text)
    except Exception as e:
        logger.warning("refiner_llm_failed", error=str(e)[:200])
        return "NO OVERRIDE"
    return "".join(parts).strip() or "NO OVERRIDE"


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
    """Resolve the agent_id_pattern for a workflow. Looks at the latest
    workflow revision; returns None when we can't pin a specific agent
    (override becomes tenant-wide)."""
    stmt = select(WorkflowRow).where(
        WorkflowRow.tenant_id == tenant_id, WorkflowRow.id == workflow_id,
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return None
    # WorkflowRow.agent_id is the canonical binding; fall back to None
    # for tenant-wide overrides when the workflow is multi-agent.
    return getattr(row, "agent_id", None)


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
            if len(sub_indexes) < 2:
                # One-sample sub-cluster can't support a pattern.
                continue
            sub_samples = [
                cluster.sample_edited_messages[i] for i in sub_indexes
            ]
            override_text = await _llm_refine(
                sub_samples, edit_type=cluster.edit_type,
            )
            if override_text == "NO OVERRIDE":
                continue

            pattern = (
                f"edit_type={cluster.edit_type} supporting={len(sub_indexes)} "
                f"(workflow {cluster.workflow_id})"
            )
            confidence = confidence_from_count(len(sub_indexes))
            verdict = validate_override_candidate(
                pattern=pattern,
                override_text=override_text,
                confidence=confidence,
            )
            if not verdict.ok:
                logger.info(
                    "refinement_candidate_rejected",
                    tenant_id=tenant_id, reason=verdict.reason,
                )
                continue

            agent_pattern = await _load_workflow_agent_pattern(
                tenant_id, cluster.workflow_id, db,
            )
            cluster_hash = _cluster_hash(
                cluster.workflow_id, cluster.edit_type, sub_indexes,
            )
            candidates.append(RefinementCandidate(
                cluster_id=cluster_hash,
                tenant_id=tenant_id,
                workflow_id=cluster.workflow_id,
                agent_id_pattern=agent_pattern,
                pattern=pattern,
                override_text=override_text,
                confidence=confidence,
                supporting_edit_count=len(sub_indexes),
            ))

    if not dry_run and candidates:
        await _persist_candidates(candidates, db)

    return candidates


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
    except Exception:
        pass
