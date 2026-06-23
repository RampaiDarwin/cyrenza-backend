"""Capability 4 — runtime-query connector protocol.

Distinct from the sync-into-Vault :class:`BaseConnector` pattern: a
runtime connector is queried AT INFERENCE TIME from a tool and does
NOT pull content into the Vault. Results stream straight back to the
calling agent for immediate reasoning.

Design decisions (see the plan's partnership-model note):

  * **BYO credentials.** Tenants supply their own Westlaw / CapIQ /
    CoStar keys via the admin credential-upload flow. Cyrenza stores
    them encrypted via the existing Fernet envelope pattern on
    :class:`ConnectorConfigRow` — the same infra that powers the
    sync connectors — so no new DB surface is needed.
  * **Free-tier fallback.** Every connector exposes a
    :meth:`query_free` path that uses an open data source (SEC EDGAR,
    CourtListener, Federal Register) so a tenant without a paid
    subscription still gets useful output. The tool wrapper
    dispatches to ``query_paid`` when credentials are configured and
    falls through to ``query_free`` otherwise.
  * **Cost guardrails.** The tool wrapper consults
    :func:`cyrenza.billing.runtime_connector_spend.check_and_reserve`
    before every paid call and records the cost after. Daily caps
    live in ``TenantQuotaRow``; breaches raise
    :class:`cyrenza.tools.base.ErrorCode.QUOTA_EXCEEDED` so the
    agent falls back to the free path automatically.

A runtime query returns :class:`RuntimeQueryResult` — a flat list of
:class:`RuntimeQueryItem` records the tool serialises into the
unified web-search result shape (title / url / snippet /
citation_marker / trust_tier). Keeping the shape shared means
existing artifact synthesis + marker registry + quality gate all
consume domain-native results without any branch.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass(frozen=True)
class RuntimeQueryItem:
    """One record returned by a runtime connector.

    ``citation_marker`` is emitted by the connector itself (not
    reconstructed downstream) so the artifact synthesis layer can
    copy-paste it into generated text without knowing about CapIQ /
    Westlaw / CoStar specifics. Marker formats live in
    :mod:`cyrenza.tools.artifact_synthesis.provenance`.
    """

    title: str
    url: str
    domain: str
    snippet: str
    citation_marker: str
    trust_tier: str = "primary"
    published_at: date | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RuntimeQueryResult:
    """Result shape the tool wrapper unwraps into the unified
    web-search shape. ``source`` is one of ``"paid" | "free"`` so
    downstream code can see whether a paid provider was actually
    queried or the connector fell back to the free path."""

    items: list[RuntimeQueryItem]
    source: str = "paid"
    estimated_cost_usd: float = 0.0


class BaseRuntimeConnector(ABC):
    """Abstract runtime connector.

    Subclasses implement the paid path (:meth:`query_paid`) against
    their vendor's API and the free path (:meth:`query_free`) against
    a public data source. The tool wrapper is the only caller — it
    selects which path to run based on credential availability and
    the tenant's remaining daily spend budget.
    """

    # Connector identifier — mirrors the sync BaseConnector contract
    # so the registry can house both types behind one lookup surface.
    connector_type: str = ""

    # Industries this connector serves — used by the agent-YAML
    # renderer to decide which agents get the tool in their default
    # loadout. Keeps finance tools out of legal agents, etc.
    industries: tuple[str, ...] = ()

    # Rough per-query estimated cost. Populated per subclass; feeds
    # :func:`check_and_reserve` on every paid call.
    estimated_cost_per_query_usd: float = 0.0

    @abstractmethod
    async def query_paid(
        self,
        *,
        query: str,
        credentials: Mapping[str, Any],
        limit: int = 10,
    ) -> RuntimeQueryResult:
        """Hit the paid vendor API with tenant-supplied credentials."""
        ...

    @abstractmethod
    async def query_free(
        self,
        *,
        query: str,
        limit: int = 10,
    ) -> RuntimeQueryResult:
        """Fall back to an open data source. Always available —
        must not require any credentials or config."""
        ...


__all__ = [
    "BaseRuntimeConnector",
    "RuntimeQueryItem",
    "RuntimeQueryResult",
]
