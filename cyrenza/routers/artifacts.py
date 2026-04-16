"""Artifact endpoints — download, preview, delete, versions."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select

from cyrenza.app_deps import get_current_user, get_session, AuthContext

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


@router.get("/artifacts/{artifact_id}")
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

    return {
        "artifact_id": artifact.id,
        "conversation_id": artifact.conversation_id,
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
        "metadata": artifact.metadata_ or {},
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

    content = await read_file_bytes(artifact.storage_path)
    content_type = _MIME_TYPES.get(artifact.format, "application/octet-stream")
    filename = f"{artifact.title}.{artifact.format}"

    return Response(
        content=content,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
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

    content = await read_file_bytes(artifact.storage_path)
    content_type = _MIME_TYPES.get(artifact.format, "application/octet-stream")
    filename = f"{artifact.title}.{artifact.format}"

    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "X-Frame-Options": "SAMEORIGIN",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.get("/artifacts/{artifact_id}/preview")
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

    return {
        "artifact_id": artifact_id,
        "preview_url": artifact.preview_url,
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
    if artifact.deleted_at:
        return  # Already deleted

    artifact.deleted_at = datetime.now(timezone.utc)
    await session.commit()


@router.get("/artifacts/{artifact_id}/versions")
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
            "artifact_id": a.id, "title": a.title, "format": a.format,
            "version": a.version, "is_latest": a.is_latest,
            "size_bytes": a.size_bytes, "created_at": a.created_at,
            "preview_url": a.preview_url,
        }
        for a in result.scalars().all()
        if not a.deleted_at
    ]


@router.get("/conversations/{conversation_id}/artifacts")
async def list_conversation_artifacts(
    conversation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List all artifacts in a conversation."""
    from cyrenza.models import ArtifactRow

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
            "artifact_id": a.id, "title": a.title, "format": a.format,
            "version": a.version, "size_bytes": a.size_bytes,
            "download_url": a.download_url, "preview_url": a.preview_url,
            "created_at": a.created_at,
        }
        for a in result.scalars().all()
    ]


# ---------------------------------------------------------------------------
# Tranche 10 10B — provenance endpoint
# ---------------------------------------------------------------------------


@router.get("/artifacts/{artifact_id}/provenance")
async def get_artifact_provenance(
    artifact_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the full provenance map for an artifact.

    Used by the FE's sources drawer to render every cited source
    inline alongside the rendered artifact. Tenant-scoped — a user
    can only retrieve provenance for their tenant's artifacts.
    """
    from cyrenza.models import ArtifactProvenanceRow, ArtifactRow

    artifact = await session.get(ArtifactRow, artifact_id)
    if artifact is None or artifact.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Artifact not found")
    if artifact.deleted_at is not None:
        raise HTTPException(404, "Artifact not found")

    stmt = (
        select(ArtifactProvenanceRow)
        .where(
            ArtifactProvenanceRow.artifact_id == artifact_id,
            ArtifactProvenanceRow.tenant_id == auth.tenant_id,
        )
        .order_by(ArtifactProvenanceRow.ordinal)
    )
    rows = list((await session.execute(stmt)).scalars().all())

    return {
        "artifact_id": artifact_id,
        "review_status": artifact.review_status,
        "reviewed_by": artifact.reviewed_by,
        "review_issues": artifact.review_issues or [],
        "provenance": [
            {
                "marker_id": r.marker_id,
                "ordinal": r.ordinal,
                "short_ref": str(r.ordinal + 1),
                "chunk_id": r.chunk_id,
                "source_file_id": r.source_file_id,
                "source_type": r.source_type,
                "page": r.page,
                "line_range": r.line_range,
                "quoted_text": r.quoted_text,
            }
            for r in rows
        ],
    }
