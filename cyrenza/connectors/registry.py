"""
Connector registry — static catalog of available connector types.
Follows the same singleton pattern as tools/registry.py.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.connectors.base import BaseConnector

logger = structlog.get_logger(__name__)

_COSTAR_CATALOG_ENTRY = {
    "connector_type": "costar",
    "display_name": "CoStar",
    "auth_method": "api_key",
    "required_scopes": [],
    "capability": "runtime_cre_data",
}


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
                "required_scopes": instance.required_scopes,
            })
        return result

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

    # CRE-first connector surface. Keep connectors that can feed deal
    # documents into the vault; transaction-grade CRE data stays exposed
    # through runtime tools such as costar_query rather than this sync registry.
    _safe_register("cyrenza.connectors.email.gmail", "GmailConnector")
    _safe_register("cyrenza.connectors.email.outlook", "OutlookConnector")
    _safe_register(
        "cyrenza.connectors.drive.google_drive", "GoogleDriveConnector",
    )
    _safe_register(
        "cyrenza.connectors.drive.onedrive", "OneDriveConnector",
    )

    logger.info("connector_registry_initialized", count=_registry.count)
    return _registry


def _safe_register(module_path: str, class_name: str) -> None:
    """Import and register a connector, logging but not crashing on failure."""
    try:
        import importlib
        mod = importlib.import_module(module_path)
        cls = getattr(mod, class_name)
        registry = _registry
        if registry is None:
            raise RuntimeError("Connector registry is not initialized")
        registry.register(cls)
    except (ImportError, AttributeError) as e:
        logger.debug("connector_registration_skipped", module=module_path, error=str(e)[:200])


def get_connector_registry() -> ConnectorRegistry:
    """Get the global connector registry (lazy init if needed)."""
    global _registry
    if _registry is None:
        _registry = init_connector_registry()
    return _registry


def available_connector_catalog() -> list[dict[str, Any]]:
    """Return the exact five CRE-relevant connected sources."""
    sync_sources = [
        {**entry, "capability": "deal_evidence"}
        for entry in get_connector_registry().list_available()
    ]
    return [*sync_sources, dict(_COSTAR_CATALOG_ENTRY)]
