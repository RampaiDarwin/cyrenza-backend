"""
BaseConnector protocol — abstract base for all external data source integrations.

Every connector pulls data from an external system, normalizes it into
domain-appropriate files, and stores them in the Vault. Agents never see
connectors — they see Vault files and RAG results.
"""

from __future__ import annotations

import asyncio
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import structlog

from cyrenza.exceptions import ConnectorError

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass
class ConnectorContext:
    """Execution context for a connector sync. Analogous to ToolContext."""

    tenant_id: str
    workspace_id: str
    user_id: str
    db: Any  # AsyncSession
    redis: Any  # Redis client
    encryption_key: str = ""


@dataclass
class SyncOptions:
    """Options for a sync operation."""

    full_sync: bool = False
    resource_ids: list[str] | None = None
    since: datetime | None = None


@dataclass
class SyncResult:
    """Result of a connector sync operation."""

    files_synced: int = 0
    files_failed: int = 0
    total_bytes: int = 0
    errors: list[str] = field(default_factory=list)
    file_ids: list[str] = field(default_factory=list)
    source_metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def status(self) -> str:
        if self.files_failed == 0 and self.files_synced > 0:
            return "success"
        if self.files_synced == 0:
            return "failed"
        return "partial"


@dataclass
class ConnectionStatus:
    """Result of a connection health check."""

    connected: bool
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConnectorResource:
    """A resource available for syncing from the external system."""

    resource_id: str
    name: str
    resource_type: str  # "report", "document", "dataset", "table"
    description: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# BaseConnector ABC
# ---------------------------------------------------------------------------


class BaseConnector(ABC):
    """Abstract base for all data source connectors.

    Subclasses implement the external API integration. The base class provides
    the shared plumbing: storing synced files in Vault + triggering RAG
    ingestion.
    """

    @property
    @abstractmethod
    def connector_type(self) -> str:
        """Unique identifier, e.g. 'quickbooks', 'clio', 'hubspot'."""

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Human-readable name, e.g. 'QuickBooks Online'."""

    @property
    @abstractmethod
    def auth_method(self) -> str:
        """Authentication method: 'oauth2' or 'api_key'."""

    @property
    def required_scopes(self) -> list[str]:
        """OAuth2 scopes required by this connector. Override if needed."""
        return []

    @property
    @abstractmethod
    def industries(self) -> list[str]:
        """Industries this connector serves, e.g. ['finance']."""

    @abstractmethod
    async def authenticate(
        self, credentials: dict, ctx: ConnectorContext
    ) -> bool:
        """Validate credentials. Returns True if authentication succeeds."""

    @abstractmethod
    async def test_connection(self, ctx: ConnectorContext) -> ConnectionStatus:
        """Health check the external system with stored credentials."""

    @abstractmethod
    async def list_resources(
        self, ctx: ConnectorContext
    ) -> list[ConnectorResource]:
        """List available resources (reports, documents, tables) from the external system."""

    @abstractmethod
    async def sync(
        self, ctx: ConnectorContext, options: SyncOptions
    ) -> SyncResult:
        """Pull data from the external system, normalize, and store in Vault.

        Subclasses should call self._store_synced_file() for each piece of
        data pulled. The base class handles VaultFileRow creation and RAG
        ingestion.
        """

    def get_oauth_config(self) -> dict | None:
        """Return OAuth2 configuration for this connector, or None for API key connectors.

        Expected keys:
            authorize_url: str — provider's authorization endpoint
            token_url: str — provider's token exchange endpoint
            client_id_setting: str — config.py setting name for client ID
            client_secret_setting: str — config.py setting name for client secret
            scopes: list[str] — required OAuth scopes
        """
        return None

    # ---------------------------------------------------------------------------
    # Shared file storage helper — every connector uses this
    # ---------------------------------------------------------------------------

    async def _store_synced_file(
        self,
        filename: str,
        content_bytes: bytes,
        document_type: str,
        ctx: ConnectorContext,
        folder: str | None = None,
    ) -> str:
        """Store a synced file in Vault and trigger RAG ingestion.

        Returns the file_id of the created VaultFileRow.
        """
        from cyrenza.vault.ingestion_task import store_and_ingest

        file_id = await store_and_ingest(
            filename=filename,
            content_bytes=content_bytes,
            doc_type=document_type,
            tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id,
            user_id=ctx.user_id,
            folder=folder or f"_connectors/{self.connector_type}",
            session=ctx.db,
            source_connector=self.connector_type,
        )
        return file_id
