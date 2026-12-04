"""Typed Pydantic schemas for the vault upload endpoints (Tranche 4).

Replaces the previous ``request.form()`` + string-juggling pattern
with explicit FastAPI ``Form()`` declarations that surface in the
OpenAPI spec. A frontend that sends ``folderId`` (camelCase) or
``folder_path`` (legacy) now gets a clean ``422 Unprocessable Entity``
from Pydantic — instead of the request silently succeeding while the
file lands at workspace root.

These models are imported by both the single and bulk upload routes
in ``cyrenza/routers/vault.py``.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class VaultUploadResponse(BaseModel):
    """Successful upload response. Strict shape (no extras)."""
    model_config = ConfigDict(extra="forbid")

    file_id: str
    filename: str
    document_type: str
    size_bytes: int
    folder_id: str | None = None
    # Materialised path of the destination folder (or "/" for root).
    # Frontend can render this as a breadcrumb without round-tripping
    # to the folders endpoint.
    folder_path: str
    storage_path: str
    created_at: datetime
    deal_id: str | None = None
    deal_document_id: str | None = None
    document_kind: str | None = None


class VaultBulkUploadResult(BaseModel):
    file_id: str
    filename: str
    document_type: str
    size_bytes: int
    status: str  # "uploaded" | "skipped"


class VaultBulkUploadError(BaseModel):
    filename: str
    error: str


class VaultBulkUploadResponse(BaseModel):
    """Bulk upload response. ``results`` is one entry per successful
    file; ``errors`` is one entry per failed file. Both arrays may be
    populated for partial-success requests."""
    model_config = ConfigDict(extra="forbid")

    uploaded: int
    failed: int
    results: list[VaultBulkUploadResult]
    errors: list[VaultBulkUploadError]
