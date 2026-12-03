"""Artifact endpoints — working material, download, preview and versions."""

import io
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from starlette.datastructures import Headers, UploadFile

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.security.deal_access import require_deal_access
from cyrenza.security.derived_access import require_artifact_evidence_access, visible_artifacts
from cyrenza.vault.safename import content_disposition

router = APIRouter(tags=["artifacts"])


_MIME_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
    "json": "application/json",
    "markdown": "text/markdown",
    "html": "text/html",
    "txt": "text/plain",
}


class ArtifactMetadataResponse(BaseModel):
    artifact_id: str
    conversation_id: str | None = None
    workspace_id: str | None = None
    deal_id: str | None = None
    message_id: str | None = None
    title: str
    format: str
    size_bytes: int
    version: int
    is_latest: bool
    parent_artifact_id: str | None = None
    download_url: str | None = None
    preview_url: str | None = None
    has_preview: bool
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)
    review_status: str
    reviewed_at: datetime | None = None
    review_issues: list[dict[str, Any]] = Field(default_factory=list)


class ArtifactPreviewResponse(BaseModel):
    artifact_id: str
    preview_url: str | None = None
    format: str
    title: str
    has_preview: bool


class ArtifactProvenanceResponse(BaseModel):
    marker_id: str
    ordinal: int
    source_type: str
    chunk_id: str | None = None
    source_file_id: str | None = None
    open_url: str | None = None
    page: int | None = None
    line_range: str | None = None
    quoted_text: str | None = None
    resolution_status: Literal[
        "resolved",
        "chunk_not_found",
        "source_mismatch",
        "validation_skipped",
    ]
    detail: dict[str, Any] | None = None


class ArtifactVersionResponse(BaseModel):
    artifact_id: str
    title: str
    format: str
    version: int
    is_latest: bool
    size_bytes: int
    created_at: datetime
    preview_url: str | None = None


class ArtifactRevisionTransitionResponse(BaseModel):
    from_artifact_id: str
    to_artifact_id: str
    from_version: int
    to_version: int
    size_bytes_delta: int
    quality_score_delta: float
    review_status_transition: str
    review_issue_count_delta: int
    title_changed: bool


class ArtifactRevisionDiffResponse(BaseModel):
    artifact_id: str
    chain_length: int
    transitions: list[ArtifactRevisionTransitionResponse]


class ConversationArtifactResponse(BaseModel):
    artifact_id: str
    title: str
    format: str
    version: int
    size_bytes: int
    download_url: str | None = None
    preview_url: str | None = None
    material_state: str | None = None
    created_at: datetime


class WorkspaceArtifactResponse(BaseModel):
    artifact_id: str
    conversation_id: str | None = None
    workspace_id: str | None = None
    deal_id: str | None = None
    title: str
    format: str
    artifact_type: str | None = None
    audience: str | None = None
    review_status: str
    version: int
    size_bytes: int
    download_url: str | None = None
    preview_url: str | None = None
    created_at: datetime


class WorkspaceArtifactListResponse(BaseModel):
    items: list[WorkspaceArtifactResponse]
    total: int
    limit: int
    offset: int


class ArtifactSaveToVaultRequest(BaseModel):
    folder_id: str | None = Field(None, max_length=36)


class ArtifactSaveToVaultResponse(BaseModel):
    artifact_id: str
    vault_file_id: str
    indexing_status: str
    already_saved: bool


class ArtifactConnectToDealRequest(BaseModel):
    deal_id: str = Field(..., min_length=1, max_length=36)
    instruction: str = Field(..., min_length=3, max_length=12000)


class ArtifactConnectToDealResponse(BaseModel):
    artifact_id: str
    deal_id: str
    deliverable_id: str
    deliverable_version_id: str
    already_promoted: bool


def _content_disposition(disposition: str, filename: str) -> str:
    """Compatibility wrapper for the shared Vault/work-product helper."""
    return content_disposition(disposition, filename)


# ---------------------------------------------------------------------------
# Workspace membership helper for artifact-id endpoints
# ---------------------------------------------------------------------------


async def _artifact_workspace_id(session, artifact, auth) -> str | None:
    """Return the direct workspace scope or derive it from the conversation.

    Deal-native artifacts carry workspace_id directly and do not need a
    synthetic chat conversation. Older artifacts retain the conversation edge.
    """
    await require_artifact_evidence_access(artifact_id=artifact.id, auth=auth, session=session)
    if artifact.workspace_id:
        return artifact.workspace_id
    from cyrenza.models import ConversationRow

    if not artifact.conversation_id:
        return None
    conv = await session.get(ConversationRow, artifact.conversation_id)
    return conv.workspace_id if conv else None


async def _artifact_for_mutation(artifact_id: str, auth: AuthContext, session):
    from cyrenza.models import ArtifactRow

    artifact = await session.get(ArtifactRow, artifact_id)
    if (
        artifact is None
        or artifact.tenant_id != auth.tenant_id
        or artifact.deleted_at is not None
        or not artifact.is_latest
    ):
        raise HTTPException(404, "Artifact not found")
    workspace_id = await _artifact_workspace_id(session, artifact, auth)
    if not workspace_id:
        raise HTTPException(409, "Artifact is not attached to a workspace")
    return artifact, workspace_id


def _require_conversation_working_material(artifact) -> None:
    if (artifact.metadata_ or {}).get("material_state") != ("conversation_working_material"):
        raise HTTPException(
            409,
            "Only conversation working material can use this action",
        )


def _public_artifact_metadata(artifact) -> dict[str, Any]:
    """Return document metadata without internal authority identifiers."""
    return {
        key: value
        for key, value in dict(artifact.metadata_ or {}).items()
        if not key.startswith("_") and key not in {
            "professional_work_promotion", "deal_connection",
            "assistant_effect_receipt", "storage_receipt", "content_sha256",
        }
    }


@router.get(
    "/artifacts/{artifact_id}",
    response_model=ArtifactMetadataResponse,
)
async def get_artifact_metadata(
    artifact_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """
    Return full metadata for a single artifact (frontend "Get one" call).

    The /preview endpoint is intentionally narrower (preview_url + has_preview);
    this endpoint returns the canonical ArtifactMetadata shape the frontend
    binds against in `useArtifacts`.
    """
    from cyrenza.models import ArtifactRow

    artifact = await session.get(ArtifactRow, artifact_id)
    if not artifact or artifact.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Artifact not found")
    if artifact.deleted_at:
        raise HTTPException(404, "Artifact not found")

    # Workspace membership enforcement (derived from artifact's conversation).
    _ws_id = await _artifact_workspace_id(session, artifact, auth)
    await require_workspace_member(_ws_id, auth, session, min_role="viewer")

    return {
        "artifact_id": artifact.id,
        "conversation_id": artifact.conversation_id,
        "workspace_id": artifact.workspace_id,
        "deal_id": artifact.deal_id,
        "message_id": artifact.message_id,
        "title": artifact.title,
        "format": artifact.format,
        "size_bytes": artifact.size_bytes,
        "version": artifact.version,
        "is_latest": artifact.is_latest,
        "parent_artifact_id": artifact.parent_artifact_id,
        "download_url": artifact.download_url,
        "preview_url": artifact.preview_url,
        "has_preview": artifact.preview_url is not None,
        "created_at": artifact.created_at,
        "metadata": _public_artifact_metadata(artifact),
        "review_status": artifact.review_status,
        "reviewed_at": artifact.reviewed_at,
        "review_issues": artifact.review_issues or [],
    }


@router.post(
    "/artifacts/{artifact_id}/save-to-vault",
    response_model=ArtifactSaveToVaultResponse,
)
async def save_artifact_to_vault(
    artifact_id: str,
    body: ArtifactSaveToVaultRequest = Body(
        default_factory=lambda: ArtifactSaveToVaultRequest(folder_id=None),
    ),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Deliberately retain conversation working material in the firm's Vault.

    This does not create a Deal or make the produced document authoritative
    Deal evidence. It creates an ordinary Vault file
    and lets the normal security, ingestion, OCR and indexing pipeline run.
    """
    from cyrenza.models import VaultFileRow
    from cyrenza.observability.task_manager import spawn
    from cyrenza.routers.vault import check_storage_quota
    from cyrenza.security.audit import log_security_event
    from cyrenza.vault.ingestion_task import ingest_vault_file
    from cyrenza.vault.safename import sanitize_filename
    from cyrenza.vault.storage import read_file_bytes, store_file

    artifact, workspace_id = await _artifact_for_mutation(artifact_id, auth, session)
    await require_workspace_member(
        workspace_id,
        auth,
        session,
        min_role="editor",
    )
    _require_conversation_working_material(artifact)
    metadata = dict(artifact.metadata_ or {})
    existing_file_id = str(metadata.get("vault_file_id") or "")
    if existing_file_id:
        existing = await session.get(VaultFileRow, existing_file_id)
        if (
            existing is not None
            and existing.tenant_id == auth.tenant_id
            and existing.workspace_id == workspace_id
            and existing.deleted_at is None
            and existing.is_latest
        ):
            return {
                "artifact_id": artifact.id,
                "vault_file_id": existing.id,
                "indexing_status": existing.indexing_status,
                "already_saved": True,
            }

    await check_storage_quota(auth.tenant_id, session)
    content = await read_file_bytes(artifact.storage_path)
    filename = sanitize_filename(f"{artifact.title}.{artifact.format}")
    upload = UploadFile(
        file=io.BytesIO(content),
        filename=filename,
        headers=Headers(
            {
                "content-type": _MIME_TYPES.get(
                    artifact.format,
                    "application/octet-stream",
                )
            }
        ),
    )
    try:
        stored = await store_file(
            upload,
            tenant_id=auth.tenant_id,
            workspace_id=workspace_id,
            user_id=auth.user_id,
            folder_id=body.folder_id,
            db=session,
        )
    finally:
        await upload.close()

    vault_file = await session.get(VaultFileRow, stored.file_id)
    if vault_file is None:
        raise HTTPException(500, "Vault file was not created")
    vault_file.metadata_ = {
        **dict(vault_file.metadata_ or {}),
        "origin": "conversation_working_material",
        "originating_artifact_id": artifact.id,
        "originating_conversation_id": artifact.conversation_id,
    }
    artifact.metadata_ = {
        **metadata,
        "vault_file_id": vault_file.id,
        "saved_to_vault_at": datetime.now(UTC).isoformat(),
        "saved_to_vault_by_user_id": auth.user_id,
    }
    from cyrenza.vault.storage import ensure_upload_ingestion
    pending = await ensure_upload_ingestion(session, vault_file.id)
    session.add(pending)
    await log_security_event(
        "file.saved_from_working_material",
        auth.tenant_id,
        auth.user_id,
        resource_type="vault_file",
        resource_id=vault_file.id,
        details={"artifact_id": artifact.id, "filename": vault_file.filename},
        db=session,
    )
    await session.commit()
    spawn("vault_ingest_file", ingest_vault_file(pending_id=pending.id))
    return {
        "artifact_id": artifact.id,
        "vault_file_id": vault_file.id,
        "indexing_status": vault_file.indexing_status,
        "already_saved": False,
    }


@router.post(
    "/artifacts/{artifact_id}/connect-to-deal",
    response_model=ArtifactConnectToDealResponse,
)
async def connect_artifact_to_deal(
    artifact_id: str,
    body: ArtifactConnectToDealRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Connect working material to a Deal through an explicit user action.

    The user selects the Deal and supplies the next instruction. The artifact
    then becomes the first version of a governed Deal output. Nothing is
    connected implicitly by the model.
    """
    from cyrenza.cre.production import create_deliverable, create_deliverable_version
    from cyrenza.cre.professional_work import (
        create_professional_work,
        resolve_deal_work_projection,
        transition_professional_work,
    )
    from cyrenza.models import (
        DealProductionDeliverableRow,
        ProductionDeliverableVersionRow,
    )

    artifact, workspace_id = await _artifact_for_mutation(artifact_id, auth, session)
    await require_workspace_member(
        workspace_id,
        auth,
        session,
        min_role="editor",
    )
    deal = await require_deal_access(
        deal_id=body.deal_id,
        auth=auth,
        session=session,
        min_role="editor",
        allow_archived=False,
        expected_workspace_id=workspace_id,
    )

    promotion = dict((artifact.metadata_ or {}).get("deal_connection") or {})
    if promotion.get("deal_id") == deal.id:
        work = await resolve_deal_work_projection(
            session,
            deal=deal,
            professional_work_id=str(promotion.get("authority_assignment_id") or ""),
        )
        deliverable = await session.get(
            DealProductionDeliverableRow,
            promotion.get("deliverable_id"),
        )
        version = await session.get(
            ProductionDeliverableVersionRow,
            promotion.get("deliverable_version_id"),
        )
        if work is not None and deliverable is not None and version is not None:
            return {
                "artifact_id": artifact.id,
                "deal_id": deal.id,
                "deliverable_id": deliverable.id,
                "deliverable_version_id": version.id,
                "already_promoted": True,
            }
    _require_conversation_working_material(artifact)
    if artifact.deal_id and artifact.deal_id != deal.id:
        raise HTTPException(409, "Artifact is already governed by another Deal")

    artifact.workspace_id = workspace_id
    artifact.deal_id = deal.id
    work = await create_professional_work(
        session,
        deal=deal,
        user_id=auth.user_id,
        assignment_type="other_cre_work",
        subject_type="deal",
        title=artifact.title,
        purpose=body.instruction,
        instructions=body.instruction,
        scope={
            "origin": "conversation_working_material",
            "originating_artifact_id": artifact.id,
            "originating_conversation_id": artifact.conversation_id,
        },
        expected_outputs=[artifact.artifact_type or artifact.format],
        owner_user_id=auth.user_id,
    )
    deliverable = await create_deliverable(
        session,
        deal=deal,
        user_id=auth.user_id,
        professional_work_id=work.id,
        deliverable_type=artifact.artifact_type or "working_document",
        title=artifact.title,
        evidence_class="client_evidence",
        evaluation_mode="live",
        scope={
            "purpose": body.instruction,
            "originating_artifact_id": artifact.id,
        },
        exclusions=[],
        responsibility_boundary={
            "cyrenza": "Produce and validate the reviewable work.",
            "client": "Provide institutional judgment and final authority.",
        },
        acceptance_requirements=None,
        source_cutoff_at=None,
        due_at=None,
        responsible_user_id=auth.user_id,
    )
    version = await create_deliverable_version(
        session,
        deliverable=deliverable,
        user_id=auth.user_id,
        artifact=artifact,
        output_context={
            "origin": "conversation_working_material",
            "instruction": body.instruction,
        },
        policy_version_ids=[],
        production_metadata={"promoted_by_user_id": auth.user_id},
        change_summary="Working material continued as Professional Work",
        produced_by="cyrenza",
        submit_for_review=False,
    )
    await transition_professional_work(
        session,
        work=work,
        deal=deal,
        user_id=auth.user_id,
        status="in_progress",
        change_summary="Working material promoted by the user",
    )
    artifact.metadata_ = {
        **dict(artifact.metadata_ or {}),
        "material_state": "deal_connected",
        "connected_to_deal": True,
        "deal_connection": {
            "deal_id": deal.id,
            "authority_assignment_id": work.id,
            "deliverable_id": deliverable.id,
            "deliverable_version_id": version.id,
            "promoted_at": datetime.now(UTC).isoformat(),
            "promoted_by_user_id": auth.user_id,
        },
    }
    await session.commit()
    return {
        "artifact_id": artifact.id,
        "deal_id": deal.id,
        "deliverable_id": deliverable.id,
        "deliverable_version_id": version.id,
        "already_promoted": False,
    }


@router.get("/artifacts/{artifact_id}/download")
async def download_artifact(
    artifact_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Download artifact as file attachment."""
    from cyrenza.models import ArtifactRow
    from cyrenza.vault.storage import read_file_bytes

    artifact = await session.get(ArtifactRow, artifact_id)
    if not artifact or artifact.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Artifact not found")
    if artifact.deleted_at:
        raise HTTPException(404, "Artifact not found")

    # Workspace membership enforcement (derived from artifact's conversation).
    _ws_id = await _artifact_workspace_id(session, artifact, auth)
    await require_workspace_member(_ws_id, auth, session, min_role="viewer")

    content = await read_file_bytes(artifact.storage_path)
    content_type = _MIME_TYPES.get(artifact.format, "application/octet-stream")
    filename = f"{artifact.title}.{artifact.format}"

    return Response(
        content=content,
        media_type=content_type,
        headers={"Content-Disposition": _content_disposition("attachment", filename)},
    )


@router.get("/artifacts/{artifact_id}/view")
async def view_artifact(
    artifact_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """
    Serve artifact in its ORIGINAL format for inline viewing in the browser.

    Returns the full artifact with `Content-Disposition: inline` so the browser
    (for PDFs) or the frontend (for DOCX/XLSX/markdown/etc) can render it
    natively without triggering a download.

    No format conversion is performed — the frontend is responsible for
    rendering DOCX/XLSX using a client-side viewer library
    (e.g. docx-preview, mammoth.js, sheetjs) or its own UI.
    """
    from cyrenza.models import ArtifactRow
    from cyrenza.vault.storage import read_file_bytes

    artifact = await session.get(ArtifactRow, artifact_id)
    if not artifact or artifact.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Artifact not found")
    if artifact.deleted_at:
        raise HTTPException(404, "Artifact not found")

    # Workspace membership enforcement (derived from artifact's conversation).
    _ws_id = await _artifact_workspace_id(session, artifact, auth)
    await require_workspace_member(_ws_id, auth, session, min_role="viewer")

    content = await read_file_bytes(artifact.storage_path)
    content_type = _MIME_TYPES.get(artifact.format, "application/octet-stream")
    filename = f"{artifact.title}.{artifact.format}"

    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Content-Disposition": _content_disposition("inline", filename),
            "X-Frame-Options": "SAMEORIGIN",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.get(
    "/artifacts/{artifact_id}/provenance",
    response_model=list[ArtifactProvenanceResponse],
)
async def get_artifact_provenance(
    artifact_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """The artifact's citation register — one row per marker, in render
    order. 2026-06-10: added for the FE citation viewer (hover a footnote
    → see the source file / page / quoted text / validation status). The
    rows have existed since migration 032; this is the first read surface.
    """
    from cyrenza.models import ArtifactProvenanceRow, ArtifactRow

    artifact = await session.get(ArtifactRow, artifact_id)
    if not artifact or artifact.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Artifact not found")
    if artifact.deleted_at:
        raise HTTPException(404, "Artifact not found")
    _ws_id = await _artifact_workspace_id(session, artifact, auth)
    await require_workspace_member(_ws_id, auth, session, min_role="viewer")

    stmt = (
        select(ArtifactProvenanceRow)
        .where(
            ArtifactProvenanceRow.artifact_id == artifact_id,
            ArtifactProvenanceRow.tenant_id == auth.tenant_id,
        )
        .order_by(ArtifactProvenanceRow.ordinal.asc())
    )
    result = await session.execute(stmt)
    return [
        {
            "marker_id": r.marker_id,
            "ordinal": r.ordinal,
            "source_type": r.source_type,
            "chunk_id": r.chunk_id,
            "source_file_id": r.source_file_id,
            "open_url": (f"/v1/vault/files/{r.source_file_id}/signed-url" if r.source_file_id else None),
            "page": r.page,
            "line_range": r.line_range,
            "quoted_text": r.quoted_text,
            "resolution_status": r.resolution_status,
            "detail": getattr(r, "provenance_detail", None),
        }
        for r in result.scalars().all()
    ]


@router.get(
    "/artifacts/{artifact_id}/preview",
    response_model=ArtifactPreviewResponse,
)
async def get_artifact_preview(
    artifact_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Get preview URL for an artifact."""
    from cyrenza.models import ArtifactRow

    artifact = await session.get(ArtifactRow, artifact_id)
    if not artifact or artifact.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Artifact not found")

    # Workspace membership enforcement (derived from artifact's conversation).
    _ws_id = await _artifact_workspace_id(session, artifact, auth)
    await require_workspace_member(_ws_id, auth, session, min_role="viewer")

    # The stored preview_url is a vault-download URL that only serves
    # registered VaultFileRow files — NOT preview artifacts — so an <img>
    # (or even an authed fetch) 404s on it. Inline the preview instead so
    # the card can render it directly, with no second cross-origin/authed
    # request:
    #   * preview.png (docx/xlsx/pptx/pdf page image) → base64 data URL
    #   * preview.txt (text-format snippet)           → the snippet text
    # The FE card treats a data:image URL as a thumbnail and any other
    # non-URL string as snippet text.
    preview_url = artifact.preview_url
    if preview_url:
        try:
            from cyrenza.vault.storage import read_file_bytes

            base = f"artifacts/{artifact.tenant_id}/{artifact_id}"
            if "preview.png" in preview_url:
                raw = await read_file_bytes(f"{base}/preview.png")
                if raw:
                    import base64

                    preview_url = "data:image/png;base64," + base64.b64encode(raw).decode()
            elif "preview.txt" in preview_url:
                raw = await read_file_bytes(f"{base}/preview.txt")
                if raw:
                    preview_url = raw.decode("utf-8", errors="replace").strip()[:400]
        # rationale: preview inline best-effort; fall back to the stored URL
        except Exception:
            pass

    return {
        "artifact_id": artifact_id,
        "preview_url": preview_url,
        "format": artifact.format,
        "title": artifact.title,
        "has_preview": artifact.preview_url is not None,
    }


@router.delete("/artifacts/{artifact_id}", status_code=204)
async def delete_artifact(
    artifact_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Soft-delete an artifact. Retained for 30 days."""
    from cyrenza.models import ArtifactRow

    artifact = await session.get(ArtifactRow, artifact_id)
    if not artifact or artifact.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Artifact not found")

    # Workspace membership enforcement (derived from artifact's conversation).
    _ws_id = await _artifact_workspace_id(session, artifact, auth)
    await require_workspace_member(_ws_id, auth, session, min_role="editor")
    if artifact.deleted_at:
        return  # Already deleted

    from cyrenza.security.artifact_retention import require_artifact_retention_release
    from cyrenza.vault.trash import EvidenceRetentionError

    await require_artifact_evidence_access(artifact_id=artifact_id, auth=auth, session=session)
    await session.refresh(artifact, with_for_update=True)
    try:
        await require_artifact_retention_release(session, artifact)
    except EvidenceRetentionError as exc:
        raise HTTPException(409, str(exc)) from exc
    artifact.deleted_at = datetime.now(UTC)
    await session.commit()


@router.get(
    "/artifacts/{artifact_id}/versions",
    response_model=list[ArtifactVersionResponse],
)
async def list_artifact_versions(
    artifact_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List all versions of an artifact."""
    from sqlalchemy import or_

    from cyrenza.models import ArtifactRow

    artifact = await session.get(ArtifactRow, artifact_id)
    if not artifact or artifact.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Artifact not found")

    # Workspace membership enforcement (derived from artifact's conversation).
    _ws_id = await _artifact_workspace_id(session, artifact, auth)
    await require_workspace_member(_ws_id, auth, session, min_role="viewer")

    # Collect all version IDs by walking the chain
    all_ids = {artifact_id}
    current = artifact
    while current.parent_artifact_id:
        all_ids.add(current.parent_artifact_id)
        current = await session.get(ArtifactRow, current.parent_artifact_id)
        if not current:
            break

    stmt = (
        select(ArtifactRow)
        .where(
            ArtifactRow.tenant_id == auth.tenant_id,
            or_(
                ArtifactRow.id.in_(all_ids),
                ArtifactRow.parent_artifact_id.in_(all_ids),
            ),
        )
        .order_by(ArtifactRow.version.desc())
    )
    result = await session.execute(stmt)

    return [
        {
            "artifact_id": a.id,
            "title": a.title,
            "format": a.format,
            "version": a.version,
            "is_latest": a.is_latest,
            "size_bytes": a.size_bytes,
            "created_at": a.created_at,
            "preview_url": a.preview_url,
        }
        for a in await visible_artifacts(result.scalars().all(), auth=auth, session=session)
    ]


@router.get(
    "/artifacts/{artifact_id}/revisions-diff",
    response_model=ArtifactRevisionDiffResponse,
)
async def artifact_revisions_diff(
    artifact_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """T12.P5 — walk the artifact's parent chain and return one
    diff entry per (parent, child) transition. Each entry carries:

      * size_bytes_delta
      * quality_score_delta
      * review_status_transition (e.g. ``"failed → passed"``)
      * review_issue_count_delta (difference in total issues)
      * title_changed (bool)

    Useful for FE "view what changed between retries" widgets.
    Cross-tenant access is denied by filtering on tenant_id."""
    from cyrenza.models import ArtifactRow

    head = await session.get(ArtifactRow, artifact_id)
    if not head or head.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Artifact not found")

    # Workspace membership enforcement (derived from artifact's conversation).
    _ws_id = await _artifact_workspace_id(session, head, auth)
    await require_workspace_member(_ws_id, auth, session, min_role="viewer")

    chain: list[ArtifactRow] = [head]
    current = head
    while current.parent_artifact_id:
        parent = await session.get(ArtifactRow, current.parent_artifact_id)
        if not parent or parent.tenant_id != auth.tenant_id:
            break
        await require_artifact_evidence_access(artifact_id=parent.id, auth=auth, session=session)
        chain.append(parent)
        current = parent
    chain.reverse()  # oldest first

    def _issue_count(a) -> int:
        return len(a.review_issues or [])

    transitions: list[dict] = []
    for i in range(1, len(chain)):
        prev = chain[i - 1]
        cur = chain[i]
        prev_status = (prev.review_status or "not_reviewed").lower()
        cur_status = (cur.review_status or "not_reviewed").lower()
        transitions.append(
            {
                "from_artifact_id": prev.id,
                "to_artifact_id": cur.id,
                "from_version": prev.version,
                "to_version": cur.version,
                "size_bytes_delta": (cur.size_bytes or 0) - (prev.size_bytes or 0),
                "quality_score_delta": ((cur.quality_score or 0.0) - (prev.quality_score or 0.0)),
                "review_status_transition": (
                    f"{prev_status} → {cur_status}" if prev_status != cur_status else prev_status
                ),
                "review_issue_count_delta": (_issue_count(cur) - _issue_count(prev)),
                "title_changed": (prev.title or "") != (cur.title or ""),
            }
        )
    return {
        "artifact_id": artifact_id,
        "chain_length": len(chain),
        "transitions": transitions,
    }


@router.get(
    "/conversations/{conversation_id}/artifacts",
    response_model=list[ConversationArtifactResponse],
)
async def list_conversation_artifacts(
    conversation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List all artifacts in a conversation."""
    from cyrenza.models import ArtifactRow, ConversationRow

    # Workspace membership enforcement — derive workspace from conversation.
    conv = await session.get(ConversationRow, conversation_id)
    if not conv or conv.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Conversation not found")
    await require_workspace_member(
        conv.workspace_id,
        auth,
        session,
        min_role="viewer",
    )

    stmt = (
        select(ArtifactRow)
        .where(
            ArtifactRow.conversation_id == conversation_id,
            ArtifactRow.tenant_id == auth.tenant_id,
            ArtifactRow.deleted_at.is_(None),
            ArtifactRow.is_latest == True,  # noqa: E712
        )
        .order_by(ArtifactRow.created_at.desc())
    )
    result = await session.execute(stmt)

    return [
        {
            "artifact_id": a.id,
            "title": a.title,
            "format": a.format,
            "version": a.version,
            "size_bytes": a.size_bytes,
            "download_url": a.download_url,
            "preview_url": a.preview_url,
            "material_state": (a.metadata_ or {}).get("material_state"),
            "created_at": a.created_at,
        }
        for a in await visible_artifacts(result.scalars().all(), auth=auth, session=session)
    ]


# ---------------------------------------------------------------------------
# G6 (Phase 12 prep) — workspace-level cross-conversation artifact discovery
# ---------------------------------------------------------------------------
# Anchor customers think in workspace terms ("show me all CMAs we did this
# quarter"), not conversation terms. The per-conversation endpoint above is
# enough for in-chat retrieval; this one surfaces the workspace-level catalog.
#
# Permission model:
#   * Same tenant required, else 404 (hides cross-tenant existence).
#   * Personal workspace: only the owner can list (else 403).
#   * Shared workspace: owner OR a row in WorkspaceMemberRow can list (else 403).
#
# Filters: artifact_type, audience, format, created_after, created_before.
# Pagination: limit (capped at 200) + offset.
# Visibility: deleted_at IS NULL AND is_latest == True (matches the per-
# conversation endpoint's contract).


@router.get(
    "/workspaces/{workspace_id}/artifacts",
    response_model=WorkspaceArtifactListResponse,
)
async def list_workspace_artifacts(
    workspace_id: str,
    artifact_type: str | None = Query(default=None),
    audience: str | None = Query(default=None),
    format: str | None = Query(default=None),
    created_after: datetime | None = Query(default=None),
    created_before: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List every artifact scoped directly or through chat to a workspace.

    Deal-native artifacts carry workspace_id directly. Historical and chat-
    generated artifacts continue to resolve through their conversation.
    """
    from cyrenza.workspaces.queries import list_workspace_artifact_rows

    # Workspace membership enforcement (read-only — VIEWER suffices to
    # list artifacts you didn't create yourself within the workspace).
    # Replaces the inline owner-or-member-row check that shipped with
    # G6 — same logic, but routed through the canonical helper so the
    # tenant-admin bypass + role enforcement land here too.
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")

    artifacts, total = await list_workspace_artifact_rows(
        session,
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        artifact_type=artifact_type,
        audience=audience,
        format=format,
        created_after=created_after,
        created_before=created_before,
        limit=limit,
        offset=offset,
        auth=auth,
    )

    return {
        "items": [
            {
                "artifact_id": a.id,
                "conversation_id": a.conversation_id,
                "workspace_id": a.workspace_id,
                "deal_id": a.deal_id,
                "title": a.title,
                "format": a.format,
                "artifact_type": a.artifact_type,
                "audience": a.audience,
                "review_status": a.review_status,
                "version": a.version,
                "size_bytes": a.size_bytes,
                "download_url": a.download_url,
                "preview_url": a.preview_url,
                "created_at": a.created_at,
            }
            for a in artifacts
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


# ---------------------------------------------------------------------------
# NOTE (2026-07-02): the Tranche-10 'provenance endpoint' that lived here was a
# DUPLICATE registration of GET /artifacts/{artifact_id}/provenance — the
# 2026-06-10 handler above registers first, so FastAPI never served this one
# (dead for three weeks). Deleted per principle #1 (if it doesn't run, it
# doesn't exist). Its richer payload (review_status + review_issues +
# short_ref) can be folded into the LIVE handler deliberately if the FE
# sources drawer needs it.
# ---------------------------------------------------------------------------
