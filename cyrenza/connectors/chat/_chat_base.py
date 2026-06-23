"""Phase H.5 batch 3 (2026-05-16) — shared chat-connector primitives.

Slack + Teams (and any future chat connector) share the same shape:

  1. Per-message author classification — firm member vs external
     guest vs bot.
  2. Channel-scoped iteration (Slack channels / Teams team channels).
  3. Thread context preservation so chunks carry surrounding
     conversation for the chunker.

Classification heuristic for chat messages:

  * Author is a firm member (recognised tenant user OR domain match
    on profile email) → ``firm_authored_legacy``.
  * Author is an external guest in a shared channel →
    ``firm_received``.
  * Author is a bot / system / app → ``external_reference``.
  * No author info → ``unclassified`` (auto-classifier picks up).
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass, field

from cyrenza.connectors.base import BaseConnector, ConnectorContext
from cyrenza.knowledge.policies import FirmKnowledgeClass

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Author classification.
# ---------------------------------------------------------------------------


@dataclass
class ChatAuthorClassification:
    """Result of analysing one message's author metadata."""
    direction: str  # firm_member | external_guest | bot | unknown

    @property
    def firm_knowledge_class(self) -> str:
        if self.direction == "firm_member":
            return FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value
        if self.direction == "external_guest":
            return FirmKnowledgeClass.FIRM_RECEIVED.value
        if self.direction == "bot":
            return FirmKnowledgeClass.EXTERNAL_REFERENCE.value
        return FirmKnowledgeClass.UNCLASSIFIED.value


_EMAIL_DOMAIN_RE = re.compile(
    r"@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})", re.IGNORECASE,
)


def _domain_of(email: str | None) -> str | None:
    if not email:
        return None
    m = _EMAIL_DOMAIN_RE.search(email)
    return m.group(1).lower() if m else None


def classify_chat_message(
    *,
    author_email: str | None,
    is_bot: bool,
    is_guest: bool,
    firm_domains: Iterable[str],
) -> ChatAuthorClassification:
    """Classify a chat message by author identity relative to firm.

    Precedence:
      1. ``is_bot=True`` → bot.
      2. Author-email domain matches firm → firm_member.
      3. ``is_guest=True`` OR author is external → external_guest.
      4. No info → unknown.
    """
    if is_bot:
        return ChatAuthorClassification(direction="bot")

    firm_set = {d.strip().lower() for d in firm_domains if d}
    dom = _domain_of(author_email)

    if dom and dom in firm_set:
        return ChatAuthorClassification(direction="firm_member")
    if is_guest or (dom and dom not in firm_set):
        return ChatAuthorClassification(direction="external_guest")
    return ChatAuthorClassification(direction="unknown")


# ---------------------------------------------------------------------------
# Normalised chat message.
# ---------------------------------------------------------------------------


@dataclass
class NormalisedChatMessage:
    """One chat message normalised for vault ingestion."""
    message_id: str
    channel_id: str
    channel_name: str
    thread_id: str | None
    author_id: str
    author_name: str
    author_email: str | None
    is_bot: bool
    is_guest: bool
    text: str
    sent_at_iso: str
    metadata: dict = field(default_factory=dict)

    def to_vault_text(self) -> str:
        """Render as a single text blob with thread + channel context."""
        header = (
            f"Channel: #{self.channel_name}\n"
            f"Author: {self.author_name}"
            + (f" <{self.author_email}>" if self.author_email else "")
            + (" [bot]" if self.is_bot else "")
            + (" [guest]" if self.is_guest else "")
            + "\n"
            f"Date: {self.sent_at_iso}\n"
            f"Message-ID: {self.message_id}\n"
            + (
                f"Thread-ID: {self.thread_id}\n" if self.thread_id else ""
            )
        )
        return header + "\n" + (self.text or "")

    def filename(self) -> str:
        """Build a vault-safe filename. Channel + first 40 chars of
        text + short message id."""
        from cyrenza.vault.safename import sanitize_filename
        slug_body = (self.text or self.message_id)[:40]
        slug = re.sub(
            r"[^A-Za-z0-9_-]+", "_",
            f"{self.channel_name}_{slug_body}",
        ).strip("_") or "message"
        try:
            return sanitize_filename(f"{slug}_{self.message_id[:12]}.txt")
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception:
            return f"message_{self.message_id[:12]}.txt"


# ---------------------------------------------------------------------------
# ChatConnectorBase — shared sync orchestration.
# ---------------------------------------------------------------------------


class ChatConnectorBase(BaseConnector):
    """Shared sync orchestration for every chat connector."""

    @property
    def industries(self) -> list[str]:
        """Team chat is universal across industries."""
        return [
            "legal", "finance", "insurance", "consulting",
            "marketing", "business", "commercial_real_estate",
            "residential_real_estate",
        ]

    async def get_firm_domains(self, ctx: ConnectorContext) -> set[str]:
        """Default firm-domain resolution: the OAuth-authed user's
        primary email domain."""
        user_email = await self._authenticated_user_email(ctx)
        if user_email:
            d = _domain_of(user_email)
            return {d} if d else set()
        return set()

    async def _authenticated_user_email(
        self, ctx: ConnectorContext,
    ) -> str | None:
        """Return the email of the OAuth-installing user. Subclasses
        override with provider-specific identity endpoint."""
        return None

    async def _fetch_messages(
        self, ctx: ConnectorContext,
        *,
        since: object | None = None,
        resource_ids: list[str] | None = None,
    ) -> AsyncIterator[NormalisedChatMessage]:
        """Yield NormalisedChatMessage. ABSTRACT."""
        raise NotImplementedError
        if False:  # pragma: no cover
            yield None

    async def sync(
        self, ctx: ConnectorContext, options: object,
    ):
        from cyrenza.connectors.base import SyncResult

        result = SyncResult()
        firm_domains = await self.get_firm_domains(ctx)
        per_class_counts: dict[str, int] = {}
        per_direction_counts: dict[str, int] = {}

        since = getattr(options, "since", None)
        resource_ids = getattr(options, "resource_ids", None) or None

        async for msg in self._fetch_messages(
            ctx, since=since, resource_ids=resource_ids,
        ):
            try:
                ac = classify_chat_message(
                    author_email=msg.author_email,
                    is_bot=msg.is_bot,
                    is_guest=msg.is_guest,
                    firm_domains=firm_domains,
                )
                cls = ac.firm_knowledge_class
                per_class_counts[cls] = per_class_counts.get(cls, 0) + 1
                per_direction_counts[ac.direction] = (
                    per_direction_counts.get(ac.direction, 0) + 1
                )
                content = msg.to_vault_text().encode("utf-8")
                file_id = await self._store_synced_file(
                    filename=msg.filename(),
                    content_bytes=content,
                    document_type="txt",
                    ctx=ctx,
                    folder=(
                        f"_connectors/{self.connector_type}/"
                        f"{msg.channel_name}"
                    ),
                    firm_knowledge_class=cls,
                )
                result.files_synced += 1
                result.total_bytes += len(content)
                result.file_ids.append(file_id)
            # rationale: per-message failure shouldn't abort the
            # batch sync.
            except Exception as e:
                result.files_failed += 1
                result.errors.append(
                    f"msg {msg.message_id[:12]}: "
                    f"{type(e).__name__}: {e}"
                )
                logger.warning(
                    "chat_connector_message_failed",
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
        }
        result.resources_synced = ["messages"]
        return result


__all__ = [
    "ChatAuthorClassification",
    "ChatConnectorBase",
    "NormalisedChatMessage",
    "classify_chat_message",
]
