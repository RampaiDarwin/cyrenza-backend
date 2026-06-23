"""Team-chat connectors (Phase H.5 batch 3 — 2026-05-16).

Slack + Teams share the same model: real-time messages organised by
channel + thread, with per-message author metadata. Both classify
similarly to email:

  * Messages authored by firm members → ``firm_authored_legacy``.
  * Messages from external participants in shared channels →
    ``firm_received``.
  * Bot / system messages → ``external_reference``.

Per-channel filtering: connectors only ingest channels the OAuth
user explicitly added the bot/app to (Slack) or has access to
(Teams). No org-wide vacuuming.
"""

from cyrenza.connectors.chat._chat_base import (
    ChatConnectorBase,
    NormalisedChatMessage,
    classify_chat_message,
)
from cyrenza.connectors.chat.slack import SlackConnector
from cyrenza.connectors.chat.teams import TeamsConnector

__all__ = [
    "ChatConnectorBase",
    "NormalisedChatMessage",
    "SlackConnector",
    "TeamsConnector",
    "classify_chat_message",
]
