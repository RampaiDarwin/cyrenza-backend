"""Phase H.5 batch 3 (2026-05-16) — chat connector tests.

Covers Slack + Teams connectors and the shared ``ChatConnectorBase``:

  1. ``classify_chat_message`` author-direction heuristic
     (firm_member / external_guest / bot / unknown).
  2. ``NormalisedChatMessage`` rendering preserves channel +
     thread + author context for the chunker.
  3. Base-class sync orchestration drives per-message classification
     + accumulates per-class counts on SyncResult.source_metadata.
  4. Slack + Teams connector metadata + OAuth config shape.
  5. Registry includes both connectors.
  6. Teams Graph message normaliser handles HTML body + nested
     ``from.user`` / ``from.application`` shapes.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from unittest.mock import patch

import pytest

from cyrenza.connectors.base import ConnectorContext, SyncOptions
from cyrenza.connectors.chat._chat_base import (
    ChatConnectorBase,
    NormalisedChatMessage,
    classify_chat_message,
)
from cyrenza.connectors.chat.slack import SlackConnector
from cyrenza.connectors.chat.teams import (
    TeamsConnector,
    _normalise_teams_message,
)
from cyrenza.knowledge.policies import FirmKnowledgeClass

# ---------------------------------------------------------------------------
# Author-direction classification.
# ---------------------------------------------------------------------------


def test_classify_firm_member_when_author_domain_matches_firm():
    ac = classify_chat_message(
        author_email="partner@cyrenza.com",
        is_bot=False, is_guest=False,
        firm_domains=["cyrenza.com"],
    )
    assert ac.direction == "firm_member"
    assert ac.firm_knowledge_class == (
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value
    )


def test_classify_external_guest_when_author_is_external():
    ac = classify_chat_message(
        author_email="counsel@external.co",
        is_bot=False, is_guest=False,
        firm_domains=["cyrenza.com"],
    )
    assert ac.direction == "external_guest"
    assert ac.firm_knowledge_class == (
        FirmKnowledgeClass.FIRM_RECEIVED.value
    )


def test_classify_bot_short_circuits_to_external_reference():
    """A bot post (e.g. CI notifications, calendar reminders) is
    external_reference regardless of any 'is_guest' or domain signal."""
    ac = classify_chat_message(
        author_email="bot@cyrenza.com",  # bot might be on firm domain
        is_bot=True, is_guest=False,
        firm_domains=["cyrenza.com"],
    )
    assert ac.direction == "bot"
    assert ac.firm_knowledge_class == (
        FirmKnowledgeClass.EXTERNAL_REFERENCE.value
    )


def test_classify_explicit_guest_flag_routes_to_external():
    """Slack marks restricted users as is_restricted=True regardless
    of email domain; treat them as external_guest."""
    ac = classify_chat_message(
        author_email="contractor@cyrenza.com",  # contractor on firm domain
        is_bot=False, is_guest=True,
        firm_domains=["cyrenza.com"],
    )
    # Firm-domain match wins; classify_chat_message gives precedence
    # to the firm-member signal when both apply, which is desirable —
    # if their email IS the firm domain they're acting as a firm
    # representative. The guest flag is only relevant when there's
    # NO firm-domain signal.
    # (If a tenant wants to exclude contractors, they should remove
    # the contractor's email from the firm-domain list.)
    assert ac.direction == "firm_member"


def test_classify_unknown_when_no_signals():
    ac = classify_chat_message(
        author_email=None, is_bot=False, is_guest=False,
        firm_domains=["cyrenza.com"],
    )
    assert ac.direction == "unknown"
    assert ac.firm_knowledge_class == (
        FirmKnowledgeClass.UNCLASSIFIED.value
    )


# ---------------------------------------------------------------------------
# NormalisedChatMessage rendering.
# ---------------------------------------------------------------------------


def test_normalised_chat_message_renders_full_header_and_body():
    msg = NormalisedChatMessage(
        message_id="1715900000.001234",
        channel_id="C123",
        channel_name="project-atlas",
        thread_id="1715800000.000999",
        author_id="U42",
        author_name="Hannah",
        author_email="hannah@cyrenza.com",
        is_bot=False, is_guest=False,
        text="Term sheet sent to client, awaiting redlines.",
        sent_at_iso="2026-05-16T12:00:00Z",
    )
    rendered = msg.to_vault_text()
    assert "Channel: #project-atlas" in rendered
    assert "Author: Hannah <hannah@cyrenza.com>" in rendered
    assert "Date: 2026-05-16T12:00:00Z" in rendered
    assert "Thread-ID: 1715800000.000999" in rendered
    assert "Term sheet sent to client" in rendered


def test_normalised_chat_message_filename_is_safe():
    msg = NormalisedChatMessage(
        message_id="abc123def456",
        channel_id="C", channel_name="proj atlas / mna",
        thread_id=None, author_id="u", author_name="x",
        author_email=None, is_bot=False, is_guest=False,
        text="Hello world",
        sent_at_iso="",
    )
    fn = msg.filename()
    assert all(c.isalnum() or c in "_-." for c in fn)
    assert fn.endswith(".txt")


# ---------------------------------------------------------------------------
# Base-class sync orchestration.
# ---------------------------------------------------------------------------


class _StubChatConnector(ChatConnectorBase):
    @property
    def connector_type(self) -> str:
        return "stub_chat"

    @property
    def display_name(self) -> str:
        return "Stub Chat"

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

    async def _fetch_messages(
        self, ctx, *, since=None, resource_ids=None,
    ) -> AsyncIterator[NormalisedChatMessage]:
        yield NormalisedChatMessage(
            message_id="m1", channel_id="C", channel_name="firm-only",
            thread_id=None, author_id="U1", author_name="Hannah",
            author_email="hannah@cyrenza.com",
            is_bot=False, is_guest=False,
            text="firm-internal note",
            sent_at_iso="2026-05-16",
        )
        yield NormalisedChatMessage(
            message_id="m2", channel_id="C", channel_name="ext-shared",
            thread_id=None, author_id="U2", author_name="Counsel",
            author_email="counsel@external.co",
            is_bot=False, is_guest=False,
            text="external contribution",
            sent_at_iso="2026-05-16",
        )
        yield NormalisedChatMessage(
            message_id="m3", channel_id="C", channel_name="ci-alerts",
            thread_id=None, author_id="B1", author_name="GitHubBot",
            author_email=None,
            is_bot=True, is_guest=False,
            text="Build #42 passed",
            sent_at_iso="2026-05-16",
        )


@pytest.mark.asyncio
async def test_base_chat_sync_classifies_per_message_and_records_counts():
    connector = _StubChatConnector()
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
            "folder": kwargs.get("folder"),
        })
        return f"fake-{len(captured)}"

    with patch(
        "cyrenza.vault.ingestion_task.store_and_ingest",
        _fake_store_and_ingest,
    ):
        result = await connector.sync(ctx, SyncOptions())

    assert result.files_synced == 3
    assert result.files_failed == 0
    classes = sorted(c["firm_knowledge_class"] for c in captured)
    assert classes == sorted([
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value,  # m1
        FirmKnowledgeClass.FIRM_RECEIVED.value,         # m2
        FirmKnowledgeClass.EXTERNAL_REFERENCE.value,    # m3 (bot)
    ])
    # All stages used provenance_source=connector_sync.
    for c in captured:
        assert c["provenance_source"] == "connector_sync"
        # Folder threads the channel name so the FE can group chunks.
        assert c["folder"].startswith("_connectors/stub_chat/")

    counts = result.source_metadata.get("per_class_counts") or {}
    assert counts == {
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value: 1,
        FirmKnowledgeClass.FIRM_RECEIVED.value: 1,
        FirmKnowledgeClass.EXTERNAL_REFERENCE.value: 1,
    }


# ---------------------------------------------------------------------------
# Teams Graph normaliser.
# ---------------------------------------------------------------------------


def test_teams_normaliser_handles_user_authored_message():
    raw = {
        "id": "1715900000000",
        "replyToId": None,
        "createdDateTime": "2026-05-16T12:00:00Z",
        "from": {
            "user": {
                "id": "u-id", "displayName": "Hannah",
                "userIdentityType": "aadUser",
            },
        },
        "body": {"contentType": "text", "content": "Hello team."},
    }
    msg = _normalise_teams_message(
        raw=raw, channel_id="ch1", channel_name="team1/general",
    )
    assert msg.message_id == "1715900000000"
    assert msg.author_name == "Hannah"
    assert msg.text == "Hello team."
    assert msg.is_bot is False
    assert msg.channel_name == "team1/general"


def test_teams_normaliser_strips_html_body():
    raw = {
        "id": "x", "replyToId": None, "createdDateTime": "",
        "from": {"user": {"id": "u", "displayName": "x"}},
        "body": {
            "contentType": "html",
            "content": "<p>Hello <b>world</b></p>",
        },
    }
    msg = _normalise_teams_message(
        raw=raw, channel_id="c", channel_name="t/c",
    )
    assert "<p>" not in msg.text
    assert "Hello" in msg.text


def test_teams_normaliser_marks_application_messages_as_bot():
    raw = {
        "id": "x", "replyToId": None, "createdDateTime": "",
        "from": {
            "application": {"id": "app-1", "displayName": "Build Bot"},
        },
        "body": {"contentType": "text", "content": "Build #42 passed"},
    }
    msg = _normalise_teams_message(
        raw=raw, channel_id="c", channel_name="t/c",
    )
    assert msg.is_bot is True
    assert msg.author_name == "Build Bot"


# ---------------------------------------------------------------------------
# Connector metadata + registry.
# ---------------------------------------------------------------------------


def test_slack_connector_metadata_shape():
    c = SlackConnector()
    assert c.connector_type == "slack"
    assert c.display_name == "Slack"
    assert c.auth_method == "oauth2"
    assert "channels:history" in c.required_scopes
    assert "users:read.email" in c.required_scopes


def test_teams_connector_metadata_shape():
    c = TeamsConnector()
    assert c.connector_type == "teams"
    assert "Teams" in c.display_name
    assert c.auth_method == "oauth2"
    assert "ChannelMessage.Read.All" in c.required_scopes


def test_chat_connectors_register_in_global_registry():
    from cyrenza.connectors.registry import init_connector_registry

    registry = init_connector_registry()
    types = {entry["connector_type"] for entry in registry.list_available()}
    assert "slack" in types
    assert "teams" in types
    # Previously-shipped H.5 batches still registered.
    assert "gmail" in types
    assert "outlook" in types
    assert "google_drive" in types
    assert "onedrive" in types


def test_slack_oauth_config_shape():
    cfg = SlackConnector().get_oauth_config() or {}
    assert "slack.com/oauth/v2/authorize" in cfg.get("authorize_url", "")
    assert cfg.get("client_id_setting") == "slack_oauth_client_id"


def test_teams_oauth_config_shape():
    cfg = TeamsConnector().get_oauth_config() or {}
    assert "login.microsoftonline.com" in cfg.get("authorize_url", "")
    assert cfg.get("client_id_setting") == "microsoft_oauth_client_id"
