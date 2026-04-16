"""
BaseAdapter protocol — abstract base for output adapters that push
Cyrenza artifacts to external systems.

Adapters are simpler than connectors: no sync loop, no scheduling,
no background jobs. Stateless push: take artifact bytes + metadata +
destination config, send, return result.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class PushResult:
    """Result of pushing an artifact to an external system."""

    success: bool
    message: str = ""
    external_id: str | None = None
    external_url: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


class BaseAdapter(ABC):
    """Abstract base for output adapters.

    Adapters push artifacts or summaries to external systems (Google Sheets,
    Slack, DocuSign, etc.). They are user-initiated or workflow-triggered,
    never agent-initiated.
    """

    @property
    @abstractmethod
    def adapter_type(self) -> str:
        """Unique identifier, e.g. 'google_sheets', 'slack'."""

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Human-readable name, e.g. 'Google Sheets'."""

    @abstractmethod
    async def push(
        self,
        artifact_bytes: bytes,
        artifact_metadata: dict[str, Any],
        destination_config: dict[str, Any],
    ) -> PushResult:
        """Push artifact content to the external system.

        Args:
            artifact_bytes: Raw artifact file content.
            artifact_metadata: Title, format, size_bytes, download_url, etc.
            destination_config: Adapter-specific target (webhook_url, spreadsheet_id, etc.)

        Returns:
            PushResult with success status and external reference.
        """

    async def validate_destination(
        self, config: dict[str, Any]
    ) -> bool:
        """Validate that the destination config is well-formed and reachable.

        Override for connectors that can pre-validate (e.g., test Slack webhook).
        Default returns True.
        """
        return True
