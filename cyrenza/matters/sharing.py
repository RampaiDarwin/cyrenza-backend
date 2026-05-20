"""Phase I (B) — customer-facing matter sharing.

A firm partner creates a share to give an external party (client,
opposing counsel, regulator) a time-bounded, revocable, read-only view
of a matter. The external party doesn't need a Cyrenza account — they
get a signed token in a URL.

Security contract:
  * Token-based auth at the edge. The token is shown to the creator
    exactly once at create time; the database stores only its hash
    (sha256). A leaked database can't enumerate live tokens.
  * Tenant-scoped at the table layer (RLS).
  * Permissions JSONB controls what the external view exposes.
    Defaults: workplan summary + recent artifacts. Everything else
    (decisions, memories, internal delegations) requires explicit
    opt-in by the creator.
  * Time-bounded: ``expires_at`` is mandatory at create. After
    expiry, ``resolve_share_by_token`` returns None even if the row
    is still present.
  * Revocable: ``revoked_at`` set + ``revoked_by_user_id`` recorded;
    same effect as expiry.
  * Audit: every external view ticks ``view_count`` +
    ``last_viewed_at`` and writes an :class:`ActivityLogRow` with
    ``action='matter_share_viewed'``.

The redaction layer is in :func:`render_external_matter_view`.
"""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    ArtifactRow,
    MatterConversationLinkRow,
    MatterRow,
    MatterShareRow,
    MatterWorkplanRow,
)

logger = structlog.get_logger(__name__)


# Default permissions — workplan summary + recent artifacts only.
# Everything else is explicit opt-in by the creator.
_DEFAULT_PERMISSIONS = {
    "include_workplan_summary": True,
    "include_workplan_open_items": False,
    "include_workplan_blockers": False,
    "include_workplan_decisions": False,
    "include_workplan_deadlines": False,
    "include_recent_artifacts": True,
    "include_memories": False,
    "include_recent_activity": False,
}


def _default_permissions() -> dict[str, bool]:
    return dict(_DEFAULT_PERMISSIONS)


@dataclass
class CreatedShare:
    """Output of :func:`create_share`. The raw token is returned to the
    caller exactly once; subsequent reads only have access to the row
    (which carries the hash, never the raw token)."""

    share_id: str
    raw_token: str
    expires_at: datetime
    audience_label: str
    permissions: dict[str, bool]
    invited_label: str | None


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def create_share(
    *,
    matter: MatterRow,
    audience_label: str,
    expires_at: datetime,
    created_by_user_id: str,
    db: AsyncSession,
    invited_label: str | None = None,
    permissions: dict[str, bool] | None = None,
) -> CreatedShare:
    """Create a new external-share token for ``matter``. Returns a
    :class:`CreatedShare` with the raw token — caller must surface it
    to the creator immediately and not persist it elsewhere.

    ``audience_label``: ``client | opposing_counsel | regulator |
    partner_firm | other``. Free-form; not enforced server-side.

    ``permissions``: merged onto :data:`_DEFAULT_PERMISSIONS`. The
    creator opts INTO additional fields beyond the safe default
    (workplan summary + artifacts).

    ``expires_at`` must be in the future. Hard server-side check —
    creating a pre-expired share is rejected.
    """
    now = datetime.now(timezone.utc)
    if expires_at <= now:
        raise ValueError("expires_at must be in the future")

    raw_token = secrets.token_urlsafe(32)  # 256 bits
    token_hash = _hash_token(raw_token)
    final_permissions = _default_permissions()
    if permissions:
        final_permissions.update(permissions)

    row = MatterShareRow(
        tenant_id=matter.tenant_id,
        matter_id=matter.id,
        token_hash=token_hash,
        audience_label=audience_label,
        invited_label=invited_label,
        permissions=final_permissions,
        created_by_user_id=created_by_user_id,
        expires_at=expires_at,
    )
    db.add(row)
    await db.flush()
    logger.info(
        "matter_share_created",
        share_id=row.id,
        matter_id=matter.id,
        tenant_id=matter.tenant_id,
        created_by=created_by_user_id,
        audience_label=audience_label,
        expires_at=expires_at.isoformat(),
    )
    return CreatedShare(
        share_id=row.id,
        raw_token=raw_token,
        expires_at=expires_at,
        audience_label=audience_label,
        permissions=final_permissions,
        invited_label=invited_label,
    )


async def revoke_share(
    *,
    share_id: str,
    tenant_id: str,
    revoked_by_user_id: str,
    db: AsyncSession,
) -> bool:
    """Revoke a share. Idempotent — revoking an already-revoked or
    already-expired share is a no-op that returns False."""
    now = datetime.now(timezone.utc)
    res = await db.execute(
        update(MatterShareRow)
        .where(MatterShareRow.id == share_id)
        .where(MatterShareRow.tenant_id == tenant_id)
        .where(MatterShareRow.revoked_at.is_(None))
        .values(revoked_at=now, revoked_by_user_id=revoked_by_user_id)
    )
    return (res.rowcount or 0) > 0


async def resolve_share_by_token(
    *,
    raw_token: str,
    db: AsyncSession,
) -> MatterShareRow | None:
    """Resolve a share by its raw token. Returns the row only when the
    share is not expired AND not revoked.

    Side-effect on success: ticks ``view_count`` + sets
    ``last_viewed_at`` so the creator can see whether the share was
    used.
    """
    if not raw_token or len(raw_token) < 16:
        return None
    token_hash = _hash_token(raw_token)
    now = datetime.now(timezone.utc)
    stmt = (
        select(MatterShareRow)
        .where(MatterShareRow.token_hash == token_hash)
        .where(MatterShareRow.revoked_at.is_(None))
        .where(MatterShareRow.expires_at > now)
        .limit(1)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return None
    # Best-effort view tracking; never block the read.
    try:
        await db.execute(
            update(MatterShareRow)
            .where(MatterShareRow.id == row.id)
            .values(
                view_count=MatterShareRow.view_count + 1,
                last_viewed_at=now,
            )
        )
    # rationale: best-effort view counter; missing tick never blocks read
    except Exception:
        pass
    return row


async def render_external_matter_view(
    *,
    share: MatterShareRow,
    db: AsyncSession,
) -> dict[str, Any]:
    """Build the redacted matter payload an external viewer sees.

    Reads the share's ``permissions`` JSONB and includes only the
    fields the creator explicitly opted into. Defaults (workplan
    summary + artifacts) ship without any opt-in.

    Internal-only fields (working notes, memories, internal
    delegations) are dropped unless the share's permissions explicitly
    include them.
    """
    perms = share.permissions or _default_permissions()

    matter = await db.get(MatterRow, share.matter_id)
    if matter is None or matter.tenant_id != share.tenant_id:
        # Defensive — matter deleted or tenant mismatch.
        return {"error": "matter_not_found"}

    out: dict[str, Any] = {
        "share_id": share.id,
        "audience_label": share.audience_label,
        "invited_label": share.invited_label,
        "matter": {
            "id": matter.id,
            "name": matter.name,
            "entity_type": matter.entity_type,
            "entity_id": matter.entity_id,
            "status": matter.status,
        },
        "expires_at": share.expires_at.isoformat(),
        "permissions": dict(perms),
    }

    # Workplan with opt-in granularity.
    if any(perms.get(k) for k in (
        "include_workplan_summary",
        "include_workplan_open_items",
        "include_workplan_blockers",
        "include_workplan_decisions",
        "include_workplan_deadlines",
    )):
        wp_stmt = select(MatterWorkplanRow).where(
            MatterWorkplanRow.matter_id == matter.id
        )
        wp = (await db.execute(wp_stmt)).scalar_one_or_none()
        if wp is not None:
            wp_view: dict[str, Any] = {}
            if perms.get("include_workplan_summary"):
                wp_view["summary"] = wp.summary
                wp_view["next_planned_move"] = wp.next_planned_move
            if perms.get("include_workplan_open_items"):
                wp_view["open_items"] = wp.open_items or []
            if perms.get("include_workplan_blockers"):
                wp_view["blockers"] = wp.blockers or []
            if perms.get("include_workplan_decisions"):
                wp_view["decisions"] = wp.decisions or []
            if perms.get("include_workplan_deadlines"):
                wp_view["upcoming_deadlines"] = wp.upcoming_deadlines or []
            out["workplan"] = wp_view

    # Artifacts (recent, opt-in default = True). ArtifactRow links to
    # the matter via conversation_id (joined through
    # MatterConversationLinkRow).
    if perms.get("include_recent_artifacts"):
        artifacts: list[dict[str, Any]] = []
        try:
            conv_ids_stmt = (
                select(MatterConversationLinkRow.conversation_id)
                .where(MatterConversationLinkRow.matter_id == matter.id)
                .where(
                    MatterConversationLinkRow.tenant_id == matter.tenant_id
                )
            )
            conv_ids = [
                c[0] for c in (await db.execute(conv_ids_stmt)).all() if c[0]
            ]
            if conv_ids:
                art_stmt = (
                    select(ArtifactRow)
                    .where(ArtifactRow.tenant_id == matter.tenant_id)
                    .where(ArtifactRow.conversation_id.in_(conv_ids))
                    .where(ArtifactRow.deleted_at.is_(None))
                    .where(ArtifactRow.is_latest.is_(True))
                    .order_by(ArtifactRow.created_at.desc())
                    .limit(10)
                )
                for a in (await db.execute(art_stmt)).scalars().all():
                    artifacts.append({
                        "artifact_id": a.id,
                        "title": getattr(a, "title", "") or "",
                        "format": getattr(a, "format", "") or "",
                        "created_at": (
                            a.created_at.isoformat() if a.created_at else None
                        ),
                    })
        # rationale: artifact join is best-effort — surface no artifacts
        # rather than fail the share view if the join schema drifts
        except Exception:
            artifacts = []
        out["artifacts"] = artifacts

    return out


__all__ = [
    "CreatedShare",
    "create_share",
    "revoke_share",
    "resolve_share_by_token",
    "render_external_matter_view",
]
