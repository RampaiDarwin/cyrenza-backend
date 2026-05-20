"""File / drive connectors (Phase H.5 batch 2 — 2026-05-16).

Google Drive / OneDrive / SharePoint OneDrive / Box share the same
conceptual model:

  * Authenticate via OAuth2 (provider-specific scopes).
  * Page through file metadata (drive listings, document libraries).
  * Download each file's bytes.
  * Classify each file by owner direction relative to the firm's
    domain — files the firm owns are work product; files external
    parties shared with the firm are received material.

The shared logic (classification heuristic, pagination orchestration,
classification → ``firm_knowledge_class`` mapping) lives in
:mod:`cyrenza.connectors.drive._file_base`. Per-provider
implementations stay focused on the provider's API + pagination
shape.
"""

from cyrenza.connectors.drive._file_base import (
    FileConnectorBase,
    NormalisedFile,
    classify_file_ownership,
)
from cyrenza.connectors.drive.google_drive import GoogleDriveConnector
from cyrenza.connectors.drive.onedrive import OneDriveConnector

__all__ = [
    "FileConnectorBase",
    "GoogleDriveConnector",
    "NormalisedFile",
    "OneDriveConnector",
    "classify_file_ownership",
]
