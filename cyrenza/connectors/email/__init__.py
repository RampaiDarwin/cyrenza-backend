"""Email connectors (Phase H.5 — 2026-05-16).

Gmail / Outlook / M365 share the same conceptual model:

  * Authenticate via OAuth2 (provider-specific scopes).
  * Sync threads / messages / attachments.
  * Classify each message by direction relative to the firm's
    domain — sent FROM the firm is firm-authored work product;
    received FROM outside is counterparty material; all-external
    is external reference.

The shared logic (classification heuristic, message → text
normalisation, attachment handling) lives in
:mod:`cyrenza.connectors.email._email_base`. Per-provider
implementations stay focused on the API calls + pagination.
"""

from cyrenza.connectors.email._email_base import (
    EmailConnectorBase,
    classify_email_direction,
    extract_firm_domains,
)
from cyrenza.connectors.email.gmail import GmailConnector
from cyrenza.connectors.email.outlook import OutlookConnector

__all__ = [
    "EmailConnectorBase",
    "GmailConnector",
    "OutlookConnector",
    "classify_email_direction",
    "extract_firm_domains",
]
