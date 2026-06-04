"""Phase H.5 batch 2 (2026-05-16) — file connector tests.

Covers:

  1. ``classify_file_ownership`` heuristic — owner direction
     relative to firm domains maps to firm_authored_legacy /
     firm_received / unclassified.
  2. NormalisedFile.doc_type() recognises common MIME + filename
     extensions.
  3. Base-class sync orchestration drives per-file classification +
     accumulates per-class counts on SyncResult.source_metadata.
  4. Google Drive + OneDrive connector metadata shape.
  5. Connector registry includes both.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from unittest.mock import patch

import pytest

from cyrenza.connectors.base import ConnectorContext, SyncOptions
from cyrenza.connectors.drive._file_base import (
    FileConnectorBase,
    NormalisedFile,
    classify_file_ownership,
)
from cyrenza.connectors.drive.google_drive import GoogleDriveConnector
from cyrenza.connectors.drive.onedrive import OneDriveConnector
from cyrenza.knowledge.policies import FirmKnowledgeClass

# ---------------------------------------------------------------------------
# Ownership classification.
# ---------------------------------------------------------------------------


def test_classify_firm_owned_when_owner_domain_matches_firm():
    own = classify_file_ownership(
        owner_email="partner@cyrenza.com",
        firm_domains=["cyrenza.com"],
    )
    assert own.direction == "firm_owned"
    assert own.firm_knowledge_class == (
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value
    )
    assert own.owner_domain == "cyrenza.com"


def test_classify_firm_received_when_owner_is_external():
    own = classify_file_ownership(
        owner_email="counterparty@external.co",
        firm_domains=["cyrenza.com"],
    )
    assert own.direction == "firm_received"
    assert own.firm_knowledge_class == (
        FirmKnowledgeClass.FIRM_RECEIVED.value
    )


def test_classify_unknown_when_no_owner_email():
    """No owner info on a file (system metadata missing) → falls
    back to UNCLASSIFIED so the auto-classifier picks it up on ingest."""
    own = classify_file_ownership(
        owner_email=None, firm_domains=["cyrenza.com"],
    )
    assert own.direction == "unknown"
    assert own.firm_knowledge_class == (
        FirmKnowledgeClass.UNCLASSIFIED.value
    )


def test_classify_handles_messy_email_with_name():
    """Real Drive APIs sometimes include the display name in the
    email field for the picker; the helper should extract just the
    domain."""
    own = classify_file_ownership(
        owner_email='"Partner Name" <partner@cyrenza.com>',
        firm_domains=["cyrenza.com"],
    )
    assert own.direction == "firm_owned"


def test_classify_empty_firm_domains_falls_back_to_external():
    """Tenant hasn't configured firm domains yet — external owner
    treated as firm_received (file is in the firm user's listing
    so presence implies access)."""
    own = classify_file_ownership(
        owner_email="anyone@external.co", firm_domains=[],
    )
    assert own.direction == "firm_received"


# ---------------------------------------------------------------------------
# NormalisedFile.doc_type.
# ---------------------------------------------------------------------------


def test_doc_type_recognises_common_mimes_and_extensions():
    cases = [
        (("application/pdf", "x.pdf"), "pdf"),
        (("application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          "memo.docx"), "docx"),
        (("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          "model.xlsx"), "xlsx"),
        (("text/csv", "data.csv"), "csv"),
        (("text/html", "report.html"), "html"),
        (("application/json", "config.json"), "json"),
        (("text/markdown", "notes.md"), "markdown"),
        (("text/plain", "x.txt"), "txt"),
        (("", "doc-with-no-mime.docx"), "docx"),
    ]
    for (mime, name), expected in cases:
        nf = NormalisedFile(
            file_id="x", name=name, mime_type=mime, content_bytes=b"",
        )
        assert nf.doc_type() == expected, (
            f"doc_type({mime!r}, {name!r}) → {nf.doc_type()}, expected {expected}"
        )


# ---------------------------------------------------------------------------
# Base-class sync orchestration.
# ---------------------------------------------------------------------------


class _StubFileConnector(FileConnectorBase):
    """Minimal concrete FileConnectorBase for orchestration tests."""

    @property
    def connector_type(self) -> str:
        return "stub_drive"

    @property
    def display_name(self) -> str:
        return "Stub Drive"

    @property
    def auth_method(self) -> str:
        return "api_key"

    async def authenticate(self, credentials, ctx):
        return True

    async def test_connection(self, ctx):
        from cyrenza.connectors.base import ConnectionStatus
        return ConnectionStatus(connected=True)

    async def list_resources(self, ctx):
        return []

    async def _authenticated_user_email(self, ctx):
        return "partner@cyrenza.com"

    async def _fetch_files(
        self, ctx, *, since=None, resource_ids=None,
    ) -> AsyncIterator[NormalisedFile]:
        yield NormalisedFile(
            file_id="f1", name="firm-memo.pdf",
            mime_type="application/pdf",
            content_bytes=b"%PDF-1.4 firm memo",
            owner_email="partner@cyrenza.com",
        )
        yield NormalisedFile(
            file_id="f2", name="opposing-draft.docx",
            mime_type=(
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            ),
            content_bytes=b"PK opposing draft",
            owner_email="opposing-counsel@external.co",
        )
        yield NormalisedFile(
            file_id="f3", name="unknown-owner.pdf",
            mime_type="application/pdf",
            content_bytes=b"%PDF mystery",
            owner_email=None,
        )


@pytest.mark.asyncio
async def test_base_class_sync_classifies_each_file_and_records_counts():
    """3 files → 3 stage calls, each with the correct
    firm_knowledge_class derived from the owner heuristic."""
    connector = _StubFileConnector()
    ctx = ConnectorContext(
        tenant_id="t", workspace_id="w", user_id="u",
        db=None, redis=None,
    )
    captured: list[dict] = []

    async def _fake_store_and_ingest(**kwargs):
        captured.append({
            "filename": kwargs.get("filename"),
            "firm_knowledge_class": kwargs.get("firm_knowledge_class"),
            "provenance_source": kwargs.get("provenance_source"),
            "source_connector": kwargs.get("source_connector"),
            "doc_type": kwargs.get("doc_type"),
        })
        return f"fake-file-{len(captured)}"

    with patch(
        "cyrenza.vault.ingestion_task.store_and_ingest",
        _fake_store_and_ingest,
    ):
        result = await connector.sync(ctx, SyncOptions())

    assert result.files_synced == 3
    assert result.files_failed == 0
    assert len(captured) == 3
    classes_by_file = {
        c["filename"]: c["firm_knowledge_class"] for c in captured
    }
    assert classes_by_file["firm-memo.pdf"] == (
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value
    )
    assert classes_by_file["opposing-draft.docx"] == (
        FirmKnowledgeClass.FIRM_RECEIVED.value
    )
    assert classes_by_file["unknown-owner.pdf"] == (
        FirmKnowledgeClass.UNCLASSIFIED.value
    )

    # provenance_source on every stage call.
    for c in captured:
        assert c["provenance_source"] == "connector_sync"
        assert c["source_connector"] == "stub_drive"
    # doc_type derives from extension/mime.
    by_name = {c["filename"]: c["doc_type"] for c in captured}
    assert by_name["firm-memo.pdf"] == "pdf"
    assert by_name["opposing-draft.docx"] == "docx"

    counts = result.source_metadata.get("per_class_counts") or {}
    assert counts == {
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value: 1,
        FirmKnowledgeClass.FIRM_RECEIVED.value: 1,
        FirmKnowledgeClass.UNCLASSIFIED.value: 1,
    }
    assert result.source_metadata.get("firm_domains") == ["cyrenza.com"]


# ---------------------------------------------------------------------------
# Connector metadata + registry.
# ---------------------------------------------------------------------------


def test_google_drive_connector_metadata_shape():
    c = GoogleDriveConnector()
    assert c.connector_type == "google_drive"
    assert "Google" in c.display_name
    assert c.auth_method == "oauth2"
    assert "drive.readonly" in str(c.required_scopes)
    assert "legal" in c.industries
    assert "finance" in c.industries


def test_onedrive_connector_metadata_shape():
    c = OneDriveConnector()
    assert c.connector_type == "onedrive"
    assert "OneDrive" in c.display_name
    assert c.auth_method == "oauth2"
    assert "Files.Read.All" in c.required_scopes
    assert "legal" in c.industries


def test_file_connectors_register_in_global_registry():
    from cyrenza.connectors.registry import init_connector_registry

    registry = init_connector_registry()
    types = {entry["connector_type"] for entry in registry.list_available()}
    assert "google_drive" in types
    assert "onedrive" in types
    # And the H.5 batch 1 connectors are still there.
    assert "gmail" in types
    assert "outlook" in types


def test_google_drive_oauth_config_shape():
    """OAuth config must surface the canonical Google endpoints +
    a setting reference for the client id/secret."""
    cfg = GoogleDriveConnector().get_oauth_config() or {}
    assert "accounts.google.com" in cfg.get("authorize_url", "")
    assert "oauth2.googleapis.com" in cfg.get("token_url", "")
    assert cfg.get("client_id_setting") == "google_oauth_client_id"


def test_onedrive_oauth_config_shape():
    cfg = OneDriveConnector().get_oauth_config() or {}
    assert "login.microsoftonline.com" in cfg.get("authorize_url", "")
    assert cfg.get("client_id_setting") == "microsoft_oauth_client_id"
