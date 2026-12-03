"""Explicit, version-checked sharing with an existing firm colleague."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import or_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import log_activity
from cyrenza.models import DealDocumentRow, DealShareRow, UserRow, VaultFileRow
from cyrenza.security.deal_sharing import (
    deal_shares_with_recipients,
    file_share_basis,
    file_share_confirmation,
    require_deal_share_manager,
)
from cyrenza.vault.acl import authorized_vault_files

router = APIRouter(tags=["deals"])


class DealShareSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(min_length=1, max_length=36)
    basis: str = Field(pattern=r"^[a-f0-9]{64}$")


class DealShareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str = Field(min_length=1, max_length=36)
    files: list[DealShareSelection] = Field(default_factory=list, max_length=200)
    expected_version: int = Field(ge=0)

    @model_validator(mode="after")
    def unique_files(self):
        if len({file.file_id for file in self.files}) != len(self.files):
            raise ValueError("Choose each file once")
        return self


class DealShareResponse(BaseModel):
    user_id: str
    name: str
    version: int
    file_ids: list[str]
    updated_at: datetime
    active: bool


class DealShareColleague(BaseModel):
    user_id: str
    name: str
    email: str


class DealShareFile(BaseModel):
    file_id: str
    name: str
    version: int
    basis: str


class DealSharingResponse(BaseModel):
    shares: list[DealShareResponse]
    colleagues: list[DealShareColleague]
    files: list[DealShareFile]
    more_colleagues: bool


def _response(share, user):
    return {
        "user_id": share.user_id,
        "name": " ".join(str((user.profile or {}).get(k) or "") for k in ("first_name", "last_name")).strip()
        or user.email,
        "version": share.version,
        "file_ids": [item["file_id"] for item in share.evidence],
        "updated_at": share.updated_at,
        "active": share.is_active,
    }


@router.get("/deals/{deal_id}/sharing", response_model=DealSharingResponse)
async def list_deal_sharing(
    deal_id: str,
    q: str | None = Query(None, min_length=2, max_length=100),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await require_deal_share_manager(session=session, auth=auth, deal_id=deal_id)
    rows = await deal_shares_with_recipients(session=session, tenant_id=auth.tenant_id, deal_id=deal_id)
    colleagues_query = select(UserRow).where(
        UserRow.tenant_id == auth.tenant_id,
        UserRow.id != auth.user_id,
        UserRow.status == "active",
        UserRow.deletion_started_at.is_(None),
    )
    if q:
        colleagues_query = colleagues_query.where(
            or_(
                UserRow.email.ilike(f"%{q}%"),
                UserRow.profile["first_name"].as_string().ilike(f"%{q}%"),
                UserRow.profile["last_name"].as_string().ilike(f"%{q}%"),
            )
        )
    colleagues = (await session.scalars(colleagues_query.order_by(UserRow.email).limit(26))).all()
    ids = list(
        (
            await session.scalars(
                select(DealDocumentRow.vault_file_id)
                .where(DealDocumentRow.tenant_id == auth.tenant_id, DealDocumentRow.deal_id == deal_id)
                .limit(201)
            )
        ).all()
    )
    if len(ids) > 200:
        raise HTTPException(409, "This Deal exceeds the current sharing file limit")
    files = await authorized_vault_files(
        tenant_id=auth.tenant_id, workspace_id=deal.workspace_id, user_id=auth.user_id, db=session, requested_ids=ids
    )
    return {
        "shares": [_response(share, user) for share, user in rows],
        "colleagues": [
            {
                "user_id": user.id,
                "name": " ".join(str((user.profile or {}).get(k) or "") for k in ("first_name", "last_name")).strip()
                or user.email,
                "email": user.email,
            }
            for user in colleagues[:25]
        ],
        "more_colleagues": len(colleagues) > 25,
        "files": [
            {"file_id": file.id, "name": file.filename, "version": file.version, "basis": file_share_confirmation(file)}
            for file in files
            if file.access_level != "confidential" and file.content_hash
        ],
    }


@router.put("/deals/{deal_id}/sharing", response_model=DealShareResponse)
async def share_deal(
    deal_id: str, body: DealShareRequest, auth: AuthContext = Depends(get_current_user), session=Depends(get_session)
):
    from cyrenza.models import DealRow

    deal = await require_deal_share_manager(session=session, auth=auth, deal_id=deal_id)
    # Serialize the first grant as well as updates/revocation on its existing parent.
    await session.scalar(select(DealRow).where(DealRow.id == deal.id).with_for_update())
    deal = await require_deal_share_manager(session=session, auth=auth, deal_id=deal_id)
    recipient = await session.scalar(
        select(UserRow)
        .where(
            UserRow.id == body.user_id,
            UserRow.tenant_id == auth.tenant_id,
            UserRow.status == "active",
            UserRow.deletion_started_at.is_(None),
        )
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if recipient is None or recipient.id == auth.user_id:
        raise HTTPException(404, "Active firm colleague not found")
    from cyrenza.security.walls import excluded_entity_ids_for_user

    excluded = await excluded_entity_ids_for_user(
        user_id=recipient.id, tenant_id=auth.tenant_id, entity_type="deal", db=session
    )
    if deal.id in excluded:
        raise HTTPException(403, "Firm access restrictions prevent this invitation")
    file_ids = {file.file_id for file in body.files}
    # A concurrent replacement or ACL update must not change what is granted
    # between this check and commit. Use a stable lock order for overlapping sets.
    if file_ids:
        await session.scalars(
            select(VaultFileRow)
            .where(VaultFileRow.tenant_id == auth.tenant_id, VaultFileRow.id.in_(file_ids))
            .order_by(VaultFileRow.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    files = await authorized_vault_files(
        tenant_id=auth.tenant_id,
        workspace_id=deal.workspace_id,
        user_id=auth.user_id,
        db=session,
        requested_ids=sorted(file_ids),
    )
    linked = set(
        (
            await session.scalars(
                select(DealDocumentRow.vault_file_id).where(
                    DealDocumentRow.tenant_id == auth.tenant_id,
                    DealDocumentRow.deal_id == deal_id,
                    DealDocumentRow.vault_file_id.in_(file_ids),
                )
            )
        ).all()
    )
    if {file.id for file in files} != file_ids or linked != file_ids:
        raise HTTPException(403, "Share only available files already attached to this Deal")
    if any(file.access_level == "confidential" or not file.content_hash for file in files):
        raise HTTPException(409, "Confidential or unprocessed evidence cannot be shared")
    selected_basis = {file.file_id: file.basis for file in body.files}
    if any(selected_basis[file.id] != file_share_confirmation(file) for file in files):
        raise HTTPException(409, "A selected file changed. Reload and review the files before sharing")
    share = await session.scalar(
        select(DealShareRow).where(
            DealShareRow.tenant_id == auth.tenant_id,
            DealShareRow.deal_id == deal_id,
            DealShareRow.user_id == recipient.id,
        )
    )
    if (share.version if share else 0) != body.expected_version:
        raise HTTPException(409, "Sharing changed; reload before changing access")
    if share is None:
        share = DealShareRow(
            tenant_id=auth.tenant_id, deal_id=deal_id, user_id=recipient.id, granted_by_user_id=auth.user_id
        )
        session.add(share)
    else:
        share.version += 1
    share.granted_by_user_id = auth.user_id
    share.is_active = True
    share.evidence = [file_share_basis(file) for file in sorted(files, key=lambda file: file.id)]
    await session.flush()
    recipient_files = await authorized_vault_files(
        tenant_id=auth.tenant_id,
        workspace_id=deal.workspace_id,
        user_id=recipient.id,
        db=session,
        requested_ids=sorted(file_ids),
    )
    if {file.id for file in recipient_files} != file_ids:
        raise HTTPException(403, "Firm access restrictions prevent sharing the selected files")
    await log_activity(
        auth, "deal.shared", "deal", deal_id, {"user_id": recipient.id, "file_ids": sorted(file_ids)}, session
    )
    await session.commit()
    await session.refresh(share)
    return _response(share, recipient)


@router.delete("/deals/{deal_id}/sharing/{user_id}", status_code=204)
async def revoke_deal_share(
    deal_id: str, user_id: str, auth: AuthContext = Depends(get_current_user), session=Depends(get_session)
):
    from cyrenza.models import DealRow

    deal = await require_deal_share_manager(session=session, auth=auth, deal_id=deal_id)
    await session.scalar(select(DealRow).where(DealRow.id == deal.id).with_for_update())
    await require_deal_share_manager(session=session, auth=auth, deal_id=deal_id)
    share = await session.scalar(
        select(DealShareRow).where(
            DealShareRow.tenant_id == auth.tenant_id, DealShareRow.deal_id == deal_id, DealShareRow.user_id == user_id
        )
    )
    if share and share.is_active:
        share.is_active = False
        share.version += 1
        await log_activity(auth, "deal.sharing_revoked", "deal", deal_id, {"user_id": user_id}, session)
        await session.commit()
