"""Admin endpoints for shadow tests (PR6).

CRUD over the new ``shadow_tests`` ledger. Tenant-scoped: admins can
only operate on tests in their own tenant.

Endpoints:

* ``POST   /v1/admin/shadow-tests``                  — create active test
* ``GET    /v1/admin/shadow-tests``                  — list active tests
* ``GET    /v1/admin/shadow-tests/{id}``             — get one test (with aggregate diff stats)
* ``GET    /v1/admin/shadow-tests/{id}/diffs``       — paginate diff samples
* ``POST   /v1/admin/shadow-tests/{id}/promote``     — promote candidate to live
* ``POST   /v1/admin/shadow-tests/{id}/abandon``     — abandon test
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.learning import shadow_tester
from cyrenza.models import ShadowDiffRow, ShadowTestRow
from cyrenza.routers.admin._common import require_admin_role

router = APIRouter(prefix="/admin/shadow-tests", tags=["admin"])


@router.post("")
async def create_shadow_test(
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Create an active shadow test.

    Body:
      * ``agent_id``: agent the test applies to (required).
      * ``baseline_overrides``: list of override dicts captured at
        creation time. Typically a snapshot of the current live
        overrides for this agent — supplying ``[]`` means "compare
        candidate against the unmodified prompt".
      * ``candidate_overrides``: list of override dicts to test.
      * ``sample_size_target``: int, default 50. Informational —
        admins can promote / abandon at any time.
    """
    require_admin_role(auth)
    agent_id = (payload or {}).get("agent_id", "").strip()
    if not agent_id:
        raise HTTPException(400, "agent_id is required")
    candidate = (payload or {}).get("candidate_overrides")
    if not isinstance(candidate, list) or not candidate:
        raise HTTPException(400, "candidate_overrides must be a non-empty list")

    import uuid as _uuid
    test = ShadowTestRow(
        id=str(_uuid.uuid4()),
        tenant_id=auth.tenant_id,
        agent_id=agent_id,
        baseline_overrides=(payload or {}).get("baseline_overrides") or [],
        candidate_overrides=candidate,
        status="active",
        sample_size_target=int((payload or {}).get("sample_size_target", 50)),
        samples_recorded=0,
        created_by_user_id=auth.user_id,
    )
    session.add(test)
    await session.commit()
    shadow_tester._clear_cache()
    return _serialise(test)


@router.get("")
async def list_shadow_tests(
    status: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List shadow tests for the caller's tenant. Defaults to ``status='active'``."""
    require_admin_role(auth)
    stmt = select(ShadowTestRow).where(
        ShadowTestRow.tenant_id == auth.tenant_id
    )
    if status:
        stmt = stmt.where(ShadowTestRow.status == status)
    else:
        stmt = stmt.where(ShadowTestRow.status == "active")
    rows = list((await session.execute(stmt.order_by(
        ShadowTestRow.created_at.desc(),
    ))).scalars().all())
    return {"tests": [_serialise(r) for r in rows]}


@router.get("/{test_id}")
async def get_shadow_test(
    test_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Get one test plus aggregate stats over its diffs."""
    require_admin_role(auth)
    test = await _load_owned(session, test_id, auth.tenant_id)
    aggregate = await _diff_aggregate(session, test_id)
    return {**_serialise(test), "diff_aggregate": aggregate}


@router.get("/{test_id}/diffs")
async def list_shadow_diffs(
    test_id: str,
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Paginate diff samples for one test, newest first."""
    require_admin_role(auth)
    await _load_owned(session, test_id, auth.tenant_id)
    stmt = (
        select(ShadowDiffRow)
        .where(ShadowDiffRow.shadow_test_id == test_id)
        .order_by(ShadowDiffRow.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = list((await session.execute(stmt)).scalars().all())
    return {
        "diffs": [
            {
                "id": r.id,
                "message_id": r.message_id,
                "structural_diff_score": r.structural_diff_score,
                "tool_call_diff": r.tool_call_diff,
                "baseline_output": (r.baseline_output or "")[:600],
                "candidate_output": (r.candidate_output or "")[:600],
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.post("/{test_id}/promote")
async def promote_shadow_test(
    test_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Apply ``candidate_overrides`` as live TenantPromptOverrideRow
    rows and flip the test to ``status='promoted'``."""
    require_admin_role(auth)
    await _load_owned(session, test_id, auth.tenant_id)
    test = await shadow_tester.promote(
        shadow_test_id=test_id, admin_user_id=auth.user_id, db=session,
    )
    return _serialise(test)


@router.post("/{test_id}/abandon")
async def abandon_shadow_test(
    test_id: str,
    payload: dict[str, Any] | None = None,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Flip the test to ``status='abandoned'``. Body: ``{"reason": "..."}``."""
    require_admin_role(auth)
    await _load_owned(session, test_id, auth.tenant_id)
    reason = ((payload or {}).get("reason") or "").strip() or "abandoned"
    test = await shadow_tester.abandon(
        shadow_test_id=test_id, admin_user_id=auth.user_id,
        reason=reason, db=session,
    )
    return _serialise(test)


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


async def _load_owned(session, test_id: str, tenant_id: str) -> ShadowTestRow:
    """Load the row and confirm tenant ownership. 404 on either miss
    so cross-tenant probing can't enumerate test_ids."""
    test = await session.get(ShadowTestRow, test_id)
    if test is None or test.tenant_id != tenant_id:
        raise HTTPException(404, f"Shadow test '{test_id}' not found")
    return test


async def _diff_aggregate(session, test_id: str) -> dict[str, Any]:
    stmt = select(
        func.count(ShadowDiffRow.id),
        func.avg(ShadowDiffRow.structural_diff_score),
        func.min(ShadowDiffRow.structural_diff_score),
        func.max(ShadowDiffRow.structural_diff_score),
    ).where(ShadowDiffRow.shadow_test_id == test_id)
    count, mean, lo, hi = (await session.execute(stmt)).one()
    return {
        "count": int(count or 0),
        "mean_score": float(mean) if mean is not None else None,
        "min_score": float(lo) if lo is not None else None,
        "max_score": float(hi) if hi is not None else None,
    }


def _serialise(test: ShadowTestRow) -> dict[str, Any]:
    return {
        "id": test.id,
        "tenant_id": test.tenant_id,
        "agent_id": test.agent_id,
        "status": test.status,
        "baseline_overrides": list(test.baseline_overrides or []),
        "candidate_overrides": list(test.candidate_overrides or []),
        "sample_size_target": test.sample_size_target,
        "samples_recorded": test.samples_recorded,
        "created_by_user_id": test.created_by_user_id,
        "created_at": test.created_at.isoformat() if test.created_at else None,
        "ended_at": test.ended_at.isoformat() if test.ended_at else None,
        "ended_by_user_id": test.ended_by_user_id,
        "ended_reason": test.ended_reason,
    }
