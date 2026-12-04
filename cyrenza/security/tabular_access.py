"""One user-facing authorization boundary for Tabular by table identity."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.professional_work import (
    ProfessionalWorkConflictError,
    require_mutable_tabular_work,
)
from cyrenza.cre.work_authority import (
    WorkEvidenceAccessError,
    assert_evidence_entitlement,
    assert_subject_entitlement,
)
from cyrenza.models import (
    DealRow,
    ProfessionalWorkRow,
    TabularTableRow,
)
from cyrenza.security.deal_access import require_deal_access


@dataclass(frozen=True)
class TabularAccess:
    """Authorized table plus its internal authority and optional Deal context."""

    review: TabularTableRow
    work: ProfessionalWorkRow
    deal: DealRow | None


async def require_tabular_access(
    *,
    tabular_id: str,
    auth: Any,
    session: Any,
    min_role: str = "viewer",
    expected_work_id: str | None = None,
    expected_deal_id: str | None = None,
    require_mutable: bool = False,
) -> TabularAccess:
    """Resolve a table by its own identity and re-check every authority edge.

    Work and Deal identifiers are optional compatibility assertions. They never
    select a different implementation. Ethical-wall and evidence entitlement
    are re-evaluated on every read because access can change after creation.
    """

    review = await session.scalar(
        select(TabularTableRow).where(
            TabularTableRow.id == tabular_id,
            TabularTableRow.tenant_id == auth.tenant_id,
        )
    )
    if review is None:
        raise HTTPException(404, "Tabular result not found")

    work = await session.get(ProfessionalWorkRow, review.professional_work_id)
    if (
        work is None
        or work.tenant_id != review.tenant_id
        or work.workspace_id != review.workspace_id
        or (expected_work_id is not None and work.id != expected_work_id)
    ):
        raise HTTPException(404, "Tabular result not found")

    await require_workspace_member(
        work.workspace_id,
        auth,
        session,
        min_role=min_role,
    )

    deal: DealRow | None = None
    if review.deal_id != work.deal_context_id:
        raise HTTPException(409, "Tabular context is inconsistent")
    if expected_deal_id is not None and review.deal_id != expected_deal_id:
        raise HTTPException(404, "Tabular result not found")
    if review.deal_id is not None:
        deal = await require_deal_access(
            deal_id=review.deal_id,
            auth=auth,
            session=session,
            min_role=min_role,
            expected_workspace_id=work.workspace_id,
        )

    try:
        await assert_subject_entitlement(
            session,
            work=work,
            user_id=auth.user_id,
        )
        await assert_evidence_entitlement(
            session,
            work=work,
            user_id=auth.user_id,
            caller_role=auth.role,
        )
    except WorkEvidenceAccessError as exc:
        raise HTTPException(403, "Tabular evidence is not available") from exc

    if require_mutable:
        try:
            await require_mutable_tabular_work(session, review=review)
        except ProfessionalWorkConflictError as exc:
            raise HTTPException(409, str(exc)) from exc

    return TabularAccess(review=review, work=work, deal=deal)


__all__ = ["TabularAccess", "require_tabular_access"]
