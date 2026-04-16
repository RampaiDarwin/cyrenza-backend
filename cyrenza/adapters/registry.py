"""
Adapter registry — catalog of available output adapters.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.adapters.base import BaseAdapter

logger = structlog.get_logger(__name__)


class AdapterRegistry:
    """Registry of available output adapter types."""

    def __init__(self) -> None:
        self._adapters: dict[str, type[BaseAdapter]] = {}

    def register(self, adapter_cls: type[BaseAdapter]) -> None:
        instance = adapter_cls()
        atype = instance.adapter_type
        if atype in self._adapters:
            logger.warning("adapter_duplicate_registration", type=atype)
            return
        self._adapters[atype] = adapter_cls
        logger.debug("adapter_registered", type=atype, name=instance.display_name)

    def get(self, adapter_type: str) -> type[BaseAdapter] | None:
        return self._adapters.get(adapter_type)

    def instantiate(self, adapter_type: str) -> BaseAdapter | None:
        cls = self._adapters.get(adapter_type)
        return cls() if cls else None

    def list_available(self) -> list[dict[str, Any]]:
        result = []
        for cls in self._adapters.values():
            instance = cls()
            result.append({
                "adapter_type": instance.adapter_type,
                "display_name": instance.display_name,
            })
        return result

    @property
    def count(self) -> int:
        return len(self._adapters)


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_registry: AdapterRegistry | None = None


def init_adapter_registry() -> AdapterRegistry:
    global _registry
    _registry = AdapterRegistry()

    _safe_register("cyrenza.adapters.google_sheets", "GoogleSheetsAdapter")
    _safe_register("cyrenza.adapters.slack", "SlackAdapter")

    logger.info("adapter_registry_initialized", count=_registry.count)
    return _registry


def _safe_register(module_path: str, class_name: str) -> None:
    try:
        import importlib
        mod = importlib.import_module(module_path)
        cls = getattr(mod, class_name)
        _registry.register(cls)
    except (ImportError, AttributeError) as e:
        logger.debug("adapter_registration_skipped", module=module_path, error=str(e)[:200])


def get_adapter_registry() -> AdapterRegistry:
    global _registry
    if _registry is None:
        _registry = init_adapter_registry()
    return _registry
