"""Cardinality-capped label bucket for tenant-scoped metrics.

Prometheus label cardinality is the #1 cause of metric-storage blow-ups.
At ~200 tenants this is not yet a problem; at ~10k it would be. The
``TenantLabelCap`` bounds the label set to the first ``max_tenants``
observed; everything after is bucketed as ``_other_``. The set is
stable: once a tenant is tracked, it stays tracked — new joiners just
can't evict existing ones.

This is intentionally simple. If a tenant's traffic volume demands its
own label, raise ``max_tenants`` or (for long-term solutions) switch
to a tenant-scoped aggregator outside Prometheus.

All operations are lock-protected so concurrent request handlers can
safely call :meth:`label` from multiple tasks.
"""

from __future__ import annotations

import hashlib
import hmac
import threading

OTHER_LABEL = "_other_"


class TenantLabelCap:
    """Bounded set of tracked tenant labels."""

    def __init__(self, max_tenants: int = 200) -> None:
        if max_tenants <= 0:
            raise ValueError("max_tenants must be positive")
        self._tracked: set[str] = set()
        self._max = max_tenants
        self._lock = threading.Lock()

    def label(self, tenant_id: str) -> str:
        """Return a bounded pseudonymous label, never the tenant identifier."""
        if not tenant_id:
            return OTHER_LABEL
        pseudonym = _tenant_pseudonym(tenant_id)
        with self._lock:
            if pseudonym in self._tracked:
                return pseudonym
            if len(self._tracked) < self._max:
                self._tracked.add(pseudonym)
                return pseudonym
            return OTHER_LABEL

    def tracked_count(self) -> int:
        with self._lock:
            return len(self._tracked)

    def reset(self) -> None:
        """Test helper — clears the tracked set."""
        with self._lock:
            self._tracked.clear()


# Module-level singleton. Cap matches typical enterprise deployment size;
# override at import time if a larger tenant base needs individual series.
TENANT_LABEL_CAP = TenantLabelCap(max_tenants=200)


def tenant_label(tenant_id: str) -> str:
    """Convenience wrapper over the module-level singleton."""
    return TENANT_LABEL_CAP.label(tenant_id)


def _tenant_pseudonym(tenant_id: str) -> str:
    from cyrenza.config import get_settings

    settings = get_settings()
    secret = (
        str(getattr(settings, "metrics_tenant_hash_secret", "") or "").strip()
        or str(settings.jwt_secret)
    )
    digest = hmac.new(
        secret.encode("utf-8"),
        tenant_id.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"tenant_{digest[:20]}"
