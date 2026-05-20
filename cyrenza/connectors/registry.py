"""
Connector registry — static catalog of available connector types.
Follows the same singleton pattern as tools/registry.py.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.connectors.base import BaseConnector

logger = structlog.get_logger(__name__)


class ConnectorRegistry:
    """Registry of available connector types."""

    def __init__(self) -> None:
        self._connectors: dict[str, type[BaseConnector]] = {}

    def register(self, connector_cls: type[BaseConnector]) -> None:
        """Register a connector class by its type."""
        instance = connector_cls()
        ctype = instance.connector_type
        if ctype in self._connectors:
            logger.warning("connector_duplicate_registration", type=ctype)
            return
        self._connectors[ctype] = connector_cls
        logger.debug("connector_registered", type=ctype, name=instance.display_name)

    def get(self, connector_type: str) -> type[BaseConnector] | None:
        """Look up a connector class by type."""
        return self._connectors.get(connector_type)

    def instantiate(self, connector_type: str) -> BaseConnector | None:
        """Create a new instance of a connector by type."""
        cls = self._connectors.get(connector_type)
        return cls() if cls else None

    def list_available(self) -> list[dict[str, Any]]:
        """List all registered connector types with metadata."""
        result = []
        for cls in self._connectors.values():
            instance = cls()
            result.append({
                "connector_type": instance.connector_type,
                "display_name": instance.display_name,
                "auth_method": instance.auth_method,
                "industries": instance.industries,
                "required_scopes": instance.required_scopes,
            })
        return result

    def list_for_industry(self, industry: str) -> list[dict[str, Any]]:
        """List connectors available for a specific industry."""
        return [
            c for c in self.list_available()
            if industry in c["industries"] or not c["industries"]
        ]

    @property
    def count(self) -> int:
        return len(self._connectors)


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_registry: ConnectorRegistry | None = None


def init_connector_registry() -> ConnectorRegistry:
    """Initialize the global connector registry with built-in connectors."""
    global _registry
    _registry = ConnectorRegistry()

    # Import and register built-in connectors.
    # Each connector module is imported lazily to avoid import errors
    # if optional dependencies (e.g., specific API SDKs) aren't installed.
    _safe_register("cyrenza.connectors.finance.quickbooks", "QuickBooksConnector")
    _safe_register("cyrenza.connectors.legal.clio", "ClioConnector")
    _safe_register("cyrenza.connectors.marketing.google_analytics", "GoogleAnalyticsConnector")
    _safe_register("cyrenza.connectors.marketing.hubspot", "HubSpotConnector")
    _safe_register("cyrenza.connectors.business.bamboohr", "BambooHRConnector")
    _safe_register("cyrenza.connectors.mcp_bridge", "MCPBridgeConnector")
    # Phase H.5 (2026-05-16) — email connectors. Gmail covers Google
    # Workspace; Outlook covers Microsoft 365 + outlook.com.
    _safe_register("cyrenza.connectors.email.gmail", "GmailConnector")
    _safe_register("cyrenza.connectors.email.outlook", "OutlookConnector")
    # Phase H.5 batch 2 (2026-05-16) — file / drive connectors.
    # Google Drive covers Google Workspace + personal drive; OneDrive
    # covers M365 OneDrive + SharePoint document libraries.
    _safe_register(
        "cyrenza.connectors.drive.google_drive", "GoogleDriveConnector",
    )
    _safe_register(
        "cyrenza.connectors.drive.onedrive", "OneDriveConnector",
    )
    # Phase H.5 batch 3 (2026-05-16) — team-chat connectors.
    # Slack covers Slack workspaces; Teams covers Microsoft Teams.
    _safe_register("cyrenza.connectors.chat.slack", "SlackConnector")
    _safe_register("cyrenza.connectors.chat.teams", "TeamsConnector")

    logger.info("connector_registry_initialized", count=_registry.count)
    return _registry


def _safe_register(module_path: str, class_name: str) -> None:
    """Import and register a connector, logging but not crashing on failure."""
    try:
        import importlib
        mod = importlib.import_module(module_path)
        cls = getattr(mod, class_name)
        _registry.register(cls)
    except (ImportError, AttributeError) as e:
        logger.debug("connector_registration_skipped", module=module_path, error=str(e)[:200])


def get_connector_registry() -> ConnectorRegistry:
    """Get the global connector registry (lazy init if needed)."""
    global _registry
    if _registry is None:
        _registry = init_connector_registry()
    return _registry
