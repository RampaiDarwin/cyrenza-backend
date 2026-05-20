"""Phase I (E) — cross-matter intelligence.

Patterns become visible when you compare across matters in a practice
area. The analyser walks recent matters in a workspace, extracts
structured signals (decision recurrence, deadline clustering, blocker
recurrence, artifact-type distribution), and identifies patterns the
firm should know about:

  * "All three of your patent litigations against companies in this
    industry resolved with treble damages."
  * "This deal's covenant package is unusual relative to your other
    M&A deals at this leverage ratio."
  * "Three of your last four commercial-property acquisitions had
    cap-rate compression in the same submarket."

The output is a list of :class:`CrossMatterFinding` objects. Findings
get persisted as ``MemoryRow(memory_type='cross_matter_finding',
scope='workspace')`` so the recall surface picks them up naturally —
the agent reading a new matter sees relevant prior-pattern findings
in its memory_context block.

Privacy: scoped to one workspace at a time. A cross-matter pattern
detected in workspace A is invisible in workspace B unless a user is
a member of both. The analyser never combines matters across
workspaces.

The patterns we detect today are simple — count recurrence of the
same decision text, deadline density, blocker recurrence. The
analyser is a foundation; richer patterns (semantic clustering of
decisions, NLP-extracted entities, time-series detection) layer on
top later.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.matters.workplan import derive_decision_id
from cyrenza.memory.store import store_memory
from cyrenza.models import (
    MatterRow,
    MatterWorkplanRow,
)

logger = structlog.get_logger(__name__)


@dataclass
class CrossMatterFinding:
    """One cross-matter pattern. Persisted as a MemoryRow with
    scope='workspace' so it shows up in recall."""

    workspace_id: str
    tenant_id: str
    kind: str  # decision_recurrence | deadline_clustering | blocker_recurrence
    summary: str
    matter_ids: list[str]
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "workspace_id": self.workspace_id,
            "tenant_id": self.tenant_id,
            "kind": self.kind,
            "summary": self.summary,
            "matter_ids": list(self.matter_ids),
            "evidence": dict(self.evidence),
        }


async def analyse_workspace(
    *,
    workspace_id: str,
    tenant_id: str,
    db: AsyncSession,
    window_days: int = 180,
    min_recurrence: int = 3,
    use_semantic_clustering: bool = True,
    embed_fn=None,
) -> list[CrossMatterFinding]:
    """Walk every matter in ``workspace_id`` over ``window_days`` and
    return cross-matter findings.

    Signals today:

      * **decision_recurrence** — the same content-hashed decision_id
        appears on ``min_recurrence`` matters. The firm has a
        *pattern*: this is what they decide on this kind of file.

      * **deadline_clustering** — multiple matters have deadlines
        within a 7-day window. The firm should staff for the burst.

      * **blocker_recurrence** — the same blocker description (after
        whitespace normalisation) appears on ``min_recurrence``
        matters. The firm has a *systemic* blocker — likely an
        upstream process issue.

    Returns an empty list when there's no signal — the workspace is
    quiet or the matters are too diverse.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)

    matters_stmt = (
        select(MatterRow)
        .where(MatterRow.tenant_id == tenant_id)
        .where(MatterRow.workspace_id == workspace_id)
        .where(MatterRow.status == "active")
        .where(MatterRow.created_at >= cutoff)
    )
    matters = (await db.execute(matters_stmt)).scalars().all()
    if len(matters) < min_recurrence:
        return []

    matter_ids = [m.id for m in matters]
    workplans_stmt = (
        select(MatterWorkplanRow)
        .where(MatterWorkplanRow.matter_id.in_(matter_ids))
    )
    workplans = (await db.execute(workplans_stmt)).scalars().all()

    findings: list[CrossMatterFinding] = []

    # ---------- decision_recurrence -------------------------------
    # Two-pass strategy: try semantic clustering (embeddings + cosine
    # similarity) first; fall back to hash-based matching if
    # embeddings are unavailable. Hash matching only catches exact-
    # text equivalence; semantic matching catches paraphrases.
    findings.extend(
        await _detect_decision_recurrence(
            workplans=workplans,
            workspace_id=workspace_id,
            tenant_id=tenant_id,
            min_recurrence=min_recurrence,
            use_semantic_clustering=use_semantic_clustering,
            embed_fn=embed_fn,
        )
    )

    # ---------- deadline_clustering + blocker_recurrence ----------
    # Shared helpers — used by both this single-workspace path and
    # the cross-workspace analyser. matter_workspace=None signals
    # "single workspace" mode (no per-finding workspaces_involved).
    findings.extend(
        _detect_deadline_clustering(
            workplans=workplans,
            workspace_id=workspace_id,
            tenant_id=tenant_id,
            min_recurrence=min_recurrence,
        )
    )
    findings.extend(
        _detect_blocker_recurrence(
            workplans=workplans,
            workspace_id=workspace_id,
            tenant_id=tenant_id,
            min_recurrence=min_recurrence,
        )
    )

    return findings


async def _detect_decision_recurrence(
    *,
    workplans: list,
    workspace_id: str,
    tenant_id: str,
    min_recurrence: int,
    use_semantic_clustering: bool,
    embed_fn,
) -> list[CrossMatterFinding]:
    """Phase I extension — semantic decision-recurrence detection.

    Tries semantic clustering first; falls through to hash-based
    matching when embeddings are unavailable. Both paths return
    findings only for clusters whose distinct-matter count meets
    ``min_recurrence`` — a single matter that records the same
    decision three times doesn't count as a pattern.
    """
    # Collect every decision text + the matter it belongs to. Each
    # element is (decision_text, matter_id).
    pairs: list[tuple[str, str]] = []
    for wp in workplans:
        for d in (wp.decisions or []):
            if not isinstance(d, dict):
                continue
            text = (d.get("decision") or "").strip()
            if not text:
                continue
            pairs.append((text, wp.matter_id))

    if not pairs:
        return []

    if use_semantic_clustering:
        try:
            return await _detect_via_semantic_clustering(
                pairs=pairs,
                workspace_id=workspace_id,
                tenant_id=tenant_id,
                min_recurrence=min_recurrence,
                embed_fn=embed_fn,
            )
        # rationale: matter helper best-effort; degraded data is acceptable when alternate sources fill the gap
        except Exception as exc:
            # rationale: semantic clustering best-effort; embeddings
            # unavailable / API error → fall through to hash matching
            # so the analyser still produces useful findings
            logger.debug(
                "cross_matter_semantic_clustering_failed",
                workspace_id=workspace_id, error=str(exc)[:200],
            )

    return _detect_via_hash(
        pairs=pairs,
        workspace_id=workspace_id,
        tenant_id=tenant_id,
        min_recurrence=min_recurrence,
    )


async def _detect_via_semantic_clustering(
    *,
    pairs: list[tuple[str, str]],
    workspace_id: str,
    tenant_id: str,
    min_recurrence: int,
    embed_fn,
) -> list[CrossMatterFinding]:
    """Embed every decision text + cluster via cosine similarity.

    Each cluster of distinct matters >= ``min_recurrence`` becomes a
    finding. The cluster's representative (first member) text is the
    summary anchor; the matter list comes from the cluster's
    membership.
    """
    from cyrenza.matters._decision_clustering import (
        cluster_decisions_semantically,
    )

    texts = [t for t, _mid in pairs]
    matter_ids = [m for _t, m in pairs]
    clusters = await cluster_decisions_semantically(
        decision_texts=texts, embed_fn=embed_fn,
    )

    findings: list[CrossMatterFinding] = []
    for cluster in clusters:
        # Distinct-matter count — a single matter recording the same
        # decision twice doesn't count as a pattern.
        cluster_matters = {
            matter_ids[i] for i in cluster.decision_indices
        }
        if len(cluster_matters) < min_recurrence:
            continue
        sample_texts = [
            texts[i] for i in cluster.decision_indices[:3]
        ]
        findings.append(CrossMatterFinding(
            workspace_id=workspace_id,
            tenant_id=tenant_id,
            kind="decision_recurrence",
            summary=(
                f"This firm has consistently decided variations of "
                f"\"{cluster.representative_text[:140]}\" across "
                f"{len(cluster_matters)} active matters in this "
                f"workspace."
            ),
            matter_ids=sorted(cluster_matters),
            evidence={
                "cluster_member_count": cluster.member_count,
                "matter_count": len(cluster_matters),
                "representative_text": cluster.representative_text[:400],
                "sample_texts": [s[:200] for s in sample_texts],
                "detection": "semantic",
            },
        ))
    return findings


def _detect_via_hash(
    *,
    pairs: list[tuple[str, str]],
    workspace_id: str,
    tenant_id: str,
    min_recurrence: int,
) -> list[CrossMatterFinding]:
    """Backwards-compatible exact-text-hash recurrence detection.

    Used when semantic clustering isn't available. Only catches
    decisions whose normalised text matches exactly — paraphrases
    miss.
    """
    from collections import defaultdict
    decision_to_matters: dict[str, set[str]] = defaultdict(set)
    decision_text: dict[str, str] = {}
    for text, matter_id in pairs:
        did = derive_decision_id(text)
        decision_to_matters[did].add(matter_id)
        decision_text[did] = text

    findings: list[CrossMatterFinding] = []
    for did, mids in decision_to_matters.items():
        if len(mids) < min_recurrence:
            continue
        findings.append(CrossMatterFinding(
            workspace_id=workspace_id,
            tenant_id=tenant_id,
            kind="decision_recurrence",
            summary=(
                f"This firm has consistently decided "
                f"\"{decision_text[did][:140]}\" across "
                f"{len(mids)} active matters in this workspace."
            ),
            matter_ids=sorted(mids),
            evidence={
                "decision_id": did,
                "decision_text": decision_text[did][:400],
                "matter_count": len(mids),
                "detection": "hash",
            },
        ))
    return findings


async def analyse_user_cross_workspace(
    *,
    user_id: str,
    tenant_id: str,
    db: AsyncSession,
    window_days: int = 180,
    min_recurrence: int = 3,
    use_semantic_clustering: bool = True,
    embed_fn=None,
) -> list[CrossMatterFinding]:
    """Phase I extension — cross-workspace pattern detection with
    ethical-wall enforcement.

    Walks every workspace the user can see (their personal workspace +
    every shared workspace they're a member of), gathers matters
    across those workspaces, applies the user's ethical-wall
    exclusion sets, and runs the analyser on the surviving matter set.

    The privacy contract is strict:

      * **Workspace-membership boundary** — the user only sees
        matters in workspaces they own or are members of. Same gate
        as every other matter-facing endpoint.
      * **Ethical walls** — for every matter's ``entity_type``, the
        user's wall exclusion set is computed via
        ``cyrenza.security.walls.excluded_entity_ids_for_user``. A
        matter whose ``entity_id`` is in that exclusion set is
        dropped before the analyser sees it. A walled matter never
        contributes to a cross-matter pattern shown to this user.
      * **No cross-workspace bleed without membership** — workspace
        A's matters and workspace B's matters only co-mingle in
        findings when the user is a member of BOTH workspaces.

    Findings carry a ``workspace_id`` field for the workspace where
    the pattern was detected. Cross-workspace patterns ARE legitimate
    when the user has access to all the contributing workspaces;
    they're labelled with ``workspace_id="cross_workspace"`` in that
    case so the FE can render them differently from single-workspace
    patterns.

    The same semantic-clustering / hash-fallback logic from
    ``analyse_workspace`` applies. ``embed_fn`` is forwarded to the
    clustering layer for tests.
    """
    from cyrenza.app_utils import list_user_visible_workspace_ids
    from cyrenza.security.walls import excluded_entity_ids_for_user

    visible_ws = await list_user_visible_workspace_ids(
        tenant_id=tenant_id, user_id=user_id, session=db,
    )
    if not visible_ws:
        return []

    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)
    matters_stmt = (
        select(MatterRow)
        .where(MatterRow.tenant_id == tenant_id)
        .where(MatterRow.workspace_id.in_(visible_ws))
        .where(MatterRow.status == "active")
        .where(MatterRow.created_at >= cutoff)
    )
    matters = (await db.execute(matters_stmt)).scalars().all()
    if not matters:
        return []

    # Resolve wall exclusions per entity_type (typically 1-2 distinct
    # types per workspace; cheap to look up).
    walls_by_entity_type: dict[str, frozenset[str]] = {}
    for m in matters:
        if m.entity_type not in walls_by_entity_type:
            walls_by_entity_type[m.entity_type] = (
                await excluded_entity_ids_for_user(
                    user_id=user_id,
                    tenant_id=tenant_id,
                    entity_type=m.entity_type,
                    db=db,
                )
            )

    # Drop walled matters.
    surviving = [
        m for m in matters
        if m.entity_id not in walls_by_entity_type.get(m.entity_type, frozenset())
    ]
    walled_count = len(matters) - len(surviving)
    if walled_count:
        logger.info(
            "cross_matter_walls_applied",
            user_id=user_id, tenant_id=tenant_id,
            walled_count=walled_count, surviving_count=len(surviving),
        )

    if len(surviving) < min_recurrence:
        return []

    matter_ids = [m.id for m in surviving]
    workplans_stmt = (
        select(MatterWorkplanRow)
        .where(MatterWorkplanRow.matter_id.in_(matter_ids))
    )
    workplans = (await db.execute(workplans_stmt)).scalars().all()

    # The analyser primitives expect a single workspace_id label on
    # findings. For cross-workspace runs we either tag them with
    # "cross_workspace" (mixed-workspace cluster) or with the single
    # workspace they all belong to.
    matter_workspace = {m.id: m.workspace_id for m in surviving}

    findings: list[CrossMatterFinding] = []
    findings.extend(
        await _detect_decision_recurrence(
            workplans=workplans,
            workspace_id="cross_workspace",
            tenant_id=tenant_id,
            min_recurrence=min_recurrence,
            use_semantic_clustering=use_semantic_clustering,
            embed_fn=embed_fn,
        )
    )

    # Re-label workspace-singleton findings with the actual workspace
    # (preserves "workspace A's pattern" rendering when all members
    # of a cluster come from one workspace).
    for f in findings:
        contributing_workspaces = {
            matter_workspace.get(mid) for mid in f.matter_ids
        }
        contributing_workspaces.discard(None)
        if len(contributing_workspaces) == 1:
            f.workspace_id = next(iter(contributing_workspaces)) or (
                "cross_workspace"
            )
            f.evidence["workspaces_involved"] = [f.workspace_id]
        else:
            f.workspace_id = "cross_workspace"
            f.evidence["workspaces_involved"] = sorted(
                ws for ws in contributing_workspaces if ws
            )

    # Deadline + blocker recurrence — reuse the same matter set,
    # workspace-label as cross_workspace.
    findings.extend(
        _detect_deadline_clustering(
            workplans=workplans,
            workspace_id="cross_workspace",
            tenant_id=tenant_id,
            min_recurrence=min_recurrence,
            matter_workspace=matter_workspace,
        )
    )
    findings.extend(
        _detect_blocker_recurrence(
            workplans=workplans,
            workspace_id="cross_workspace",
            tenant_id=tenant_id,
            min_recurrence=min_recurrence,
            matter_workspace=matter_workspace,
        )
    )

    return findings


def _detect_deadline_clustering(
    *,
    workplans: list,
    workspace_id: str,
    tenant_id: str,
    min_recurrence: int,
    matter_workspace: dict[str, str | None] | None = None,
) -> list[CrossMatterFinding]:
    """Helper used by both single-workspace and cross-workspace
    paths. Same logic as the inline code in analyse_workspace; lifted
    out so cross-workspace can re-use it with the right workspace
    label."""
    deadlines_by_week: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for wp in workplans:
        for dl in (wp.upcoming_deadlines or []):
            if not isinstance(dl, dict):
                continue
            when_raw = dl.get("when_utc")
            if not when_raw:
                continue
            try:
                when = datetime.fromisoformat(
                    str(when_raw).replace("Z", "+00:00")
                )
            except (ValueError, AttributeError):
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            week_key = when.strftime("%G-W%V")
            deadlines_by_week[week_key].append((wp.matter_id, dl))

    findings: list[CrossMatterFinding] = []
    for week, entries in deadlines_by_week.items():
        unique_matters = {mid for mid, _ in entries}
        if len(unique_matters) < min_recurrence:
            continue
        ws_label = workspace_id
        evidence: dict[str, Any] = {
            "week": week,
            "deadline_count": len(entries),
            "samples": [
                {
                    "matter_id": mid,
                    "what": (dl.get("what") or "")[:140],
                    "when_utc": dl.get("when_utc"),
                }
                for mid, dl in entries[:5]
            ],
        }
        if matter_workspace is not None:
            workspaces = {
                matter_workspace.get(mid) for mid in unique_matters
            }
            workspaces.discard(None)
            if len(workspaces) == 1:
                ws_label = next(iter(workspaces)) or workspace_id
            evidence["workspaces_involved"] = sorted(
                ws for ws in workspaces if ws
            )

        findings.append(CrossMatterFinding(
            workspace_id=ws_label,
            tenant_id=tenant_id,
            kind="deadline_clustering",
            summary=(
                f"{len(unique_matters)} matters have deadlines "
                f"clustering in week {week}. Plan capacity ahead of time."
            ),
            matter_ids=sorted(unique_matters),
            evidence=evidence,
        ))
    return findings


def _detect_blocker_recurrence(
    *,
    workplans: list,
    workspace_id: str,
    tenant_id: str,
    min_recurrence: int,
    matter_workspace: dict[str, str | None] | None = None,
) -> list[CrossMatterFinding]:
    blocker_to_matters: dict[str, set[str]] = defaultdict(set)
    blocker_sample: dict[str, str] = {}
    for wp in workplans:
        for b in (wp.blockers or []):
            if not isinstance(b, dict):
                continue
            desc = " ".join((b.get("description") or "").lower().split())
            if len(desc) < 10:
                continue
            blocker_to_matters[desc].add(wp.matter_id)
            blocker_sample[desc] = b.get("description") or ""

    findings: list[CrossMatterFinding] = []
    for desc, mids in blocker_to_matters.items():
        if len(mids) < min_recurrence:
            continue
        ws_label = workspace_id
        evidence: dict[str, Any] = {
            "blocker_description": blocker_sample[desc][:400],
            "matter_count": len(mids),
        }
        if matter_workspace is not None:
            workspaces = {
                matter_workspace.get(mid) for mid in mids
            }
            workspaces.discard(None)
            if len(workspaces) == 1:
                ws_label = next(iter(workspaces)) or workspace_id
            evidence["workspaces_involved"] = sorted(
                ws for ws in workspaces if ws
            )
        findings.append(CrossMatterFinding(
            workspace_id=ws_label,
            tenant_id=tenant_id,
            kind="blocker_recurrence",
            summary=(
                f"\"{blocker_sample[desc][:140]}\" is blocking "
                f"{len(mids)} matters. Likely a systemic issue worth "
                f"escalating beyond the matter level."
            ),
            matter_ids=sorted(mids),
            evidence=evidence,
        ))
    return findings


async def persist_findings_as_memories(
    *,
    findings: list[CrossMatterFinding],
    user_id: str,
    db: AsyncSession,
) -> int:
    """Persist findings as workspace-scoped memories so the recall
    surface picks them up on every matter-anchored chat in the
    workspace. Idempotent on (workspace_id, kind, summary[:200]) — the
    nightly job can re-run without duplicating.

    Returns the count of newly-persisted memories (existing
    duplicates are skipped).
    """
    persisted = 0
    for f in findings:
        # Deduping: a memory with this exact content + workspace
        # already implies the finding is recorded.
        from cyrenza.models import MemoryRow
        dup_stmt = (
            select(MemoryRow.id)
            .where(MemoryRow.tenant_id == f.tenant_id)
            .where(MemoryRow.workspace_id == f.workspace_id)
            .where(MemoryRow.memory_type == "cross_matter_finding")
            .where(MemoryRow.content == f.summary)
            .limit(1)
        )
        if (await db.execute(dup_stmt)).scalar_one_or_none() is not None:
            continue
        await store_memory(
            tenant_id=f.tenant_id,
            user_id=user_id,
            workspace_id=f.workspace_id,
            content=f.summary,
            memory_type="cross_matter_finding",
            importance=0.7,
            entities=list(f.matter_ids[:10]),
            db=db,
            scope="workspace",
            trigger="cross_matter_analyser",
            auto_generated=True,
        )
        persisted += 1
    return persisted


__all__ = [
    "CrossMatterFinding",
    "analyse_workspace",
    "analyse_user_cross_workspace",
    "persist_findings_as_memories",
]
