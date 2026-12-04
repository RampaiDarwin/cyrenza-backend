"""Opaque citation-handle resolution endpoint.

The FE never receives raw ``chunk_id`` / ``source_file_id`` values on
the wire (see :mod:`cyrenza.security.citation_handle`). To open a
cited source it presents the opaque ``handle`` it got from the
``citation_delta`` SSE frame or ``MessageOut.citations`` array to
the endpoint below, which verifies the HMAC, confirms the handle's
tenant matches the caller's, and returns a tenant-signed download
URL (with ``#page=N`` fragment when applicable).

Threat model
------------
* Forged handle  → HMAC mismatch → 404.
* Cross-tenant handle → tenant claim mismatch → 404 (identical
  response to "doesn't exist" so existence isn't probeable).
* Handle for a file the caller can't read (workspace ACL / wall /
  soft-delete) → 404 (resolution refuses to bypass the existing
  vault read gate).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.security.citation_handle import verify_citation_handle

router = APIRouter(tags=["citations"])


@router.get("/citations/{handle}/preview-url")
async def resolve_citation_handle(
    handle: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, object]:
    """Resolve an opaque citation handle to a deep-link preview URL.

    Returns ``{filename, page, preview_url, section_path?}``. A
    forged / cross-tenant / unresolvable handle returns ``404 Not
    Found`` — same response shape so handle existence cannot be
    probed.
    """
    payload = verify_citation_handle(handle, expected_tenant=auth.tenant_id)
    if not payload:
        raise HTTPException(status_code=404, detail="Citation not found")
    kind = payload.get("k", "")
    if kind != "prov":
        # WEB / FACT carry their URL / identifier directly on the
        # wire today — no resolution needed. The endpoint exists for
        # the PROV / vault case where the file_id is tenant-private.
        raise HTTPException(
            status_code=400,
            detail="Resolution only supports PROV citations",
        )
    source_file_id = str(payload.get("f") or "")
    page = int(payload.get("p") or 0)
    if not source_file_id:
        raise HTTPException(status_code=404, detail="Citation not found")

    # Resolve through the same membership, ACL and relationship-aware wall
    # boundary as Vault and Assistant retrieval. Citations may point to an
    # older exact source version, so ``latest_only`` deliberately remains
    # false.
    from cyrenza.vault.acl import authorized_vault_file
    file_row = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=source_file_id,
        db=session,
        latest_only=False,
        tenant_role=auth.role,
    )
    if not file_row:
        raise HTTPException(status_code=404, detail="Citation not found")

    from cyrenza.vault.storage import get_download_url
    base_url = await get_download_url(
        file_row.storage_path, backend=file_row.storage_backend,
    )
    preview_url = f"{base_url}#page={page}" if page else base_url
    return {
        "filename": file_row.filename,
        "page": page,
        "preview_url": preview_url,
    }


__all__ = ["router"]
