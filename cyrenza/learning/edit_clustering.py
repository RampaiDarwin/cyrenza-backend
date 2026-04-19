"""Cluster WorkflowOutputEditRow rows into actionable patterns.

Pure statistics; no LLM. Given the `diff_summary` JSONB captured at edit
time, classify each edit into one of four buckets:

  * ``additions``     — user added material to the baseline output
  * ``deletions``     — user removed material from the baseline output
  * ``reformatting``  — content replaced wholesale (add + remove, small net)
  * ``minor``         — small tweaks (ignored for learning)

A ``cluster`` is any ``(workflow_id, edit_type)`` pair with at least
``settings.learning_edit_cluster_min`` rows (default 5). The driver pulls
the last N days of edits, assembles clusters, and attaches a sample of
the post-edit `MessageRow.content` so the refiner can see what users
produced in place of the baseline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import MessageRow, WorkflowOutputEditRow

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Edit classification
# ---------------------------------------------------------------------------


def classify_edit(diff: dict[str, Any] | None) -> str:
    """Classify a single WorkflowOutputEditRow.diff_summary dict.

    Returns one of: ``additions``, ``deletions``, ``reformatting``, ``minor``.
    Unknown / malformed diffs return ``minor`` (i.e. ignored).
    """
    if not isinstance(diff, dict):
        return "minor"
    try:
        added = int(diff.get("chars_added") or 0)
        removed = int(diff.get("chars_removed") or 0)
        net = int(diff.get("net_change") or 0)
    except (TypeError, ValueError):
        return "minor"

    # Strong additions: substantial new content appended, net positive.
    if added > 200 and net > 100:
        return "additions"
    # Strong deletions: substantial content removed, net negative.
    if removed > 200 and net < -100:
        return "deletions"
    # Wholesale replacement: both sides heavy, net near zero — users
    # rewriting the body in a different style.
    if added > 100 and removed > 100 and abs(net) < 50:
        return "reformatting"
    return "minor"


# ---------------------------------------------------------------------------
# Cluster dataclass + driver
# ---------------------------------------------------------------------------


@dataclass
class EditCluster:
    workflow_id: str
    edit_type: str
    edit_rows: list[WorkflowOutputEditRow] = field(default_factory=list)
    sample_edited_messages: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.edit_rows)

    def as_dict(self) -> dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "edit_type": self.edit_type,
            "count": self.count,
            "edit_ids": [e.id for e in self.edit_rows],
            "sample_edited_messages": list(self.sample_edited_messages),
        }


async def run_edit_clustering(
    tenant_id: str,
    db: AsyncSession,
    window_days: int = 1,
    min_cluster: int | None = None,
    sample_size: int = 5,
) -> list[EditCluster]:
    """Pull the last ``window_days`` of edits for ``tenant_id``, classify
    each, and return clusters that meet the minimum threshold.

    Parameters
    ----------
    tenant_id: scoping
    db:        session to query
    window_days: lookback for edits. Nightly job uses 1. Manual runs can
                 widen this for back-fill.
    min_cluster: override ``settings.learning_edit_cluster_min`` (default 5)
    sample_size: how many edited message snippets to attach per cluster.
    """
    from cyrenza.config import get_settings

    settings = get_settings()
    if min_cluster is None:
        min_cluster = int(getattr(settings, "learning_edit_cluster_min", 5) or 5)

    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, window_days))

    stmt = (
        select(WorkflowOutputEditRow)
        .where(
            WorkflowOutputEditRow.tenant_id == tenant_id,
            WorkflowOutputEditRow.created_at >= cutoff,
        )
        .order_by(WorkflowOutputEditRow.created_at.desc())
    )
    rows = list((await db.execute(stmt)).scalars().all())
    if not rows:
        return []

    # Bucket by (workflow_id, edit_type).
    buckets: dict[tuple[str, str], list[WorkflowOutputEditRow]] = {}
    for row in rows:
        etype = classify_edit(row.diff_summary)
        if etype == "minor":
            continue
        buckets.setdefault((row.workflow_id, etype), []).append(row)

    clusters: list[EditCluster] = []
    for (workflow_id, edit_type), edits in buckets.items():
        if len(edits) < min_cluster:
            continue

        # Sample post-edit MessageRow.content for the refiner's prompt.
        sample_ids = [e.message_id for e in edits[:sample_size] if e.message_id]
        samples: list[str] = []
        if sample_ids:
            msg_stmt = select(MessageRow).where(MessageRow.id.in_(sample_ids))
            msg_rows = (await db.execute(msg_stmt)).scalars().all()
            for m in msg_rows:
                content = (m.content or "").strip()
                if content:
                    samples.append(content[:2000])

        clusters.append(
            EditCluster(
                workflow_id=workflow_id,
                edit_type=edit_type,
                edit_rows=edits,
                sample_edited_messages=samples,
            )
        )

    clusters.sort(key=lambda c: c.count, reverse=True)

    logger.info(
        "edit_clustering_complete",
        tenant_id=tenant_id,
        edits_scanned=len(rows),
        clusters_formed=len(clusters),
        min_cluster=min_cluster,
    )

    # Master-plan metric — Item 3 finishing work.
    try:
        from cyrenza.observability.metrics import record_learning_edits_clustered
        for cluster in clusters:
            record_learning_edits_clustered(
                tenant_id=tenant_id,
                edit_type=cluster.edit_type,
                count=cluster.count,
            )
    # rationale: cluster computation best-effort; absence of clusters falls back silently
    except Exception:
        # Metric emission must never fail the clustering job.
        pass

    return clusters
