"""Authenticated resolution of durable assistant user-action requests."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import ChoiceResponse, UserActionRequestRow


class UserActionResolutionError(ValueError):
    """A response cannot resolve the requested action in this security scope."""


async def get_latest_pending_user_action(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    conversation_id: str,
) -> UserActionRequestRow | None:
    """Load the one current user boundary without putting SQL in a router."""

    return await session.scalar(
        select(UserActionRequestRow)
        .where(
            UserActionRequestRow.tenant_id == tenant_id,
            UserActionRequestRow.workspace_id == workspace_id,
            UserActionRequestRow.conversation_id == conversation_id,
            UserActionRequestRow.status == "pending",
        )
        .order_by(UserActionRequestRow.created_at.desc())
        .limit(1)
    )


async def resolve_user_action(
    session: AsyncSession,
    *,
    response: ChoiceResponse,
    tenant_id: str,
    workspace_id: str,
    conversation_id: str,
    user_id: str,
) -> UserActionRequestRow:
    """Resolve one pending request from the authenticated user boundary.

    This records the human response. It deliberately does not execute the
    requested approval, risk acceptance, decision or policy action. Reserved
    mutations remain explicit user-facing API actions with their own authority
    checks.
    """

    row = await session.scalar(
        select(UserActionRequestRow).where(
            UserActionRequestRow.id == response.choice_id,
            UserActionRequestRow.tenant_id == tenant_id,
            UserActionRequestRow.workspace_id == workspace_id,
            UserActionRequestRow.conversation_id == conversation_id,
            UserActionRequestRow.requested_by_user_id == user_id,
        )
    )
    if row is None:
        raise UserActionResolutionError("User action request was not found")
    if row.status != "pending":
        raise UserActionResolutionError("User action request is no longer pending")

    option_id = response.option_id.strip()
    freeform_text = (response.freeform_text or "").strip()
    allowed_options = {
        str(item.get("id") or "")
        for item in (row.options or [])
        if isinstance(item, dict)
    }
    if option_id not in allowed_options:
        if not row.allow_freeform or not freeform_text:
            raise UserActionResolutionError(
                "The selected response is not permitted for this request"
            )
    if freeform_text and not row.allow_freeform:
        raise UserActionResolutionError(
            "This request does not permit a free-form response"
        )

    row.status = "resolved"
    row.selected_option_id = option_id
    row.response_text = freeform_text or None
    row.resolved_by_user_id = user_id
    row.resolved_at = datetime.now(UTC)
    await session.commit()
    return row


def resolved_action_model_context(row: UserActionRequestRow) -> str:
    """Return a bounded model-visible record only after server resolution."""

    option = next(
        (
            item for item in (row.options or [])
            if isinstance(item, dict)
            and str(item.get("id") or "") == row.selected_option_id
        ),
        {},
    )
    label = str(option.get("label") or row.selected_option_id or "")
    parts = [
        "[CONFIRMED_USER_ACTION",
        f"request_id={row.id}",
        f"kind={row.action_kind}",
        f"reason={row.reason}",
        f"selection={label[:120]}",
    ]
    if row.response_text:
        parts.append(f"response={row.response_text[:500]}")
    parts.append(
        "boundary=recorded_user_response_not_execution_of_reserved_authority]"
    )
    return " ".join(parts)


__all__ = [
    "get_latest_pending_user_action",
    "UserActionResolutionError",
    "resolve_user_action",
    "resolved_action_model_context",
]
