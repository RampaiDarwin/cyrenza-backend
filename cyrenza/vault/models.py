"""
Vault domain models. Lightweight — the ORM model is in models.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class FileUploadResult:
    file_id: str
    filename: str
    document_type: str
    size_bytes: int
    storage_path: str
    # Tranche 4: ``folder_id`` is the canonical identifier; ``folder``
    # (the materialised path) is kept for one release as a display
    # convenience for the response builder.
    folder_id: str | None = None
    folder: str | None = None  # derived from folder_id's path
    created_at: datetime | None = None
    deal_id: str | None = None
    deal_document_id: str | None = None
    document_kind: str | None = None
    security_status: str = "pending"
