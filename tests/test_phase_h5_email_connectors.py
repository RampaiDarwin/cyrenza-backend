"""Phase H.5 (2026-05-16) — email connector tests.

Covers:

  1. Classification heuristic — firm-authored vs firm-received vs
     external-only based on from/to/cc domains.
  2. ``extract_firm_domains`` precedence (admin override > OAuth
     user email > empty).
  3. ``NormalisedMessage.to_vault_text`` produces a stable header
     + body layout for the chunker.
  4. Gmail message normaliser converts the v1 API shape correctly
     (base64url body decode + header list flatten).
  5. Outlook (Graph) message normaliser converts the nested
     address objects correctly.
  6. Sync orchestration — base class drives ``_fetch_messages``,
     classifies, stages each via ``_store_synced_file`` with the
     right ``firm_knowledge_class``, accumulates per-class counts
     on the result.
  7. Registry — both connectors are registered + reachable.
  8. ``_store_synced_file`` threads ``firm_knowledge_class`` +
     ``provenance_source`` through ``store_and_ingest``.
"""
from __future__ import annotations

import base64
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.connectors.base import (
    BaseConnector,
    ConnectorContext,
    SyncOptions,
)
from cyrenza.connectors.email._email_base import (
    EmailConnectorBase,
    NormalisedMessage,
    classify_email_direction,
    extract_firm_domains,
)
from cyrenza.connectors.email.gmail import (
    GmailConnector,
    _extract_gmail_body_text,
    _normalise_gmail_message,
)
from cyrenza.connectors.email.outlook import (
    OutlookConnector,
    _normalise_graph_message,
)
from cyrenza.knowledge.policies import FirmKnowledgeClass

# ---------------------------------------------------------------------------
# Direction classification.
# ---------------------------------------------------------------------------


def test_classify_firm_authored_when_from_matches_firm_domain():
    d = classify_email_direction(
        from_addrs=['"Partner" <partner@cyrenza.com>'],
        to_addrs=["client@external.co"],
        cc_addrs=[],
        firm_domains=["cyrenza.com"],
    )
    assert d.direction == "firm_authored"
    assert d.firm_knowledge_class == FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value


def test_classify_firm_received_when_external_sender_to_firm():
    d = classify_email_direction(
        from_addrs=["counterparty@external.co"],
        to_addrs=["partner@cyrenza.com"],
        cc_addrs=[],
        firm_domains=["cyrenza.com"],
    )
    assert d.direction == "firm_received"
    assert d.firm_knowledge_class == FirmKnowledgeClass.FIRM_RECEIVED.value


def test_classify_external_only_when_firm_is_only_in_cc_not_to():
    """Sanity edge — firm gets cc'd on a thread. Still counts as
    received because to/cc both qualify for the firm-receipt signal."""
    d = classify_email_direction(
        from_addrs=["counterparty@external.co"],
        to_addrs=["someone-else@external.co"],
        cc_addrs=["partner@cyrenza.com"],
        firm_domains=["cyrenza.com"],
    )
    assert d.direction == "firm_received"


def test_classify_external_only_when_firm_not_a_participant():
    d = classify_email_direction(
        from_addrs=["a@external.co"],
        to_addrs=["b@external.co"],
        cc_addrs=["c@external.co"],
        firm_domains=["cyrenza.com"],
    )
    assert d.direction == "external_only"
    assert d.firm_knowledge_class == FirmKnowledgeClass.EXTERNAL_REFERENCE.value


def test_classify_handles_messy_address_formats():
    """Real email APIs ship `"First Last" <addr@domain>` shapes."""
    d = classify_email_direction(
        from_addrs=['"Hannah, Partner" <hannah@cyrenza.com>'],
        to_addrs=['"Smith, John" <john@external.co>, jane@external.co'],
        cc_addrs=[],
        firm_domains=["cyrenza.com"],
    )
    assert d.direction == "firm_authored"


def test_classify_empty_firm_domains_defaults_to_external():
    """Tenant hasn't configured firm domains yet — every message
    classifies external_only so the firm-work denial check stays
    conservative."""
    d = classify_email_direction(
        from_addrs=["a@cyrenza.com"], to_addrs=["b@cyrenza.com"],
        cc_addrs=[], firm_domains=[],
    )
    assert d.direction == "external_only"


# ---------------------------------------------------------------------------
# extract_firm_domains precedence.
# ---------------------------------------------------------------------------


def test_extract_firm_domains_admin_override_wins():
    out = extract_firm_domains(
        authenticated_user_email="user@acme.com",
        admin_override=["cyrenza.com", "cyrenza-partners.com"],
    )
    assert out == {"cyrenza.com", "cyrenza-partners.com"}


def test_extract_firm_domains_falls_back_to_oauth_user_email():
    out = extract_firm_domains(
        authenticated_user_email="hannah@cyrenza.com",
    )
    assert out == {"cyrenza.com"}


def test_extract_firm_domains_empty_when_nothing_configured():
    out = extract_firm_domains(
        authenticated_user_email=None, admin_override=None,
    )
    assert out == set()


# ---------------------------------------------------------------------------
# NormalisedMessage rendering.
# ---------------------------------------------------------------------------


def test_normalised_message_to_vault_text_includes_headers_and_body():
    msg = NormalisedMessage(
        message_id="abc123",
        thread_id="thread-9",
        subject="Re: Project Atlas — term sheet",
        from_addr="partner@cyrenza.com",
        to_addrs=["client@external.co"],
        cc_addrs=["junior@cyrenza.com"],
        sent_at_iso="2026-05-16T12:00:00Z",
        body_text="Per our call, attached please find the revised term sheet.",
    )
    text = msg.to_vault_text()
    assert "Subject: Re: Project Atlas — term sheet" in text
    assert "From: partner@cyrenza.com" in text
    assert "To: client@external.co" in text
    assert "Cc: junior@cyrenza.com" in text
    assert "Date: 2026-05-16T12:00:00Z" in text
    assert "Message-ID: abc123" in text
    assert "Thread-ID: thread-9" in text
    # Body present.
    assert "attached please find the revised term sheet" in text


def test_normalised_message_filename_is_safe():
    msg = NormalisedMessage(
        message_id="abcdef1234567890",
        thread_id=None,
        subject="Re: M&A / Project Atlas / Sunday discussion",
        from_addr="x",
        to_addrs=[], cc_addrs=[],
        sent_at_iso="",
        body_text="",
    )
    fn = msg.filename()
    assert all(c.isalnum() or c in "_-." for c in fn), (
        f"Unsafe characters in filename: {fn}"
    )
    assert fn.endswith(".txt")


# ---------------------------------------------------------------------------
# Gmail message normaliser.
# ---------------------------------------------------------------------------


def test_normalise_gmail_message_decodes_body_and_flattens_headers():
    body_text = "Hello from Gmail."
    body_b64 = base64.urlsafe_b64encode(
        body_text.encode("utf-8"),
    ).decode("ascii").rstrip("=")
    payload = {
        "id": "msg-1", "threadId": "t-9",
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "From", "value": "hannah@cyrenza.com"},
                {"name": "To", "value": "client@external.co"},
                {"name": "Subject", "value": "Hi"},
                {"name": "Date", "value": "Fri, 16 May 2026 12:00:00 +0000"},
            ],
            "body": {"data": body_b64},
        },
    }
    msg = _normalise_gmail_message(payload)
    assert msg.message_id == "msg-1"
    assert msg.thread_id == "t-9"
    assert msg.subject == "Hi"
    assert msg.from_addr == "hannah@cyrenza.com"
    assert msg.to_addrs == ["client@external.co"]
    assert msg.body_text == body_text


def test_extract_gmail_body_text_walks_multipart_tree():
    """A real Gmail payload is often multipart/alternative with
    text/plain + text/html siblings under a multipart/mixed root."""
    plain = base64.urlsafe_b64encode(b"plain body").decode().rstrip("=")
    payload_part = {
        "mimeType": "multipart/mixed",
        "parts": [
            {"mimeType": "text/plain", "body": {"data": plain}},
            {
                "mimeType": "multipart/alternative",
                "parts": [
                    {
                        "mimeType": "text/html",
                        "body": {
                            "data": base64.urlsafe_b64encode(
                                b"<p>html body</p>",
                            ).decode().rstrip("="),
                        },
                    },
                ],
            },
        ],
    }
    extracted = _extract_gmail_body_text(payload_part)
    # plain text portion always recovered; HTML stripped to text.
    assert "plain body" in extracted


# ---------------------------------------------------------------------------
# Outlook (Graph) message normaliser.
# ---------------------------------------------------------------------------


def test_normalise_graph_message_collapses_nested_address_objects():
    payload = {
        "id": "AAMkAGI1=",
        "conversationId": "conv-7",
        "subject": "Q3 review",
        "from": {
            "emailAddress": {
                "address": "hannah@cyrenza.com", "name": "Hannah",
            },
        },
        "toRecipients": [
            {
                "emailAddress": {
                    "address": "cfo@client.co", "name": "CFO",
                },
            },
        ],
        "ccRecipients": [],
        "sentDateTime": "2026-05-16T12:00:00Z",
        "body": {"contentType": "text", "content": "Body text."},
    }
    msg = _normalise_graph_message(payload)
    assert msg.message_id == "AAMkAGI1="
    assert msg.thread_id == "conv-7"
    assert msg.subject == "Q3 review"
    assert '"Hannah"' in msg.from_addr and "hannah@cyrenza.com" in msg.from_addr
    assert any("cfo@client.co" in t for t in msg.to_addrs)
    assert msg.body_text == "Body text."


def test_normalise_graph_message_strips_html_body():
    payload = {
        "id": "x", "conversationId": "y", "subject": "html test",
        "from": {"emailAddress": {"address": "a@b", "name": ""}},
        "toRecipients": [], "ccRecipients": [],
        "sentDateTime": "",
        "body": {
            "contentType": "html",
            "content": "<p>Hello <b>world</b></p>",
        },
    }
    msg = _normalise_graph_message(payload)
    assert "<p>" not in msg.body_text
    assert "Hello" in msg.body_text


# ---------------------------------------------------------------------------
# Base-class sync orchestration.
# ---------------------------------------------------------------------------


class _StubEmailConnector(EmailConnectorBase):
    """Minimal concrete EmailConnectorBase for orchestration tests.
    Returns a deterministic stream of NormalisedMessage objects."""

    @property
    def connector_type(self) -> str:
        return "stub_email"

    @property
    def display_name(self) -> str:
        return "Stub Email"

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
    ) -> AsyncIterator[NormalisedMessage]:
        yield NormalisedMessage(
            message_id="m1", thread_id=None,
            subject="Outbound to client",
            from_addr="partner@cyrenza.com",
            to_addrs=["client@external.co"], cc_addrs=[],
            sent_at_iso="2026-05-16", body_text="body 1",
        )
        yield NormalisedMessage(
            message_id="m2", thread_id=None,
            subject="Inbound from counsel",
            from_addr="counsel@external.co",
            to_addrs=["partner@cyrenza.com"], cc_addrs=[],
            sent_at_iso="2026-05-16", body_text="body 2",
        )
        yield NormalisedMessage(
            message_id="m3", thread_id=None,
            subject="Bystander thread",
            from_addr="a@external.co",
            to_addrs=["b@external.co"], cc_addrs=[],
            sent_at_iso="2026-05-16", body_text="body 3",
        )


@pytest.mark.asyncio
async def test_base_class_sync_classifies_per_message_and_records_counts():
    """End-to-end orchestration: 3 messages → 3 stage calls each
    with the right firm_knowledge_class; counts roll up on the result."""
    connector = _StubEmailConnector()
    ctx = ConnectorContext(
        tenant_id="t", workspace_id="w", user_id="u",
        db=None, redis=None,
    )

    # Capture the firm_knowledge_class each stage call received.
    captured: list[dict] = []

    async def _fake_store_and_ingest(**kwargs):
        captured.append({
            "filename": kwargs.get("filename"),
            "firm_knowledge_class": kwargs.get("firm_knowledge_class"),
            "provenance_source": kwargs.get("provenance_source"),
            "source_connector": kwargs.get("source_connector"),
        })
        return f"fake-file-{len(captured)}"

    with patch(
        "cyrenza.vault.ingestion_task.store_and_ingest",
        _fake_store_and_ingest,
    ):
        result = await connector.sync(ctx, SyncOptions())

    # Three messages staged, zero failures.
    assert result.files_synced == 3
    assert result.files_failed == 0
    assert len(captured) == 3

    # Class assignments match the directional classification.
    classes_by_filename = {c["filename"]: c["firm_knowledge_class"] for c in captured}
    # We don't depend on exact filename order — just check that we
    # got one of each class.
    classes = sorted(classes_by_filename.values())
    assert classes == sorted([
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value,  # m1: outbound
        FirmKnowledgeClass.FIRM_RECEIVED.value,         # m2: inbound
        FirmKnowledgeClass.EXTERNAL_REFERENCE.value,    # m3: bystander
    ])

    # Every stage call ran as connector_sync.
    for c in captured:
        assert c["provenance_source"] == "connector_sync"
        assert c["source_connector"] == "stub_email"

    # Per-class counts surface on the result.
    counts = result.source_metadata.get("per_class_counts") or {}
    assert counts == {
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value: 1,
        FirmKnowledgeClass.FIRM_RECEIVED.value: 1,
        FirmKnowledgeClass.EXTERNAL_REFERENCE.value: 1,
    }
    assert result.source_metadata.get("firm_domains") == ["cyrenza.com"]


# ---------------------------------------------------------------------------
# Registry.
# ---------------------------------------------------------------------------


def test_gmail_and_outlook_connectors_register_in_global_registry():
    from cyrenza.connectors.registry import init_connector_registry

    registry = init_connector_registry()
    types = {entry["connector_type"] for entry in registry.list_available()}
    assert "gmail" in types
    assert "outlook" in types


def test_gmail_connector_metadata_shape():
    c = GmailConnector()
    assert c.connector_type == "gmail"
    assert c.display_name == "Gmail / Google Workspace Mail"
    assert c.auth_method == "oauth2"
    assert "gmail.readonly" in str(c.required_scopes)
    # Email is universal — every industry can use it.
    assert "legal" in c.industries
    assert "finance" in c.industries


def test_outlook_connector_metadata_shape():
    c = OutlookConnector()
    assert c.connector_type == "outlook"
    assert c.display_name == "Outlook / Microsoft 365 Mail"
    assert c.auth_method == "oauth2"
    assert "Mail.Read" in c.required_scopes


# ---------------------------------------------------------------------------
# _store_synced_file kwarg threading.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_base_store_synced_file_threads_classification_kwargs():
    """The H.5 extension on BaseConnector._store_synced_file must
    pass firm_knowledge_class + provenance_source through to
    store_and_ingest verbatim."""

    class _AnyConnector(BaseConnector):
        @property
        def connector_type(self): return "any"
        @property
        def display_name(self): return "Any"
        @property
        def auth_method(self): return "api_key"
        @property
        def industries(self): return ["legal"]
        async def authenticate(self, credentials, ctx): return True
        async def test_connection(self, ctx):
            from cyrenza.connectors.base import ConnectionStatus
            return ConnectionStatus(connected=True)
        async def list_resources(self, ctx): return []
        async def sync(self, ctx, options):
            from cyrenza.connectors.base import SyncResult
            return SyncResult()

    captured: dict = {}

    async def _fake_store_and_ingest(**kwargs):
        captured.update(kwargs)
        return "f-1"

    ctx = ConnectorContext(
        tenant_id="t", workspace_id="w", user_id="u",
        db=None, redis=None,
    )
    with patch(
        "cyrenza.vault.ingestion_task.store_and_ingest",
        _fake_store_and_ingest,
    ):
        await _AnyConnector()._store_synced_file(
            filename="f.txt", content_bytes=b"x", document_type="txt",
            ctx=ctx,
            firm_knowledge_class="firm_authored_legacy",
        )
    assert captured.get("firm_knowledge_class") == "firm_authored_legacy"
    assert captured.get("provenance_source") == "connector_sync"
    assert captured.get("source_connector") == "any"
