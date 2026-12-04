"""Phase H.5 (2026-05-16) — shared email-connector primitives.

Every email connector (Gmail / Outlook / M365 / IMAP-future) needs
the same three things:

  1. A way to classify each message by direction relative to the
     firm's domain set, so the chunk lands in Weaviate with the
     right ``firm_knowledge_class``.
  2. A normalised "one-file-per-message" format the vault can
     ingest (subject + headers + body as readable text, attachments
     stored separately).
  3. Helper to derive the firm's domain set from tenant config
     (initially: the OAuth-authenticated user's email domain;
     admins can override).

This module is provider-agnostic — the Gmail / Outlook subclasses
hand it pre-fetched message metadata + the connector context, and
the helpers do the classification.
"""

from __future__ import annotations

import logging
import re
from abc import abstractmethod
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from datetime import datetime

from cyrenza.connectors.base import BaseConnector, ConnectorContext
from cyrenza.knowledge.policies import FirmKnowledgeClass

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Direction classification.
# ---------------------------------------------------------------------------


@dataclass
class EmailDirection:
    """Result of the from/to/cc analysis for one message.

    The classification flows directly to ``firm_knowledge_class``:

      * ``firm_authored`` → ``firm_authored_legacy`` (firm work product)
      * ``firm_received`` → ``firm_received`` (counterparty material)
      * ``external_only`` → ``external_reference`` (bystander to thread)
    """
    direction: str  # firm_authored | firm_received | external_only
    firm_in_from: bool
    firm_in_to_or_cc: bool

    @property
    def firm_knowledge_class(self) -> str:
        """Map direction → Phase H firm_knowledge_class value."""
        if self.direction == "firm_authored":
            return FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value
        if self.direction == "firm_received":
            return FirmKnowledgeClass.FIRM_RECEIVED.value
        return FirmKnowledgeClass.EXTERNAL_REFERENCE.value


_EMAIL_DOMAIN_RE = re.compile(
    r"@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})", re.IGNORECASE,
)


def _extract_domains(addrs: Iterable[str]) -> set[str]:
    """Pull every email domain out of a list of address strings.

    Accepts the loose RFC-2822 formats real email APIs return:
    ``"Foo Bar" <foo@x.com>``, ``foo@x.com``, comma-separated
    ``"a@x.com, b@y.com"``. Returns lower-cased domain set.
    """
    out: set[str] = set()
    for raw in addrs or []:
        if not raw:
            continue
        for m in _EMAIL_DOMAIN_RE.finditer(str(raw)):
            out.add(m.group(1).lower())
    return out


def classify_email_direction(
    *,
    from_addrs: Iterable[str],
    to_addrs: Iterable[str],
    cc_addrs: Iterable[str],
    firm_domains: Iterable[str],
) -> EmailDirection:
    """Classify a message by direction relative to ``firm_domains``.

    Rules (in precedence order):

      1. From-domain matches any firm domain → ``firm_authored``.
      2. From is external AND firm appears in To or Cc →
         ``firm_received``.
      3. Otherwise → ``external_only`` (firm wasn't a primary
         participant; this can happen when an admin syncs a shared
         mailbox the firm doesn't own).
    """
    firm_set = {d.strip().lower() for d in firm_domains if d}
    from_doms = _extract_domains(from_addrs)
    to_cc_doms = _extract_domains(list(to_addrs) + list(cc_addrs))

    firm_in_from = bool(from_doms & firm_set)
    firm_in_to_or_cc = bool(to_cc_doms & firm_set)

    if firm_in_from:
        direction = "firm_authored"
    elif firm_in_to_or_cc:
        direction = "firm_received"
    else:
        direction = "external_only"

    return EmailDirection(
        direction=direction,
        firm_in_from=firm_in_from,
        firm_in_to_or_cc=firm_in_to_or_cc,
    )


def extract_firm_domains(
    *,
    authenticated_user_email: str | None,
    admin_override: Iterable[str] | None = None,
) -> set[str]:
    """Derive the firm's domain set for classification.

    Precedence:
      1. Admin override (explicit list configured per tenant).
      2. The OAuth-authenticated user's email domain — the safe
         default for a single-user connector (the user is presumably
         a firm employee, so their domain IS the firm's).

    Returns lower-cased set. Empty set means "no domain configured" —
    every message classifies as ``external_only`` until an admin
    sets the domain list.
    """
    if admin_override:
        return {d.strip().lower() for d in admin_override if d}
    if authenticated_user_email:
        doms = _extract_domains([authenticated_user_email])
        return doms
    return set()


# ---------------------------------------------------------------------------
# Message → vault-file normalisation.
# ---------------------------------------------------------------------------


@dataclass
class NormalisedMessage:
    """One email message normalised for vault ingestion.

    The ``body_text`` carries headers + body in a readable plain-text
    layout so the chunker has stable context per chunk. Attachments
    are NOT inlined — they stage as separate vault files with their
    own classification (typically the same as the parent message).
    """
    message_id: str
    thread_id: str | None
    subject: str
    from_addr: str
    to_addrs: list[str]
    cc_addrs: list[str]
    sent_at_iso: str
    body_text: str

    def to_vault_text(self) -> str:
        """Render the message as a single text blob suitable for
        vault ingest. Headers first (for chunk context), then body."""
        to_line = ", ".join(self.to_addrs) if self.to_addrs else ""
        cc_line = ", ".join(self.cc_addrs) if self.cc_addrs else ""
        header_block = (
            f"Subject: {self.subject}\n"
            f"From: {self.from_addr}\n"
            f"To: {to_line}\n"
            + (f"Cc: {cc_line}\n" if cc_line else "")
            + f"Date: {self.sent_at_iso}\n"
            f"Message-ID: {self.message_id}\n"
            + (f"Thread-ID: {self.thread_id}\n" if self.thread_id else "")
        )
        return header_block + "\n" + (self.body_text or "")

    def filename(self) -> str:
        """Build a vault-safe filename from subject + message id."""
        from cyrenza.vault.safename import sanitize_filename
        # Use subject as the leading slug; fall back to message id.
        slug = (self.subject or self.message_id)[:60]
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", slug).strip("_") or "message"
        try:
            return sanitize_filename(f"{slug}_{self.message_id[:12]}.txt")
        # rationale: filename sanitiser raises on edge-case strings;
        # we already stripped to safe chars so the fallback is rare.
        except Exception:
            return f"message_{self.message_id[:12]}.txt"


# ---------------------------------------------------------------------------
# EmailConnectorBase — shared sync orchestration.
# ---------------------------------------------------------------------------


class EmailConnectorBase(BaseConnector):
    """Shared sync orchestration for every email connector.

    Subclasses implement:

      * ``connector_type`` / ``display_name``
        — connector metadata.
      * ``authenticate`` / ``test_connection`` /
        ``list_resources`` — provider-specific API integration.
      * ``_fetch_messages`` — yield NormalisedMessage objects.
        The base class handles classification + vault staging via
        the H.5-extended ``_store_synced_file`` so per-message
        ``firm_knowledge_class`` flows through.

    The base ``sync`` implementation:
      1. Resolves the firm-domain set.
      2. Iterates messages from ``_fetch_messages``.
      3. Classifies each (firm_authored / firm_received /
         external_only).
      4. Stages via ``_store_synced_file`` with the matching class.
      5. Tracks per-class counts in ``SyncResult.source_metadata``.
    """

    async def get_firm_domains(self, ctx: ConnectorContext) -> set[str]:
        """Default firm-domain resolution: use the OAuth-authenticated
        user's email domain. Subclasses can override to pull a tenant-
        configured override from settings.
        """
        user_email = await self._authenticated_user_email(ctx)
        return extract_firm_domains(authenticated_user_email=user_email)

    async def _authenticated_user_email(
        self, ctx: ConnectorContext,
    ) -> str | None:
        """Return the email of the user the OAuth tokens belong to.
        Subclasses override to call the provider's "userinfo"
        endpoint. Default returns None → classification falls back
        to external_only for every message."""
        return None

    @abstractmethod
    def _fetch_messages(
        self, ctx: ConnectorContext,
        *,
        since: datetime | None = None,
        resource_ids: list[str] | None = None,
    ) -> AsyncIterator[NormalisedMessage]:
        """Yield messages with provider-specific pagination."""
        ...

    async def sync(
        self, ctx: ConnectorContext, options: object,
    ):
        """Default sync orchestration. Subclasses can override for
        provider-specific batching but most will inherit this."""
        from cyrenza.connectors.base import SyncResult

        result = SyncResult()
        firm_domains = await self.get_firm_domains(ctx)
        per_class_counts: dict[str, int] = {}
        per_direction_counts: dict[str, int] = {}
        imported_files: list[dict[str, object]] = []

        since = getattr(options, "since", None)
        resource_ids = getattr(options, "resource_ids", None) or None

        async for msg in self._fetch_messages(
            ctx, since=since, resource_ids=resource_ids,
        ):
            try:
                direction = classify_email_direction(
                    from_addrs=[msg.from_addr],
                    to_addrs=msg.to_addrs,
                    cc_addrs=msg.cc_addrs,
                    firm_domains=firm_domains,
                )
                cls = direction.firm_knowledge_class
                per_class_counts[cls] = per_class_counts.get(cls, 0) + 1
                per_direction_counts[direction.direction] = (
                    per_direction_counts.get(direction.direction, 0) + 1
                )
                content = msg.to_vault_text().encode("utf-8")
                file_id = await self._store_synced_file(
                    filename=msg.filename(),
                    content_bytes=content,
                    document_type="txt",
                    ctx=ctx,
                    folder=f"_connectors/{self.connector_type}",
                    source_reference=msg.message_id,
                    source_path=msg.thread_id,
                    firm_knowledge_class=cls,
                )
                result.files_synced += 1
                result.total_bytes += len(content)
                result.file_ids.append(file_id)
                imported_files.append({
                    "vault_file_id": file_id,
                    "source_reference": msg.message_id,
                    "source_path": None,
                    "metadata": {
                        "thread_id": msg.thread_id,
                        "subject": msg.subject,
                        "sent_at": msg.sent_at_iso,
                    },
                })
            # rationale: connector sync best-effort; per-message
            # failure shouldn't sink the batch.
            except Exception as e:
                result.files_failed += 1
                result.errors.append(
                    f"msg {msg.message_id[:12]}: "
                    f"{type(e).__name__}: {e}"
                )
                logger.warning(
                    "email_connector_message_failed",
                    extra={
                        "connector": self.connector_type,
                        "message_id": msg.message_id,
                        "error": str(e)[:200],
                    },
                )

        result.source_metadata = {
            "firm_domains": sorted(firm_domains),
            "per_class_counts": per_class_counts,
            "per_direction_counts": per_direction_counts,
            "imported_files": imported_files,
        }
        result.resources_synced = ["messages"]
        return result


__all__ = [
    "EmailConnectorBase",
    "EmailDirection",
    "NormalisedMessage",
    "classify_email_direction",
    "extract_firm_domains",
]
